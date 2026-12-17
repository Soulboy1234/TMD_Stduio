"""Offline synthetic drivers only. Both consumers must see identical nodes."""

import base64
from io import BytesIO
from threading import Event
from zipfile import ZipFile

import pytest

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.models.jb2008 import Jb2008
from thermodensity.models.nrlmsis21 import Nrlmsis21
from thermodensity.models.tmd_resnet import TmdResNet
from thermodensity.services.manual_csv import layout, parse_csv, template

TIMES = ("2025-01-01T00:00:00Z", "2025-01-01T01:00:00Z")


@pytest.mark.parametrize(
    "adapter,mode,width",
    [(Nrlmsis21, "daily", 4), (Nrlmsis21, "storm", 10), (Jb2008, "", 10), (TmdResNet, "", 59)],
)
def test_layout_and_samples(adapter, mode, width):
    meta = layout(adapter().get_metadata(), {"geomagnetic_activity": mode} if mode else {})
    raw = template(meta, TIMES)
    from thermodensity.orbit.time_system import utc
    from thermodensity.services.manual_files import templates

    package = templates([meta], tuple(map(utc, TIMES)), Event())
    stem = package["filename"].removesuffix(".zip")
    with ZipFile(BytesIO(base64.b64decode(package["content_base64"]))) as archive:
        assert archive.namelist() == [stem + ".csv", stem + ".README.txt"]
        assert archive.read(stem + ".csv").decode() == raw
        readme = archive.read(stem + ".README.txt").decode()
        labels = raw.splitlines()[0].split(",")
        assert len(labels) == width
        for i, label in enumerate(labels, 1):
            assert f"{i}. {label} " in readme
        example = readme.split("合成示例（仅演示格式）\n")[1]
        parse_csv(example.encode(), meta)
    with pytest.raises(ValueError, match="number"):
        parse_csv(raw.encode(), meta)
    table = parse_csv(("\ufeff" + raw.replace("REPLACE_WITH_VALUE", "100")).encode(), meta)
    assert len(table.times) == 2
    assert sum(len(parts) for _, parts in table.orbit_drivers("step", "Synthetic")) == width - 1


def test_manual_csv_rejections_and_cancellation():
    meta = Nrlmsis21().get_metadata()
    raw = template(layout(meta, {"geomagnetic_activity": "daily"}), TIMES).replace(
        "REPLACE_WITH_VALUE", "80"
    )
    for broken, error in [
        (raw.replace("Z", ""), "UTC"),
        (raw.replace("Z", "+00:60"), "UTC"),
        (raw.replace("T00:", "X00:"), "UTC"),
        (raw.replace(TIMES[0], "0001-01-01T00:00:00+01:00"), "UTC"),
        (raw.replace("01:00:00Z", "01:00:00+01:00"), "UTC"),
        (raw.replace("Ap (index)", "F10.7 (sfu)"), "模板"),
        (raw.replace(",80,80,80", ",,,", 1), "第 2 行"),
        (raw.replace("Z,80", "Z,"), "F10.7"),
        (raw.replace(",80", ",inf", 1), "F10.7"),
        (raw.replace(",80", ",80,1", 1), "第 2 行"),
    ]:
        with pytest.raises(ValueError, match=error):
            parse_csv(broken.encode(), meta)
    with pytest.raises(ValueError, match="ap_history"):
        parse_csv(raw.encode(), layout(meta, {"geomagnetic_activity": "storm"}))
    with pytest.raises(ValueError, match="storm_interp"):
        layout(meta, {"geomagnetic_activity": "storm_interp"})
    stop = Event()
    stop.set()
    with pytest.raises(SimulationCancelled):
        parse_csv(raw.encode(), meta, stop)
    with pytest.raises(SimulationCancelled):
        template(meta, TIMES, stop)


