"""SCI-03. Synthetic point batches only, no weights, native backend or network."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import numpy as np
import pytest

from thermodensity.compute.cache import GridCache
from thermodensity.core.config import AppSettings
from thermodensity.core.schemas import DriverMode
from thermodensity.core.section import SectionTimeSeriesRequest
from thermodensity.models.registry import ModelRegistry
from thermodensity.models.tmd_resnet import TmdResNet, batching
from thermodensity.services import perturbation_service as quiet
from thermodensity.services.history_service import HistoryService
from thermodensity.services.model_service import ModelService
from thermodensity.services.section_service import SectionService


class BatchRuntime:
    """Consume a different set of synthetic draws at each sub-batch boundary."""

    version = "synthetic-backend-v1"

    def availability(self):
        return None

    def native_samples(self, features, members, seed, *, batch_rows):
        rng = np.random.default_rng(seed)
        points = batch_rows // members
        rows = []
        for i in range(0, len(features), points):
            flux = features[i : i + points, 9]
            rows.append((flux + rng.random((members, len(flux)))) * 1e-12)
        return np.concatenate(rows, axis=1)


def open_models(root):
    models = ModelService.from_settings(AppSettings(data_root=root))
    models.registry = ModelRegistry([TmdResNet(BatchRuntime())])
    return models


def section(models, options, chunk_size=16384):
    request = SectionTimeSeriesRequest(
        "tmd_resnet",
        "2025-01-01T00:00:00Z",
        "2025-01-01T01:00:00Z",
        timedelta(hours=1),
        400,
        "longitude",
        30,
        2,
        driver_mode="manual",
        synchronize=False,
        model_options=options,
        chunk_size=chunk_size,
    )
    meta = models.registry.get(request.model).get_metadata()
    values = dict(
        f107=120, f107a=120, ae=75, symh=-6, bx=1, by=1, bz=1, sw_n=7, sw_v=330, sw_t=28000
    )
    inputs = tuple(
        quiet.ReferenceInput(
            r.name, r.unit, r.description, r.minimum, r.maximum, r.width, values[r.name]
        )
        for r in meta.required_drivers
    )
    drivers = quiet.manual_values(request.sampling_request(), meta, inputs)
    source = SectionService(models).run([request], {request.model: drivers})[0]
    return source, inputs


@pytest.mark.parametrize(
    ("source_pressure", "options", "chunk", "expected"),
    [
        (1, {}, 16384, 32768),
        (2, {"mc_seed": "42", "mc_samples": "60"}, 211, 8192),
        (4, {"mc_seed": "1", "mc_samples": "60"}, 211, 4096),
        (4, {"batch_rows": "16384"}, 16384, 16384),
    ],
)
def test_equal_drivers_replay_source_batches_on_reopen(
    tmp_path, monkeypatch, source_pressure, options, chunk, expected
):
    monkeypatch.setattr(batching, "memory_snapshot", lambda: (32 * 1024**3, source_pressure))
    models = open_models(tmp_path)
    try:
        original, inputs = section(models, options, chunk)
        assert original.calculation_metadata["max_batch_rows"] == expected
        history = HistoryService(models.history, GridCache(tmp_path / "cache"))
        history.save_group(
            "section",
            str(uuid4()),
            datetime.now(UTC),
            [original],
            {"axis": "longitude", "fixed": 30, "resolution_deg": 2},
        )
    finally:
        models.close()

    models = open_models(tmp_path)
    try:
        history = HistoryService(models.history, GridCache(tmp_path / "cache"))
        field = history.stored_samples([original.run_id]).load().fields[0]
        for pressure in (2, 4, 1):
            monkeypatch.setattr(
                batching, "memory_snapshot", lambda level=pressure: (32 * 1024**3, level)
            )
            reference = quiet.run_reference(models, field, inputs).field
            delta = quiet.perturbation_delta(field, reference)
            np.testing.assert_array_equal(delta, np.zeros((2, 180)))
            np.testing.assert_array_equal(field.density_std_kg_m3, reference.density_std_kg_m3)
            assert field.request.model_options == options
            assert reference.request.driver_mode == DriverMode.MANUAL
            assert reference.request.chunk_size == chunk
            assert reference.request.model_options["batch_rows"] == str(expected)
            assert reference.run_id != original.run_id
            row = history.details(reference.run_id)
            assert row["request"]["model_options"]["batch_rows"] == str(expected)
            assert row["calculation_metadata"]["max_batch_rows"] == expected
        assert history.details(field.run_id)["request"]["model_options"] == options
        altered = tuple(replace(i, value=170) if i.name == "f107" else i for i in inputs)
        changed = quiet.run_reference(models, field, altered).field
        assert np.all(quiet.perturbation_delta(field, changed) < 0)
    finally:
        models.close()


@pytest.fixture(scope="module")
def tmd_source(tmp_path_factory):
    models = open_models(tmp_path_factory.mktemp("sample"))
    try:
        yield models, *section(models, {"batch_rows": "8192", "mc_seed": "42"})
    finally:
        models.close()


@pytest.mark.parametrize(
    ("key", "invalid"),
    [
        ("weights_sha256", "wrong"),
        ("runtime", "not loaded"),
        ("runtime", ""),
        ("max_batch_rows", 1234),
        ("max_batch_rows", 4096),
        ("max_batch_rows", 8192.0),
        ("mc_samples", 0),
        ("mc_seed", True),
        ("mc_seed", 1),
        ("chunk_size", 1),
        ("seed_schedule", "other schedule"),
        ("sampling_strategy", "other strategy"),
        ("feature_algorithm", "other features"),
        ("pole_policy", "other policy"),
        ("std_ddof", 1),
    ],
)
def test_unverifiable_source_stops_before_manual_run(tmd_source, monkeypatch, key, invalid):
    models, source, inputs = tmd_source
    monkeypatch.setattr(models, "run_with_drivers", lambda *_: pytest.fail("unexpected run"))
    metadata = dict(source.calculation_metadata)
    del metadata[key]
    for broken in (metadata, {**metadata, key: invalid}):
        with pytest.raises(ValueError, match="TMD"):
            quiet.run_reference(models, replace(source, calculation_metadata=broken), inputs)


def test_different_runtime_or_model_version_cannot_supply_a_delta(tmd_source, monkeypatch):
    models, source, inputs = tmd_source
    runtime = models.registry.get("tmd_resnet").runtime
    monkeypatch.setattr(runtime, "version", "not loaded")
    monkeypatch.setattr(
        runtime, "load", lambda: setattr(runtime, "version", "synthetic-backend-v2"), raising=False
    )
    monkeypatch.setattr(models, "run_with_drivers", lambda *_: pytest.fail("unexpected run"))
    with pytest.raises(ValueError, match="TMD"):
        quiet.run_reference(models, source, inputs)
    assert runtime.version == "synthetic-backend-v2"
    for mismatch in (
        replace(source, model_version="older"),
        replace(source, calculation_metadata={**source.calculation_metadata, "runtime": "other"}),
    ):
        with pytest.raises(ValueError, match="TMD"):
            quiet.perturbation_delta(source, mismatch)


def test_check_the_actual_reference_after_running(tmd_source, monkeypatch):
    models, source, inputs = tmd_source
    other = replace(source, calculation_metadata={**source.calculation_metadata, "mc_seed": 0})
    monkeypatch.setattr(models, "run_with_drivers", lambda *_: (other, None))
    with pytest.raises(ValueError, match="mc_seed"):
        quiet.run_reference(models, source, inputs)


def test_saved_pairs_are_checked_without_recomputing_or_rewriting(tmd_source):
    models, source, inputs = tmd_source
    ref = quiet.run_reference(models, source, inputs).field
    record = models.history.get(ref.run_id)
    quiet.validate_saved_tmd_pair(source, record)
    for bad in (
        None,
        {**record, "status": "failed"},
        {**record, "driver_mode": "database"},
        {**record, "model_id": "other"},
        {**record, "model_version": "old"},
        {**record, "calculation_metadata": None},
        {**record, "calculation_metadata": {**ref.calculation_metadata, "max_batch_rows": 4096}},
    ):
        with pytest.raises(ValueError, match="TMD"):
            quiet.validate_saved_tmd_pair(source, bad)
    assert models.history.get(ref.run_id) == record


def test_reopen_tmd_delta_requires_matching_execution_records(tmd_source, tmp_path):
    """An old array with a valid digest can still have been sampled incorrectly."""
    from thermodensity.services.perturbation_store import PerturbationStore

    models, source, inputs = tmd_source
    history = HistoryService(models.history, GridCache(tmp_path / "cache"))
    reference = quiet.run_reference(models, source, inputs).field
    delta = quiet.perturbation_delta(source, reference)
    directory = tmp_path / "perturbations"
    location = dict(axis="longitude", fixed=30, resolution_deg=2)
    PerturbationStore(directory).save(
        source,
        kind="section",
        inputs=inputs,
        delta=delta,
        stats=quiet.perturbation_stats(delta),
        reference_run_id=reference.run_id,
        **location,
    )
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    assert history.reference_metadata(str(uuid4())) is None
    row = history.reference_metadata(reference.run_id)
    assert "inputs" not in row and "request" not in row
    record = PerturbationStore(directory, reference_lookup=history.reference_metadata).load(
        source, "section", **location
    )
    assert record.record is not None and record.record.reference_run_id == reference.run_id
    altered = {
        **row,
        "calculation_metadata": {**row["calculation_metadata"], "max_batch_rows": 4096},
    }
    for lookup in (None, lambda _: altered, lambda _: None):
        bad = PerturbationStore(directory, reference_lookup=lookup).load(
            source, "section", **location
        )
        assert bad.record is None and "复核" in bad.problem
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before
