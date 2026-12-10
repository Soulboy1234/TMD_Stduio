"""Session retention of finished simulations so results stay comparable.

The console keeps the most recent groups of each output kind in memory. A
group is one task's completed fields: a global grid with one or more models,
a fixed-point time series, or a time–coordinate section. Comparison pages
read these groups instead of silently falling back to the newest one.

Retention is deliberately session-scoped: the persisted DuckDB run history
stays the long-term record, while these groups keep the arrays needed to
redraw and compare without reopening NPZ artifacts.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast
from uuid import uuid4

ResultKind = Literal["grid", "series", "section"]
RESULT_KINDS: tuple[ResultKind, ...] = ("grid", "series", "section")
DEFAULT_RETENTION = 8
#: Panel-by-panel comparison (sections, map panels) accepts at most this many groups.
MAX_COMPARISON_GROUPS = 2
#: Series overlays accept at most this many groups before the legend stops reading.
MAX_SERIES_GROUPS = 4
#: Series overlays stay readable with this many curves.
MAX_SERIES_CURVES = 8


@dataclass(frozen=True)
class ResultEntry:
    """One completed result group, newest first in :class:`ResultLibrary`."""

    result_id: str
    kind: ResultKind
    outcome: Any
    created_at: datetime
    label: str
    short_label: str
    figure_label: str
    summary: dict[str, Any]

    @property
    def fields(self) -> tuple[Any, ...]:
        return tuple(self.outcome.fields)

    def field(self, model_id: str) -> Any | None:
        return next((field for field in self.fields if field.model_id == model_id), None)

    def payload(self) -> dict[str, Any]:
        """JSON-ready description; the arrays stay on the server."""
        return {
            "id": self.result_id,
            "kind": self.kind,
            "label": self.label,
            "short": self.short_label,
            "created_at": self.created_at.isoformat().replace("+00:00", "Z"),
            **self.summary,
        }


class ResultLibrary:
    """Bounded, kind-separated retention with stable reference IDs."""

    def __init__(self, retention: int = DEFAULT_RETENTION) -> None:
        if retention < 5:
            raise ValueError("结果库至少保留 5 组结果")
        self.retention = retention
        self._entries: dict[str, list[ResultEntry]] = {kind: [] for kind in RESULT_KINDS}
        self._removed: list[ResultEntry] = []

    def add(self, kind: ResultKind, outcome: Any) -> ResultEntry:
        if kind not in RESULT_KINDS:
            raise ValueError(f"未知结果类型 {kind}")
        label, short_label, summary = describe(kind, outcome)
        entry = ResultEntry(
            result_id=f"{kind}-{uuid4().hex[:10]}",
            kind=kind,
            outcome=outcome,
            created_at=datetime.now(UTC),
            label=label,
            short_label=short_label,
            figure_label=figure_label(kind, outcome),
            summary=summary,
        )
        bucket = self._entries[kind]
        bucket.insert(0, entry)
        del bucket[self.retention :]
        return entry

    def entries(self, kind: ResultKind) -> tuple[ResultEntry, ...]:
        return tuple(self._entries.get(kind, ()))

    def get(self, result_id: str) -> ResultEntry | None:
        return next(
            (
                entry
                for bucket in self._entries.values()
                for entry in bucket
                if entry.result_id == result_id
            ),
            None,
        )

    def select(self, kind: ResultKind, result_ids: Sequence[str]) -> tuple[ResultEntry, ...]:
        """Resolve IDs in the requested order, rejecting missing or foreign ones."""
        if not result_ids:
            return ()
        known = {entry.result_id: entry for entry in self._entries[kind]}
        if len(set(result_ids)) != len(result_ids):
            raise ValueError("同一结果组只能选择一次")
        missing = [item for item in result_ids if item not in known]
        if missing:
            raise ValueError(f"结果组不存在或已被新的运行替换：{missing[0]}")
        return tuple(known[item] for item in result_ids)

    def clear(self) -> None:
        self._removed.clear()
        for bucket in self._entries.values():
            bucket.clear()

    def remove_runs(self, run_ids: set[str]) -> None:
        for kind, entries in self._entries.items():
            self._removed.extend(
                entry
                for entry in entries
                if any(str(field.run_id) in run_ids for field in entry.fields)
            )
            self._entries[kind] = [
                entry
                for entry in entries
                if not any(str(field.run_id) in run_ids for field in entry.fields)
            ]
        self._removed = self._removed[-self.retention * len(RESULT_KINDS) :]

    def restore_runs(self, run_ids: set[str], still_deleted: set[str]) -> None:
        for entry in tuple(self._removed):
            ids = {str(field.run_id) for field in entry.fields}
            if ids & run_ids and not ids & still_deleted:
                bucket = self._entries[entry.kind]
                bucket.insert(0, entry)
                del bucket[self.retention :]
                self._removed.remove(entry)

    def forget_runs(self, run_ids: set[str]) -> None:
        self.remove_runs(run_ids)
        self._removed = [
            entry
            for entry in self._removed
            if not any(str(field.run_id) in run_ids for field in entry.fields)
        ]

    def __len__(self) -> int:
        return sum(len(bucket) for bucket in self._entries.values())


def record_for(outcome: Any, run_id: str | None) -> dict[str, Any] | None:
    """Find the persisted run record that belongs to a field."""
    if not run_id:
        return None
    return next(
        (item for item in outcome.records if str(item.get("run_id")) == str(run_id)),
        None,
    )


def figure_label(kind: ResultKind, outcome: Any) -> str:
    """ASCII-only group label for text drawn inside a PNG.

    matplotlib 的默认字体没有中文字形，写进图里的中文会变成方框；中文措辞留给
    结果选择器和诊断行，图内只用这段只含拉丁字符的标签。
    """
    fields = tuple(outcome.fields)
    if not fields:
        return ""
    if kind == "grid":
        moment = cast(datetime, fields[0].time_utc.flat[0])
        altitude = float(fields[0].altitude_km.flat[0])
        return f"{_short(moment)} · {altitude:g} km"
    if kind in ("series", "section"):
        times = fields[0].time_utc if kind == "section" else fields[0].time_utc.reshape(-1)
        window = (
            f"{_short(cast(datetime, times[0, 0]))}→{_short(cast(datetime, times[-1, 0]))}"
            if kind == "section"
            else f"{_short(cast(datetime, times[0]))}→{_short(cast(datetime, times[-1]))}"
        )
        if kind == "series":
            return window
        detail = "latitude section" if str(outcome.axis) == "latitude" else "longitude section"
        line = (
            _longitude(float(outcome.fixed))
            if str(outcome.axis) == "latitude"
            else _latitude(float(outcome.fixed))
        )
        return f"{window} · {line} {detail}"
    return ""


def describe(kind: ResultKind, outcome: Any) -> tuple[str, str, dict[str, Any]]:
    """Human-readable group label plus the facts every comparison relies on."""
    fields = tuple(outcome.fields)
    if not fields:
        raise ValueError("空结果不能加入结果库")
    models = [
        {
            "model_id": field.model_id,
            "model_name": str(field.calculation_metadata.get("model_name", field.model_id)),
            "run_id": field.run_id,
        }
        for field in fields
    ]
    summary: dict[str, Any] = {
        "models": models,
        "model_count": len(models),
        "samples": int(fields[0].time_utc.size),
        "altitude_km": float(fields[0].altitude_km.flat[0]),
    }
    if kind == "grid":
        moment = cast(datetime, fields[0].time_utc.flat[0])
        resolution = _resolution(outcome)
        summary.update(
            time_utc=_utc(moment),
            start_utc=_utc(moment),
            end_utc=_utc(moment),
            resolution_deg=resolution,
        )
        parts = [
            f"{_stamp(moment)} UTC",
            f"{float(fields[0].altitude_km.flat[0]):g} km",
            f"{resolution}°" if resolution else "网格未知",
            f"{len(models)} 个模型",
        ]
        return " · ".join(parts), _short(moment), summary

    if kind == "series":
        times = fields[0].time_utc.reshape(-1)
        start, end = cast(datetime, times[0]), cast(datetime, times[-1])
        latitude = float(fields[0].latitude_deg.flat[0])
        longitude = float(fields[0].longitude_deg.flat[0])
        summary.update(
            time_utc=_utc(start),
            start_utc=_utc(start),
            end_utc=_utc(end),
            latitude=latitude,
            longitude=longitude,
            samples=int(times.size),
        )
        parts = [
            f"{_stamp(start)} → {_stamp(end)} UTC",
            f"{float(fields[0].altitude_km.flat[0]):g} km",
            f"{_latitude(latitude)} {_longitude(longitude)}",
            f"{len(models)} 个模型",
        ]
        return " · ".join(parts), f"{_short(start)}→{_short(end)}", summary

    if kind == "section":
        times = fields[0].time_utc[:, 0]
        start, end = cast(datetime, times[0]), cast(datetime, times[-1])
        axis = str(outcome.axis)
        fixed = float(outcome.fixed)
        detail = (
            f"{_longitude(fixed)} 纬度剖面"
            if axis == "latitude"
            else f"{_latitude(fixed)} 经度剖面"
        )
        summary.update(
            time_utc=_utc(start),
            start_utc=_utc(start),
            end_utc=_utc(end),
            axis=axis,
            fixed=fixed,
            resolution_deg=int(outcome.resolution_deg),
            samples=int(times.size),
        )
        parts = [
            f"{_stamp(start)} → {_stamp(end)} UTC",
            f"{float(fields[0].altitude_km.flat[0]):g} km",
            detail,
            f"{len(models)} 个模型",
        ]
        return " · ".join(parts), f"{_short(start)}→{_short(end)} · {detail}", summary

    raise ValueError(f"未知结果类型 {kind}")


def _resolution(outcome: Any) -> int | None:
    records = tuple(outcome.records)
    if not records:
        return None
    value = records[0].get("grid_resolution_deg")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M")


def _short(moment: datetime) -> str:
    return moment.strftime("%m-%d %H:%MZ")


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _latitude(value: float) -> str:
    hemisphere = "N" if value >= 0 else "S"
    return f"{abs(value):.2f}°{hemisphere}"


def _longitude(value: float) -> str:
    hemisphere = "E" if value >= 0 else "W"
    return f"{abs(value):.2f}°{hemisphere}"
