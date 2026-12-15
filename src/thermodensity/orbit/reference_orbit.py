"""Regular observation tables and declared ITRS SP3-c/d position/velocity arcs."""

import csv
import gzip
import re
from bisect import bisect_right
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from threading import Event
from typing import Any

import erfa
import numpy as np
from scipy.interpolate import CubicHermiteSpline, make_interp_spline

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.frames import EarthOrientation, to_gcrs, to_itrs
from thermodensity.orbit.schemas import InitialState, OrbitSeries
from thermodensity.orbit.time_system import OrbitClock, utc, utc_jd

HEADERS = {
    "density": "time_utc,density_kg_m3",
    "state": "time_utc,x_m,y_m,z_m,vx_m_s,vy_m_s,vz_m_s",
    "eop": "time_utc,dut1_s,xp_arcsec,yp_arcsec",
}
Table = tuple[list[datetime], FloatArray]


def check(cancel: Event) -> None:
    if cancel.is_set():
        raise SimulationCancelled("轨道数据处理已取消")


def validate(times: list[datetime], v: FloatArray, kind: str) -> float:
    if len(times) < 2 or not np.isfinite(v).all():
        raise ValueError("需要至少两行完整且有限的轨道输入")
    step = times[1] - times[0]
    if step.total_seconds() <= 0 or any(
        b - a != step for a, b in zip(times, times[1:], strict=False)
    ):
        raise ValueError("UTC 必须严格递增、采样间隔一致，拒绝缺测与重复")
    if kind != "eop":
        OrbitClock(times[0]).validate_window(times[-1])
    if kind == "density":
        if np.any(v <= 0):
            raise ValueError("密度必须为正，单位 kg/m³")
    elif kind == "state":
        radius = np.linalg.norm(v[:, :3], axis=1)
        speed = np.linalg.norm(v[:, 3:], axis=1)
        if (
            step.total_seconds() > 120
            or np.any((radius < 6.35e6) | (radius > 1.1e8))
            or np.any((speed < 1) | (speed > 13000))
        ):
            raise ValueError("参考状态超出范围，核对 m、m/s 及采样间隔（≤120 s）")
    return step.total_seconds()


def read_table(data: bytes, kind: str, cancel: Event) -> Table:
    reader = csv.reader(StringIO(data.decode("utf-8-sig")), strict=True)
    keys = HEADERS[kind].split(",")
    if next(reader, None) != keys:
        raise ValueError(f"应使用表头 {HEADERS[kind]}")
    times = []
    values = []
    for i, row in enumerate(reader):
        if i % 1024 == 0:
            check(cancel)
        if len(row) != len(keys) or i >= 2_000_000:
            raise ValueError(f"第 {i + 2} 行列数错误或超过 200 万点")
        times.append(utc(row[0]))
        values.append([float(x) for x in row[1:]])
    v = np.asarray(values, dtype=float)
    validate(times, v, kind)
    return times, v


def _sp3_time(line: str, system: str) -> datetime:
    fields = line[1:].split()
    if len(fields) != 6:
        raise ValueError("SP3 历元不完整")
    if not re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,8})?", fields[5]):
        raise ValueError("SP3 历元秒字段无效")
    micro = Decimal(fields[5]) * 1000000
    if micro != int(micro) or not 0 <= micro < 60000000:
        raise ValueError("SP3 时间超出微秒精度或含闰秒标签")
    yy, mm, dd, hh, minute = map(int, fields[:5])
    t = datetime(yy, mm, dd, hh, minute, tzinfo=UTC) + timedelta(microseconds=int(micro))
    if system == "GPS":
        if t.year < 1980:
            raise ValueError("SP3 GPS 历元无效")
        # TAI = GPS + 19 s. Convert on two-part Julian dates even near leap days.
        a, b = erfa.dtf2d(
            "TAI", t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6
        )
        y, m, d, hms = erfa.d2dtf("UTC", 6, *erfa.taiutc(a, b + 19 / 86400))
        h, minute, s, us = map(int, hms)
        t = datetime(int(y), int(m), int(d), h, minute, s, us, tzinfo=UTC)
        utc_jd(t)
    return t