def test_chunk_lifetime_sizes_and_order(tmp_path, monkeypatch):

    from thermodensity.services.manual_files import ManualFiles

    files = ManualFiles(tmp_path)
    chunk = dict(
        filename="test.csv", total=4, offset=0, content_base64=base64.b64encode(b"ab").decode()
    )
    for update in [
        dict(filename="drivers.zip"),
        dict(total=0),
        dict(total=16 * 1024**2 + 1),
        dict(offset=2),
        dict(content_base64=""),
        dict(total=1),
    ]:
        with pytest.raises(ValueError):
            files.chunk(chunk | update)
    first = files.chunk(chunk)
    second = dict(chunk, upload=first["upload"], offset=2)
    for invalid in [dict(offset=0), dict(total=5), dict(upload="obsolete")]:
        with pytest.raises(ValueError):
            files.chunk(second | invalid)
    assert files.chunk(second)["size"] == 4
    for _ in range(3):
        files.chunk(dict(chunk, total=16 * 1024**2))
    with pytest.raises(ValueError, match="64 MiB"):
        files.chunk(dict(chunk, total=16 * 1024**2))
    for item in files.uploads.values():
        item.touched -= 7201
    with pytest.raises(ValueError):
        files.chunk(second)
    assert not files.uploads


def test_tmd_long_table_and_missing_values(tmp_path, monkeypatch):
    from datetime import timedelta

    from thermodensity.core.exceptions import DriverError
    from thermodensity.orbit.time_system import utc
    from thermodensity.services import manual_csv
    from thermodensity.services.manual_files import ManualFiles, templates

    meta = TmdResNet().get_metadata()
    times = tuple(utc(TIMES[0]) + timedelta(minutes=i) for i in range(10000))
    body = base64.b64decode(templates([meta], times, Event())["content_base64"])
    body = ZipFile(BytesIO(body)).read("drivers-tmd_resnet.csv")
    assert 10 * 1024**2 < len(body) < 16 * 1024**2
    raw = body.replace(b"REPLACE_WITH_VALUE", b"100.000000")
    files = ManualFiles(tmp_path)
    step = 1024**2
    upload = ""
    for i in range(0, len(raw), step):
        result = files.chunk(
            {
                "offset": i,
                "filename": "long.csv",
                "upload": upload,
                "total": len(raw),
                "content_base64": base64.b64encode(raw[i : i + step]).decode(),
            }
        )
        upload = result["upload"]
    row = dict(upload=upload, sha256=result["sha256"], model=meta.model_id)
    doc = files.bind({"manual_files": [row]}, {meta.model_id})[meta.model_id]
    table, _ = doc.load(meta, times, None)
    assert tuple(table.times) == times and len(table.columns) == 58
    raw = template(meta, TIMES).replace("REPLACE_WITH_VALUE", "100")
    with pytest.raises(DriverError, match="缺测码"):
        parse_csv(raw.replace(",100", ",999.9", 1).encode(), meta)
    header, line, *_ = raw.splitlines()
    cells = line.split(",")
    cells[next(i for i, h in enumerate(header.split(",")) if h.startswith("sw_v[0]"))] = "0"
    with pytest.raises(ValueError, match="sw_v"):
        parse_csv((header + "\n" + ",".join(cells)).encode(), meta)
    monkeypatch.setattr(manual_csv, "MAX_CELLS", 60)
    with pytest.raises(ValueError, match="超过限制"):
        parse_csv(raw.encode(), meta)


