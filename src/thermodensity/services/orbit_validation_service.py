"""Sequential science jobs. Fit only on the first arc, score new runs from the boundary."""

from collections.abc import Callable
from datetime import timedelta
from statistics import median
from threading import Event
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

from pydantic import Field, FiniteFloat

from thermodensity.orbit.calibration import fit_drag
from thermodensity.orbit.propagation import OrbitPropagator
from thermodensity.orbit.reference_orbit import ReferenceOrbit, check
from thermodensity.orbit.schemas import (
    Assessment,
    Calibration,
    EnvironmentConfig,
    Forces,
    FrozenInput,
    OrbitSeries,
    OrbitSimulationRequest,
)
from thermodensity.orbit.time_system import utc

if TYPE_CHECKING:
    from thermodensity.services.orbit_service import OrbitService


class ValidationPlan(FrozenInput):
    request: OrbitSimulationRequest
    reference: OrbitSeries
    experiment: Literal["gravity", "baseline", "calibration", "density", "matrix"] = "calibration"
    fit_hours: FiniteFloat = Field(default=24, gt=0, le=4320)
    fit_step_s: int = Field(default=60, ge=1, le=3600)
    holdout: bool = True
    control: bool = True
    daily: bool = False
    models: tuple[str, ...] = Field(default=(), max_length=12)
    path: Literal["coupled", "reference"] = "coupled"
    compare_degrees: tuple[Literal[20, 40, 60, 90], ...] = ()


def request_for(req: OrbitSimulationRequest, **kwargs: Any) -> OrbitSimulationRequest:
    return OrbitSimulationRequest.model_validate({**req.model_dump(), **kwargs})


def fit(
    service: "OrbitService",
    plan: ValidationPlan,
    ref: ReferenceOrbit,
    cancel: Event,
    report: Callable[[object], None],
) -> tuple[Calibration, dict[str, Any]]:
    from thermodensity.services.model_service import _git_commit
    from thermodensity.services.orbit_service import (
        _runtime_versions,
        code_fingerprint,
    )

    req = plan.request
    start = req.initial_state.epoch
    cut = start + timedelta(hours=plan.fit_hours)
    if cut > req.end or (cut == req.end and plan.holdout):
        raise ValueError("模拟时长须覆盖标定窗口，并为检验留出后续时段")
    if req.environment.sample_reference:
        raise ValueError("请使用实时传播位置求值或密度序列进行标定")
    ref = ref.through(cut)
    fit_req = request_for(
        req,
        initial_state=ref.initial(start),
        end=cut,
        output_step_s=plan.fit_step_s,
        assessment=None,
    )
    preflight, env = service.prepare(fit_req, cancel)
    result = fit_drag(
        fit_req, ref, OrbitPropagator(service.assets.field(req.forces)), env, cancel, report
    )
    check(cancel)
    record = {
        "fit": result,
        "configuration": fit_req.model_dump(mode="json"),
        "reference": ref.source.model_dump(mode="json"),
        "environment": env.provenance,
        "code_sha256": code_fingerprint(),
        "code_revision": _git_commit(),
        "versions": _runtime_versions(),
        "warnings": preflight["warnings"],
    }
    key = service.assets.remember_fit(record)
    return Calibration(sha256=key, scale=result["scale"]), {**result, "sha256": key}


def variants(
    service: "OrbitService", plan: ValidationPlan, link: Calibration | None
) -> list[tuple[str, OrbitSimulationRequest]]:
    base = plan.request
    env = base.environment
    forces = base.forces
    mode = plan.experiment
    items = []
    original = base.spacecraft.model_copy(update={"calibration": None})
    calibrated = original.model_copy(update={"calibration": link})

    def add(
        name: str, force: Forces = forces, environment: EnvironmentConfig = env, apply: bool = True
    ) -> None:
        items.append(
            (
                name,
                request_for(
                    base,
                    spacecraft=calibrated if apply else original,
                    forces=force,
                    environment=environment,
                    assessment=None,
                ),
            )
        )

    if mode in ("gravity", "matrix"):
        if not forces.egm96:
            raise ValueError("重力场对照需要先选择并导入 EGM96")
        add(
            "A · J2", forces.model_copy(update={"egm96": None, "j2": True}), apply=mode == "gravity"
        )
        add(f"B · EGM96 {forces.egm96.degree}", apply=mode == "gravity")
        for degree in dict.fromkeys(plan.compare_degrees):
            if degree != forces.egm96.degree:
                field = forces.egm96.model_copy(update={"degree": degree})
                add(
                    f"EGM96 {degree}",
                    forces.model_copy(update={"egm96": field}),
                    apply=mode == "gravity",
                )
    if mode == "calibration":
        if plan.control:
            add("标定前", apply=False)
        add("标定后")
    if mode in ("baseline", "density", "matrix"):
        if not env.series:
            raise ValueError("此实验需要导入密度序列")
        add("C · 密度序列" + (" · 已标定" if link else ""))
    if mode in ("density", "matrix"):
        if not plan.models:
            raise ValueError("请选择至少一个可用模型")
        for model in dict.fromkeys(plan.models):
            meta = service.models.registry.get(model).get_metadata()
            if not meta.orbit_supported or "database" not in meta.supported_driver_modes:
                raise ValueError(f"{model} 不支持本地数据库沿轨计算")
            if env.series and env.series.purpose != "observation":
                raise ValueError("模型历史对照要求观测用途密度，不可混用合成序列")
            cfg = EnvironmentConfig(
                kind="model",
                model=model,
                driver_mode="database",
                scenario="historical",
                source="科学验证 · 本地历史驱动",
                valid_start=base.initial_state.epoch,
                valid_end=base.end,
                sample_reference=plan.reference if plan.path == "reference" else None,
            )
            add(meta.model_name, environment=cfg)
    if mode in ("baseline", "matrix"):
        add("G · 无阻力", forces.model_copy(update={"drag": False}))
    return items