def parse_sp3(files: list[bytes], satellite: str, cancel: Event) -> Table:
    states: dict[datetime, tuple[float, list[float]]] = {}
    budget = 128 * 1024 * 1024
    if not files:
        raise ValueError("需要至少一份 SP3 文件")
    conventions = set()
    for raw in files:
        check(cancel)
        if raw.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
                raw = stream.read(budget + 1)
        budget -= len(raw)
        if budget < 0:
            raise ValueError("SP3 解压后超过 128 MiB")
        lines = raw.decode("ascii").splitlines()
        if len(lines) < 3 or not lines[0].startswith(("#cV", "#dV")):
            raise ValueError("需要含原生速度的 SP3-c/d V 文件")
        # SP3-c/d columns 41–45 (data used) may be blank. Splitting on
        # whitespace can mistake this descriptor for the frame in 47–51.
        header = lines[0]
        timing = lines[1].split()
        if len(header) < 47 or len(timing) < 4 or timing[0] != "##":
            raise ValueError("SP3 文件头不完整")
        count = int(header[32:39])
        frame = header[46:51].strip()
        cadence = float(timing[3])
        system = next(
            (row.split()[3] for row in lines if row.startswith("%c ") and len(row.split()) >= 4), ""
        )
        conventions.add((frame, cadence, system))
        if (
            len(conventions) > 1
            or system not in {"UTC", "GPS"}
            or not (frame == "CTS" or frame.startswith(("ITR", "IGS", "IGb")))
            or not 0 < cadence <= 120
        ):
            raise ValueError("SP3 仅支持一致的地固参考系、GPS/UTC 和 ≤120 s 间隔")
        times = []
        samples: list[dict[str, list[float]]] = []
        for i, line in enumerate(lines):
            if i % 1024 == 0:
                check(cancel)
            if line.startswith("* "):
                times.append(_sp3_time(line, system))
                samples.append({})
            elif line[:1] in ("P", "V") and line[1:4] == satellite:
                if not samples or line[0] in samples[-1] or len(line) < 46:
                    raise ValueError("SP3 记录重复、截断或缺少历元")
                if line[78:79] == "M" or line[79:80] == "P":
                    raise ValueError("拒绝 SP3 机动或预测轨道")
                factor = 1000 if line[0] == "P" else 0.1
                samples[-1][line[0]] = [float(line[k : k + 14]) * factor for k in (4, 18, 32)]
        if (
            len(times) != count
            or count < 2
            or any(set(p) != {"P", "V"} for p in samples)
            or any(
                (b - a).total_seconds() != cadence for a, b in zip(times, times[1:], strict=False)
            )
        ):
            raise ValueError("SP3 卫星编号、位置速度、时间间隔或历元数不完整")
        for j, (stamp, pair) in enumerate(zip(times, samples, strict=True)):
            # RSO arcs overlap. Use the record closest to its arc centre.
            delta = abs(2 * j - count + 1)
            if stamp not in states or delta < states[stamp][0]:
                states[stamp] = (delta, pair["P"] + pair["V"])
    times = sorted(states)
    v = np.array([states[t][1] for t in times])
    if validate(times, v, "state") != cadence:
        raise ValueError("合并后的 SP3 采样间隔与文件头不一致")
    return times, v


class ReferenceOrbit:
    def __init__(self, source: OrbitSeries, table: Table):
        self.source = source
        self.table = table
        t, v = table
        self.start, self.end = t[0], t[-1]
        self.step = (t[1] - t[0]).total_seconds()
        self.sp3 = source.kind == "sp3"
        if self.sp3:
            if len(t) < 8:
                raise ValueError("SP3 七次样条取样至少需要八个节点")
            self.spline = make_interp_spline(np.arange(len(t)) * self.step, v, k=7)
            return
        self.spline = CubicHermiteSpline(
            np.arange(len(t)) * self.step, v[:, :3], v[:, 3:], extrapolate=False
        )

    def through(self, cut: datetime) -> "ReferenceOrbit":
        # Never let a spline used by the estimator see later reference states.
        times, values = self.table
        count = bisect_right(times, cut)
        if count < 2:
            raise ValueError("标定窗口内参考轨道样本不足")
        return ReferenceOrbit(self.source, (times[:count], values[:count]))

    def coverage(self, start: datetime, end: datetime) -> None:
        if not self.start <= start <= end <= self.end:
            raise ValueError("参考轨道未覆盖所选时段，拒绝外推")

    def at(self, t: datetime) -> FloatArray:
        self.coverage(t, t)
        x = (t - self.start).total_seconds()
        if self.sp3:
            return np.asarray(self.spline(x), dtype=float)
        return np.concatenate((self.spline(x), self.spline(x, 1)))

    def initial(self, t: datetime) -> InitialState:
        v = self.at(t) / 1000
        return InitialState(
            mode="cartesian",
            epoch=t,
            frame=self.source.frame,
            position_km=tuple(v[:3]),
            velocity_km_s=tuple(v[3:]),
        )

    def inertial(self, t: datetime, eop: EarthOrientation) -> FloatArray:
        state = self.at(t)
        return state if self.source.frame == "GCRS" else to_gcrs(state, t, eop)

    def fixed(self, t: datetime, eop: EarthOrientation) -> FloatArray:
        state = self.at(t)
        return state if self.source.frame == "ITRS" else to_itrs(state, t, eop)

    def summary(self) -> dict[str, Any]:
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "cadence_s": self.step,
            "interpolation": "independent degree-7 splines of native P and V"
            if self.sp3
            else "cubic Hermite P,V",
            "reference": self.source.model_dump(mode="json"),
            "initial_state": self.initial(self.start).model_dump(mode="json"),
        }