def test_cross_consumer_shapes_tags_and_step_rules(tmp_path, monkeypatch):
    from dataclasses import replace
    from datetime import timedelta
    from hashlib import sha256
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np

    from thermodensity.core.grid import GridRequest
    from thermodensity.core.section import SectionTimeSeriesRequest
    from thermodensity.models.base import ModelStatus
    from thermodensity.models.drivers.resolver import DriverResolver
    from thermodensity.models.registry import ModelRegistry
    from thermodensity.orbit.time_system import utc
    from thermodensity.services.manual_files import Binding, Document
    from thermodensity.services.manual_preview import density_csv
    from thermodensity.services.model_service import ModelService

    for model, key, width, tags in [
        (Nrlmsis21(), "ap_history", 6, 20),
        (TmdResNet(), "bx", 7, 13),
        (Jb2008(), "dTc", 1, 1),
    ]:
        meta = replace(model.get_metadata(), status=ModelStatus.EXPERIMENTAL)
        monkeypatch.setattr(model, "get_metadata", lambda m=meta: m)
        models = ModelService(ModelRegistry([model]), DriverResolver({}), SimpleNamespace())
        raw = template(meta, TIMES).replace("REPLACE_WITH_VALUE", "100").encode()
        b = Binding(model=meta.model_id, upload="local", sha256=sha256(raw).hexdigest())
        doc = Document(b, "test.csv", raw, tmp_path)
        grid = GridRequest(meta.model_id, TIMES[0], 400, driver_mode="manual")
        values, info = density_csv(models, grid, doc)
        assert np.size(values[key].values) == width and np.size(values[key].time_tags) == tags
        times = tuple(map(utc, TIMES))
        env = doc.orbit(meta, times, Event())
        part = dict(env["drivers"])[key][0]
        assert part["samples"][0][1] == np.ravel(values[key].values)[0]
        assert part["file_sha256"] == info["sha256"] and part["unit"] == values[key].unit
        section = SectionTimeSeriesRequest(
            meta.model_id, *TIMES, timedelta(hours=1), 400, "longitude", 30, 5, driver_mode="manual"
        )
        items, _ = density_csv(models, section, doc)
        assert items[key].values.shape == ((2, 1, width) if width > 1 else (2, 1))
        assert len(info["tags"][TIMES[0]][key]) == tags
        if key == "ap_history":
            assert info["tags"][TIMES[0]]["F10.7"] == ["2024-12-31T00:00:00Z"]
        if key == "dTc":
            with pytest.raises(ValueError, match="整数"):
                parse_csv(raw.replace(b",100\r", b",100.5\r"), meta)
            assert part["interpolation"] == "linear"
        if key == "bx":
            modes = dict(parse_csv(raw, meta).orbit_drivers("tmd_minute_linear", "fixture"))
            assert (
                modes["bx"][0]["interpolation"] == "linear"
                and modes["f107"][0]["interpolation"] == "step"
            )
            fixture = (
                Path(__file__).parents[2] / "docs/examples/tmd_resnet_orbit_synthetic.csv"
            ).read_bytes()
            source = b.model_copy(
                update={"sha256": sha256(fixture).hexdigest(), "scenario": "historical"}
            )
            with pytest.raises(ValueError, match="合成"):
                Document(source, "example.csv", fixture, tmp_path).load(meta, times, None)


def test_csv_limits_and_bad_rows(tmp_path):
    from hashlib import sha256
    from pathlib import Path

    from thermodensity.orbit.schemas import SYNTHETIC_CSV_DIGESTS
    from thermodensity.services.manual_csv import MAX_BYTES
    from thermodensity.services.manual_files import Binding, Document

    meta = layout(Nrlmsis21().get_metadata(), {"geomagnetic_activity": "daily"})
    root = Path(__file__).parents[2]
    raw = (root / "docs/manual/nrlmsis21-daily-synthetic.csv").read_bytes()
    table = parse_csv(raw, meta)
    assert table.digest in SYNTHETIC_CSV_DIGESTS
    for invalid in [
        b'"bad',
        raw.splitlines()[0],
        raw.replace(b"150", b"1_50"),
        b"a" * (MAX_BYTES + 1),
    ]:
        with pytest.raises(ValueError):
            parse_csv(invalid, meta)
    with pytest.raises(ValueError, match="两个"):
        parse_csv(b"\n".join(raw.splitlines()[:2]), meta).orbit_drivers("step", "test")
    other = tmp_path / "elsewhere"
    other.mkdir()
    (tmp_path / "raw").symlink_to(other, target_is_directory=True)
    document = Document(
        Binding(model=meta.model_id, upload="test", sha256=sha256(raw).hexdigest()),
        "test.csv",
        raw,
        tmp_path,
    )
    with pytest.raises(ValueError, match="符号链接"):
        document.archive()
    assert not list(other.iterdir())


