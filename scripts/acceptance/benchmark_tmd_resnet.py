"""Real local weights: author encoding, Manual Service, and orbit-point MC benchmark.

Offline, synthetic manual scenario derived from the author's manual notebook.
Not an observation or independent scientific validation. Never reads the research folder.
Run: uv run --extra tmd-resnet python scripts/acceptance/benchmark_tmd_resnet.py
"""

import argparse
import ast
import json
import platform
import tempfile
from collections.abc import Callable
from functools import partial
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from thermodensity.core.config import AppSettings
from thermodensity.core.schemas import SimulationRequest
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.registry import ModelRegistry
from thermodensity.models.tmd_resnet import TmdResNet
from thermodensity.models.tmd_resnet.batching import DEFAULT_ROWS
from thermodensity.models.tmd_resnet.features import HISTORY_NAMES, encode
from thermodensity.models.tmd_resnet.runtime import (
    ROOT,
    WEIGHT_SHA256,
    Runtime,
    make_masks,
    summarize,
)
from thermodensity.services.manual_drivers import load_manual_drivers
from thermodensity.services.model_service import ModelService

PROJECT = Path(__file__).resolve().parents[2]


def reference_prediction() -> Any:
    """Compile the unchanged author function without importing notebook/UI dependencies."""
    tree = ast.parse((ROOT / "reference" / "tool.py.txt").read_text())
    body: list[ast.stmt] = [
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "prediction_SYMH_AE_IMF_TMDModel"
    ]
    scope: dict[str, Any] = {"np": np}
    exec(compile(ast.Module(body=body, type_ignores=[]), "local_author_tool", "exec"), scope)
    return scope["prediction_SYMH_AE_IMF_TMDModel"]


def request() -> SimulationRequest:
    return SimulationRequest(
        model="tmd_resnet",
        time="2008-08-08T12:00:00Z",
        altitude_km=400,
        latitude=0,
        longitude=0,
        driver_mode="manual",
    )


def author_args(req: SimulationRequest, values: Any) -> list[Any]:
    t = req.time_utc.ravel().tolist()
    return [
        np.array([x.hour + x.minute / 60 + (x.second + x.microsecond / 1e6) / 3600 for x in t]),
        np.array([x.timetuple().tm_yday for x in t]),
        req.longitude_deg.ravel(),
        req.latitude_deg.ravel(),
        req.altitude_km.ravel(),
        values["f107"].ravel(),
        values["f107a"].ravel(),
        *(
            np.column_stack((np.full(req.time_utc.size, 1), values[n].reshape(-1, 7)))
            for n in HISTORY_NAMES
        ),
    ]


