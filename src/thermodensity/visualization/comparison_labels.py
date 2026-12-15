"""Model labels for plots and console text. Keep stored formulae and IDs intact."""

import re
from collections.abc import Sequence

from thermodensity.core.schemas import DensityField


def model_name(field: DensityField) -> str:
    return str(field.calculation_metadata.get("model_name") or field.model_id)


def model_labels(fields: Sequence[DensityField]) -> list[str]:
    """Disambiguate two results from the same model in comparison order."""
    names = [model_name(field) for field in fields]
    if len(names) == 2 and names[0] == names[1]:
        return [f"{names[0]} (A)", f"{names[1]} (B)"]
    return names


def named_formula(formula: str, names: Sequence[str]) -> str:
    """Substitute operands in one pass so letters in model names remain untouched."""
    left, right = names
    operands = {"A": left, "B": right, "Δρ_A": f"Δρ({left})", "Δρ_B": f"Δρ({right})"}
    return re.sub(r"Δρ_[AB]|\b[AB]\b", lambda match: operands[match[0]], formula)


def formula_title(formula: str) -> str:
    """Break long fractions before the denominator on a single 7.6-inch panel."""
    if len(formula) > 64:
        return formula.replace(" / ", "\n/ ", 1)
    return formula
