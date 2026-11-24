from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from thermodensity.core.exceptions import DataFormatError, ModelError
from thermodensity.core.schemas import ProvenanceStatus, SimulationRequest, SourceRecord
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.jb2008_drivers import JB2008DriverProvider
from thermodensity.data.types import ProcessingLevel, TimeWindow
from thermodensity.models.drivers.database import IndexedValues
from thermodensity.models.drivers.jb2008 import assemble, dtc_hours, wanted_samples
from thermodensity.models.drivers.manual import ManualValue
from thermodensity.models.drivers.resolver import DriverResolver
from thermodensity.models.jb2008 import JB_REQUIREMENTS, Jb2008
from thermodensity.services.model_service import ModelService

FIXTURES = Path(__file__).parents[1] / "fixtures" / "space_weather"
T0 = datetime(2024, 1, 1, tzinfo=UTC)


def test_solf_and_dtc_read_distinct_drivers() -> None:
    provider = JB2008DriverProvider()
    solar, dtc = provider.products

    def fetch(url, params, role):
        assert params == {}
        fixture = "solfsmy_sample.txt" if url.endswith("SOLFSMY.TXT") else "dtcfile_sample.txt"
        return Payload(role, url, (FIXTURES / fixture).read_bytes(), {})

    daily = TimeWindow(T0, T0 + timedelta(days=1))
    rows = provider.parse(solar, daily, provider.download(solar, daily, fetch))
    assert {r.parameter: r.value for r in rows} == {
        "F10.7": 101,
        "F10.7_81d": 102,
        "S10.7": 103,
        "S10.7_81d": 104,
        "M10.7": 105,
        "M10.7_81d": 106,
        "Y10.7": 107,
        "Y10.7_81d": 108,
    }
    assert all(r.time_utc == T0 and r.processing_level == ProcessingLevel.UNKNOWN for r in rows)
    assert all(r.version_code == "8_1_0" for r in rows)
    assert [r.source_flag for r in rows] == list("11BB1111")
    hourly = TimeWindow(T0 + timedelta(hours=3), T0 + timedelta(hours=5))
    temps = provider.parse(dtc, hourly, provider.download(dtc, hourly, fetch))
    assert [(r.parameter, r.value) for r in temps] == [("dTc", 3), ("dTc", 4)]


def test_solf_rejects_mismatched_julian_day() -> None:
    provider = JB2008DriverProvider()
    data = Payload("data", "https://example.test", b"2024 001 2460312.0 1 2 3 4 5 6 7 8\n", {})
    with pytest.raises(DataFormatError, match="Julian"):
        provider.parse(provider.products[0], TimeWindow(T0, T0 + timedelta(days=1)), (data,))


def test_solf_marks_explicit_source_interpolation_without_filling_values() -> None:
    from thermodensity.data.types import Quality

    provider = JB2008DriverProvider()
    payload = Payload(
        "data",
        "https://example.test",
        (b"2024 001 2460311.0 80 99 102 103 104 105 106 107 0B61\n"),
        {},
    )
    rows = provider.parse(provider.products[0], TimeWindow(T0, T0 + timedelta(days=1)), (payload,))
    flags = {row.parameter: row.quality_flag for row in rows}
    assert flags["F10.7"] == flags["M10.7"] == Quality.INTERPOLATED
    assert flags["F10.7_81d"] == Quality.VALID


@pytest.mark.parametrize(("correction", "allowed"), [(10, True), (10.0, True), (10.5, False)])
def test_manual_dtc_requires_final_integer_kelvin(correction, allowed) -> None:
    request = SimulationRequest(
        model="jb2008",
        time="2025-01-01T12:00:00Z",
        altitude_km=400,
        latitude=0,
        longitude=0,
        driver_mode="manual",
    )
    values = {
        rule.name: ManualValue(
            correction if rule.name == "dTc" else 100,
            rule.unit,
            rule.time_tags(request.time_utc.item())[0],
        )
        for rule in JB_REQUIREMENTS
    }
    adapter = Jb2008()
    drivers = DriverResolver({}).resolve(adapter.get_metadata(), request, values)
    if allowed:
        assert adapter.validate_inputs(request, drivers).allowed
    else:
        with pytest.raises(ModelError, match="integer K.*source hour"):
            ModelService.validate_resolved(adapter, request, drivers)


def test_database_dtc_rounds_adjacent_source_hours_across_year() -> None:
    request = SimulationRequest(
        model="jb2008",
        time="2024-12-31T23:30:00Z",
        altitude_km=400,
        latitude=0,
        longitude=0,
        driver_mode="database",
    )
    wanted = wanted_samples(request)
    source = SourceRecord("fixture", "synthetic-set", quality_flags=("valid",))
    data = {
        name: IndexedValues({stamp: 100 for stamp in stamps}, (source,))
        for name, stamps in wanted.items()
    }
    first, second = dtc_hours(request.time_utc.item())
    assert (first.year, second.year) == (2024, 2025)
    data["dTc"] = IndexedValues({first: 10, second: 15}, (source,))
    resolved = assemble(
        request, Jb2008().get_metadata(), "fixture", data, ProvenanceStatus.COMPLETE
    )
    assert resolved.values["dTc"].item() == 13
    assert resolved.provenance[-1].time_tags.item() == request.time_utc.item()
