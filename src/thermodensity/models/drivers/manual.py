"""Validate explicitly supplied driver values and associated time tags."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import ArrayLike

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import (
    DriverMode,
    DriverProvenance,
    FloatArray,
    ProvenanceStatus,
    SimulationRequest,
    SourceRecord,
    utc_array,
)
from thermodensity.models.base import ModelMetadata, ResolvedDrivers


@dataclass(frozen=True)
class ManualValue:
    values: ArrayLike
    unit: str
    time_tags: Any
    source: SourceRecord = SourceRecord("user", "manual")


class ManualDriverProvider:
    def resolve(
        self,
        request: SimulationRequest,
        metadata: ModelMetadata,
        supplied: Mapping[str, ManualValue],
    ) -> ResolvedDrivers:
        requirements = {r.name: r for r in (*metadata.required_drivers, *metadata.optional_drivers)}
        missing = {r.name for r in metadata.required_drivers} - supplied.keys()
        unknown = supplied.keys() - requirements.keys()
        if missing or unknown:
            raise DriverError(
                f"Manual drivers missing {sorted(missing)}, unknown {sorted(unknown)}"
            )

        actual: dict[str, FloatArray] = {}
        provenance = []
        for name, value in supplied.items():
            requirement = requirements[name]
            if value.unit != requirement.unit:
                raise DriverError(f"Manual {name} unit must be {requirement.unit}")
            expected = requirement.expected_tags(request)
            try:
                tags = np.broadcast_to(utc_array(value.time_tags), expected.shape)
            except ValueError as error:
                raise DriverError(f"Manual {name} time tag shape or format is invalid") from error
            if not np.array_equal(expected, tags):
                raise DriverError(f"Manual {name} time tags disagree with the model time window")
            shape = request.shape + ((requirement.width,) if requirement.width > 1 else ())
            try:
                actual[name] = np.broadcast_to(np.asarray(value.values, dtype=float), shape)
            except (TypeError, ValueError) as error:
                raise DriverError(f"Manual {name} values must broadcast to {shape}") from error
            provenance.append(DriverProvenance(name, value.unit, tags, (value.source,)))
        return ResolvedDrivers(
            actual, DriverMode.MANUAL, "manual", tuple(provenance), ProvenanceStatus.PARTIAL
        )
