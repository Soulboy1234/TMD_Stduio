"""Discover models independently of the UI and driver sources."""

from collections.abc import Iterable

from thermodensity.models.base import DensityModel, ModelMetadata


class ModelRegistry:
    def __init__(self, models: Iterable[DensityModel]) -> None:
        self._models: dict[str, DensityModel] = {}
        for model in models:
            model_id = model.get_metadata().model_id
            if model_id in self._models:
                raise ValueError(f"Model registry has duplicate ID: {model_id}")
            self._models[model_id] = model

    def get(self, model_id: str) -> DensityModel:
        try:
            return self._models[model_id]
        except KeyError as error:
            raise ValueError(f"Unknown model: {model_id}") from error

    def metadata(self) -> tuple[ModelMetadata, ...]:
        return tuple(model.get_metadata() for model in self._models.values())
