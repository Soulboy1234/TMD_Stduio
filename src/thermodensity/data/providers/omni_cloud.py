"""NASA HelioCloud copies of the original OMNI HRO monthly v01 files."""

from calendar import monthrange
from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from numpy.typing import NDArray

from thermodensity.core.exceptions import DataFormatError
from thermodensity.data.providers.base import Payload
from thermodensity.data.providers.hapi import Column
from thermodensity.data.providers.omni_high_res import COLUMNS
from thermodensity.data.quality import normalize
from thermodensity.data.types import Observation, Product, Quality, TimeWindow

ROOT = "https://gov-nasa-hdrl-data1.s3.amazonaws.com/spdf/cdaweb/data/omni/omni_cdaweb"
_DIRECTORIES = {"OMNI_HRO_1MIN": "hro_1min", "OMNI_HRO_5MIN": "hro_5min"}


def month_url(product: Product, window: TimeWindow) -> str:
    start = window.start
    folder = _DIRECTORIES[product.product_id]
    return f"{ROOT}/{folder}/{start:%Y}/omni_{folder}_{start:%Y%m}01_v01.cdf"


def _read(
    path: Path, product: Product, window: TimeWindow, columns: Mapping[str, Column]
) -> dict[str, NDArray[np.float32 | np.int32]]:
    from cdflib import CDF, cdfepoch  # type: ignore[import-untyped]

    start = window.start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    days = monthrange(start.year, start.month)[1]
    count = days * 86400 // product.cadence_seconds
    if window.end > start + timedelta(days=days) or (window.start - start) % product.step:
        raise ValueError("expected an aligned request within one UTC month")
    with CDF(path, validate=True) as cdf:
        attrs = cdf.globalattsget()
        source = attrs["Logical_source"]
        if source != [product.product_id.lower()] or attrs["Data_version"] != ["1"]:
            raise ValueError("expected original HRO v01")
        # CDF_EPOCH is in milliseconds. Check every UTC bin before slicing the file.
        epoch = cdfepoch.compute_epoch([start.year, start.month, 1, 0, 0, 0, 0])
        expected = epoch + np.arange(count) * (product.cadence_seconds * 1000)
        time_info = cdf.varinq("Epoch")
        if (
            time_info.Data_Type_Description != "CDF_EPOCH"
            or time_info.Last_Rec != count - 1
            or time_info.Num_Dims
            or not np.array_equal(cdf.varget("Epoch"), expected)
        ):
            raise ValueError("wrong month, missing or misaligned Epoch")
        data: dict[str, NDArray[np.float32 | np.int32]] = {}
        for name, binding in columns.items():
            field = binding.upstream
            if field in data:
                continue
            info = cdf.varinq(field)
            if info.Num_Dims or not info.Rec_Vary or info.Last_Rec != count - 1:
                raise ValueError(f"expected one {field} scalar per sample")
            meta = cdf.varattsget(field)
            spec = COLUMNS[name]
            types = ("CDF_INT4",) if name in {"AE", "SYM-H"} else ("CDF_REAL4", "CDF_FLOAT")
            if (
                meta["DEPEND_0"] != "Epoch"
                or meta["UNITS"] != spec.unit
                or Decimal(str(meta["FILLVAL"])) != Decimal(spec.fill)
                or info.Data_Type_Description not in types
            ):
                raise ValueError(f"unexpected metadata for {field}")
            array = np.asarray(cdf.varget(field))
            if array.shape != (count,):
                raise ValueError(f"incomplete {field}")
            data[field] = array
        return data


def parse_month(
    payload: Payload, product: Product, window: TimeWindow, columns: Mapping[str, Column]
) -> tuple[Observation, ...]:
    try:
        if payload.url != month_url(product, window) or not payload.body.startswith(
            bytes.fromhex("cdf300010000ffff")
        ):
            raise ValueError("expected the original uncompressed NASA CDF")
        # Give the decoder a private local file, never a URL or a remote filename.
        with TemporaryDirectory() as directory:
            path = Path(directory) / "month.cdf"
            path.write_bytes(payload.body)
            data = _read(path, product, window, columns)
    except ImportError as exc:
        raise DataFormatError("NASA CDF 备用下载需要 cdflib，请同步项目锁定依赖") from exc
    except Exception as exc:
        # cdflib can raise several backend-specific errors on truncated files.
        raise DataFormatError(f"Invalid OMNI CDF from {payload.url}: {exc}") from exc

    result = []
    first = window.start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    fields = [(k, c, Decimal(COLUMNS[k].fill)) for k, c in columns.items()]
    stamp = window.start
    while stamp < window.end:
        i = (stamp - first) // product.step
        label = stamp.isoformat().replace("+00:00", "Z")
        for name, binding, fill in fields:
            # str on a float32 preserves its shortest round-trip decimal, including fills.
            row = normalize(
                stamp,
                name,
                str(data[binding.upstream][i]),
                COLUMNS[name].unit,
                fill=(fill,),
                version="v01",
                raw_time=label,
                conversion=f"NASA HelioCloud CDF {binding.upstream}, UTC bin start, "
                f"{binding.conversion}",
            )
            if binding.derived and row.quality_flag == Quality.VALID:
                row = replace(row, quality_flag=Quality.DERIVED)
            result.append(row)
        stamp += product.step
    return tuple(result)