def check_member_masks(runtime: Runtime, features: Any) -> list[dict[str, int]]:
    """Probe all saved Dropout operators and the seven task-owned mask tensors."""
    layers = [layer for layer in runtime.network.layers if type(layer).__name__ == "Dropout"]
    assert len(layers) == 7
    checks = []
    for k in (1, 10, 30, 37, 60, 100):
        masks = make_masks(k, 42)

        # Ones expose every actual Bernoulli decision, including units normally at zero.
        def native_masks(tensors: Any) -> list[Any]:
            runtime.tf.random.set_seed(42)
            return [
                layer(runtime.tf.ones(mask.shape), training=True).numpy()
                for layer, mask in zip(layers, tensors, strict=True)
            ]

        native = native_masks(masks)
        for a, b in zip(native, native_masks(masks), strict=True):
            np.testing.assert_array_equal(a, b)
        for ensemble in (native, list(masks)):
            assert len({a.tobytes() for a in ensemble}) == 7
            for mask in ensemble:
                assert np.unique(mask, axis=0).shape[0] == k
                assert set(np.unique(mask)) == {0, 2.5}
        # Force a memory break between two identical points and replay the complete run.
        points = np.repeat(features, 2, axis=0)
        samples = runtime.native_samples(points, k, 42, batch_rows=k)
        np.testing.assert_array_equal(samples, runtime.native_samples(points, k, 42, batch_rows=k))
        assert samples.shape == (k, 2) and not np.array_equal(samples[:, 0], samples[:, 1])
        predict = runtime.bind_orbit(masks)
        orbit = predict(features)
        np.testing.assert_array_equal(orbit, predict(features))
        np.testing.assert_allclose(
            orbit, runtime.member_samples(features, masks), rtol=2e-5, atol=2e-18
        )
        for values in (samples, orbit):
            mean, std = summarize(values)
            np.testing.assert_array_equal(mean, values.mean(axis=0))
            np.testing.assert_array_equal(std, values.std(axis=0, ddof=0))
            assert np.all(std == 0) if k == 1 else np.all(std > 0)
        checks.append({"members": k, "native_layers": len(native), "orbit_layers": len(masks)})
    return checks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=PROJECT / "data/tmd-resnet-benchmark.json")
    parser.add_argument("--repeats", type=int, default=12)
    args = parser.parse_args()
    if args.repeats < 3:
        parser.error("--repeats must be >=3")
    runtime = Runtime()
    start = perf_counter()
    runtime.load()
    cold = perf_counter() - start
    manual = load_manual_drivers(PROJECT / "docs/examples/tmd_resnet_manual.json")["tmd_resnet"]
    req = request()
    adapter = TmdResNet(runtime)
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), req, manual)
    features = encode(req, drivers)
    mask_checks = check_member_masks(runtime, features)
    prediction = reference_prediction()
    original = author_args(req, drivers.values)

    class Capture:
        def predict(self, x: Any, **kwargs: Any) -> Any:
            np.testing.assert_array_equal(np.asarray(x, np.float32), features)
            return np.ones((len(x), 1))

    prediction(Capture(), *original)
    with tempfile.TemporaryDirectory(prefix="tmd-manual-") as temp:
        service = ModelService.from_settings(AppSettings(data_root=Path(temp)))
        service.registry = ModelRegistry([adapter])
        try:
            field = service.run(req, manual)
            assert field.run_id is not None
            record = service.history.get(field.run_id)
            assert record and record["calculation_metadata"]["weights_sha256"] == WEIGHT_SHA256
        finally:
            service.close()
    assert field.density_std_kg_m3 is not None
    native = runtime.native_samples(features, 30, 0)
    replay = runtime.native_samples(features, 30, 0)
    np.testing.assert_array_equal(native, replay)
    mean, std = summarize(native)
    np.testing.assert_allclose(field.density_kg_m3, mean[0], rtol=0, atol=0)
    np.testing.assert_allclose(field.density_std_kg_m3, std[0], rtol=0, atol=0)

    class NativeAuthor:
        def predict(self, x: Any, **kwargs: Any) -> Any:
            return runtime.network(np.asarray(x, np.float32), training=True).numpy()

    runtime.tf.random.set_seed(0)
    author_native = np.array([prediction(NativeAuthor(), *original).item() for _ in range(30)])
    old = runtime.native_samples(features, 30, 0, serial=True)
    np.testing.assert_allclose(author_native, old[:, 0], rtol=1e-6, atol=1e-19)
    runtime.tf.random.set_seed(0)
    repeated = [np.repeat(arg, 30, axis=0) for arg in original]
    author_batch = prediction(NativeAuthor(), *repeated).ravel()
    np.testing.assert_allclose(author_batch, native[:, 0], rtol=1e-6, atol=1e-19)
    assert np.unique(native).size > 1
    assert not np.array_equal(native, runtime.native_samples(features, 30, 42))
    # Identical inputs on both sides of the split must not reuse a mask sequence.
    boundary = DEFAULT_ROWS // 30
    repeated_points = np.repeat(features, 2 * boundary + 1, axis=0)
    split = runtime.native_samples(repeated_points, 30, 42)
    np.testing.assert_array_equal(split, runtime.native_samples(repeated_points, 30, 42))
    assert np.unique(split.T, axis=0).shape[0] == len(repeated_points)
    np.testing.assert_allclose(
        [author_native.mean(), author_native.std(ddof=0)],
        np.asarray(summarize(old)).ravel(),
        rtol=1e-6,
        atol=1e-19,
    )
    np.testing.assert_allclose(
        [author_batch.mean(), author_batch.std(ddof=0)],
        [float(field.density_kg_m3), float(field.density_std_kg_m3)],
        rtol=1e-6,
        atol=1e-19,
    )

    masks = make_masks(30, 2026)
    serial = runtime.member_samples(features, masks, serial=True)
    batch = runtime.member_samples(features, masks)
    np.testing.assert_allclose(serial, batch, rtol=2e-5, atol=2e-18)
    np.testing.assert_array_equal(batch, runtime.member_samples(features, masks))

    class ControlledAuthor:
        def __init__(self) -> None:
            self.member = 0

        def predict(self, x: Any, **kwargs: Any) -> Any:
            i = self.member
            self.member += 1
            return runtime.controlled(
                np.asarray(x, np.float32), tuple(m[i : i + 1] for m in masks)
            ).numpy()

    author = ControlledAuthor()
    reference = np.array([prediction(author, *original).item() for _ in range(30)])
    np.testing.assert_allclose(reference, batch, rtol=2e-5, atol=2e-18)
    # Verify each point separately; members of different spatial points are never pooled.
    second = features.copy()
    second[:, 6:8] = (np.sin(np.pi / 4), np.cos(np.pi / 4))
    second_serial = runtime.member_samples(second, masks, serial=True)
    second_batch = runtime.member_samples(second, masks)
    np.testing.assert_allclose(second_serial, second_batch, rtol=2e-5, atol=2e-18)
    # Member chunks retain original indices, including a final short chunk.
    chunks = [
        runtime.member_samples(features, tuple(m[i : i + 7] for m in masks))
        for i in range(0, 30, 7)
    ]
    np.testing.assert_allclose(np.concatenate(chunks), batch, rtol=2e-5, atol=2e-18)

    # Predeclare pilot-derived six-sigma tolerance, then evaluate independent holdout seeds.
    # Original native Keras predict: 30 repeated rows in one call, independent row masks.
    groups = 64
    runtime.tf.random.set_seed(2026)

    def distribution(first_seed: int) -> tuple[Any, Any]:
        a, b = [], []
        for seed in range(first_seed, first_seed + groups):
            a.append(runtime.network.predict(np.repeat(features, 30, axis=0), verbose=0))
            b.append(runtime.member_samples(features, make_masks(30, seed + 10000)) * 1e12)

        # A seeded graph on Metal can replay the same entire batch on every call.
        assert np.unique(np.stack(a), axis=0).shape[0] == groups, "Repeated Dropout batches"

        def stats(v: Any) -> Any:
            arr = np.asarray(v).reshape(groups, 30) / 1e12
            return np.column_stack((arr.mean(axis=1), arr.std(axis=1, ddof=0)))

        return stats(a), stats(b)

    pilot_a, pilot_b = distribution(100)
    tolerances = 6 * np.sqrt((pilot_a.var(axis=0, ddof=1) + pilot_b.var(axis=0, ddof=1)) / groups)
    hold_a, hold_b = distribution(1000)
    differences = np.abs(hold_a.mean(axis=0) - hold_b.mean(axis=0))
    assert np.all(differences <= tolerances), (differences, tolerances)

    # Compare the deployed sampler to independent frozen masks with the same pilot rule.
    def batch_stats(start: int) -> Any:
        draws = np.stack(
            [
                runtime.native_samples(features, 30, seed)[:, 0]
                for seed in range(start, start + groups)
            ]
        )
        assert np.unique(draws, axis=0).shape[0] == groups
        return np.column_stack((draws.mean(axis=1), draws.std(axis=1, ddof=0)))

    pilot_batch = batch_stats(100)
    batch_limits = 6 * np.sqrt(
        (pilot_batch.var(axis=0, ddof=1) + pilot_b.var(axis=0, ddof=1)) / groups
    )
    batch_delta = np.abs(batch_stats(1000).mean(axis=0) - hold_b.mean(axis=0))
    assert np.all(batch_delta <= batch_limits), (batch_delta, batch_limits)

    def author_loop(members: int) -> Any:
        return np.stack([prediction(runtime.network, *original) for _ in range(members)])

    measurements = []
    for members in (10, 30, 60):
        fixed = make_masks(members, 2026)
        functions: dict[str, Callable[[], Any]] = {
            "author_predict_loop": partial(author_loop, members),
            "resident_native_loop": partial(
                runtime.native_samples, features, members, 0, serial=True
            ),
            "native_batch": partial(runtime.native_samples, features, members, 0),
            "controlled_serial": partial(runtime.member_samples, features, fixed, serial=True),
            "controlled_batch": partial(runtime.member_samples, features, fixed),
            "orbit_resident_batch": partial(runtime.bind_orbit(fixed), features),
        }
        np.testing.assert_array_equal(
            functions["orbit_resident_batch"](), functions["controlled_batch"]()
        )
        for call in functions.values():
            call()
        times: dict[str, list[float]] = {name: [] for name in functions}
        # Alternate execution order to reduce drift from thermal/frequency effects.
        for turn in range(args.repeats):
            for name in list(functions)[:: 1 if turn % 2 == 0 else -1]:
                start = perf_counter()
                functions[name]()
                times[name].append((perf_counter() - start) * 1000)
        row: dict[str, Any] = {"members": members, "repeats": args.repeats}
        for name, values in times.items():
            row[name] = {
                "median_ms": float(np.median(values)),
                "p95_ms": float(np.percentile(values, 95)),
            }
        for name in ("author_predict_loop", "resident_native_loop", "controlled_serial"):
            row[f"speedup_vs_{name}"] = (
                row[name]["median_ms"] / row["controlled_batch"]["median_ms"]
            )
        row["native_batch_speedup"] = (
            row["resident_native_loop"]["median_ms"] / row["native_batch"]["median_ms"]
        )
        row["network_calls_per_sample"] = {"serial": members, "batch": 1}
        measurements.append(row)
        print(json.dumps(row), flush=True)
    import resource

    result = {
        "scenario": "synthetic manual constants from author notebook; not observations",
        "utc": str(req.time_utc.item()),
        "altitude_km": 400,
        "latitude": 0,
        "longitude": 0,
        "weights_sha256": WEIGHT_SHA256,
        "runtime": runtime.version,
        "numpy": np.__version__,
        "platform": platform.platform(),
        "devices": [str(x) for x in runtime.tf.config.list_physical_devices()],
        "threads": {
            "intra": runtime.tf.config.threading.get_intra_op_parallelism_threads(),
            "inter": runtime.tf.config.threading.get_inter_op_parallelism_threads(),
        },
        "cold_load_seconds": cold,
        "process_peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "manual_mean_kg_m3": float(field.density_kg_m3),
        "manual_std_kg_m3": float(field.density_std_kg_m3),
        "mc_samples": 30,
        "mc_seed": 0,
        "features_float32": features.tolist(),
        "native_members_kg_m3": native[:, 0].tolist(),
        "controlled_members_kg_m3": batch.tolist(),
        "matched_max_abs_kg_m3": float(np.max(np.abs(serial - batch))),
        "author_native_mean_std": [float(author_native.mean()), float(author_native.std())],
        "matched_mean_std": {
            "serial": [float(np.mean(serial)), float(np.std(serial))],
            "batch": [float(np.mean(batch)), float(np.std(batch))],
        },
        "statistical_check": {
            "groups": groups,
            "batch_six_sigma_tolerances": batch_limits.tolist(),
            "batch_holdout_differences": batch_delta.tolist(),
            "members_per_group": 30,
            "six_sigma_tolerances": tolerances.tolist(),
            "holdout_differences": differences.tolist(),
            "native_mean_std": hold_a.mean(axis=0).tolist(),
            "frozen_mean_std": hold_b.mean(axis=0).tolist(),
        },
        "member_masks": mask_checks,
        "checks": {
            "author_feature_exact": True,
            "service_mean_std": True,
            "author_native_mean_std": True,
            "seeded_native_replay": True,
            "two_point_member_equivalence": True,
            "member_chunk_equivalence": True,
            "frozen_mask_replay": True,
            "native_vs_frozen_distribution": True,
        },
        "timings": measurements,
        "scope": "Single density evaluation only; no whole-orbit speedup claim",
    }
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Saved {args.json}", flush=True)


if __name__ == "__main__":
    main()
