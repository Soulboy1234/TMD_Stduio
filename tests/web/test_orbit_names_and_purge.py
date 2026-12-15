"""Naming, rename integrity and confirmed deletion in disposable offline workspaces."""

import json
from contextlib import contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from threading import Event
from uuid import uuid4
from zipfile import ZipFile

import pytest
from conftest import grid_payload, wait_job

from thermodensity.core.exceptions import SimulationCancelled, StorageError
from thermodensity.data.database.schema import connect
from thermodensity.services.orbit_service import OrbitService
from thermodensity.services.result_lifecycle import ResultLifecycleService


def orbit_payload(name=""):
    data = json.loads(
        (Path(__file__).parents[1] / "fixtures/orbit/synthetic_request.json").read_text()
    )
    data.update(name=name, end="2025-01-01T00:01:00Z", output_step_s=10)
    data["forces"]["drag"] = True
    return data


def completed(client, endpoint, payload):
    code, job = client.post(endpoint, payload)
    assert code == 202, job
    result = wait_job(client, job["id"])
    assert result["status"] == "completed", result
    return result["result"]


def purge(client, kind, ids):
    return completed(
        client,
        "/api/results/purge",
        {
            "kind": kind,
            "run_ids": ids,
            "confirm": "permanently_delete",
        },
    )


def default_name(number):
    return f"Run{datetime.now().astimezone():%Y%m%d}{number:03d}"


def test_default_counter_and_rename_preserve_science_and_support_legacy(console_factory):
    console = console_factory()
    client = console.client
    service = console.state.workspace.orbit
    assert client.get("/api/orbit/options")[1]["next_name"] == default_name(1)
    result = completed(client, "/api/orbit/run", orbit_payload())
    run_id, original = result["run_id"], result["manifest"]
    assert original["name"] == default_name(1)
    directory = service.store.directory(run_id)
    assert directory.name.startswith(
        f"{default_name(1)}_20250101T000000Z_20250101T000100Z_恒定密度_已完成__"
    )
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    # Simulate an existing UUID-only directory, retaining every byte.
    legacy = directory.with_name(run_id)
    directory.rename(legacy)
    assert client.post("/api/orbit/rename", {"run_id": run_id, "name": "试验 / A"})[0] == 200
    directory = service.store.directory(run_id)
    assert directory.name.startswith("试验_A_")
    assert {name: sha256((directory / name).read_bytes()).hexdigest() for name in hashes} == hashes
    assert client.get(f"/api/orbit/request?run_id={run_id}")[1]["name"] == "试验 / A"
    assert json.loads((directory / "request.json").read_text())["name"] == default_name(1)
    rebuilt = OrbitService(service.models, service.data_root)
    assert rebuilt.history()["runs"][0]["name"] == "试验 / A"
    assert rebuilt.history()["next_name"] == default_name(2)
    assert client.post("/api/orbit/rename", {"run_id": run_id, "name": "  "})[0] == 400
    assert client.post("/api/orbit/rename", {"run_id": run_id, "name": "bad\nname"})[0] == 400
    exported = completed(client, "/api/orbit/export", {"run_id": run_id})
    file = service.download(run_id, exported["export_id"])
    assert file.name == exported["download_name"]
    assert file.name.startswith("试验_A_")
    with ZipFile(file) as archive:
        assert json.loads(archive.read("manifest.json"))["name"] == "试验 / A"
        assert json.loads(archive.read("request.json"))["name"] == default_name(1)
    second = completed(client, "/api/orbit/run", orbit_payload("自定义模拟"))
    assert second["manifest"]["name"] == "自定义模拟"
    assert client.get("/api/orbit/history")[1]["next_name"] == default_name(3)


