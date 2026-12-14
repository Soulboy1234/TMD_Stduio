"""Validate explicitly supplied driver values and associated time tags."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import ArrayLike

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import (
    DriverInterpolation,
    DriverMode,
    DriverProvenance,
    FloatArray,
    ProvenanceStatus,
    SimulationRequest,
    SourceRecord,
    utc_array,
)
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.tmd_resnet.screening import check_manual_fill


@dataclass(frozen=True)
class ManualValue:
    values: ArrayLike
    unit: str
    time_tags: Any
    source: SourceRecord = SourceRecord("user", "manual")


def snapshot_manual_value(value: ManualValue) -> ManualValue:
    """Detach caller-owned arrays at the request boundary."""
    values = np.array(value.values, copy=True)
    tags = np.array(value.time_tags, copy=True) if np.ndim(value.time_tags) else value.time_tags
    return ManualValue(values, value.unit, tags, value.source)


class ManualDriverProvider:
    def resolve(
        self,
        request: SimulationRequest,
        metadata: ModelMetadata,
        supplied: Mapping[str, ManualValue],
    ) -> ResolvedDrivers:
        if request.driver_interpolation != DriverInterpolation.STEP:
            raise DriverError(
                "Manual drivers are already given at the model time tags; "
                "supply interpolated values in the JSON instead of asking the model to interpolate"
            )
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
                tags = np.array(
                    np.broadcast_to(utc_array(value.time_tags), expected.shape), copy=True
                )
            except ValueError as error:
                raise DriverError(f"Manual {name} time tag shape or format is invalid") from error
            if not np.array_equal(expected, tags):
                raise DriverError(f"Manual {name} time tags disagree with the model time window")
            shape = request.shape + ((requirement.width,) if requirement.width > 1 else ())
            values = np.array(value.values, dtype=float, copy=True)
            if metadata.model_id == "tmd_resnet":
                check_manual_fill(
                    name,
                    values,
                    hypothetical=(
                        value.source.data_source == "user"
                        and value.source.product_id == "hypothetical"
                    ),
                )
            if requirement.width > 1 and (
                values.ndim == 0 or values.shape[-1] != requirement.width
            ):
                raise DriverError(
                    f"Manual {name} requires an explicit trailing axis of width {requirement.width}"
                )
            try:
                resolved = np.array(np.broadcast_to(values, shape), dtype=float, copy=True)
            except (TypeError, ValueError) as error:
                raise DriverError(f"Manual {name} values must broadcast to {shape}") from error
            resolved.setflags(write=False)
            tags.setflags(write=False)
            actual[name] = resolved
            provenance.append(DriverProvenance(name, value.unit, tags, (value.source,)))
        return ResolvedDrivers(
            actual, DriverMode.MANUAL, "manual", tuple(provenance), ProvenanceStatus.PARTIAL
        )
