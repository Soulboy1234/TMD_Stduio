"""One-parameter drag fit with fixed initial state and disjoint holdout arcs."""

from collections.abc import Callable
from datetime import timedelta
from threading import Event
from typing import Any

import numpy as np
from scipy.optimize import least_squares

from thermodensity.core.schemas import FloatArray
from thermodensity.orbit.atmosphere import PreparedEnvironment
from thermodensity.orbit.elements import state_to_elements
from thermodensity.orbit.frames import geodetic, to_itrs
from thermodensity.orbit.propagation import OrbitPropagator, Point
from thermodensity.orbit.reference_orbit import ReferenceOrbit, check
from thermodensity.orbit.schemas import Calibration, OrbitSimulationRequest
from thermodensity.orbit.spacecraft import SpacecraftProvider
from thermodensity.orbit.time_system import utc


def basis(state: FloatArray) -> FloatArray:
    radial = state[:3] / np.linalg.norm(state[:3])
    h = np.cross(radial, state[3:])
    if np.linalg.norm(h) < 1e-8:
        raise ValueError("参考轨道角动量退化")
    normal = h / np.linalg.norm(h)
    return np.stack([radial, np.cross(normal, radial), normal])


def fit_drag(
    req: OrbitSimulationRequest,
    ref: ReferenceOrbit,
    propagator: OrbitPropagator,
    env: PreparedEnvironment,
    cancel: Event,
    report: Callable[[object], None],
) -> dict[str, Any]:
    start = req.initial_state.epoch
    end = req.end
    n = round((end - start).total_seconds() / req.output_step_s)
    if n < 3 or n > 50000 or start + timedelta(seconds=n * req.output_step_s) != end:
        raise ValueError("标定时长须为取样间隔整数倍，至少 3 个、至多 50000 个间隔")
    if not req.forces.drag or req.spacecraft.calibration or req.environment.scenario == "forecast":
        raise ValueError("标定需启用阻力、使用未标定原始参数，不能使用预报")
    body = SpacecraftProvider(req.spacecraft, start, end)
    k0 = body.parameters_at(start).cd_area_over_mass_m2_kg
    if k0 <= 0:
        raise ValueError("起点气动响应为零，无法标定")
    # Non-aligned native epochs (for example GPS SP3) can leave a short tail
    # before the cut. Never invent a residual at the cut by extrapolation.
    n = min(n, int((ref.end - start).total_seconds() // req.output_step_s))
    if n < 3:
        raise ValueError("标定窗口内可用参考点不足")
    eop = req.eop.provider()
    targets = {}
    for i in range(n + 1):
        check(cancel)
        t = start + timedelta(seconds=i * req.output_step_s)
        y = ref.inertial(t, eop)
        targets[t.isoformat()] = (y[:3], basis(y)[1])
    calls = 0
    original: FloatArray | None = None
    latest: tuple[float, FloatArray] | None = None

    def residual(value: FloatArray) -> FloatArray:
        nonlocal calls, original, latest
        check(cancel)
        factor = float(value[0])
        if latest and latest[0] == factor:
            return latest[1]
        calls += 1
        report(f"沿轨最小二乘标定 · 第 {calls} 次传播 · K 倍率 {factor:.7g}")
        # Transient trial. No trial is published or used as a reusable calibration.
        trial = Calibration.model_construct(sha256="0" * 64, scale=factor)
        params = req.spacecraft.model_copy(update={"calibration": trial})
        dr = []

        def consume(batch: list[Point]) -> None:
            for p in batch:
                if p["time_utc"] in targets:
                    r, tangent = targets[p["time_utc"]]
                    dr.append((p["position_gcrs_m"] - r) @ tangent)

        out = propagator.propagate(
            req.model_copy(update={"spacecraft": params}), env, cancel, lambda _: None, consume
        )
        check(cancel)
        if out.status != "completed" or len(dr) != len(targets):
            raise ValueError(f"标定传播不完整 {out.termination_reason}")
        latest = (factor, np.array(dr))
        if calls == 1:
            original = latest[1].copy()
        return latest[1]

    solution = least_squares(
        residual, [1.0], bounds=(0.1, 3.0), diff_step=0.001, ftol=1e-7, xtol=1e-6, max_nfev=16
    )
    scale = float(solution.x[0])
    assert original is not None
    sensitivity = float(np.linalg.norm(solution.jac) / np.sqrt(n + 1))
    if not np.isfinite(sensitivity) or sensitivity < max(
        0.01, 10 * req.integration.position_atol_m
    ):
        raise ValueError("沿轨残差对 K 不敏感，延长标定时段或检查密度")
    if not solution.success or solution.active_mask[0] or not 0.10001 < scale < 2.99999:
        raise ValueError("标定未收敛或触及倍率边界，检查轨道和气动输入")
    ids = np.unique(np.linspace(0, n, min(n + 1, 600), dtype=int))
    return {
        "scale": scale,
        "original_k": k0,
        "effective_k": k0 * scale,
        "effective_b": 1 / (k0 * scale),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "samples": n + 1,
        "last_residual_utc": t.isoformat(),
        "method": "bounded least squares, reference T (m), scale in (0.1,3)",
        "sensitivity_m": sensitivity,
        "evaluations": calls,
        "rmse_before_m": float(np.sqrt(np.mean(original**2))),
        "rmse_after_m": float(np.sqrt(np.mean(solution.fun**2))),
        "curve": [
            [float(i * req.output_step_s), float(original[i]), float(solution.fun[i])] for i in ids
        ],
    }


class Residuals:
    """Append residuals to full resolution output, aggregate the common requested UTC grid."""

    def __init__(self, ref: ReferenceOrbit, req: OrbitSimulationRequest):
        self.ref = ref
        self.req = req
        self.eop = req.eop.provider()
        self.rows: list[list[float]] = []

    def add(self, batch: list[Point]) -> None:
        for p in batch:
            t = utc(p["time_utc"])
            y = self.ref.inertial(t, self.eop)
            diff = p["position_gcrs_m"] - y[:3]
            r, a, n = basis(y) @ diff
            h = geodetic(to_itrs(y, t, self.eop)[:3])[2]
            d = float(np.linalg.norm(diff))
            dh = p["altitude_m"] - h
            da = p["semimajor_axis_m"] - state_to_elements(y).semimajor_axis_m
            p.update(
                reference_distance_m=d,
                reference_radial_m=r,
                reference_along_m=a,
                reference_normal_m=n,
                reference_height_difference_m=dh,
                reference_semimajor_difference_m=da,
            )
            sec = p["elapsed_s"]
            if (
                round(sec * 1e6) % round(self.req.output_step_s * 1e6) == 0
                or t == self.req.end
                or round(sec * 1e6) % 86400000000 == 0
            ):
                self.rows.append([sec, d, r, a, n, dh, da, p["cumulative_drag_delta_v_m_s"]])

    def summary(self) -> dict[str, Any]:
        if not self.rows:
            return {}
        arr = np.asarray(self.rows)
        ids = np.unique(np.linspace(0, len(arr) - 1, min(500, len(arr)), dtype=int))
        return {
            "samples": len(arr),
            "end_m": float(arr[-1, 1]),
            "max_m": float(arr[:, 1].max()),
            "rmse_m": float(np.sqrt(np.mean(arr[:, 1] ** 2))),
            "rtn_rmse_m": np.sqrt(np.mean(arr[:, 2:5] ** 2, axis=0)).tolist(),
            "daily_end_m": [
                float(row[1]) for row in arr if row[0] and round(row[0] * 1e6) % 86400000000 == 0
            ],
            "curve_keys": [
                "elapsed_s",
                "distance_m",
                "R_m",
                "T_m",
                "N_m",
                "height_m",
                "a_m",
                "drag_delta_v_m_s",
            ],
            "curve": arr[ids].tolist(),
        }
