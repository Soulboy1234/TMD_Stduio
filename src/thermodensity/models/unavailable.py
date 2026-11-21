"""Metadata-only registry entry for an atmospheric model that cannot run yet."""

from dataclasses import dataclass
from typing import NoReturn

from thermodensity.core.exceptions import ModelError
from thermodensity.core.schemas import SimulationRequest
from thermodensity.models.base import ModelMetadata, ResolvedDrivers, ValidationReport


@dataclass(frozen=True)
class UnavailableModel:
    metadata: ModelMetadata

    def get_metadata(self) -> ModelMetadata:
        return self.metadata

    def validate_inputs(
        self, request: SimulationRequest, drivers: ResolvedDrivers
    ) -> ValidationReport:
        return ValidationReport((self.metadata.validation_status,))

    def calculate(self, request: SimulationRequest, drivers: ResolvedDrivers) -> NoReturn:
        raise ModelError(self.metadata.validation_status)