def test_confirmed_orbit_purge_removes_files_exports_and_cannot_recover(console_factory):
    import shutil

    console = console_factory()
    client = console.client
    service = console.state.workspace.orbit
    run_id = completed(client, "/api/orbit/run", orbit_payload())["run_id"]
    directory = service.store.directory(run_id)
    backup = directory.parent.parent.parent / f"synthetic-backup-{run_id}"
    shutil.copytree(directory, backup)
    exported = completed(client, "/api/orbit/export", {"run_id": run_id})
    file = service.download(run_id, exported["export_id"])
    assert client.post("/api/results/purge", {"kind": "orbit", "run_ids": [run_id]})[0] == 400
    code, job = client.post(
        "/api/results/purge",
        {
            "kind": "orbit",
            "run_ids": [run_id],
            "confirm": "permanently_delete",
        },
    )
    assert code == 202
    assert wait_job(client, job["id"])["status"] == "failed"  # active result cannot be purged
    assert directory.exists()
    client.post("/api/results/delete", {"kind": "orbit", "run_ids": [run_id]})
    outcome = purge(client, "orbit", [run_id])
    assert outcome["recoverable"] is False
    assert not directory.exists() and not file.exists()
    assert client.get("/api/results/trash")[1]["results"] == []
    shutil.copytree(backup, directory)  # stale copied bytes must not bypass the purge tombstone
    assert service.store.recover()
    assert service.history()["runs"] == []
    assert service.history()["next_name"] == default_name(2)  # no reuse after permanent deletion
    assert client.post("/api/results/restore", {"kind": "orbit", "run_ids": [run_id]})[0] == 400
    assert client.get(f"/api/orbit/trajectory?run_id={run_id}")[0] == 400


def test_model_purge_preserves_shared_cache_then_removes_last_reference(console_factory):
    from thermodensity.services.result_archive import ResultArchiveService

    console = console_factory()
    client = console.client
    repo = console.state.workspace.simulation.history
    completed(client, "/api/simulation", grid_payload())
    first = client.get("/api/library?kind=grid")[1]["results"][0]
    first_id = first["models"][0]["run_id"]
    other_id = first["models"][1]["run_id"]
    exported = completed(client, "/api/results/export", {"result_ids": [first["id"]]})
    bundle = ResultArchiveService(console.state.settings.data_root).download(
        exported["download_url"].split("=")[1]
    )
    file = Path(repo.get(first_id)["output_path"])
    completed(client, "/api/simulation", grid_payload())
    second = client.get("/api/library?kind=grid")[1]["results"][0]
    second_id = second["models"][0]["run_id"]
    assert repo.get(second_id)["output_path"] == str(file)
    client.post("/api/results/delete", {"kind": "model", "run_ids": [first_id]})
    purge(client, "model", [first_id])
    assert repo.get(first_id) is None
    with connect(console.state.settings.database_path) as connection:
        assert connection.execute(
            "SELECT request, calculation_metadata, task_id, model_name, output_path "
            "FROM model_runs WHERE run_id=?",
            [first_id],
        ).fetchone() == (None, None, None, None, None)
    assert client.post("/api/results/delete", {"kind": "model", "run_ids": [first_id]})[0] == 400
    assert file.is_file() and repo.get(second_id) is not None
    assert bundle.is_file()  # a shared download remains while another contained run is retained
    # Invalid restoration must not resurrect a removed in-memory group.
    assert client.post("/api/results/restore", {"kind": "model", "run_ids": [first_id]})[0] == 400
    client.post("/api/results/delete", {"kind": "model", "run_ids": [second_id]})
    # A tombstone makes the entire restore batch invalid, even after a valid ID.
    status, _ = client.post("/api/results/restore", {"run_ids": [second_id, first_id]})
    assert status == 400
    assert [r["run_id"] for r in client.get("/api/results/trash")[1]["results"]] == [second_id]
    purge(client, "model", [second_id])
    assert not file.exists()
    assert repo.get(second_id) is None
    client.post("/api/results/delete", {"kind": "model", "run_ids": [other_id]})
    purge(client, "model", [other_id])
    assert not bundle.exists()


