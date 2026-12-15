"""Transaction and download tests using only synthetic files under tmp_path."""

import errno
import json
from io import BytesIO
from threading import Event
from unittest.mock import Mock
from uuid import uuid4
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.schemas import DensityField, SimulationRequest
from thermodensity.services import result_purge
from thermodensity.services.result_archive import ResultArchiveService


@pytest.fixture
def purger(tmp_path):
    service = result_purge.ResultPurger(tmp_path / "db" / "fixture.duckdb")
    service.repository = Mock()
    service.repository.model_file_references.return_value = ([], set())
    return service


def test_purge_only_removes_unshared_files_with_identifiable_owners(purger):
    root = purger.root
    cache = root / "cache"
    cache.mkdir()
    shared = cache / "shared"
    owned = cache / "one"
    protected = root / "raw" / "data"
    protected.parent.mkdir()
    for item in (shared, owned, protected):
        item.write_bytes(b"fixture")
    purger.repository.model_file_references.return_value = (
        [("a", str(path)) for path in (shared, owned, protected)] + [("b", str(shared))],
        {"old"},
    )
    directory = root / "exports/results"
    directory.mkdir(parents=True)
    broken = directory / "broken.zip"
    broken.write_bytes(b"corrupt")
    for name, owners in (("exclusive", ["a", "old"]), ("shared", ["a", "b"])):
        with ZipFile(directory / f"{name}.zip", "w") as archive:
            for index, run_id in enumerate(owners):
                archive.writestr(f"result-{index}.json", json.dumps({"run_id": run_id}))
    manifest = root / "perturbations" / "source.json"
    manifest.parent.mkdir()
    manifest.write_text('{"source_run_id":"a"}')
    array = manifest.with_suffix(".npy")
    array.write_bytes(b"fixture")
    result = purger.purge({"model": ["a"]}, Event())
    assert result["removed_paths"] == 4 and len(result["warnings"]) == 2
    assert not any(p.exists() for p in (manifest, array, owned, directory / "exclusive.zip"))
    assert all(p.is_file() for p in (broken, shared, protected, directory / "shared.zip"))
    purger.repository.commit_purge.assert_called_once_with({"model": ["a"]})


@pytest.mark.parametrize("stage", ["plan", "commit", "cleanup"])
def test_purge_recovers_at_transaction_boundaries(purger, stage, monkeypatch):
    source = purger.root / "cache" / "result"
    source.parent.mkdir()
    source.write_bytes(b"original")
    purger.repository.model_file_references.return_value = ([("a", str(source))], set())
    with monkeypatch.context() as patch:
        if stage == "plan":
            # Inject an exception before even creating a plan, without allocating disk space.
            patch.setattr(
                result_purge, "atomic_output", Mock(side_effect=OSError(errno.ENOSPC, "fixture"))
            )
        elif stage == "commit":
            purger.repository.commit_purge.side_effect = OSError("fixture")
        else:
            patch.setattr(result_purge.shutil, "rmtree", Mock(side_effect=OSError("fixture")))
        if stage == "cleanup":
            result = purger.purge({"model": ["a"]}, Event())
            assert "重试" in result["warnings"][0]
            assert not source.exists() and any(purger.staging.iterdir())
        else:
            with pytest.raises(OSError, match="fixture"):
                purger.purge({"model": ["a"]}, Event())
            assert source.read_bytes() == b"original"
            assert not any(purger.staging.iterdir())
    purger.repository.purge_committed.return_value = stage == "cleanup"
    purger.recover()
    assert not any(purger.staging.iterdir())
    assert source.exists() == (stage != "cleanup")


def test_recover_abandoned_plan_preserves_unknown_slots(purger):
    folder = purger.staging / "one"
    folder.mkdir(parents=True)
    purger.recover()
    assert not folder.exists()
    folder.mkdir()
    slot = folder / "0"
    slot.write_bytes(b"retained")
    with pytest.raises(ValueError, match="清单缺失"):
        purger.recover()
    plan = folder / "plan.json"
    plan.write_text("{}")
    with pytest.raises(ValueError, match="缺少选择"):
        purger.recover()
    assert slot.read_bytes() == b"retained"
    purger.repository.purge_committed.assert_not_called()


def test_rollback_refuses_conflicts_and_non_numeric_slots(purger):
    folder = purger.staging / "run"
    folder.mkdir(parents=True)
    saved = folder / "0"
    saved.write_bytes(b"saved")
    existing = purger.root / "cache" / "one"
    existing.parent.mkdir()
    existing.write_bytes(b"current")
    for slot, reason in (("one", "无效"), ("0", "目标已存在")):
        with pytest.raises(ValueError, match=reason):
            purger.rollback(folder, {"entries": [{"slot": slot, "source": "cache/one"}]})
    assert saved.read_bytes() == b"saved" and existing.read_bytes() == b"current"


