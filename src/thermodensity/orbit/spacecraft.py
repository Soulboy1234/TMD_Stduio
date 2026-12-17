"""Independent field sampling, followed by physical parameter composition."""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime

from thermodensity.core.interpolation import linear_value
from thermodensity.orbit.schemas import Parameter, SpacecraftConfig
from thermodensity.orbit.time_system import utc

UNITS = {
    "mass_kg": "kg",
    "area_m2": "m2",
    "cd": "1",
    "area_mass_ratio_m2_kg": "m2/kg",
    "ballistic_coefficient_kg_m2": "kg/m2",
}


class ParameterSampler:
    def __init__(self, parameter: Parameter) -> None:
        self.parameter = parameter
        self.times = tuple(utc(t) for t, _ in parameter.samples)

    def sampling_at(self, stamp: datetime) -> str:
        """Classify a covered series point for the saved driver trace."""
        i = bisect_right(self.times, stamp) - 1
        return "exact" if self.times[i] == stamp else self.parameter.interpolation

    def at(self, stamp: datetime, *, integer: bool = False) -> float:
        parameter, times = self.parameter, self.times
        if parameter.mode == "constant":
            assert parameter.value is not None
            return parameter.value
        if not times[0] <= stamp <= times[-1]:
            raise ValueError(
                f"parameter: missing coverage at {stamp.isoformat()}; extrapolation refused"
            )
        i = bisect_right(times, stamp) - 1
        left = parameter.samples[i][1]
        if parameter.interpolation == "step" or i == len(times) - 1:
            return left
        right = parameter.samples[i + 1][1]
        elapsed, interval = stamp - times[i], times[i + 1] - times[i]
        return linear_value(left, right, elapsed, interval, integer=integer)


def sample(parameter: Parameter, stamp: datetime) -> float:
    """One-off sampling; stage providers compile their samplers once."""
    return ParameterSampler(parameter).at(utc(stamp))


@dataclass(frozen=True)
class SpacecraftSample:
    cd_area_over_mass_m2_kg: float
    mass_kg: float | None
    area_m2: float | None
    cd: float | None


class SpacecraftProvider:
    def __init__(self, config: SpacecraftConfig, start: datetime, end: datetime) -> None:
        required = {
            "mass_area_cd": {"mass_kg", "area_m2", "cd"},
            "area_mass_ratio_cd": {"area_mass_ratio_m2_kg", "cd"},
            "ballistic_coefficient": {"ballistic_coefficient_kg_m2"},
        }[config.parameterization]
        self.config = config
        self.fields = {
            key: getattr(config, key) for key in UNITS if getattr(config, key) is not None
        }
        if not required <= self.fields.keys() or self.fields.keys() - required - {"mass_kg"}:
            raise ValueError("spacecraft: missing or conflicting parameterization fields")
        self._breaks: set[datetime] = set()
        self._samplers = {key: ParameterSampler(p) for key, p in self.fields.items()}
        for key, p in self.fields.items():
            if p.unit != UNITS[key]:
                raise ValueError(f"spacecraft.{key}: unit must be {UNITS[key]}")
            values = [p.value] if p.mode == "constant" else [v for _, v in p.samples]
            if any(
                v is None or v < 0 or (key in {"mass_kg", "ballistic_coefficient_kg_m2"} and v == 0)
                for v in values
            ):
                raise ValueError(f"spacecraft.{key}: invalid physical range")
            sample(p, start)
            sample(p, end)
            self._breaks.update(utc(t) for t, _ in p.samples if start < utc(t) < end)

    def breakpoints(self, start: datetime, end: datetime) -> tuple[datetime, ...]:
        return tuple(sorted(t for t in self._breaks if start < t < end))

    def parameters_at(self, stamp: datetime) -> SpacecraftSample:
        values = {key: sampler.at(stamp) for key, sampler in self._samplers.items()}
        if self.config.parameterization == "mass_area_cd":
            k = values["cd"] * values["area_m2"] / values["mass_kg"]
        elif self.config.parameterization == "area_mass_ratio_cd":
            k = values["cd"] * values["area_mass_ratio_m2_kg"]
        else:
            k = 1 / values["ballistic_coefficient_kg_m2"]
        if self.config.calibration:
            k *= self.config.calibration.scale
        return SpacecraftSample(k, values.get("mass_kg"), values.get("area_m2"), values.get("cd"))
