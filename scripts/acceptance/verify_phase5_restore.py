"""Verify the Phase 4 archive after restoring it to a separate, offline data root."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr
from PIL import Image

from thermodensity.core.files import file_sha256
from thermodensity.core.result import result_hash
from thermodensity.data.repositories.observations import ObservationRepository
from thermodensity.data.types import TimeWindow, parse_utc
from thermodensity.services.history_service import HistoryService
from thermodensity.services.simulation_service import SimulationService

BASELINE = {
    "eb418a20-b451-489a-9196-545e579f6f89": (
        "a155e9510a74b0693bade869ba891e5d07d6a065e9acb802e8f74207060048e5"
    ),
    "5c7b723d-5cf1-4a5f-be21-ffc68520f760": (
        "86ceb05f500553fa0a769ea14109d469178602603af8e140756d22d71a45c7a6"
    ),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    root = parser.parse_args().data_root.resolve()
    service = SimulationService.from_config(data_root=root)
    history = HistoryService(service.history, service.cache)
    observations = ObservationRepository(service.history.database_path)
    window = TimeWindow(parse_utc("2024-01-01T00:00:00Z"), parse_utc("2026-01-01T00:00:00Z"))
    current = observations.query(window)
    revisions = observations.query(window, revisions=True)
    assert len(current) == len(revisions) == 102
    for path, digest in revisions[["raw_path", "sha256"]].drop_duplicates().itertuples(index=False):
        assert file_sha256(root / path) == digest
    outputs = {}
    files: set[Path] = set()
    for run_id, digest in BASELINE.items():
        field = history.open_result(run_id)
        record = history.details(run_id)
        assert result_hash(field) == record["result_hash"] == digest
        density = np.asarray(field.density_kg_m3)
        assert density.shape == (91, 180)
        cache = Path(record["output_path"])
        assert cache.is_relative_to(root)
        assert file_sha256(cache) == record["output_sha256"]
        for item in record["inputs"]:
            for source in item["source_records"]:
                assert file_sha256(root / source["source_file"]) == source["file_hash"]
        for artifact in record["artifacts"]:
            path = Path(artifact["path"])
            assert path.is_relative_to(root)
            files.add(path)
            assert file_sha256(path) == artifact["sha256"]
            if path.suffix == ".png":
                with Image.open(path) as image:
                    image.verify()
                    assert all(abs(dpi - 300) < 0.01 for dpi in image.info["dpi"])
            if path.stem != field.model_id:
                continue
            if path.suffix == ".nc":
                with xr.open_dataset(path, engine="h5netcdf") as ds:
                    assert ds.density.dims == ("time", "altitude", "latitude", "longitude")
                    assert ds.density.attrs["units"] == "kg m-3"
                    assert json.loads(ds.attrs["run_metadata"])["run_id"] == run_id
                    np.testing.assert_array_equal(ds.latitude, field.latitude_deg[:, 0])
                    np.testing.assert_array_equal(ds.longitude, field.longitude_deg[0, :])
                    np.testing.assert_array_equal(ds.density[0, 0], field.density_kg_m3)
            elif path.suffix in (".csv", ".parquet"):
                table = (
                    pd.read_csv(path, float_precision="round_trip")
                    if path.suffix == ".csv"
                    else pd.read_parquet(path)
                )
                np.testing.assert_array_equal(table["density_kg_m3"], density.ravel())
        outputs[run_id] = {"result_hash": digest, "cache_sha256": record["output_sha256"]}
    assert len(files) == 14
    print(
        json.dumps(
            {
                "current_observations": len(current),
                "revisions": len(revisions),
                "runs": outputs,
                "export_files": len(files),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
