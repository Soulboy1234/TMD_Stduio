"""Match frozen source records to the UTC samples used by each orbit output."""

from bisect import bisect_left
from datetime import UTC, datetime, timedelta

from thermodensity.core.schemas import DriverProvenance
from thermodensity.models.drivers.interpolation import BIN, DAY, bin_fraction, day_fraction
from thermodensity.models.drivers.jb2008 import HOUR, dtc_hours
from thermodensity.models.nrlmsis21 import flux_window
from thermodensity.models.tmd_resnet.features import HISTORY_NAMES, MINUTE, history_windows
from thermodensity.models.tmd_resnet.screening import FILL_PRODUCT
from thermodensity.orbit.schemas import EnvironmentConfig


def _windows(
    model: str, trace: DriverProvenance, stamp: datetime, linear: bool
) -> tuple[tuple[datetime, datetime], ...]:
    """Half-open ranges of native labels with nonzero weight, in model column order."""
    name = trace.parameter
    if model == "tmd_resnet" and name in HISTORY_NAMES:
        if linear and (stamp.second or stamp.microsecond):
            # Union the two overlapping minute windows for each component.
            # Only the left endpoint contributes at an exact minute boundary.
            left = stamp.replace(second=0, microsecond=0)
            windows = history_windows(left, delayed=name not in {"symh", "ae"})
            return tuple((start, stop + MINUTE) for start, stop in windows)
        return history_windows(stamp, delayed=name not in {"symh", "ae"})
    if model == "jb2008" and name == "dTc":
        hours = dtc_hours(stamp)
        return ((hours[0], hours[-1] + HOUR),)
    if model == "nrlmsis21" and name == "ap_history":
        # The first four bins are individual columns, the remaining two are
        # means of eight bins each. Linear sampling blends before averaging.
        bins = trace.time_tags.ravel().tolist()
        width = 2 * BIN if linear and bin_fraction(stamp) else BIN
        return tuple(
            (bins[last], bins[first] + width)
            for first, last in ((0, 0), (1, 1), (2, 2), (3, 3), (4, 11), (12, 19))
        )
    # Published SET averages carry a single lagged tag. GFZ and OMNI averages
    # are constructed locally and therefore depend on all 81 daily records.
    if (model, name) in {("nrlmsis21", "F10.7_81d"), ("tmd_resnet", "f107a")}:
        days = flux_window(stamp)
        start, end = days[0], days[-1]
    else:
        start = end = trace.time_tags.item()
    if model in {"nrlmsis21", "tmd_resnet"} and linear and day_fraction(stamp):
        end += DAY
    return ((start, end + DAY),)


class OrbitDriverQuality:
    """Keep whole-window validation intact and select evidence only for display."""

    def __init__(self, config: EnvironmentConfig) -> None:
        self.model = config.model
        self.manual = config.driver_mode == "manual"
        self.index: dict[str, tuple[tuple[datetime, ...], ...]] = {}
        self.cadence: dict[str, timedelta] = {}
        # Native pymsis supplies a single union of codes for its CSV. A source
        # time list alone cannot associate each of those codes with a label.
        if config.snapshot_provider == "pymsis-native":
            return
        for driver in config.snapshot:
            name = driver.name
            if any(not s.source_time_tags or s.product_id == FILL_PRODUCT for s in driver.sources):
                # Derived fills may rely on neighbours outside a nominal window.
                continue
            step = {"dTc": HOUR, "ap_history": BIN}.get(name, DAY)
            if self.model == "tmd_resnet" and name in HISTORY_NAMES:
                step = MINUTE
            labels = [tag for s in driver.sources for tag in s.source_time_tags]
            # Historical snapshots can be partial. Claim point precision only
            # when each required native UTC label maps to exactly one record.
            if len(set(labels)) != len(labels) or any(
                tag.utcoffset() is None or (tag - datetime(1970, 1, 1, tzinfo=UTC)) % step
                for tag in labels
            ):
                continue
            self.index[name] = tuple(tuple(sorted(s.source_time_tags)) for s in driver.sources)
            self.cadence[name] = step

    def at(self, trace: DriverProvenance, stamp: datetime, *, linear: bool) -> dict[str, object]:
        flags = [s.quality_conditions() for s in trace.sources]
        if self.model == "tmd_resnet" and linear:
            # Preserve the original source's filled/interpolated status for
            # independent gap-policy validation. This flag is model sampling.
            flags = [source_flags | {"time_linear"} for source_flags in flags]

        def summary(indices: set[int]) -> list[str]:
            return sorted({flag for index in indices for flag in flags[index]})

        fallback: dict[str, object] = {
            "quality": summary(set(range(len(flags)))),
            "quality_scope": "point" if self.manual else "window",
        }
        records = self.index.get(trace.parameter)
        if not records or self.model not in {"nrlmsis21", "jb2008", "tmd_resnet"}:
            return fallback
        step = self.cadence[trace.parameter]
        components = []
        for start, stop in _windows(self.model, trace, stamp, linear):
            # Search ordered tags instead of rebuilding thousands of TMD
            # minute labels per point. Gaps cannot masquerade as coverage.
            selected = set()
            count = 0
            for index, tags in enumerate(records):
                matched = bisect_left(tags, stop) - bisect_left(tags, start)
                if matched:
                    selected.add(index)
                    count += matched
            if count != (stop - start) // step:
                return fallback
            components.append(selected)
        used = set.union(*components)
        result: dict[str, object] = {
            "quality": summary(used),
            "quality_scope": "point",
            "source_indices": sorted(used),
        }
        if len(components) > 1:
            result["component_quality"] = [summary(indices) for indices in components]
        return result
