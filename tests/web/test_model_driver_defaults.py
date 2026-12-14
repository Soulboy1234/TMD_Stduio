"""Model-specific mode preference reaches bootstrap and HTTP request construction."""

from dataclasses import replace

from conftest import ExampleAdapter, grid_payload, wait_job

from thermodensity.core.schemas import DriverMode


def test_database_default_without_manual_file(console_factory):
    adapter = ExampleAdapter("tmd_resnet", delay=0)
    adapter.metadata = replace(adapter.metadata, default_driver_mode=DriverMode.DATABASE)
    console = console_factory(adapters=(adapter,))
    status, bootstrap = console.client.get("/api/bootstrap")
    assert status == 200
    assert bootstrap["models"][0]["default_mode"] == "database"
    status, job = console.client.post(
        "/api/simulation", grid_payload(models=[{"model": "tmd_resnet"}])
    )
    assert status == 202
    result = wait_job(console.client, job["id"])
    assert result["status"] == "completed"
    assert result["result"]["records"][0]["driver_mode"] == "database"


def test_tmd_gap_help_distinguishes_local_observations_from_network_search(console_factory):
    adapter = ExampleAdapter("tmd_resnet", options={"current_gap": ("linear", "error")})
    console = console_factory(adapters=(adapter,))
    status, bootstrap = console.client.get("/api/bootstrap")
    assert status == 200
    model = bootstrap["models"][0]
    note = model["mode_notes"]["database"]
    assert "3小时" not in note.replace(" ", "")
    assert "历史整窗无有效值" in note and "双侧" in note
    gap = model["option_help"]["current_gap"]
    assert gap["default"] == "linear"
    linear = gap["values"]["linear"]
    assert "不限跨度" in linear and "联网每侧补查最多 7 天" in linear and "不外推" in linear
    assert "不补缺" in gap["values"]["error"]


def test_other_models_keep_automatic_default(console_factory):
    console = console_factory(adapters=(ExampleAdapter("other", delay=0),))
    status, job = console.client.post("/api/simulation", grid_payload(models=[{"model": "other"}]))
    assert status == 202
    result = wait_job(console.client, job["id"])
    assert result["status"] == "completed"
    assert result["result"]["records"][0]["driver_mode"] == "automatic"