def test_purge_selection_rejects_ambiguous_requests_and_accepts_orbit_only(console_factory):
    console = console_factory()
    client = console.client
    orbit = completed(client, "/api/orbit/run", orbit_payload())["run_id"]
    service = console.state.workspace.results
    service.trash("orbit", [orbit])
    payload = {"selection": {"orbit": [orbit]}, "confirm": "permanently_delete"}
    for endpoint in ("delete", "restore"):
        assert client.post(f"/api/results/{endpoint}", payload)[0] == 400
    endpoint = "/api/results/purge"
    status, job = client.post(endpoint, {**payload, "kind": "orbit", "run_ids": [orbit]})
    assert status == 202
    assert wait_job(client, job["id"])["status"] == "failed"
    assert [item["run_id"] for item in service.list_trash()] == [orbit]
    assert completed(client, endpoint, payload)["selection"] == {"orbit": [orbit]}
    assert not service.list_trash()


def test_purge_mixed_selection_over_100_only_removes_confirmed_trash(console_factory):
    console = console_factory()
    client = console.client
    completed(client, "/api/simulation", grid_payload())
    grid = client.get("/api/library?kind=grid")[1]["results"][0]
    model, retained = [item["run_id"] for item in grid["models"]]
    repo = console.state.workspace.simulation.history
    file = Path(repo.get(model)["output_path"])
    orbit = completed(client, "/api/orbit/run", orbit_payload())["run_id"]
    directory = console.state.workspace.orbit.store.directory(orbit)
    # Synthetic history entries exercise a large selection without running more models.
    with connect(console.state.settings.database_path) as connection:
        rows = connection.execute("""
            INSERT INTO model_runs (run_id, model_id, model_version, time_utc, altitude_km, status)
            SELECT uuid(), 'fixture', '1', current_timestamp, 400, 'failed' FROM range(100)
            RETURNING run_id::VARCHAR
        """).fetchall()
    extra = [row[0] for row in rows]
    service = console.state.workspace.results
    service.trash("model", extra)
    assert client.post("/api/results/delete", {"kind": "model", "run_ids": [model]})[0] == 200
    selection = {"model": [model, *extra], "orbit": [orbit]}
    endpoint = "/api/results/purge"
    assert client.post(endpoint, {"selection": selection})[0] == 400
    payload = {"selection": selection, "confirm": "permanently_delete"}
    # The active orbit invalidates the whole selection, including valid density records.
    status, job = client.post(endpoint, payload)
    assert status == 202
    failed = wait_job(client, job["id"])
    assert failed["status"] == "failed" and "回收站" in failed["error"]
    with pytest.raises(ValueError, match="回收站"):
        service.repository.commit_purge(selection)
    assert repo.get(model)["output_path"] == str(file)
    assert file.is_file() and directory.is_dir()
    assert len(service.list_trash()) == 101
    service.trash("orbit", [orbit])
    service.trash("model", [retained])  # added after selection, never confirmed
    outcome = completed(client, endpoint, payload)
    assert outcome["selection"] == selection and outcome["recoverable"] is False
    assert not directory.exists() and not file.exists()
    assert [item["run_id"] for item in service.list_trash()] == [retained]
    assert repo.get(model) is None and repo.get(extra[-1]) is None
    assert client.post("/api/results/restore", {"kind": "model", "run_ids": [retained]})[0] == 200
    # The remaining model can reopen without resurrecting its purged peer.
    assert console.state.library.get(grid["id"]).run_ids == (retained,)


