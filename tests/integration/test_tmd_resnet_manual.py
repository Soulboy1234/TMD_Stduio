"""Synthetic optional-backend integration; no TensorFlow or weight reads."""

from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

from thermodensity.core.config import AppSettings
from thermodensity.core.exceptions import ModelError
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

    def bind_orbit(self, masks):
        return lambda features: self.member_samples(features, masks)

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


def test_manual_orbit_csv_and_custom_ensemble(tmp_path, orbit_request, monkeypatch):
    from thermodensity.orbit.schemas import EnvironmentConfig
    from thermodensity.services.orbit_service import OrbitService

    runtime = SyntheticRuntime()
    models = ModelService.from_settings(AppSettings(data_root=tmp_path))
    models.registry = ModelRegistry([TmdResNet(runtime)])
    service = OrbitService(models, tmp_path)
    csv = Path(__file__).parents[2] / "docs/examples/tmd_resnet_orbit_synthetic.csv"

    inputs = []

    def members(features, masks):
        inputs.append(features.copy())
        assert features.shape == (1, 67) and len(masks[0]) == 10
        return np.linspace(1e-12, 3e-12, 10)

    monkeypatch.setattr(runtime, "member_samples", members, raising=False)
    try:
        option = service.options()["models"][0]
        assert option["enabled"] and "batch_rows" not in option["model_options"]
        assert option["supported_driver_modes"] == ["database", "manual"]
        config = EnvironmentConfig.model_validate(
            {
                **orbit_request.environment.model_dump(),
                "kind": "model",
                "model": "tmd_resnet",
                "density_kg_m3": None,
                "model_options": [("mc_samples", "10"), ("mc_seed", "42")],
                **service.environment_input(
                    {"model": "tmd_resnet", "source": "synthetic CSV"}, csv.read_bytes()
                ),
            }
        )
        start = orbit_request.initial_state.epoch
        env = models.prepare_orbit_evaluator(config, (start, orbit_request.end))
        assert env.provenance["sampling"]["mc_seed"] == 42
        assert env.provenance["sampling"]["pole_policy"] == "exact_pole_lon_0_first_sample_v1"
        # Check a marker on an interior knot not visited by any preparation probe.
        raw = config.model_dump(mode="json")
        number_density = dict(raw["drivers"])["sw_n"][3]
        number_density["samples"].insert(1, [(start + timedelta(seconds=5)).isoformat(), 999.99])
        raw["scenario"] = "historical"
        with pytest.raises(ValueError, match="sw_n"):
            models.prepare_orbit_evaluator(
                EnvironmentConfig.model_validate(raw), (start, orbit_request.end)
            )
        raw["scenario"] = "hypothetical"
        hypothetical = models.prepare_orbit_evaluator(
            EnvironmentConfig.model_validate(raw), (start, orbit_request.end)
        )
        assert any("sw_n" in w and "假设" in w for w in hypothetical.provenance["warnings"])
        point = env.sample(start, 0, 0, 400000)
        for offset in (0, 15.125, 0.25):
            stamp = start + timedelta(seconds=offset)
            full = env.sample(stamp, -12, 179, 420000)
            stage = env.sample_stage(stamp, -12, 179, 420000)
            np.testing.assert_array_equal(inputs[-1], inputs[-2])
            assert stage.density_kg_m3 == full.density_kg_m3
            assert stage.drivers == "{}" and full.drivers != "{}"
        assert not np.array_equal(inputs[-1], inputs[-3])
        with pytest.raises(ModelError, match="300"):
            env.sample_stage(start, 0, 0, 299999)
        with pytest.raises(ValueError, match="coverage"):
            env.sample_stage(start - timedelta(seconds=1), 0, 0, 420000)
        np.testing.assert_allclose(point.density_kg_m3, 2e-12)
        np.testing.assert_allclose(point.density_std_kg_m3, np.std(np.linspace(1e-12, 3e-12, 10)))
    finally:
        models.close()