def run_validation(
    service: "OrbitService",
    payload: dict[str, Any],
    cancel: Event,
    report: Callable[[object], None],
) -> dict[str, Any]:
    plan = ValidationPlan.model_validate(payload)
    check(cancel)
    req = plan.request
    if req.environment.scenario == "forecast" or (
        not req.forces.drag and plan.experiment != "gravity"
    ):
        raise ValueError("历史验证禁止预报，密度对照及标定需要启用阻力")
    if req.environment.series and req.environment.series.satellite != plan.reference.satellite:
        raise ValueError("参考轨道与密度序列的卫星编号不一致")
    ref = service.assets.reference(plan.reference, cancel)
    start = req.initial_state.epoch
    ref.coverage(
        start,
        req.end
        if plan.holdout or plan.experiment != "calibration"
        else start + timedelta(hours=plan.fit_hours),
    )
    link = req.spacecraft.calibration
    output: dict[str, Any] = {
        "group_id": str(uuid4()),
        "experiment": plan.experiment,
        "daily": plan.daily,
        "model_sampling": plan.path if plan.experiment in ("matrix", "density") else None,
        "density": req.environment.series.model_dump(mode="json")
        if req.environment.series
        else None,
        "gravity": req.forces.model_dump(mode="json"),
        "output_step_s": req.output_step_s,
        "reference": ref.summary(),
        "runs": [],
    }
    # Preflight the complete target arc before fitting or publishing a partial group.
    fitting = plan.experiment in ("calibration", "matrix")
    cut = start + timedelta(hours=plan.fit_hours) if fitting else start
    if plan.daily and (plan.holdout or not fitting) and (req.end - cut) % timedelta(days=1):
        raise ValueError("每日重置请使用整天的检验时长")
    checks = variants(service, plan, link)
    if (plan.holdout or not fitting) and cut < req.end:
        initial = ref.initial(cut)
        for label, variant in checks:
            check(cancel)
            report(f"预检 · {label}")
            service.prepare(request_for(variant, initial_state=initial, assessment=None), cancel)
    if fitting and plan.holdout and cut >= req.end:
        raise ValueError("需要在标定之后保留独立检验时段")
    if plan.experiment in ("calibration", "matrix"):
        link, details = fit(service, plan, ref, cancel, report)
        output["fit"] = details
        if not plan.holdout:
            return output
        start = utc(details["end"])
    elif link:
        record = service.calibration(req)
        if utc(record["fit"]["end"]) > start:
            raise ValueError("检验时段与原标定时段重叠，请调整起点")
    items = variants(service, plan, link)
    step = timedelta(days=1)

    while start < req.end:
        stop = min(start + step, req.end) if plan.daily else req.end
        initial = ref.initial(start)
        for label, variant in items:
            check(cancel)
            report(f"科学验证 · {label} · {start.isoformat()}")
            assessment = Assessment(
                reference=plan.reference,
                experiment=plan.experiment,
                group_id=output["group_id"],
                role=label,
                daily=plan.daily,
            )
            suffix = " · " + label + (" · " + start.date().isoformat() if plan.daily else "")
            run = request_for(
                variant,
                initial_state=initial,
                end=stop,
                name=req.name[: 200 - len(suffix)] + suffix,
                assessment=assessment,
            )
            result = service.run(run.model_dump(mode="json"), cancel, report)
            check(cancel)
            manifest = result["manifest"]
            if manifest["partial"]:
                raise ValueError(
                    f"{label} 未完整传播，已保留部分结果 {manifest['termination_reason']}"
                )
            stats = manifest["diagnostics"]["assessment"]
            if plan.daily:
                # Raw samples remain in each NetCDF. Bound the batch display size.
                stats = dict(stats, curve=[stats["curve"][0], stats["curve"][-1]])
            output["runs"].append(
                {
                    "label": label,
                    "run_id": result["run_id"],
                    "forces": run.forces.model_dump(mode="json"),
                    "model": run.environment.model,
                    "k_multiplier": run.spacecraft.calibration.scale
                    if run.spacecraft.calibration
                    else 1.0,
                    "start": start.isoformat(),
                    "end": stop.isoformat(),
                    **stats,
                }
            )
        start = stop
    if plan.daily:
        output["daily_summary"] = [
            {
                "label": label,
                "days": len(values),
                "median_end_m": median(values),
                "max_end_m": max(values),
            }
            for label, _ in items
            if (values := [r["end_m"] for r in output["runs"] if r["label"] == label])
        ]
    return output
