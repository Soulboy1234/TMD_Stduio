"""Compare aligned density fields and report exclusions specific to each formula."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike

from thermodensity.core.schemas import DENSITY_UNIT, DensityField, FloatArray


@dataclass(frozen=True)
class Difference:
    name: str
    formula: str
    unit: str
    values: FloatArray
    invalid: Mapping[str, int]

    @property
    def masked_count(self) -> int:
        return sum(self.invalid.values())


def require_aligned(a: DensityField, b: DensityField) -> None:
    if a.request.shape != b.request.shape:
        raise ValueError("Comparison field shape differs")
    if a.density_unit != b.density_unit or a.density_unit != DENSITY_UNIT:
        raise ValueError("Comparison requires the same SI density unit on both fields")
    for axis, left, right in (
        ("UTC", a.time_utc, b.time_utc),
        ("altitude", a.altitude_km, b.altitude_km),
        ("latitude", a.latitude_deg, b.latitude_deg),
        ("longitude", a.longitude_deg, b.longitude_deg),
    ):
        if not np.array_equal(left, right):
            raise ValueError(f"Comparison {axis} coordinates or order differ")


def compare_fields(a: DensityField, b: DensityField) -> tuple[Difference, Difference, Difference]:
    require_aligned(a, b)
    return compare_density(a.density_kg_m3, b.density_kg_m3)


def compare_density(
    density_a: ArrayLike, density_b: ArrayLike
) -> tuple[Difference, Difference, Difference]:
    a = np.asarray(density_a, dtype=float)
    b = np.asarray(density_b, dtype=float)
    if a.shape != b.shape:
        raise ValueError("Comparison density shape differs")
    finite = np.isfinite(a) & np.isfinite(b)
    negative = finite & ((a < 0) | (b < 0))
    valid = finite & ~negative
    zero_denominator = valid & (b == 0)
    zero_numerator = valid & ~zero_denominator & (a == 0)
    relative_valid = valid & ~zero_denominator
    log_valid = relative_valid & ~zero_numerator
    base = {
        reason: int(mask.sum())
        for reason, mask in (("nonfinite_density", ~finite), ("negative_density", negative))
        if mask.any()
    }

    def values() -> FloatArray:
        return np.full(a.shape, np.nan)

    absolute = np.subtract(a, b, out=values(), where=valid)
    with np.errstate(over="ignore", under="ignore"):
        relative = np.divide(absolute, b, out=values(), where=relative_valid) * 100
    # Subtract logarithms to avoid overflow and underflow in the density ratio.
    log_ratio = np.log10(a, out=values(), where=log_valid) - np.log10(
        b, out=values(), where=log_valid
    )

    def difference(
        name: str, formula: str, unit: str, data: FloatArray, **reasons: int
    ) -> Difference:
        data.setflags(write=False)
        return Difference(name, formula, unit, data, base | {k: v for k, v in reasons.items() if v})

    overflow = relative_valid & ~np.isfinite(relative)
    relative[overflow] = np.nan
    return (
        difference("absolute_difference", "A − B", DENSITY_UNIT, absolute),
        difference(
            "relative_difference",
            "100 × (A − B) / B",
            "%",
            relative,
            zero_denominator=int(zero_denominator.sum()),
            nonfinite_result=int(overflow.sum()),
        ),
        difference(
            "log10_ratio",
            "log10(A / B)",
            "1",
            log_ratio,
            zero_denominator=int(zero_denominator.sum()),
            zero_numerator=int(zero_numerator.sum()),
        ),
    )
