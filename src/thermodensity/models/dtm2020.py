"""Separate catalog entries for the operational and research DTM2020 variants."""

from thermodensity.models.base import ModelMetadata, ModelStatus
from thermodensity.models.unavailable import UnavailableModel

_ROOT = "https://github.com/swami-h2020-eu/mcm/blob/a488a7c9d030bfbe86e88ab3d28a7ec5589b92e0"


def _candidate(variant: str, model_id: str, source: str, inputs: str) -> UnavailableModel:
    return UnavailableModel(
        ModelMetadata(
            model_id=model_id,
            model_name=f"DTM2020 {variant}",
            model_version=f"2020-{variant.lower()}",
            package_name=None,
            source_code=f"{_ROOT}/src/dtm2020/{source}",
            reference="https://doi.org/10.1051/swsc/2021032",
            valid_altitude_range=(120, 1500),
            required_drivers=(),
            supported_driver_modes=frozenset(),
            available_outputs=(
                "density",
                "temperature",
                "exospheric_temperature",
                "partial densities",
            ),
            license_status="CNES / SWAMI academic non-commercial license; integration pending",
            validation_status="Author benchmark exists; local wrapper and regression pending",
            status=ModelStatus.LICENSE_PENDING,
            driver_provider=inputs,
        )
    )


DTM2020 = _candidate(
    "operational", "dtm2020", "dtm2020_F107_Kp-subr.f90", "F10.7, 81-day mean, Kp / 24 h mean"
)
DTM2020_RESEARCH = _candidate(
    "research",
    "dtm2020_research",
    "dtm2020_F30_Hp-subr.f90",
    "scaled F30, 81-day mean, ten ap60 values derived from Hp60",
)