def test_sparse_utc_columns_and_integer_ties():
    from thermodensity.orbit.schemas import Parameter
    from thermodensity.orbit.spacecraft import ParameterSampler
    from thermodensity.orbit.time_system import utc

    meta = Nrlmsis21().get_metadata()
    raw = b"""time_utc,F10.7 (sfu),F10.7_81d (sfu),Ap (index)
2024-12-31T23:00:00Z,120,130,4
2025-01-01T00:00:00Z,,,8
2025-01-01T01:00:00Z,140,132,12
2025-01-01T01:05:00Z,150,,13
"""
    table = parse_csv(raw, meta)
    times = tuple(map(utc, TIMES))
    values, stats = table.sample(times)
    assert list(values.values()) == [[130, 140], [131, 132], [8, 12]]
    assert stats["coverage"] == ["2024-12-31T23:00:00Z", TIMES[1]]
    assert stats["interpolated"] == 2 and stats["unused"] == 1
    assert stats["nodes"]["F10.7 (sfu)"] == 3
    with pytest.raises(ValueError, match="F10.7_81d"):
        table.sample((table.times[-1],))
    single = parse_csv(raw.replace(b",130,", b",,"), meta)
    assert single.sample((times[1],))[0]["F10.7_81d (sfu)"] == [132]
    with pytest.raises(ValueError, match="F10.7_81d"):
        single.sample(times)
    meta = Jb2008().get_metadata()
    raw = (
        template(meta, TIMES)
        .replace("REPLACE_WITH_VALUE", "100")
        .replace(",100\r", ",0\r", 1)
        .replace(",100\r", ",45\r")
    )
    table = parse_csv(raw.encode(), meta)
    when = utc("2025-01-01T00:42:00Z")
    assert table.sample((when,))[0]["dTc (K)"] == [32]
    item = dict(table.orbit_drivers("linear", "synthetic"))["dTc"][0]
    assert ParameterSampler(Parameter.model_validate(item)).at(when, integer=True) == 32


@pytest.mark.parametrize("adapter,name", [(Nrlmsis21, "ap_history"), (TmdResNet, "bx")])
def test_staggered_array_components_are_sampled_separately(adapter, name):
    from thermodensity.orbit.schemas import Parameter
    from thermodensity.orbit.spacecraft import ParameterSampler
    from thermodensity.orbit.time_system import utc
    from thermodensity.services.manual_csv import headings

    meta = adapter().get_metadata()
    middle = "2025-01-01T00:15:00Z"
    lines = template(meta, [TIMES[0], middle, TIMES[1]]).splitlines()
    header = lines[0].split(",")
    width = len(header) - 1
    column = next(i for i, v in enumerate(header) if v.startswith(name + "[0]"))
    mid = [""] * width
    mid[column] = "35"
    raw = "\n".join(
        [lines[0], TIMES[0] + ",20" * width, middle + "," + ",".join(mid), TIMES[1] + ",40" * width]
    )
    table = parse_csv(raw.encode(), meta)
    when = utc(middle)
    values, stats = table.sample((when,))
    parts = dict(table.orbit_drivers("linear", "synthetic"))[name]
    for i, label in enumerate(headings(table.fields[name])):
        sampler = ParameterSampler(Parameter.model_validate(parts[i]))
        assert values[label][0] == sampler.at(when) == (35 if i == 1 else 25)
        assert stats["linear_counts"][label] == int(i != 1)
        assert sampler.sampling_at(when) == ("exact" if i == 1 else "linear")
    with pytest.raises(ValueError, match="所有分量"):
        parse_csv(",".join(header[:column] + header[column + 1 :]).encode(), meta)
    with pytest.raises(ValueError, match="历史文件缺少精确节点"):
        table.sample((when,), exact=True)
