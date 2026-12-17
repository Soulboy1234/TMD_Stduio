"""Single background job with progress, cancellation and a bounded log."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Event, Lock, Thread
from time import monotonic
from typing import Any, Literal
from uuid import uuid4

from thermodensity.core.exceptions import SimulationCancelled
from thermodensity.web.input_errors import orbit_time_error
from thermodensity.workers.compute_worker import Progress, SimulationTask

logger = logging.getLogger(__name__)

JobStatus = Literal["running", "completed", "failed", "cancelled"]

STAGES = {
    "resolving_drivers": "解析驱动",
    "checking_database": "检查本地库覆盖与缺口",
    "synchronizing": "检查覆盖并按需同步",
    "checking_cache": "核对缓存",
    "computing": "计算网格",
    "publishing": "保存网格",
    "cache_hit": "缓存命中",
    "model_completed": "模型完成",
    "completed": "计算完成",
    "failed": "计算失败",
    "cancelled": "已取消",
}
LOG_LIMIT = 400
BEGIN_PUBLICATION = object()

Operation = Callable[[Callable[[object], None], Event], dict[str, Any]]


@dataclass
class Job:
    kind: str
    operation: Operation
    id: str = field(default_factory=lambda: str(uuid4()))
    status: JobStatus = "running"
    stage: str = "pending"
    message: str = "已提交"
    completed: int = 0
    total: int = 0
    log: list[str] = field(default_factory=list)
    error: str | None = None
    diagnostic: str | None = None
    result: dict[str, Any] | None = None
    started_at: float = field(default_factory=monotonic)
    finished_at: float | None = None
    _lock: Lock = field(default_factory=Lock, repr=False)
    _cancelled: Event = field(default_factory=Event, repr=False)
    _task: SimulationTask | None = field(default=None, repr=False)
    _cancelling: bool = field(default=False, repr=False)

    def start(self) -> None:
        Thread(target=self._run, name=f"thermodensity-{self.kind}", daemon=True).start()

    def _run(self) -> None:
        try:
            result = self.operation(self.report, self._cancelled)
        except SimulationCancelled as error:
            self._finish("cancelled", error=str(error) or "已取消")
        except Exception as error:
            logger.exception("Console job %s failed", self.kind)
            feedback = orbit_time_error(error) if self.kind.startswith("orbit_") else None
            self._finish(
                "failed",
                error=str(feedback or error) or type(error).__name__,
                diagnostic=feedback.diagnostic if feedback else None,
            )
        else:
            orbit = result.get("manifest", {}) if self.kind.startswith("orbit_") else {}
            if orbit.get("status") == "cancelled":
                self._finish("cancelled", result=result)
            elif orbit.get("status") == "failed":
                self._finish("failed", error=orbit.get("termination_reason"), result=result)
            else:
                self._finish("completed", result=result)

    def _finish(
        self,
        status: JobStatus,
        *,
        error: str | None = None,
        diagnostic: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self.status = status
            self.error = error
            self.diagnostic = diagnostic
            self.result = result
            self.finished_at = monotonic()
            if status == "cancelled":
                self.stage = "cancelled"
                self.message = "已取消"
            elif status == "failed":
                self.stage = "failed"
                self.message = f"失败 · {error}"
            else:
                self.stage = "completed"
                self.message = "完成"
                if self.kind == "sync" and result:
                    summary = result.get("summary", {})
                    if failed := len(result.get("failed", [])):
                        self.message += f" · {failed} 项下载失败"
                    if empty := summary.get("empty"):
                        self.message += f" · {empty} 个产品未返回观测"
                    if not failed and not result.get("complete", True):
                        self.message += " · 仍有缺口"
        self._append(self.message)

    def report(self, event: object) -> None:
        if event is BEGIN_PUBLICATION:
            # Publication and cancellation race under exactly one lock.
            with self._lock:
                if self._cancelling:
                    raise SimulationCancelled(
                        "打开历史结果已取消" if self.kind == "open" else "导出已取消"
                    )
                self.stage = "committing"
            return
        if isinstance(event, SimulationTask):
            with self._lock:
                self._task = event
                if self._cancelling:
                    event.cancel()
            return
        if isinstance(event, Progress):
            message = STAGES.get(event.stage, event.stage)
            if event.model:
                message += f" · {event.model}"
            with self._lock:
                self.stage = event.stage
                self.message = message
                self.completed = event.completed
                self.total = event.total
            self._append(message)
            return
        message = str(event)
        with self._lock:
            if self.kind == "sync":
                self.stage = "synchronizing"
            self.message = message
        self._append(message)

    def cancel(self) -> bool:
        with self._lock:
            if self.status != "running" or self._cancelling or self.stage == "committing":
                return False
            self._cancelling = True
            self.message = "正在取消，等待当前步骤结束"
            task = self._task
        self._append(self.message)
        self._cancelled.set()
        if task is not None:
            task.cancel()
        return True

    def _append(self, message: str) -> None:
        with self._lock:
            if not self.log or self.log[-1] != message:
                self.log.append(message)
                if len(self.log) > LOG_LIMIT:
                    del self.log[: len(self.log) - LOG_LIMIT]

    @property
    def active(self) -> bool:
        return self.status == "running"

    def view(self) -> dict[str, Any]:
        with self._lock:
            return {
                "id": self.id,
                "kind": self.kind,
                "status": self.status,
                "stage": self.stage,
                "message": self.message,
                "completed": self.completed,
                "total": self.total,
                "log": list(self.log),
                "error": self.error,
                **({"diagnostic": self.diagnostic} if self.diagnostic else {}),
                "result": self.result,
                "elapsed_seconds": round((self.finished_at or monotonic()) - self.started_at, 3),
            }