def test_purge_batch_failure_cancel_and_commit_failure_restore_files(console_factory, monkeypatch):
    import thermodensity.data.repositories.result_lifecycle as module

    console = console_factory()
    client = console.client
    service = console.state.workspace.orbit
    lifecycle = console.state.workspace.results
    ids = [completed(client, "/api/orbit/run", orbit_payload())["run_id"] for _ in range(2)]
    dirs = [service.store.directory(run_id) for run_id in ids]
    before = {str(p): sha256(p.read_bytes()).hexdigest() for d in dirs for p in d.iterdir()}
    # Recheck inside the write transaction, even if a preflight selection is stale.
    lifecycle.trash("orbit", ids[:1])
    with pytest.raises(ValueError, match="回收站"):
        lifecycle.repository.commit_purge({"orbit": ids})
    assert [r["run_id"] for r in lifecycle.list_trash()] == ids[:1]
    assert [r["run_id"] for r in service.history()["runs"]] == ids[1:]
    client.post("/api/results/delete", {"kind": "orbit", "run_ids": ids})
    with pytest.raises(ValueError, match="回收站"):
        lifecycle.purge("orbit", [ids[0], str(uuid4())], Event())
    cancelled = Event()
    cancelled.set()
    with pytest.raises(SimulationCancelled):
        lifecycle.purge("orbit", ids, cancelled)
    original = module.transaction

    @contextmanager
    def failing_commit(database):
        with original(database) as connection:
            yield connection
            raise OSError("synthetic transaction failure")

    monkeypatch.setattr(module, "transaction", failing_commit)
    with pytest.raises(StorageError, match="synthetic"):
        lifecycle.purge("orbit", ids, Event())
    assert {name: sha256(Path(name).read_bytes()).hexdigest() for name in before} == before
    assert {r["run_id"] for r in lifecycle.list_trash()} == set(ids)
    with connect(console.state.settings.database_path) as connection:
        assert connection.execute("SELECT count(*) FROM result_purges").fetchone()[0] == 0
    assert not list((console.state.settings.data_root / ".result-purge").iterdir())


def test_purge_cleanup_retry_and_uncommitted_staging_recovery(console_factory, monkeypatch):
    import thermodensity.services.result_purge as module

    console = console_factory()
    root = console.state.settings.data_root
    database = console.state.settings.database_path
    service = console.state.workspace.orbit
    run_id = completed(console.client, "/api/orbit/run", orbit_payload())["run_id"]
    directory = service.store.directory(run_id)
    console.state.workspace.results.trash("orbit", [run_id])
    folder = root / ".result-purge" / str(uuid4())
    folder.mkdir(parents=True)
    plan = {
        "selection": [["orbit", run_id]],
        "entries": [
            {"source": directory.relative_to(root).as_posix(), "slot": "0"},
        ],
    }
    (folder / "plan.json").write_text(json.dumps(plan))
    directory.rename(folder / "0")
    ResultLifecycleService(database)  # crash before DB commit rolls the move back
    assert directory.is_dir() and not folder.exists()
    original = module.shutil.rmtree
    monkeypatch.setattr(
        module.shutil, "rmtree", lambda path: (_ for _ in ()).throw(OSError("busy"))
    )
    result = console.state.workspace.results.purge("orbit", [run_id], Event())
    assert result["warnings"] and not directory.exists()
    monkeypatch.setattr(module.shutil, "rmtree", original)
    ResultLifecycleService(database)  # committed staging is physically removed on reopen
    assert not list((root / ".result-purge").iterdir())


def test_recovery_preserves_staging_without_a_purge_selection(console_factory):
    settings = console_factory().state.settings
    folder = settings.data_root / ".result-purge" / str(uuid4())
    folder.mkdir(parents=True)
    plan = {"selection": [], "entries": [{"source": "cache/fixture.bin", "slot": "0"}]}
    (folder / "plan.json").write_text(json.dumps(plan))
    (folder / "0").write_bytes(b"synthetic staged result")
    with pytest.raises(ValueError, match="恢复清单"):
        ResultLifecycleService(settings.database_path)
    assert (folder / "0").read_bytes() == b"synthetic staged result"


