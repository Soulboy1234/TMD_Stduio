import pytest

from thermodensity.core.exceptions import ModelError
from thermodensity.models.base import ModelStatus
from thermodensity.services.model_service import ModelService


def test_dtm_variants_are_discoverable_and_fail_before_driver_resolution(tmp_path):
    service = ModelService.from_config(data_root=tmp_path)
    models = {item.model_id: item for item in service.registry.metadata()}
    assert models["dtm2013"].status == ModelStatus.UNAVAILABLE
    assert models["dtm2020"].status == ModelStatus.LICENSE_PENDING
    assert models["dtm2020_research"].status == ModelStatus.LICENSE_PENDING
    assert models["dtm2020"].model_version != models["dtm2020_research"].model_version
    for name in ("dtm2013", "dtm2020", "dtm2020_research"):
        assert not models[name].supported_driver_modes
        with pytest.raises(ModelError, match="status") as error:
            service.calculate(
                model=name,
                time="2025-01-01T00:00:00Z",
                altitude_km=400,
                longitude=0,
                latitude=0,
            )
        assert service.history.get(error.value.run_id)["inputs"] == []
