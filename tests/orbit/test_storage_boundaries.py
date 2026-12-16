"""Orbit persistence failures with synthetic manifests and empty trajectory files."""

import json
from unittest.mock import Mock
from uuid import uuid4

import pytest

from thermodensity.core.files import file_sha256
from thermodensity.services.orbit_inputs import import_spacecraft_csv
from thermodensity.services.orbit_store import OrbitStore, OrbitWriter


@pytest.fixture
def stored(tmp_path):
    repository = Mock(database_path=tmp_path / "db" / "test.duckdb")
    repository.is_purged.return_value = False
    store = OrbitStore(tmp_path / "orbits", repository)
    run_id = str(uuid4())
    directory = store.directory(run_id)
    directory.mkdir(parents=True)
    stamp = "2025-01-01T00:00:00Z"
    # Keep unrelated rollback, cancellation and pagination tests on a verified v1 record.
    for filename in (
        "request",
        "spacecraft_snapshot",
        "environment_snapshot",
        "eop_snapshot",
        "diagnostics",
    ):
        (directory / f"{filename}.json").write_text("{}", encoding="utf-8")
    OrbitWriter(directory / "trajectory.nc", stamp).close()
    manifest = dict(
        schema_version=1,
        run_id=run_id,
        name="original",
        epoch=stamp,
        actual_end=stamp,
        created_at=stamp,
        model="fixture",
        status="partial",
        partial=True,
        sha256={file.name: file_sha256(file) for file in directory.iterdir()},
    )
    (directory / "manifest.json").write_text(json.dumps(manifest))
    return store, directory, run_id


@pytest.mark.parametrize("existing", [True, False])
def test_failed_rename_restores_both_directory_and_display(stored, existing):
    store, directory, run_id = stored
    display = directory / "display.json"
    if existing:
        display.write_text('{"name":"old"}')
    original = store.manifest(run_id)
    store.repository.update_display.side_effect = OSError("index unavailable")
    with pytest.raises(OSError, match="index unavailable"):
        store.rename(run_id, "replacement")
    assert display.exists() is existing
    assert list(store.root.iterdir()) == [directory]
    assert store.manifest(run_id) == original


def test_recovery_keeps_partial_and_refuses_ambiguous_ids(stored):
    store, directory, run_id = stored
    partial = store.root / ".partial"
    partial.mkdir()
    assert store.recover() == ["uncommitted partial orbit retained: .partial"]
    assert partial.exists()
    store.repository.record.assert_called_once()
    with pytest.raises(ValueError, match="invalid run ID"):
        store.directory(run_id.replace("-", ""))
    (store.root / f"renamed__{run_id}").mkdir()
    with pytest.raises(ValueError, match="duplicate"):
        store.directory(run_id)
    assert directory.is_dir()


def test_manifest_validates_shape_identity_and_display_target(stored):
    store, directory, run_id = stored
    file = directory / "manifest.json"
    manifest = json.loads(file.read_text())
    file.write_text("[]")
    with pytest.raises(ValueError, match="structure"):
        store.manifest(run_id)
    file.write_text(json.dumps(manifest | {"run_id": str(uuid4())}))
    with pytest.raises(ValueError, match="mismatch"):
        store.manifest(run_id)
    file.write_text(json.dumps(manifest))
    (directory / "display.json").symlink_to(file)
    with pytest.raises(ValueError, match="presentation"):
        store.manifest(run_id)


def test_empty_writer_has_no_accepted_trajectory(stored):
    store, directory, run_id = stored
    writer = OrbitWriter(directory / "trajectory.nc", store.manifest(run_id)["epoch"])
    try:
        writer.append([])
        assert writer.count == 0
    finally:
        writer.close()
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["sha256"]["trajectory.nc"] = file_sha256(directory / "trajectory.nc")
    path.write_text(json.dumps(manifest), "utf-8")
    with pytest.raises(ValueError, match="no accepted"):
        store.read(run_id)


@pytest.mark.parametrize(
    "content,message",
    [
        (b"\xff", "UTF-8"),
        ("time_utc,unknown", "recognized"),
        ("time_utc", "no parameter"),
        ("time_utc,mass_kg\n2025-01-01T00:00:00Z,", "row 2"),
        ("time_utc,cd,cd", "recognized"),
    ],
)
def test_import_rejects_ambiguous_spacecraft_columns(content, message):
    with pytest.raises(ValueError, match=message):
        import_spacecraft_csv(content, "step")


def test_spacecraft_csv_size_limit_applies_before_decoding():
    with pytest.raises(ValueError, match="2 MiB"):
        import_spacecraft_csv(b"\xff" * (2 * 1024 * 1024 + 1), "step")


def test_orbit_download_refuses_invalid_or_unavailable_export(tmp_path, monkeypatch):
    from thermodensity.services.orbit_service import OrbitService

    models = Mock()
    models.history.database_path = tmp_path / "fixture.duckdb"
    service = OrbitService(models, tmp_path)
    monkeypatch.setattr(service.store.repository, "is_purged", lambda _: False)
    run_id = str(uuid4())
    with pytest.raises(ValueError, match="invalid ID"):
        service.download(run_id, uuid4().hex)
    with pytest.raises(ValueError, match="unavailable"):
        service.download(run_id, str(uuid4()))


