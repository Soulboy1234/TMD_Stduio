"""Run bounded blocks in row-major order with one resolved set of time drivers."""

from collections.abc import Callable, Mapping
from dataclasses import replace

import numpy as np

from thermodensity.core.exceptions import ModelError
from thermodensity.core.grid import GridRequest
from thermodensity.core.result import field_outputs
from thermodensity.core.schemas import DensityField, FloatArray, ProvenanceStatus, SimulationRequest
from thermodensity.models.base import DensityModel, ResolvedDrivers


def assemble_field(
    request: GridRequest | SimulationRequest,
    model_version: str,
    outputs: Mapping[str, FloatArray],
    drivers: ResolvedDrivers | None,
) -> DensityField:
    """Validate outputs, leaving provenance unknown for a numeric preview."""
    for array in outputs.values():
        array.setflags(write=False)
    return DensityField(
        request.field_request() if isinstance(request, GridRequest) else request,
        model_version,
        outputs["density"],
        outputs.get("temperature"),
        {
            key: value
            for key, value in outputs.items()
            if key not in {"density", "temperature", "exospheric_temperature", "density_std"}
        },
        outputs.get("exospheric_temperature"),
        drivers.provenance if drivers is not None else (),
        drivers.provenance_status if drivers is not None else ProvenanceStatus.UNKNOWN,
        density_std_kg_m3=outputs.get("density_std"),
    )


def run_grid(
    request: GridRequest,
    adapter: DensityModel,
    drivers: ResolvedDrivers,
    *,
    before_block: Callable[[], None] = lambda: None,
    after_block: Callable[[int], None] = lambda count: None,
) -> DensityField:
    grid = request.grid
    outputs: dict[str, FloatArray] = {}
    version = adapter.get_metadata().model_version
    # Resolve resource-dependent options once so all grid blocks use the same RNG layout.
    resolve_options = getattr(adapter, "resolve_grid_options", None)
    block_request = request
    if resolve_options is not None:
        options = resolve_options(request.model_options, min(request.chunk_size, grid.size))
        block_request = replace(request, model_options=options)
    calculate_block = getattr(adapter, "calculate_grid_block", None)
    peak_rows = 0
    last_part: DensityField
    for start in range(0, grid.size, request.chunk_size):
        before_block()
        stop = min(start + request.chunk_size, grid.size)
        rows, columns = np.divmod(np.arange(start, stop), grid.longitude.size)
        point_request = block_request.point_request(grid.latitude[rows], grid.longitude[columns])
        length = stop - start
        block_drivers = replace(
            drivers,
            values={
                name: np.broadcast_to(value, (length, *value.shape))
                for name, value in drivers.values.items()
            },
            provenance=tuple(
                replace(
                    trace,
                    time_tags=np.broadcast_to(trace.time_tags, (length, *trace.time_tags.shape)),
                )
                for trace in drivers.provenance
            ),
        )
        last_part = (
            calculate_block(point_request, block_drivers, point_offset=start)
            if calculate_block is not None
            else adapter.calculate(point_request, block_drivers)
        )
        if last_part.request is not point_request or last_part.model_version != version:
            raise ModelError("Adapter returned an inconsistent grid block")
        peak_rows = max(peak_rows, int(last_part.calculation_metadata.get("actual_batch_rows", 0)))
        values = field_outputs(last_part)
        if start == 0:
            outputs = {name: np.empty(grid.shape) for name in values}
        if values.keys() != outputs.keys():
            raise ModelError("Adapter outputs changed across grid blocks")
        for name, value in values.items():
            outputs[name].ravel()[start:stop] = value
        after_block(stop)
    if getattr(adapter, "single_valued_poles", False):
        # GlobalGrid always spans ±90° at one UTC, altitude and set of drivers.
        # A row may span several independently sampled blocks.
        for array in outputs.values():
            array[0, :] = array[0, 0]
            array[-1, :] = array[-1, 0]
    field = assemble_field(request, version, outputs, drivers)
    metadata = dict(last_part.calculation_metadata)
    if peak_rows:
        metadata["actual_batch_rows"] = peak_rows
    return replace(field, calculation_metadata=metadata)
