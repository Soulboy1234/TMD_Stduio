"""Console orchestration. HTTP accesses orbit capabilities only through services."""

import base64
import copy
from typing import TYPE_CHECKING, Any, Literal

from thermodensity.core.operation import operation_context
from thermodensity.orbit.time_system import duration_end, utc
from thermodensity.services.orbit_inputs import import_spacecraft_csv

if TYPE_CHECKING:
    from thermodensity.web.state import StudioState


def get(state: "StudioState", path: str, query: dict[str, str]) -> dict[str, Any]:
    service = state.workspace.orbit
    if path == "options":
        result = service.options()
        for model in result["models"]:
            if model["id"] in state.preferences.disabled("models"):
                model.update(enabled=False, disabled_reason="用户已停用该模型")
        result["models"].sort(key=lambda model: not model["enabled"])
        return result
    if path == "history":
        return service.history(int(query.get("limit", 100)), int(query.get("offset", 0)))
    if path == "request":
        return service.request_snapshot(query["run_id"])
    if path == "compare-window":
        return service.comparison_window(query["window_id"], int(query["index"]))
    if path == "track-window":
        return service.results(query["run_id"], recent_at_s=float(query["at_s"]), limit=100)
    if path == "track-points":
        return service.track_points(
            run_id=query.get("run_id"),
            window_id=query.get("window_id"),
            offset=int(query.get("offset", 0)),
        )
    if path in {"results", "trajectory", "series", "sample"}:
        if path == "sample" and "at_s" in query:
            return service.sample_at(query["run_id"], float(query["at_s"]))
        budget: int | Literal["auto"] | None = None
        if "budget" in query:
            raw = query["budget"]
            budget = "auto" if path == "trajectory" and raw == "auto" else int(raw)
        return service.results(
            query["run_id"],
            offset=int(query.get("offset", 0)),
            limit=int(query.get("limit", 10000 if budget == "auto" else 1000)),
            budget=budget,
            start_s=float(query["start_s"]) if "start_s" in query else None,
            end_s=float(query["end_s"]) if "end_s" in query else None,
        )
    raise ValueError("unknown orbit endpoint")


def post(state: "StudioState", path: str, payload: dict[str, Any]) -> dict[str, Any]:
    service = state.workspace.orbit
    if path == "input-chunk":
        state.ensure_idle()
        return service.assets.chunk(payload)
    if path == "rename":
        state.ensure_idle()
        return service.rename(str(payload["run_id"]), payload["name"])
    if path == "convert":
        return service.convert(payload)
    if path == "normalize":
        return service.normalize(payload)
    if path == "initial-preset":
        return service.initial_preset(payload)
    if path == "mean-height":
        return service.set_mean_height(payload)
    if path == "duration":
        return {
            "end": duration_end(
                utc(payload["epoch"]), float(payload["value"]), str(payload["unit"])
            ).isoformat()
        }
    if path == "import":
        content = (
            base64.b64decode(payload["content_base64"], validate=True)
            if "content_base64" in payload
            else str(payload["content"])
        )
        return {"fields": import_spacecraft_csv(content, str(payload.get("interpolation", "step")))}
    if path in {"environment-template", "environment-import"}:
        environment_content = (
            base64.b64decode(payload["content_base64"], validate=True)
            if path == "environment-import"
            else None
        )
        return service.environment_input(payload, environment_content)
    frozen = copy.deepcopy(payload)
    if path in {"validate", "run", "preview", "science", "manual-config"}:
        request = frozen.get("request", {}) if path == "science" else frozen
        env = request.get("environment", {})
        model = env.get("model")
        document = None
        if "manual_files" in request:
            if (
                env.get("kind") != "model"
                or env.get("driver_mode") != "manual"
                or env.get("snapshot")
                or env.get("drivers")
            ):
                raise ValueError("手动 CSV 不能与其他驱动或已冻结输入混用")
            document = state.manual_files.bind(request, {model})[model]
            del request["manual_files"]
            pairs = env.get("model_options", [])
            options = dict(pairs)
            if len(options) != len(pairs):
                raise ValueError("模型选项不能重复")
            if model == "nrlmsis21":
                options.pop("geomagnetic_activity", None)
                env["model_options"] = list(options.items())
            meta = state._manual_targets(
                {
                    "orbit": True,
                    "models": [
                        {
                            "model": model,
                            "mode": "manual",
                            "options": options,
                        }
                    ],
                }
            )[0]

        def prepare(cancelled: Any) -> None:
            if document:
                times = (utc(request["initial_state"]["epoch"]), utc(request["end"]))
                env.update(document.orbit(meta, times, cancelled))
                if path in {"run", "science"}:
                    document.archive()

    if path in {"validate", "run", "preview", "manual-config"}:
        model = frozen.get("environment", {}).get("model")
        if model in state.preferences.disabled("models"):
            raise ValueError("orbit: selected model is disabled")

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            prepare(cancelled)
            if path == "manual-config":
                return service.normalize(frozen)
            if path == "validate":
                return service.preflight(frozen, cancelled)
            if path == "preview":
                return service.preview(frozen, cancelled)
            return service.run(frozen, cancelled, report)
    elif path == "science":
        disabled = state.preferences.disabled("models")
        selected = frozen.get("request", {}).get("environment", {}).get("model")
        if selected in disabled or any(key in disabled for key in frozen.get("models", [])):
            raise ValueError("orbit: selected model is disabled")

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            prepare(cancelled)
            return service.validate_science(frozen, cancelled, report)
    elif path == "ingest":

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            report("校验本地轨道输入、单位与时间覆盖")
            return service.import_orbit_data(frozen, cancelled)
    elif path == "export":

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            return service.export(str(frozen["run_id"]), cancelled)
    elif path == "context":

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            report("读取结果时段内的本地 AE、SYM-H、F10.7 观测")
            return service.context(
                str(frozen["run_id"]), cancelled, download=frozen.get("download") is True
            )
    elif path == "averages":

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            report("按完整保存样本计算逐圈和逐日时间均值及损失")
            return {
                **service.averages(
                    str(frozen["run_id"]), cancelled, recompute=frozen.get("recompute") is True
                ),
                "download": frozen.get("download") is True,
            }
    elif path == "compare":

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            return service.compare(frozen, cancelled, report)
    elif path == "rerun":

        def operation(report: Any, cancelled: Any) -> dict[str, Any]:
            run_id = str(frozen["run_id"])
            return service.run(
                service.rerun_payload(run_id), cancelled, report, frozen_run_id=run_id
            )
    else:
        raise ValueError("unknown orbit endpoint")

    def run_job(report: Any, cancelled: Any) -> dict[str, Any]:
        # Synchronous driver providers use this context during the pre-integration freeze.
        with operation_context(report, cancelled):
            return operation(report, cancelled)

    return state._start(f"orbit_{path}", run_job).view()