@pytest.mark.parametrize("level", ["root", "folder", "plan", "source"])
def test_recovery_does_not_follow_symlinks(purger, level):
    other = purger.root / "safe"
    other.mkdir()
    target = other / "file"
    target.write_bytes(b"retained")
    link = {
        "root": purger.staging,
        "folder": purger.staging / "one",
        "plan": purger.staging / "one/plan.json",
        "source": purger.root / "cache" / "reference",
    }[level]
    link.parent.mkdir(parents=True, exist_ok=True)
    if level in ("root", "folder"):
        link.symlink_to(other, target_is_directory=True)
    else:
        link.symlink_to(target)
    with pytest.raises(ValueError, match="无效|符号链接"):
        if level == "source":
            purger.local(str(link))
        else:
            purger.recover()
    assert target.read_bytes() == b"retained"


@pytest.fixture
def synthetic_field():
    request = SimulationRequest(
        model="synthetic", time=["2025-01-01T00:00:00Z"], altitude_km=400, latitude=0, longitude=0
    )
    return DensityField(
        request,
        "1",
        np.array([1e-12]),
        run_id="a",
        density_std_kg_m3=np.array([2e-14]),
        temperature_k=np.array([900.0]),
        exospheric_temperature_k=np.array([980.0]),
        species_number_density={"O": np.array([1e13])},
    )


def test_archive_round_trips_science_arrays_and_units(tmp_path, synthetic_field):
    service = ResultArchiveService(tmp_path)
    response = service.export(
        [synthetic_field], [{"run_id": "a", "missing": np.float32(np.nan)}], Event()
    )
    with ZipFile(service.download(response["download_url"].split("=")[-1])) as archive:
        metadata = json.loads(archive.read("result-1.json"))
        assert metadata["record"]["missing"] is None
        assert metadata["units"]["temperature_k"] == "K"
        with np.load(BytesIO(archive.read("result-1.npz")), allow_pickle=False) as arrays:
            for key, expected in {
                "temperature_k": 900,
                "exospheric_temperature_k": 980,
                "O_number_density_m3": 1e13,
                "density_std_kg_m3": 2e-14,
            }.items():
                np.testing.assert_array_equal(arrays[key], [expected])
                assert key in archive.read("result-1.csv").decode().splitlines()[0].split(",")


@pytest.mark.parametrize("before_cancel", [1, 2])
def test_cancel_during_or_after_csv_never_publishes_archive(
    tmp_path, synthetic_field, before_cancel
):
    service = ResultArchiveService(tmp_path)
    cancelled = Mock()
    cancelled.is_set.side_effect = [False] * before_cancel + [True]
    with pytest.raises(SimulationCancelled):
        service.export([synthetic_field], [], cancelled)
    assert not list(service.root.iterdir())


def test_archive_missing_inputs_and_cancelled_observations(tmp_path):
    service = ResultArchiveService(tmp_path)
    with pytest.raises(ValueError, match="没有"):
        service.export([], [], Event())
    with pytest.raises(ValueError, match="没有"):
        service.export_observations(pd.DataFrame(), Event())
    with pytest.raises(ValueError, match="无效"):
        service.download(uuid4().hex)
    with pytest.raises(ValueError, match="不存在"):
        service.download(str(uuid4()))
    cancelled = Mock()
    cancelled.is_set.side_effect = [False, True]
    with pytest.raises(SimulationCancelled):
        service.export_observations(pd.DataFrame({"synthetic": [1]}), cancelled)
    assert not list(service.root.iterdir())


def test_invalid_trash_and_purge_selections_never_open_database(tmp_path):
    from thermodensity.services.result_lifecycle import ResultLifecycleService

    path = tmp_path / "fixture.duckdb"
    service = ResultLifecycleService(path)
    run_id = uuid4()
    for ids, reason in (
        ([], "选择无效"),
        ([str(run_id)] * 2, "选择无效"),
        ([run_id.hex], "ID 无效"),
    ):
        with pytest.raises(ValueError, match=reason):
            service.trash("model", ids)
        with pytest.raises(ValueError, match=reason):
            service.purge("orbit", ids, Event())
    valid = [str(run_id)]
    for selection in (
        None,
        {},
        {"unknown": valid},
        {"orbit": [None]},
        {"model": valid, "orbit": []},
    ):
        with pytest.raises(ValueError, match="选择无效"):
            service.purge_selection(selection, Event())
    with pytest.raises(ValueError, match="选择无效"):
        service.purge("model", [str(uuid4()) for _ in range(101)], Event())
    assert not path.exists()


@pytest.mark.parametrize(
    "payload,reason",
    [
        ([], "顶层"),
        ({"demo": []}, "参数对象"),
        ({"demo": {"flux": {}}}, "必须包含"),
        ({"demo": {"flux": {"values": 1, "unit": 42, "time_tags": []}}}, "字符串"),
    ],
)
def test_manual_driver_file_contract(tmp_path, payload, reason):
    from thermodensity.services.manual_drivers import load_manual_drivers

    path = tmp_path / "synthetic.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match=reason):
        load_manual_drivers(path)
