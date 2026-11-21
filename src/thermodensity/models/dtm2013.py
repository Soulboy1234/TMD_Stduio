"""DTM2013 model catalog entry while an authorized implementation is evaluated."""

from thermodensity.models.base import ModelMetadata, ModelStatus
from thermodensity.models.unavailable import UnavailableModel

DTM2013 = UnavailableModel(
    ModelMetadata(
        model_id="dtm2013",
        model_name="DTM2013",
        model_version="2013",
        package_name=None,
        source_code="https://ccmc.gsfc.nasa.gov/models/DTM~2013/",
        reference="https://doi.org/10.1051/swsc/2015001",
        valid_altitude_range=(120, 1500),
        required_drivers=(),
        supported_driver_modes=frozenset(),
        available_outputs=("density", "temperature", "exospheric_temperature", "partial densities"),
        license_status="Version-specific source and license pending",
        validation_status="Exact source, driver mapping and independent reference unresolved",
        status=ModelStatus.UNAVAILABLE,
        driver_provider="CCMC variant uses scaled F30, 81-day mean and Kp",
    )
)