def test_purge_rejects_symlink_and_cancellation_after_move_rolls_back(console_factory, monkeypatch):
    console = console_factory()
    service = console.state.workspace.orbit
    lifecycle = console.state.workspace.results
    result = completed(console.client, "/api/orbit/run", orbit_payload())
    run_id = result["run_id"]
    directory = service.store.directory(run_id)
    lifecycle.trash("orbit", [run_id])
    external = console.state.settings.data_root.parent / "protected-synthetic-fixture"
    directory.rename(external)
    directory.symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="path|链接"):
        lifecycle.purge("orbit", [run_id], Event())
    assert (external / "trajectory.nc").is_file()
    directory.unlink()
    external.rename(directory)
    event = Event()
    rename = Path.rename

    def cancel_after_move(path, target):
        result = rename(path, target)
        if path == directory:
            event.set()
        return result

    monkeypatch.setattr(Path, "rename", cancel_after_move)
    with pytest.raises(SimulationCancelled):
        lifecycle.purge("orbit", [run_id], event)
    assert (directory / "trajectory.nc").is_file()
    assert lifecycle.list_trash()[0]["run_id"] == run_id


def test_schema_seven_upgrade_keeps_old_results_and_trash(console_factory):
    from thermodensity.data.database.schema import initialize_database, transaction

    console = console_factory()
    result = completed(console.client, "/api/orbit/run", orbit_payload("历史名称"))
    run_id = result["run_id"]
    directory = console.state.workspace.orbit.store.directory(run_id)
    before = sha256((directory / "trajectory.nc").read_bytes()).hexdigest()
    lifecycle = console.state.workspace.results
    lifecycle.trash("orbit", [run_id])
    database = console.state.settings.database_path
    with transaction(database) as connection:
        connection.execute("DROP TABLE density_results")
        connection.execute("DROP TABLE result_purges")
        connection.execute("DROP TABLE orbit_run_creations")
        connection.execute("DELETE FROM schema_migrations WHERE version>=8")
    initialize_database(database)
    initialize_database(database)
    assert lifecycle.list_trash()[0]["run_id"] == run_id
    assert console.state.workspace.orbit.history()["next_name"] == default_name(2)
    assert sha256((directory / "trajectory.nc").read_bytes()).hexdigest() == before


def test_daily_name_uses_creation_date_counts_custom_names_and_survives_purge(
    console_factory, monkeypatch
):
    from thermodensity.data.database.schema import transaction
    from thermodensity.data.repositories.orbit_runs import OrbitRunRepository

    console = console_factory()
    service = console.state.workspace.orbit
    now = datetime.now().astimezone()
    first = completed(console.client, "/api/orbit/run", orbit_payload("自定义组"))["run_id"]
    assert service.history()["next_name"] == default_name(2)
    service.store.repository.record(service.store.manifest(first))  # recovery is idempotent
    assert service.history()["next_name"] == default_name(2)
    tomorrow = now + timedelta(days=1)
    monkeypatch.setattr(OrbitRunRepository, "local_now", staticmethod(lambda: tomorrow))
    assert service.history()["next_name"] == f"Run{tomorrow:%Y%m%d}001"
    # A run created yesterday but purged today must not inflate today's sequence.
    with transaction(service.store.repository.database_path) as connection:
        connection.execute(
            "UPDATE orbit_run_creations SET created_at=? WHERE run_id=?", [now, first]
        )
    console.state.workspace.results.trash("orbit", [first])
    purge(console.client, "orbit", [first])
    assert service.history()["next_name"] == f"Run{tomorrow:%Y%m%d}001"
    monkeypatch.setattr(OrbitRunRepository, "local_now", staticmethod(lambda: now))
    assert service.history()["next_name"] == default_name(2)


def test_daily_counter_pads_three_digits_and_does_not_truncate_overflow(console_factory):
    from thermodensity.data.database.schema import transaction

    service = console_factory().state.workspace.orbit
    with transaction(service.store.repository.database_path) as connection:
        connection.execute(
            "INSERT INTO orbit_run_creations SELECT uuid(), current_timestamp FROM range(999)"
        )
    assert service.history()["next_name"] == default_name(1000)
