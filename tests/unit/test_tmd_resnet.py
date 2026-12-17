"""Offline synthetic contract cases; ordinary tests never load the supplied weights."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from thermodensity.compute.cache import GridCache
from thermodensity.compute.grid_runner import assemble_field
from thermodensity.core.exceptions import DriverError, ModelError
from thermodensity.core.grid import GridRequest
from thermodensity.core.result import field_outputs, result_hash
from thermodensity.core.schemas import DensityField, SimulationRequest
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.tmd_resnet import TmdResNet
from thermodensity.models.tmd_resnet.features import encode, history_tags
from thermodensity.models.tmd_resnet.runtime import Runtime, make_masks, summarize
from thermodensity.services.manual_drivers import load_manual_drivers


class SyntheticRuntime:
    version = "synthetic-no-backend"

    def availability(self):
        return None

    def native_samples(self, features, members, seed, *, batch_rows):
        assert features.dtype == np.float32 and features.shape[1] == 67
        return np.tile(np.linspace(1, 3, members)[:, None], (1, len(features))) * 1e-12


def scenario(latitude=0, longitude=0, altitude=400):
    req = SimulationRequest(
        model="tmd_resnet",
        time="2008-08-08T12:00:00Z",
        altitude_km=altitude,
        latitude=latitude,
        longitude=longitude,
        driver_mode="manual",
    )
    manual = load_manual_drivers(
        Path(__file__).parents[2] / "docs/examples/tmd_resnet_manual.json"
    )["tmd_resnet"]
    adapter = TmdResNet(SyntheticRuntime())
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), req, manual)
    return req, adapter, drivers, manual


def test_author_feature_contract_and_broadcast():
    req, adapter, drivers, _ = scenario(np.array([[0], [45]]), np.array([0, 90, 180]))
    x = encode(req, drivers)
    assert x.shape == (6, 67)
    np.testing.assert_allclose(
        x[0, :11],
        [
            0,
            -1,
            np.sin(221 / 365.25 * 2 * np.pi),
            np.cos(221 / 365.25 * 2 * np.pi),
            0,
            1,
            0,
            1,
            0.5,
            np.log10(117.9) / 3,
            np.log10(134.1864197530864) / 3,
        ],
        atol=1e-7,
    )
    expected = [
        -6 / 500,
        np.log10(75) / 5,
        0.46 / 60,
        -0.06 / 60,
        0.14 / 60,
        np.log10(7.24) / 2,
        (327.75 - 200) / 900,
        (np.log10(28752) - 3) / 4,
    ]
    for group, value in enumerate(expected):
        np.testing.assert_allclose(x[:, 11 + 7 * group : 18 + 7 * group], value, rtol=1e-7)
    field = adapter.calculate(req, drivers)
    assert field.density_kg_m3.shape == (2, 3)
    np.testing.assert_allclose(field.density_kg_m3, 2e-12, rtol=1e-14, atol=0)
    np.testing.assert_allclose(
        field.density_std_kg_m3, np.std(np.linspace(1, 3, 30)) * 1e-12, rtol=1e-14, atol=0
    )
    assert field.calculation_metadata["std_ddof"] == 0
    assert field.calculation_metadata["sampling_strategy"] == "native_dropout_point_batches_v2"
    assert field.calculation_metadata["max_batch_rows"] == 32768


@pytest.mark.parametrize("change", ["width", "unit", "tag", "zero", "nan"])
def test_invalid_manual_inputs_rejected(change):
    req, adapter, _, manual = scenario()
    entry = manual["ae"]
    if change == "width":
        entry = replace(entry, values=[75] * 6)
    elif change == "unit":
        entry = replace(entry, unit="index")
    elif change == "tag":
        tags = list(entry.time_tags)
        tags[0] = "2008-08-08T11:59:00Z"
        entry = replace(entry, time_tags=tags)
    else:
        entry = replace(entry, values=[0 if change == "zero" else np.nan] * 7)
    with pytest.raises(DriverError):
        DriverResolver({}).resolve(adapter.get_metadata(), req, {**manual, "ae": entry})


def test_height_and_mode_guards_and_scalar_output():
    req, adapter, drivers, _ = scenario()
    f = adapter.calculate(req, drivers)
    assert isinstance(f.density_kg_m3, float) and isinstance(f.density_std_kg_m3, float)
    other, _, _, manual = scenario(altitude=299)
    assert not adapter.validate_inputs(other, drivers).allowed
    with pytest.raises(ModelError, match="300"):
        adapter.calculate(other, drivers)
    assert adapter.get_metadata().orbit_supported is True
    assert {x.value for x in adapter.get_metadata().supported_driver_modes} == {
        "database",
        "manual",
    }


@pytest.mark.parametrize(
    "t", [datetime(2024, 2, 29, 0, 0, tzinfo=UTC), datetime(2025, 1, 1, 0, 0, 0, 1, tzinfo=UTC)]
)
def test_window_endpoint_tags_across_leap_day_and_year(t):
    tags = history_tags(t)
    assert tags[:3] == (t, t - timedelta(hours=3), t)
    assert tags[-2:] == (t - timedelta(hours=57), t - timedelta(hours=33))
    assert tuple(x - timedelta(minutes=8) for x in tags) == history_tags(t, delayed=True)


@pytest.mark.parametrize("count", [1, 10, 30, 37, 60, 100])
def test_masks_have_independent_member_and_layer_streams(count):
    masks = make_masks(count, 42)
    again = make_masks(count, 42)
    assert len(masks) == 7
    assert len({a.tobytes() for a in masks}) == 7
    for a, b in zip(masks, again, strict=True):
        np.testing.assert_array_equal(a, b)
        assert not a.flags.writeable
        assert set(np.unique(a)) == {0, 2.5}
        assert len(np.unique(a, axis=0)) == count
    assert not np.array_equal(masks[0], masks[4])
    assert not np.array_equal(masks[0], make_masks(count, 43)[0])


def test_std_is_not_a_species_and_survives_cache(tmp_path):
    req, adapter, drivers, _ = scenario()
    grid = GridRequest("tmd_resnet", req.time_utc.item(), 400, driver_mode="manual")
    field = assemble_field(
        grid,
        "synthetic",
        {
            "density": np.full(grid.grid.shape, 2e-12),
            "density_std": np.full(grid.grid.shape, 1e-13),
        },
        drivers,
    )
    assert field.species_number_density == {}
    assert field_outputs(field).keys() == {"density", "density_std"}
    other = replace(field, density_std_kg_m3=np.zeros(grid.grid.shape))
    assert result_hash(other) != result_hash(field)
    cache = GridCache(tmp_path)
    entry = cache.publish("a" * 64, "00000000-0000-0000-0000-000000000001", field, lambda: None)
    loaded = cache.load(
        "a" * 64,
        grid,
        "synthetic",
        drivers,
        "00000000-0000-0000-0000-000000000001",
        artifact_path=entry.path,
    )
    assert loaded is not None
    np.testing.assert_array_equal(loaded.field.density_std_kg_m3, field.density_std_kg_m3)
    assert loaded.field.species_number_density == {}
    old = replace(field, density_std_kg_m3=None)
    old_entry = cache.publish("b" * 64, "00000000-0000-0000-0000-000000000002", old, lambda: None)
    loaded_old = cache.load(
        "b" * 64,
        grid,
        "synthetic",
        drivers,
        "00000000-0000-0000-0000-000000000002",
        artifact_path=old_entry.path,
    )
    assert loaded_old.field.density_std_kg_m3 is None


@pytest.mark.parametrize("std", [-1e-12, np.nan, [1e-13]])
def test_invalid_std_rejected(std):
    req, _, _, _ = scenario()
    with pytest.raises(ValueError, match="standard deviation"):
        DensityField(req, "synthetic", 2e-12, density_std_kg_m3=std)
    mean, sigma = summarize(np.ones((30, 1)) * 2e-12)
    assert mean[0] > 0 and sigma[0] < 1e-26
    with pytest.raises(ModelError):
        summarize(np.array([[np.nan]]))


def test_local_weight_and_backend_diagnostics(tmp_path, monkeypatch):
    runtime = Runtime()
    assert runtime.path.parent.name == "weights"
    assert runtime.path.parent.parent.name == "tmd_resnet"
    runtime.path = tmp_path / "absent.hdf5"
    assert not TmdResNet(runtime).get_metadata().orbit_supported
    with pytest.raises(ModelError, match="Missing model-local"):
        runtime.load()
    runtime.path.write_bytes(b"corrupt synthetic artifact")
    monkeypatch.setattr(runtime, "availability", lambda: None)
    with pytest.raises(ModelError, match="SHA-256 mismatch"):
        runtime.load()
    monkeypatch.setattr(
        "thermodensity.models.tmd_resnet.runtime.importlib.util.find_spec", lambda _: None
    )
    without_backend = Runtime()
    without_backend.path = runtime.path
    assert "optional backend" in without_backend.availability()


def test_std_exports_keep_density_units(tmp_path):
    import pandas as pd
    import xarray as xr

    from thermodensity.export.netcdf import write_netcdf
    from thermodensity.export.tables import write_table

    req, _, drivers, _ = scenario()
    grid = GridRequest("tmd_resnet", req.time_utc.item(), 400, driver_mode="manual")
    field = assemble_field(
        grid,
        "synthetic",
        {
            "density": np.full(grid.grid.shape, 2e-12),
            "density_std": np.full(grid.grid.shape, 1e-13),
        },
        drivers,
    )
    meta = {
        "quality_flags": [],
        "inputs": [],
        "driver_sources": ["synthetic"],
        "package_version": None,
        "software_version": "test",
        "git_commit": None,
    }
    write_netcdf(tmp_path / "grid.nc", grid, field, meta)
    with xr.open_dataset(tmp_path / "grid.nc", engine="h5netcdf") as ds:
        assert ds.density_std.attrs["units"] == "kg m-3"
        np.testing.assert_array_equal(ds.density_std.values[0, 0], field.density_std_kg_m3)
    write_table(tmp_path / "grid.csv", tmp_path / "grid.parquet", grid, field, meta)
    for frame in (
        pd.read_csv(tmp_path / "grid.csv", float_precision="round_trip"),
        pd.read_parquet(tmp_path / "grid.parquet"),
    ):
        np.testing.assert_array_equal(frame.density_std_kg_m3, field.density_std_kg_m3.ravel())


def test_varying_history_columns_match_frozen_author_reference():
    import json

    from thermodensity.models.drivers.manual import ManualValue

    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures/tmd_resnet/author_features.json").read_text()
    )
    req = SimulationRequest(
        model="tmd_resnet",
        time=fixture["time"],
        altitude_km=fixture["altitude_km"],
        latitude=fixture["latitude"],
        longitude=fixture["longitude"],
        driver_mode="manual",
    )
    adapter = TmdResNet(SyntheticRuntime())
    supplied = {
        r.name: ManualValue(fixture["physical_drivers"][r.name], r.unit, r.expected_tags(req))
        for r in adapter.get_metadata().required_drivers
    }
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), req, supplied)
    np.testing.assert_array_equal(
        encode(req, drivers), np.asarray(fixture["expected_float32"], np.float32)
    )


def test_native_members_share_input_and_transfer_once():
    from types import SimpleNamespace

    runtime = Runtime()
    calls = []
    seeds = []
    transfers = []
    features = np.ones((2, 67), np.float32)

    def forward(x, *, training):
        assert training and x is features
        calls.append(x)
        return np.array([[len(calls)], [10 + len(calls)]], np.float32)

    def stack(outputs):
        def transfer():
            transfers.append(True)
            return np.stack(outputs)

        return SimpleNamespace(numpy=transfer)

    runtime.network = forward
    runtime.tf = SimpleNamespace(
        random=SimpleNamespace(set_seed=seeds.append),
        convert_to_tensor=np.asarray,
        stack=stack,
    )
    samples = runtime.native_samples(features, 3, 42, serial=True)
    assert seeds == [42] and transfers == [True]
    np.testing.assert_array_equal(samples, np.array([[1, 11], [2, 12], [3, 13]]) / 1e12)


@pytest.mark.parametrize("members", [10, 30, 60])
@pytest.mark.parametrize("points", [1, 2, 5])
def test_native_batch_preserves_points_and_seed(members, points):
    from types import SimpleNamespace

    limit = 2 * members + 1
    runtime = Runtime()
    calls = []
    seeds = []
    rng = np.random.default_rng()

    def seed_rng(seed):
        nonlocal rng
        seeds.append(seed)
        rng = np.random.default_rng(seed)

    def forward(x, *, training):
        assert training
        calls.append(len(x))
        return x[:, :1] + rng.random((len(x), 1))

    runtime.network = forward
    runtime.tf = SimpleNamespace(
        random=SimpleNamespace(set_seed=seed_rng),
        concat=lambda outputs, axis: SimpleNamespace(numpy=lambda: np.concatenate(outputs, axis)),
    )
    x = np.zeros((points, 67), np.float32)
    x[:, 0] = np.arange(points)
    samples = runtime.native_samples(x, members, 42, batch_rows=limit)
    assert calls == [min(2, points - i) * members for i in range(0, points, 2)]
    assert seeds == [42]
    expected = x[:, :1] + np.random.default_rng(42).random((points, members))
    np.testing.assert_array_equal(samples, expected.T / 1e12)
    np.testing.assert_array_equal(samples, runtime.native_samples(x, members, 42, batch_rows=limit))
    assert not np.array_equal(samples, runtime.native_samples(x, members, 1, batch_rows=limit))


def test_manual_wind_speed_must_be_positive_in_every_window():
    req, adapter, _, manual = scenario()
    wind = replace(manual["sw_v"], values=[400] * 6 + [0])
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), req, {**manual, "sw_v": wind})
    with pytest.raises(ModelError, match="sw_v"):
        adapter.calculate(req, drivers)


def test_orbit_binds_masks_once_per_task(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    runtime = Runtime()
    monkeypatch.setattr(runtime, "load", lambda: None)
    uploads = []

    def constant(value):
        uploads.append(value.shape)
        return value.copy()

    def graph(x, masks):
        return SimpleNamespace(numpy=lambda: x[:, :1] + masks[0][:, :1])

    runtime.tf = SimpleNamespace(constant=constant, device=lambda _: nullcontext())
    runtime.controlled = SimpleNamespace(get_concrete_function=lambda: graph)
    x = np.ones((1, 67), dtype=np.float32)
    masks = make_masks(30, 42)
    predict = runtime.bind_orbit(masks)
    assert uploads == [v.shape for v in masks]
    for point in (x, x * 2):
        np.testing.assert_array_equal(
            predict(point), (point[0, 0] + masks[0][:, 0]).astype(float) / 1e12
        )
    with pytest.raises(ValueError, match="one"):
        predict(np.repeat(x, 2, axis=0))
    assert uploads[7:] == [(30, 67)] * 2


class RowRuntime(SyntheticRuntime):
    """Make accidental resampling of a pole observable in both moments."""

    def native_samples(self, features, members, seed, *, batch_rows):
        return super().native_samples(features, members, seed, batch_rows=batch_rows) * (
            np.arange(len(features)) + seed + 1
        )


def test_exact_poles_share_features_and_statistics_only_for_identical_inputs():
    req, _, drivers, _ = scenario(
        [90, 90, -90, -90, 89.9999, 89.9999, 90],
        [155, -8, 75, 120, 50, 75, -8],
        [400] * 6 + [401],
    )
    x = encode(req, drivers)
    np.testing.assert_array_equal(x[:4, 4:6], [[0, 1]] * 4)
    assert not np.array_equal(x[4], x[5])
    field = TmdResNet(RowRuntime()).calculate(req, drivers)
    for result in field_outputs(field).values():
        assert result[0] == result[1] != result[2] == result[3]
        assert result[4] != result[5] and result[6] != result[1]
    assert field.request.longitude_deg[0] == 155
    assert "pole_policy" in field.calculation_metadata


def test_global_poles_share_one_draw_across_block_boundaries():
    from thermodensity.compute.grid_runner import run_grid
    from thermodensity.core.grid import GlobalGrid

    req, _, drivers, _ = scenario()
    grid = GridRequest(
        "tmd_resnet", req.time_utc.item(), 400, GlobalGrid(5), driver_mode="manual", chunk_size=31
    )
    field = run_grid(grid, TmdResNet(RowRuntime()), drivers)
    for result in field_outputs(field).values():
        assert np.ptp(result[0]) == np.ptp(result[-1]) == 0
        assert np.ptp(result[1]) > 0 and result[0, 0] != result[-1, 0]


@pytest.mark.parametrize(
    ("name", "marker"), [("f107", 999.9), ("f107a", 999.9), ("sw_n", 999.99), ("sw_t", 9999999.0)]
)
def test_manual_fill_codes_include_float32_and_each_history_column(name, marker):
    req, adapter, _, manual = scenario()
    for sentinel in [marker, float(np.float32(marker)), marker - 0.01]:
        value = sentinel if name.startswith("f") else [2.0] * 4 + [sentinel, 2.0, 2.0]
        manual[name] = replace(manual[name], values=value)
        if sentinel == marker - 0.01:
            DriverResolver({}).resolve(adapter.get_metadata(), req, manual)
        else:
            with pytest.raises(DriverError, match=name):
                DriverResolver({}).resolve(adapter.get_metadata(), req, manual)


def test_explicit_hypothesis_is_recorded_and_warned(tmp_path):
    import json

    data = json.loads(
        (Path(__file__).parents[2] / "docs/examples/tmd_resnet_manual.json").read_text()
    )
    data["tmd_resnet"]["f107"].update(values=999.9, hypothetical=True)
    path = tmp_path / "manual.json"
    path.write_text(json.dumps(data))
    req, adapter, _, _ = scenario()
    manual = load_manual_drivers(path)["tmd_resnet"]
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), req, manual)
    assert manual["f107"].source.product_id == "hypothetical"
    assert manual["f107"].source.file_hash
    assert any("f107" in w and "假设" in w for w in adapter.validate_inputs(req, drivers).warnings)
    data["tmd_resnet"]["f107"]["hypothetical"] = "false"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="hypothetical"):
        load_manual_drivers(path)


def test_orbit_csv_rejects_marker_before_interpolation():
    from thermodensity.services.orbit_inputs import import_environment_csv

    data = (Path(__file__).parents[2] / "docs/examples/tmd_resnet_orbit_synthetic.csv").read_bytes()
    with pytest.raises(ValueError, match="sw_n"):
        import_environment_csv(
            data.replace(b"7.24", b"999.99", 1),
            TmdResNet(SyntheticRuntime()).get_metadata(),
            "linear",
            "test",
        )


@pytest.mark.parametrize(
    "name,value,reason",
    [
        ("ae", np.ones(6), "shape"),
        ("ae", np.zeros(7), "log10"),
        ("sw_t", np.full(7, np.nan), "nonfinite"),
        ("f107", np.array(-1.0), "log10"),
    ],
)
def test_resolved_features_still_enforce_contract(name, value, reason):
    req, adapter, drivers, _ = scenario()
    changed = replace(drivers, values={**drivers.values, name: value})
    with pytest.raises(ValueError, match=reason):
        encode(req, changed)
    assert not adapter.validate_inputs(req, changed).allowed


def test_revalidate_fill_and_mode_before_network():
    from thermodensity.core.schemas import DriverMode
    from thermodensity.models.tmd_resnet.screening import screening_summaries

    req, adapter, drivers, _ = scenario()
    assert not adapter.validate_inputs(req, replace(drivers, mode=DriverMode.DATABASE)).allowed
    bad = replace(drivers, values={**drivers.values, "bx": np.full(7, 9999.99)})
    assert any("缺测码" in msg for msg in adapter.validate_inputs(req, bad).errors)
    for method in ("legacy metadata", '{"algorithm":"unrecognized"}'):
        old = replace(
            drivers, provenance=tuple(replace(t, method=method) for t in drivers.provenance)
        )
        assert screening_summaries(old) == {}
    altered = SimulationRequest(
        model="tmd_resnet",
        time=req.time_utc.item(),
        latitude=0,
        longitude=0,
        altitude_km=400,
        driver_mode="manual",
        model_options={"mc_samples": "101"},
    )
    with pytest.raises(ModelError, match="MC"):
        adapter.calculate_grid_block(altered, drivers, point_offset=0)


def test_mask_order_and_input_checks_without_tensorflow():
    from types import SimpleNamespace

    runtime = Runtime()
    runtime.network = object()

    def controlled(x, masks):
        # Row-sensitive synthetic output, different masks must stay with their members.
        rows = x[:, :1] + sum(mask[:, :1] for mask in masks)
        return SimpleNamespace(numpy=lambda: rows)

    runtime.controlled = controlled
    point = np.ones((1, 67), np.float32)
    masks = make_masks(10, 2026)
    for bad in [masks[:-1], (*masks[:-1], masks[-1][:-1])]:
        with pytest.raises(ValueError, match="masks"):
            runtime.member_samples(point, bad)
    with pytest.raises(ValueError, match="point"):
        runtime.member_samples(np.ones((2, 67)), masks)
    with pytest.raises(ValueError, match="member count"):
        runtime.native_samples(point, 11, 0, batch_rows=10)
    for k in [0, 101, 1.5, True]:
        with pytest.raises(ValueError, match="members"):
            make_masks(k, 0)
    expected = np.array([1 + sum(float(m[i, 0]) for m in masks) for i in range(10)]) / 1e12
    for serial in (False, True):
        np.testing.assert_array_equal(runtime.member_samples(point, masks, serial=serial), expected)


def test_memory_failure_keeps_original_exception_and_does_not_retry():
    from types import SimpleNamespace
    from unittest.mock import Mock

    runtime = Runtime()
    runtime.tf = SimpleNamespace(
        random=Mock(), errors=SimpleNamespace(ResourceExhaustedError=MemoryError)
    )
    runtime.network = Mock(side_effect=MemoryError("simulated"))
    with pytest.raises(ModelError, match="30 行") as exc:
        runtime.native_samples(np.ones((2, 67)), 30, 0, batch_rows=30)
    assert isinstance(exc.value.__cause__, MemoryError)
    runtime.network.assert_called_once()


def test_window_neighbors_bound_synchronization_to_absent_edges():
    from unittest.mock import Mock

    from thermodensity.models.drivers.database import IndexedValues
    from thermodensity.models.drivers.tmd_current import with_window_neighbors
    from thermodensity.models.tmd_resnet.features import history_windows, minute_window_tags
    from thermodensity.models.tmd_resnet.screening import invalid_minutes

    t = datetime(2025, 1, 1, 12, 0, 30, tzinfo=UTC)
    assert minute_window_tags(t, t + timedelta(minutes=1)) == (
        t.replace(second=0) + timedelta(minutes=1),
    )
    with pytest.raises(ValueError, match="No minute"):
        invalid_minutes({}, "other", (0, 1), ())
    assert invalid_minutes({t.replace(second=0): 1200}, "bx", (-1000, 1000), ()) == {
        t.replace(second=0): "outside_sanity_bounds"
    }
    reader = Mock()
    reader.data.repository.neighboring_time.return_value = None
    reader.read.side_effect = lambda product, parameter, tags, unit, **kw: IndexedValues(
        dict.fromkeys(tags, 1.0), ()
    )
    result = with_window_neighbors(
        reader,
        IndexedValues({}, ()),
        Mock(),
        "BX_GSE",
        "nT",
        (t,),
        "bx",
        (-1000, 1000),
        synchronize=True,
    )
    assert reader.read.call_count == 2
    windows = history_windows(t, delayed=True)
    assert len(result.values) == 10
    assert sum(k < windows[-1][0] for k in result.values) == 5
    assert sum(k >= windows[0][1] for k in result.values) == 5
    assert all(call.kwargs["synchronize"] for call in reader.read.call_args_list)


def test_feature_transform_rejects_nonpositive_flux_and_missing_minutes():
    from types import SimpleNamespace

    from thermodensity.models.tmd_resnet.screening import screen_history

    request, _, drivers, _ = scenario()
    values = dict(drivers.values)
    values["f107"] = np.zeros_like(values["f107"])
    with pytest.raises(ValueError, match="f107 must be positive for log10"):
        encode(request, SimpleNamespace(values=values))
    with pytest.raises(ValueError, match="missing minute labels UTC"):
        screen_history({}, (request.time_utc.item(),), "bx", (-1000, 1000), ())
    with pytest.raises(ValueError, match="no extrapolation"):
        screen_history({}, (request.time_utc.item(),), "bx", (-1000, 1000), (), current_linear=True)


@pytest.mark.parametrize("members", [1, 10, 30, 37, 60, 100])
def test_sample_count_is_per_point_independent_of_memory_limit(members):
    req, adapter, drivers, _ = scenario([0, 40], [0, 60])
    request = SimulationRequest(
        model="tmd_resnet",
        time=req.time_utc,
        latitude=req.latitude_deg,
        longitude=req.longitude_deg,
        altitude_km=400,
        driver_mode="manual",
        model_options={"mc_samples": str(members), "batch_rows": "4096"},
    )
    report = adapter.validate_inputs(request, drivers)
    assert ("单次随机采样，无法评估随机离散程度" in report.warnings) is (members == 1)
    field = adapter.calculate(request, drivers)
    assert field.calculation_metadata["actual_batch_rows"] == 2 * members
    assert field.calculation_metadata["max_batch_rows"] == 4096
    assert field.calculation_metadata["mc_samples"] == members
    draws = np.linspace(1, 3, members) * 1e-12
    np.testing.assert_allclose(field.density_kg_m3, draws.mean(), rtol=1e-14, atol=0)
    np.testing.assert_allclose(field.density_std_kg_m3, draws.std(ddof=0), rtol=1e-14, atol=0)