def test_orbit_averages_never_replace_invalid_or_cancelled_input(stored):
    from threading import Event

    from thermodensity.core.exceptions import SimulationCancelled
    from thermodensity.services.orbit_analysis import orbit_averages

    store, directory, run_id = stored
    target = directory / "manifest.json"
    original = target.read_bytes()
    cache = directory / "orbit_averages.cache.json"
    cache.symlink_to(target)
    with pytest.raises(ValueError, match="cache path"):
        orbit_averages(store, run_id, Event())
    assert target.read_bytes() == original
    cache.unlink()
    cancelled = Mock()
    cancelled.is_set.side_effect = [False, True]
    with pytest.raises(SimulationCancelled):
        orbit_averages(store, run_id, cancelled)
    assert not cache.exists()


@pytest.mark.parametrize("stage", ["inputs", "csv", "plot", "publish"])
def test_orbit_export_cancellation_removes_staging(stored, tmp_path, monkeypatch, stage):
    import h5netcdf

    from thermodensity.core.exceptions import SimulationCancelled
    from thermodensity.export import orbit_export

    store, directory, run_id = stored
    trajectory = directory / "trajectory.nc"
    with h5netcdf.File(trajectory, "w") as data:
        data.dimensions["sample"] = 1
        data.attrs["valid_count"] = 1
        for name in ("elapsed_s", "altitude_m", "longitude_deg", "latitude_deg"):
            data.create_variable(name, ("sample",), float)[:] = [0.0]
    metadata = directory / "manifest.json"
    manifest = json.loads(metadata.read_text())
    manifest["sha256"]["trajectory.nc"] = file_sha256(trajectory)
    metadata.write_text(json.dumps(manifest))
    monkeypatch.setattr(store, "read", Mock(side_effect=AssertionError("display page in export")))
    monkeypatch.setattr(orbit_export, "orbit_averages", Mock(return_value={}))
    monkeypatch.setattr(
        orbit_export, "draw_orbit", lambda _, path, track: path.write_bytes(b"fixture")
    )
    cancelled = Mock()
    stages = ["inputs"] * len(manifest["sha256"]) + ["csv", "plot", "publish"]
    cancelled.is_set.side_effect = [False] * stages.index(stage) + [True]
    output = tmp_path / "exports"
    with pytest.raises(SimulationCancelled):
        orbit_export.export_orbit(store, output, run_id, cancelled)
    assert not list((output / run_id).iterdir())
    assert store.manifest(run_id)["sha256"] == manifest["sha256"]


def test_reference_csv_requires_metadata_and_bounded_input():
    from threading import Event

    from thermodensity.services.orbit_comparison import import_reference

    with pytest.raises(ValueError, match="对象"):
        import_reference([], Event())
    with pytest.raises(ValueError, match="2 MiB"):
        import_reference(dict(kind="synthetic", source="test", content_base64=None), Event())


def test_daily_export_keeps_every_minute_beyond_the_display_budget(stored, tmp_path, monkeypatch):
    """Four synthetic UTC days with every minute flagged as a forcing boundary."""
    from threading import Event
    from zipfile import ZipFile

    import numpy as np

    from thermodensity.export import orbit_export

    store, directory, run_id = stored
    nc = directory / "trajectory.nc"
    start = "2025-01-01T00:00:00Z"
    writer = OrbitWriter(nc, start)
    try:
        writer.append(
            [
                dict(
                    elapsed_s=i * 60,
                    input_boundary=1,
                    latitude_deg=0,
                    longitude_deg=0,
                    altitude_m=400000 - i,
                    semimajor_axis_m=6778137 - i,
                    drag_semimajor_change_m=-i,
                )
                for i in range(5761)
            ]
        )
    finally:
        writer.close()
    metadata = directory / "manifest.json"
    manifest = json.loads(metadata.read_text())
    manifest["actual_end"] = "2025-01-05T00:00:00Z"
    manifest["sha256"]["trajectory.nc"] = file_sha256(nc)
    metadata.write_text(json.dumps(manifest))

    def verify_plot(columns, path, track):
        np.testing.assert_array_equal(columns["elapsed_s"], np.arange(5761) * 60)
        assert track["source_count"] == 5761
        path.write_bytes(b"synthetic PNG fixture")

    monkeypatch.setattr(orbit_export, "draw_orbit", verify_plot)
    output = tmp_path / "exports"
    result = orbit_export.export_orbit(store, output, run_id, Event())
    with ZipFile(output / run_id / result["download_name"]) as archive:
        daily = json.loads(archive.read("orbit_averages.json"))["daily"]
        assert daily["complete_count"] == 4
        assert daily["rows"][-1]["mean_drag_semimajor_drop_m"] == 1440
        assert len(archive.read("trajectory.csv").splitlines()) == 5762
