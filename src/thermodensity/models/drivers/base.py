"""Provider boundary for obtaining drivers and evidence in a single operation."""

from typing import Protocol

from thermodensity.core.schemas import SimulationRequest
from thermodensity.models.base import ModelMetadata, ResolvedDrivers


class DriverProvider(Protocol):
    def resolve(self, request: SimulationRequest, metadata: ModelMetadata) -> ResolvedDrivers: ...
