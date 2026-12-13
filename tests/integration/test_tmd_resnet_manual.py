"""Synthetic optional-backend integration; no TensorFlow or weight reads."""

from pathlib import Path

import numpy as np

from thermodensity.core.config import AppSettings
from thermodensity.core.grid import GridRequest
from thermodensity.models.registry import ModelRegistry
from thermodensity.models.tmd_resnet import TmdResNet
from thermodensity.services.history_service import HistoryService
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.model_service import ModelService
from thermodensity.services.simulation_service import SimulationService


class SyntheticRuntime:
    version = "synthetic-no-backend"

    def __init__(self):
        self.limits = []
        self.seeds = []

    def availability(self):
        return None

    def native_samples(self, features, members, seed, *, batch_rows):
        self.limits.append(batch_rows)
        self.seeds.append(seed)
        return np.broadcast_to(
            np.linspace(1e-12, 3e-12, members)[:, None], (members, len(features))
        )


def test_manual_service_history_and_stochastic_cache_policy(tmp_path, monkeypatch):
    from thermodensity.models.tmd_resnet import batching

    snapshots = iter([(30 * 1024**3, 1), (30 * 1024**3, 2)])
    monkeypatch.setattr(batching, "memory_snapshot", lambda: next(snapshots))
    runtime = SyntheticRuntime()
    models = ModelService.from_settings(AppSettings(data_root=tmp_path))
    models.registry = ModelRegistry([TmdResNet(runtime)])
    service = SimulationService(models, tmp_path)
    manual = load_manual_drivers(Path(__file__).parents[2] / "docs/examples/tmd_resnet_manual.json")
    request = GridRequest(
        "tmd_resnet", "2008-08-08T12:00:00Z", 400, driver_mode="manual", chunk_size=1000
    )
    try:
        first = service.run([request], manual)[0]
        assert len(runtime.limits) > 1 and set(runtime.limits) == {32768}
        expected = list(range(0, request.grid.size, request.chunk_size))
        assert runtime.seeds == expected
        runtime.seeds.clear()
        runtime.limits.clear()
        second = service.run([request], manual)[0]
        assert set(runtime.limits) == {8192}
        assert runtime.seeds == expected
        assert second.calculation_metadata["max_batch_rows"] == 8192
        a, b = models.history.get(first.run_id), models.history.get(second.run_id)
        assert a["status"] == b["status"] == "success"
        assert a["cache_key"] != b["cache_key"]
        assert a["cached_from_run_id"] is b["cached_from_run_id"] is None
        reopened = HistoryService(models.history, service.cache).open_result(first.run_id)
        np.testing.assert_array_equal(reopened.density_std_kg_m3, first.density_std_kg_m3)
        assert reopened.species_number_density == {}
        assert reopened.calculation_metadata["mc_samples"] == 30
        assert reopened.calculation_metadata["max_batch_rows"] == 32768
        assert (
            reopened.calculation_metadata["seed_schedule"] == "mc_seed_plus_global_block_start_v1"
        )
        history = HistoryService(models.history, service.cache)
        requests, supplied, _ = history.prepare_rerun([first.run_id])
        assert requests[0].model_options["batch_rows"] == "32768"
        runtime.limits.clear()
        runtime.seeds.clear()
        service.run(requests, supplied)
        assert set(runtime.limits) == {32768} and runtime.seeds == expected
        assert {item["parameter"] for item in a["inputs"]} == set(manual["tmd_resnet"])
    finally:
        models.close()
