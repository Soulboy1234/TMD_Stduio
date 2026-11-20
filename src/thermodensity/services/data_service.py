"""Browse persisted space-weather data without fetching from external sources."""

from collections.abc import Sequence
from typing import TypedDict, Unpack

import pandas as pd
import xarray as xr

from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import FIELDS, TimeWindow


class QueryFilters(TypedDict, total=False):
    parameters: Sequence[str]
    source: str
    product_id: str
    cadence_seconds: int
    revisions: bool


class DataService:
    def __init__(self, repository: ObservationRepository) -> None:
        self.repository = repository

    def query_dataframe(self, window: TimeWindow, **filters: Unpack[QueryFilters]) -> pd.DataFrame:
        parameters = filters.get("parameters")
        if parameters is not None and (unknown := set(parameters) - FIELDS.keys()):
            raise ValueError(f"Unknown parameters: {', '.join(sorted(unknown))}")
        cadence = filters.get("cadence_seconds")
        if cadence is not None and cadence <= 0:
            raise ValueError("Cadence must be positive")
        return self.repository.query(window, **filters)

    def query_xarray(self, window: TimeWindow, **filters: Unpack[QueryFilters]) -> xr.Dataset:
        frame = self.query_dataframe(window, **filters)
        time_columns = ("time_utc", "ingested_at_utc", "last_seen_at_utc")
        for column in time_columns:
            # xarray's numpy datetime coordinates carry the UTC convention as metadata.
            frame[column] = pd.to_datetime(frame[column], utc=True).dt.tz_localize(None)
        frame.index.name = "observation"
        dataset = xr.Dataset.from_dataframe(frame).set_coords(
            ["time_utc", "parameter", "source", "product_id", "cadence_seconds"]
        )
        for column in time_columns:
            dataset[column].attrs["timezone"] = "UTC"
        dataset["cadence_seconds"].attrs["units"] = "s"
        dataset["value"].attrs["units_field"] = "unit"
        return dataset
