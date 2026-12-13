"""Compare aligned density fields and report exclusions specific to each formula."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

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


@dataclass(frozen=True)
class DeviationMetrics:
    """One family of paired deviations, in the unit of the compared quantity."""

    mean: float | None
    mean_absolute: float | None
    rms: float | None
    median_absolute: float | None
    maximum_absolute: float | None

    def payload(self) -> dict[str, float | None]:
        return {
            "mean": self.mean,
            "mean_absolute": self.mean_absolute,
            "rms": self.rms,
            "median_absolute": self.median_absolute,
            "maximum_absolute": self.maximum_absolute,
        }


@dataclass(frozen=True)
class DeviationSummary:
    """Paired deviation of a candidate field from one explicit reference field.

    ``absolute`` is in kg/m³ and keeps every valid pair whose difference is
    finite. ``relative_percent`` divides by the reference, so it excludes pairs
    where the reference is zero or the percentage overflows. Empty selections
    leave the affected metrics ``None`` instead of inventing a zero.
    """

    total_points: int
    absolute_points: int
    relative_points: int
    excluded: Mapping[str, int]
    absolute: DeviationMetrics
    relative_percent: DeviationMetrics

    def payload(self) -> dict[str, Any]:
        return {
            "total_points": self.total_points,
            "absolute_points": self.absolute_points,
            "relative_points": self.relative_points,
            "excluded": dict(self.excluded),
            "absolute": self.absolute.payload(),
            "relative_percent": self.relative_percent.payload(),
        }


@dataclass(frozen=True)
class _PairMasks:
    finite: NDArray[np.bool_]
    negative: NDArray[np.bool_]
    valid: NDArray[np.bool_]
    zero_denominator: NDArray[np.bool_]
    zero_numerator: NDArray[np.bool_]
    relative_valid: NDArray[np.bool_]
    log_valid: NDArray[np.bool_]


def _pair_masks(a: FloatArray, b: FloatArray) -> _PairMasks:
    """Masks shared by the difference fields and the deviation summary."""
    finite = np.isfinite(a) & np.isfinite(b)
    negative = finite & ((a < 0) | (b < 0))
    valid = finite & ~negative
    zero_denominator = valid & (b == 0)
    zero_numerator = valid & ~zero_denominator & (a == 0)
    relative_valid = valid & ~zero_denominator
    log_valid = relative_valid & ~zero_numerator
    return _PairMasks(
        finite=finite,
        negative=negative,
        valid=valid,
        zero_denominator=zero_denominator,
        zero_numerator=zero_numerator,
        relative_valid=relative_valid,
        log_valid=log_valid,
    )


def _stable_mean(values: FloatArray) -> float:
    """Mean that does not overflow when the finite inputs are near float64 max."""
    scale = float(np.max(np.abs(values)))
    if scale == 0:
        return 0.0
    return float(scale * np.mean(values / scale))


def _stable_rms(values: FloatArray) -> float:
    scale = float(np.max(np.abs(values)))
    if scale == 0:
        return 0.0
    return float(scale * np.sqrt(np.mean(np.square(values / scale))))


def _stable_median(values: FloatArray) -> float:
    """Median that does not overflow while averaging the two middle samples."""
    # Magnitudes are nonnegative. Only the middle pair needs averaging.
    left, right = (values.size - 1) // 2, values.size // 2
    ordered = np.partition(values, (left, right))
    lo, hi = float(ordered[left]), float(ordered[right])
    return lo + (hi - lo) / 2


def _metrics(values: FloatArray, mask: NDArray[np.bool_]) -> DeviationMetrics:
    selected = values[mask]
    if selected.size == 0:
        return DeviationMetrics(None, None, None, None, None)
    magnitude = np.abs(selected)
    return DeviationMetrics(
        mean=_stable_mean(selected),
        mean_absolute=_stable_mean(magnitude),
        rms=_stable_rms(selected),
        median_absolute=_stable_median(magnitude),
        maximum_absolute=float(np.max(magnitude)),
    )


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
    masks = _pair_masks(a, b)
    base = {
        reason: int(mask.sum())
        for reason, mask in (
            ("nonfinite_density", ~masks.finite),
            ("negative_density", masks.negative),
        )
        if mask.any()
    }

    def values() -> FloatArray:
        return np.full(a.shape, np.nan)

    absolute = np.subtract(a, b, out=values(), where=masks.valid)
    with np.errstate(over="ignore", under="ignore"):
        relative = np.divide(absolute, b, out=values(), where=masks.relative_valid)
        relative *= 100.0
    # Subtract logarithms to avoid overflow and underflow in the density ratio.
    log_ratio = np.log10(a, out=values(), where=masks.log_valid) - np.log10(
        b, out=values(), where=masks.log_valid
    )

    def difference(
        name: str, formula: str, unit: str, data: FloatArray, **reasons: int
    ) -> Difference:
        data = np.asarray(data)
        data.setflags(write=False)
        return Difference(name, formula, unit, data, base | {k: v for k, v in reasons.items() if v})

    overflow = masks.relative_valid & ~np.isfinite(relative)
    relative[overflow] = np.nan
    return (
        difference("absolute_difference", "A − B", DENSITY_UNIT, absolute),
        difference(
            "relative_difference",
            "100 × (A − B) / B",
            "%",
            relative,
            zero_denominator=int(masks.zero_denominator.sum()),
            nonfinite_result=int(overflow.sum()),
        ),
        difference(
            "log10_ratio",
            "log10(A / B)",
            "1",
            log_ratio,
            zero_denominator=int(masks.zero_denominator.sum()),
            zero_numerator=int(masks.zero_numerator.sum()),
        ),
    )


def _perturbation_differences(
    a: FloatArray, b: FloatArray, finite: NDArray[np.bool_]
) -> tuple[FloatArray, FloatArray]:
    """Keep representable percentages even when opposite signs overflow subtraction."""
    valid = finite & (b != 0)
    with np.errstate(over="ignore", under="ignore"):
        absolute = np.subtract(a, b, out=np.full(a.shape, np.nan), where=finite)
        relative = np.divide(absolute, np.abs(b), out=np.full(a.shape, np.nan), where=valid)
        overflow = finite & ~np.isfinite(absolute)
        if overflow.any():
            absolute[overflow] = np.nan
            relative[overflow] = a[overflow] / np.abs(b[overflow]) - np.sign(b[overflow])
        relative *= 100.0
    return absolute, relative


def compare_perturbations(
    delta_a: ArrayLike, delta_b: ArrayLike
) -> tuple[Difference, Difference, Difference]:
    """Apply the same three difference families to two saved perturbations.

    Δρ 可正可负，因此这里不能沿用密度那套「负值即无效」的掩膜：绝对差保留
    所有有限配对；相对差以 ``|Δρ_B|`` 为分母，避免 B 为负时百分比符号反转
    （密度恒为正，``|B| = B``，两者在密度上完全一致）；对数比取幅度比
    ``log10(|Δρ_A| / |Δρ_B|)``，因为带符号扰动的比值本身没有对数。
    """
    a = np.asarray(delta_a, dtype=float)
    b = np.asarray(delta_b, dtype=float)
    if a.shape != b.shape:
        raise ValueError("Perturbation comparison shape differs")
    finite = np.isfinite(a) & np.isfinite(b)
    nonzero_denominator = finite & (b != 0)
    nonzero_both = nonzero_denominator & (a != 0)
    base = {"nonfinite_value": int((~finite).sum())} if (~finite).any() else {}

    def values() -> FloatArray:
        return np.full(a.shape, np.nan)

    absolute, relative = _perturbation_differences(a, b, finite)
    log_ratio = np.log10(np.abs(a), out=values(), where=nonzero_both) - np.log10(
        np.abs(b), out=values(), where=nonzero_both
    )

    def difference(
        name: str, formula: str, unit: str, data: FloatArray, **reasons: int
    ) -> Difference:
        data = np.asarray(data)
        data.setflags(write=False)
        return Difference(name, formula, unit, data, base | {k: v for k, v in reasons.items() if v})

    overflow = nonzero_denominator & ~np.isfinite(relative)
    relative[overflow] = np.nan
    return (
        difference(
            "absolute_difference",
            "Δρ_A − Δρ_B",
            DENSITY_UNIT,
            absolute,
            nonfinite_result=int((finite & ~np.isfinite(absolute)).sum()),
        ),
        difference(
            "relative_difference",
            "100 × (Δρ_A − Δρ_B) / |Δρ_B|",
            "%",
            relative,
            zero_denominator=int((finite & (b == 0)).sum()),
            nonfinite_result=int(overflow.sum()),
        ),
        difference(
            "log10_ratio",
            "log10(|Δρ_A| / |Δρ_B|)",
            "1",
            log_ratio,
            zero_denominator=int((finite & (b == 0)).sum()),
            zero_numerator=int((nonzero_denominator & (a == 0)).sum()),
        ),
    )


def perturbation_summary(reference: ArrayLike, candidate: ArrayLike) -> DeviationSummary:
    """Aggregate ``Δρ_candidate − Δρ_reference`` over paired samples.

    与 :func:`deviation_summary` 同一张表、同一组指标，只换掩膜：负扰动是正常
    数据，不因符号被剔除；相对族的除数是 ``|Δρ_reference|``，所以参照为负时
    候选值向零增加时得到正的百分比。
    """
    reference_values = np.asarray(reference, dtype=float)
    candidate_values = np.asarray(candidate, dtype=float)
    if reference_values.shape != candidate_values.shape:
        raise ValueError("Perturbation deviation shape differs")
    finite = np.isfinite(reference_values) & np.isfinite(candidate_values)
    zero_reference = finite & (reference_values == 0)
    nonzero_reference = finite & ~zero_reference
    difference, relative = _perturbation_differences(candidate_values, reference_values, finite)
    absolute_mask = finite & np.isfinite(difference)
    relative_mask = nonzero_reference & np.isfinite(relative)

    excluded = {
        reason: int(mask.sum())
        for reason, mask in (
            ("nonfinite_value", ~finite),
            ("zero_reference", zero_reference),
            ("nonfinite_absolute", finite & ~absolute_mask),
            ("nonfinite_relative", nonzero_reference & ~relative_mask),
        )
        if mask.any()
    }
    return DeviationSummary(
        total_points=int(reference_values.size),
        absolute_points=int(absolute_mask.sum()),
        relative_points=int(relative_mask.sum()),
        excluded=excluded,
        absolute=_metrics(difference, absolute_mask),
        relative_percent=_metrics(relative, relative_mask),
    )


def deviation_summary(reference: ArrayLike, candidate: ArrayLike) -> DeviationSummary:
    """Aggregate ``candidate − reference`` over a paired sample.

    The reference is the subtrahend and the relative-denominator, mirroring
    ``100 × (A − B) / B`` in :func:`compare_density`: pass ``B`` as
    ``reference`` and ``A`` as ``candidate`` to summarise a comparison. Pairs
    with non-finite or negative densities are excluded; pairs whose reference
    is zero still contribute to the absolute family but not to the relative
    family. When no pair is usable every metric is ``None``.
    """
    reference_values = np.asarray(reference, dtype=float)
    candidate_values = np.asarray(candidate, dtype=float)
    if reference_values.shape != candidate_values.shape:
        raise ValueError("Deviation density shape differs")
    masks = _pair_masks(candidate_values, reference_values)
    with np.errstate(invalid="ignore", over="ignore"):
        difference = candidate_values - reference_values
    absolute_mask = masks.valid & np.isfinite(difference)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore", under="ignore"):
        relative = np.divide(difference, reference_values) * 100.0
    relative_mask = masks.relative_valid & np.isfinite(relative)

    excluded = {
        reason: int(mask.sum())
        for reason, mask in (
            ("nonfinite_density", ~masks.finite),
            ("negative_density", masks.negative),
            ("zero_reference", masks.zero_denominator),
            ("nonfinite_relative", masks.relative_valid & ~relative_mask),
        )
        if mask.any()
    }
    return DeviationSummary(
        total_points=int(reference_values.size),
        absolute_points=int(absolute_mask.sum()),
        relative_points=int(relative_mask.sum()),
        excluded=excluded,
        absolute=_metrics(difference, absolute_mask),
        relative_percent=_metrics(relative, relative_mask),
    )


def single_deviation(reference: float, candidate: float) -> tuple[float | None, float | None]:
    """One pair's ``candidate − reference`` and percentage from :func:`deviation_summary`.

    Returns ``(None, None)`` for non-finite or negative densities, a relative
    value of ``None`` when the reference is zero or the percentage overflows,
    and ``(difference, 0.0)`` when candidate equals a non-zero reference.
    """
    if not np.isfinite(reference) or not np.isfinite(candidate):
        return None, None
    if reference < 0 or candidate < 0:
        return None, None
    difference = float(candidate - reference)
    if reference == 0:
        return difference, None
    with np.errstate(over="ignore"):
        relative = float(difference / reference * 100.0)
    if not np.isfinite(relative):
        return difference, None
    return difference, relative
