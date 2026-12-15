"""Shared console view keys and labels, available before loading the plotting backend."""

from collections.abc import Sequence

from thermodensity.core.schemas import DensityField
from thermodensity.visualization.comparison_labels import model_labels, named_formula

DIFFERENCE_KEYS = ("absolute", "relative", "log10")
DIFFERENCE_LABELS = {
    "absolute": "绝对差 A − B [kg m-3]",
    "relative": "相对差 100 × (A − B) / B [%]",
    "log10": "对数比 log10(A / B)",
}
#: 时序比较的叠加视图键；剖面比较的分面视图键。
SERIES_OVERLAY_VIEW = "overlay"
SECTION_PANELS_VIEW = "panels"
DIFFERENCE_VIEW_PREFIX = "diff:"
#: 扰动值的三种差值：对象是已保存的 Δρ，负值合法，相对差以 |Δρ_B| 为分母。
PERTURBATION_DIFFERENCE_LABELS = {
    "absolute": "绝对差 Δρ_A − Δρ_B [kg m-3]",
    "relative": "相对差 100 × (Δρ_A − Δρ_B) / |Δρ_B| [%]",
    "log10": "对数比 log10(|Δρ_A| / |Δρ_B|)",
}


def difference_views(
    fields: Sequence[DensityField], *, perturbation: bool = False
) -> list[dict[str, str]]:
    templates = PERTURBATION_DIFFERENCE_LABELS if perturbation else DIFFERENCE_LABELS
    names = model_labels(fields)
    return [
        {"key": f"{DIFFERENCE_VIEW_PREFIX}{key}", "label": named_formula(label, names)}
        for key, label in templates.items()
    ]
