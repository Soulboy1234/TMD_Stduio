"""Shared console view keys and labels, available before loading the plotting backend."""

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
#: 扰动值的三种差值：对象是已保存的 Δρ，负值合法，相对差以 |ΔρB| 为分母。
PERTURBATION_DIFFERENCE_LABELS = {
    "absolute": "绝对差 ΔρA − ΔρB [kg m-3]",
    "relative": "相对差 100 × (ΔρA − ΔρB) / |ΔρB| [%]",
    "log10": "对数比 log10(|ΔρA| / |ΔρB|)",
}
