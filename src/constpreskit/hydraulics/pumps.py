"""Pump curves, combinations, affinity laws, NPSH and the operating point
against a system of emitters (nozzles, sprinklers, orifices) and pipes."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from constpreskit import water
from constpreskit.hydraulics.pipes import Pipe
from constpreskit.units import G, PA_PER_BAR, head_m_to_bar


class Emitter(Protocol):
    """Anything whose flow follows Q = K·√P (L/min, bar): nozzles, sprinklers,
    drippers without compensation, orifices."""

    @property
    def k(self) -> float: ...


@dataclass
class PumpCurve:
    """A centrifugal or peripheral pump curve: pressure in bar versus flow in L/min.

    points: (flow_lpm, pressure_bar) pairs with increasing flow and
    non-increasing pressure. Between points the curve is interpolated linearly.
    """

    name: str
    points: Sequence[tuple[float, float]]

    def __post_init__(self) -> None:
        pts = sorted(self.points)
        if len(pts) < 2:
            raise ValueError("A pump curve needs at least two points")
        for (q0, p0), (q1, p1) in zip(pts, pts[1:]):
            if q1 <= q0:
                raise ValueError("Flows in a pump curve must be distinct")
            if p1 > p0:
                raise ValueError("Pressure must not rise with flow in a pump curve")
        self.points = pts

    @classmethod
    def from_head(cls, name: str, points_m: Sequence[tuple[float, float]]) -> "PumpCurve":
        """Build from (flow L/min, head m) pairs, as most curves are published."""
        return cls(name, [(q, head_m_to_bar(h)) for q, h in points_m])

    @property
    def max_flow(self) -> float:
        return self.points[-1][0]

    def pressure(self, flow_lpm: float) -> float:
        pts = self.points
        if flow_lpm <= pts[0][0]:
            return pts[0][1]
        for (q0, p0), (q1, p1) in zip(pts, pts[1:]):
            if q0 <= flow_lpm <= q1:
                return p0 + (p1 - p0) * (flow_lpm - q0) / (q1 - q0)
        return pts[-1][1]


@dataclass
class PositiveDisplacementPump:
    """Plunger (triplex) pump: fixed flow, pressure set by the nozzles up to the
    relief/unloader setting."""

    name: str
    flow_lpm: float
    max_pressure_bar: float


@dataclass
class DutyRequest:
    """No pump chosen yet: the design states the pressure wanted at the
    nozzles, and the calculation returns the duty point (flow and pressure)
    to ask suppliers for."""

    nozzle_pressure_bar: float
    margin: float = 0.10  # extra flow and pressure asked of the supplier
    name: str = "pump to select"

    def __post_init__(self) -> None:
        if self.nozzle_pressure_bar <= 0:
            raise ValueError("Nozzle pressure must be positive")
        if not 0 <= self.margin < 1:
            raise ValueError("Margin must be between 0 and 1")


def suggest_pump_type(pressure_bar: float) -> str:
    """Rule of thumb for the pump family at a discharge pressure."""
    if pressure_bar > 25:
        return "positive-displacement plunger pump (triplex)"
    if pressure_bar > 8:
        return "multistage centrifugal pump (vertical or horizontal)"
    return "centrifugal pump (single-stage or small multistage)"


def nozzle_system_pressure(nozzles: Sequence[Emitter], flow_lpm: float) -> float:
    """Manifold pressure needed to push flow_lpm through nozzles in parallel."""
    k_total = sum(n.k for n in nozzles)
    return (flow_lpm / k_total) ** 2


def system_pressure(
    nozzles: Sequence[Emitter], pipe: Pipe | None, flow_lpm: float, static_bar: float = 0.0
) -> float:
    """Pump discharge pressure needed for a flow: nozzles + pipe + static lift."""
    p = nozzle_system_pressure(nozzles, flow_lpm) + static_bar
    if pipe is not None:
        p += pipe.loss_bar(flow_lpm)
    return p


@dataclass
class OperatingPoint:
    flow_lpm: float
    pump_pressure_bar: float
    nozzle_pressure_bar: float
    pipe_loss_bar: float


def _bisect(fn: Callable[[float], float], lo: float, hi: float, tol: float = 1e-6) -> float:
    f_lo = fn(lo)
    for _ in range(200):
        mid = (lo + hi) / 2.0
        f_mid = fn(mid)
        if abs(hi - lo) < tol:
            break
        if (f_mid > 0) == (f_lo > 0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def operating_point(
    pump: PumpCurve | PositiveDisplacementPump,
    nozzles: Sequence[Emitter],
    pipe: Pipe | None = None,
    static_bar: float = 0.0,
) -> OperatingPoint:
    """Where the pump curve meets the system curve."""
    if not nozzles:
        raise ValueError("At least one nozzle is required")

    if isinstance(pump, PositiveDisplacementPump):
        q = pump.flow_lpm
        p_needed = system_pressure(nozzles, pipe, q, static_bar)
        if p_needed > pump.max_pressure_bar:
            # The unloader/relief valve opens: nozzles get the pressure the
            # pump can hold and the rest of the flow bypasses.
            p_pump = pump.max_pressure_bar
            q = _bisect(
                lambda x: system_pressure(nozzles, pipe, x, static_bar) - p_pump, 0.0, q
            )
        else:
            p_pump = p_needed
    else:
        def balance(x: float) -> float:
            return pump.pressure(x) - system_pressure(nozzles, pipe, x, static_bar)

        if balance(0.0) <= 0:
            return OperatingPoint(0.0, pump.pressure(0.0), 0.0, 0.0)
        q = _bisect(balance, 0.0, pump.max_flow)
        p_pump = pump.pressure(q)

    loss = pipe.loss_bar(q) if pipe else 0.0
    p_nozzle = max(p_pump - loss - static_bar, 0.0)
    return OperatingPoint(q, p_pump, p_nozzle, loss)


def pressure_drop_fraction(curve: PumpCurve, flow_lpm: float) -> float:
    """Fraction of shut-off pressure lost at this flow (0 = shut-off, 1 = none left)."""
    shutoff = curve.pressure(0.0)
    return 1.0 - curve.pressure(flow_lpm) / shutoff if shutoff > 0 else math.nan


# ---- combinations and affinity laws -------------------------------------------


def in_series(name: str, *curves: PumpCurve, points: int = 25) -> PumpCurve:
    """Identical-flow pumps in series: pressures add at each flow."""
    q_max = min(c.max_flow for c in curves)
    flows = [q_max * i / (points - 1) for i in range(points)]
    return PumpCurve(name, [(q, sum(c.pressure(q) for c in curves)) for q in flows])


def in_parallel(name: str, *curves: PumpCurve, points: int = 25) -> PumpCurve:
    """Pumps in parallel: flows add at each pressure.

    A pump whose shut-off pressure is below the common pressure delivers no
    flow (its check valve stays closed).
    """
    p_max = max(c.pressure(0.0) for c in curves)
    out = []
    for i in range(points):
        p = p_max * i / (points - 1)
        q = sum(_flow_at_pressure(c, p) for c in curves)
        out.append((q, p))
    out.sort()
    # merge duplicate flows (flat segments), keeping the highest pressure
    merged: dict[float, float] = {}
    for q, p in out:
        merged[round(q, 9)] = max(p, merged.get(round(q, 9), 0.0))
    return PumpCurve(name, sorted(merged.items()))


def _flow_at_pressure(curve: PumpCurve, pressure_bar: float) -> float:
    if pressure_bar >= curve.pressure(0.0):
        return 0.0
    if pressure_bar <= curve.pressure(curve.max_flow):
        return curve.max_flow
    return _bisect(lambda q: curve.pressure(q) - pressure_bar, 0.0, curve.max_flow)


def affinity(curve: PumpCurve, speed_ratio: float, name: str | None = None) -> PumpCurve:
    """Same pump at another speed (or trimmed impeller, approximately):
    Q ∝ n, H ∝ n², P ∝ n³."""
    if speed_ratio <= 0:
        raise ValueError("Speed ratio must be positive")
    return PumpCurve(
        name or f"{curve.name} at {speed_ratio:.0%} speed",
        [(q * speed_ratio, p * speed_ratio**2) for q, p in curve.points],
    )


def npsh_available_m(
    suction_pressure_bar_abs: float,
    static_suction_head_m: float,
    suction_loss_m: float,
    temperature_c: float = 20.0,
) -> float:
    """Net positive suction head available, in metres of liquid.

    suction_pressure_bar_abs: absolute pressure on the liquid surface feeding
    the pump (about 1.013 bar for an open tank at sea level; less at altitude).
    static_suction_head_m: liquid level above the pump inlet (negative for a
    suction lift).
    """
    rho = water.density(temperature_c)
    to_m = PA_PER_BAR / (rho * G)
    return (
        suction_pressure_bar_abs * to_m
        + static_suction_head_m
        - suction_loss_m
        - water.vapor_pressure_bar(temperature_c) * to_m
    )


def atmospheric_pressure_bar(altitude_m: float) -> float:
    """Standard-atmosphere pressure at an altitude (barometric formula)."""
    return 1.01325 * (1 - 2.25577e-5 * altitude_m) ** 5.25588


def cavitation_margin_m(npsh_available: float, npsh_required: float, margin_m: float = 0.5) -> float:
    """NPSHa − (NPSHr + margin). Negative means cavitation risk."""
    return npsh_available - (npsh_required + margin_m)


