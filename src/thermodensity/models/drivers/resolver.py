"""Dispatch exactly the selected mode and validate the provider's actual values."""

from collections.abc import Mapping

import numpy as np

from thermodensity.core.exceptions import DriverError
from thermodensity.core.schemas import DriverMode, SimulationRequest
from thermodensity.models.base import ModelMetadata, ResolvedDrivers
from thermodensity.models.drivers.base import DriverProvider
from thermodensity.models.drivers.manual import ManualDriverProvider, ManualValue
from thermodensity.models.tmd_resnet.screening import CURRENT_FILL_PRODUCT, SCREENED_NAMES


class DriverResolver:
    def __init__(
        self,
        providers: Mapping[tuple[str, DriverMode], DriverProvider],
        manual: ManualDriverProvider | None = None,
    ) -> None:
        self._providers = dict(providers)
        self._manual = manual or ManualDriverProvider()

    def resolve(
        self,
        metadata: ModelMetadata,
        request: SimulationRequest,
        manual: Mapping[str, ManualValue] | None = None,
    ) -> ResolvedDrivers:
        mode = request.driver_mode
        if mode not in metadata.supported_driver_modes:
            raise DriverError(f"{metadata.model_id} does not support {mode} mode")
        if request.driver_interpolation not in metadata.driver_interpolations:
            raise DriverError(
                f"{metadata.model_id} does not support {request.driver_interpolation} "
                "driver time interpolation"
            )
        if mode == DriverMode.MANUAL:
            resolved = self._manual.resolve(request, metadata, manual or {})
        else:
            if manual is not None:
                raise DriverError("Explicit drivers require manual mode")
            provider = self._providers.get((metadata.model_id, mode))
            if provider is None:
                raise DriverError(f"No {mode} provider configured for {metadata.model_id}")
            resolved = provider.resolve(request, metadata)
        self._validate(request, metadata, resolved)
        return resolved

    @staticmethod
    def _validate(
        request: SimulationRequest, metadata: ModelMetadata, result: ResolvedDrivers
    ) -> None:
        if result.mode != request.driver_mode:
            raise DriverError("Provider returned a different driver mode")
        supported = {r.name: r for r in (*metadata.required_drivers, *metadata.optional_drivers)}
        missing = {r.name for r in metadata.required_drivers} - result.values.keys()
        unknown = result.values.keys() - supported.keys()
        if missing or unknown:
            raise DriverError(f"Drivers missing {sorted(missing)}, unknown {sorted(unknown)}")
        traces = {record.parameter: record for record in result.provenance}
        if traces.keys() != result.values.keys() or len(traces) != len(result.provenance):
            raise DriverError("Driver provenance does not match resolved values")
        for name, values in result.values.items():
            requirement = supported[name]
            shape = request.shape + ((requirement.width,) if requirement.width > 1 else ())
            if values.shape != shape or not np.all(
                np.isfinite(values)
                & (values >= requirement.minimum)
                & (values <= requirement.maximum)
            ):
                raise DriverError(f"{name} requires finite values in range with shape {shape}")
            trace = traces[name]
            if (
                trace.unit != requirement.unit
                or not trace.sources
                or not np.array_equal(trace.time_tags, requirement.expected_tags(request))
            ):
                raise DriverError(f"Invalid driver units, sources or time tags for {name}")
            for source in trace.sources:
                try:
                    flags = set(source.quality_conditions())
                except ValueError as error:
                    raise DriverError(
                        f"Conflicting quality evidence for {name} from {source.product_id}: {error}"
                    ) from error
                policy = request.quality_policy
                if not policy.allow_stale and "stale" in flags:
                    windows = "、".join(source.affected_time_windows) or "未知时段"
                    detail = f"；刷新错误：{source.refresh_error}" if source.refresh_error else ""
                    raise DriverError(
                        f"Data quality policy rejected stale {name} from {source.product_id}; "
                        f"affected UTC windows: {windows}{detail}"
                    )
                if not policy.allow_predicted and "predicted" in flags:
                    raise DriverError(
                        f"Data quality policy rejected {name} from {source.product_id}. "
                        "The driver includes predicted data. Choose an earlier UTC date "
                        "or explicitly allow predicted drivers."
                    )
                if (
                    flags & {"missing", "fill_value", "suspect"}
                    or (
                        not policy.allow_unknown
                        and (
                            "unknown" in flags
                            or not flags
                            or (source.prediction_status == "unknown" and "predicted" not in flags)
                        )
                    )
                    or (not policy.allow_provisional and flags & {"quicklook", "provisional"})
                ):
                    raise DriverError(
                        f"Data quality policy rejected {name} from {source.product_id}"
                    )
                current_fill = (
                    metadata.model_id == "tmd_resnet"
                    and name in SCREENED_NAMES
                    and request.driver_mode == DriverMode.DATABASE
                    and request.model_options.get("current_gap", "linear") == "linear"
                    and source.data_source == "studio"
                    and source.product_id == CURRENT_FILL_PRODUCT
                    and source.source_version == "current_linear_v1"
                    and source.interpolation_status == "filled"
                )
                if not policy.allow_interpolated and "interpolated" in flags and not current_fill:
                    raise DriverError(
                        f"Data quality policy rejected {name} from {source.product_id}. "
                        "The driver includes values the source marks as interpolated. "
                        "Choose another UTC window or explicitly allow interpolated drivers."
                    )
