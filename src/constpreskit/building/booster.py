"""Constant-pressure booster: pumps on variable frequency drives (VFD) that hold
a set point at the discharge whatever the demand.

    cistern ──> pump(s) + VFD ──> [treatment, if after the booster] ──> network

Set point at the pump discharge

    = what the critical fixture group needs at the booster (network.py)
    + pressure lost in the treatment equipment downstream of the pumps

Pump head = set point − suction head (cistern level above the pump inlet).

Duty and standby: n duty pumps share the peak flow; with a standby pump one
can fail or be serviced without loss of service, and the drives alternate them.
Each pump is chosen from the Altamira TX catalog (vertical multistage, public
datasheet) or from curves you give.

With the affinity laws (Q ∝ n, H ∝ n²) the speed needed at any flow follows.
At very low demand (one tap, a leak) the drive stops and a small precharged
pressure tank holds the pressure; a common rule from drive manuals is a tank of
at least 20 % of one pump's rated flow (litres per L/min), precharged to about
70 % of the set point.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from constpreskit.catalogs import altamira_tx
from constpreskit.hydraulics import pumps
from constpreskit.units import G, LPM_PER_GPM, WATER_DENSITY

BAR_PER_M = WATER_DENSITY * G / 1e5
ONE_FIXTURE_LPM = 1.5 * LPM_PER_GPM  # a lavatory tap
MAX_STATIC_BAR = 5.5  # 80 psi: above this a pressure-reducing valve is required (IPC 604.8)


@dataclass
class BoosterInput:
    suction_head_m: float = 0.0  # cistern level above the pump inlet (negative: lift)
    duty_pumps: int = 1
    standby: bool = False
    efficiency: float = 0.55  # for pumps given as curves
    max_speed_at_peak: float = 0.95  # keep some margin at peak
    curves: list[tuple[str, list[tuple[float, float]], float]] = field(default_factory=list)
    # (name, [(L/min, m)], efficiency) — if empty the Altamira catalog is used

    def __post_init__(self) -> None:
        if not 1 <= self.duty_pumps <= 4:
            raise ValueError("Duty pumps must be between 1 and 4")


@dataclass
class PumpOption:
    name: str
    hp: float | None
    curve: pumps.PumpCurve
    efficiency: float
    speed_at_peak: float | None
    speed_one_fixture: float | None
    shaft_kw: float
    motor_ok: bool
    min_flow_lpm: float = 0.0


@dataclass
class BoosterDesign:
    peak_lpm: float
    per_pump_lpm: float
    set_point_bar: float
    head_m: float
    hydraulic_kw: float
    chosen: PumpOption | None
    others: list[PumpOption]
    tank_l: float
    tank_precharge_bar: float
    warnings: list[str] = field(default_factory=list)


def speed_for_duty(curve: pumps.PumpCurve, flow_lpm: float, head_bar: float) -> float | None:
    """Speed ratio n with n²·H₁(Q/n) = H; None if full speed is not enough."""
    def head_at(n: float) -> float:
        q1 = flow_lpm / n
        if q1 > curve.max_flow:
            return -1.0
        return n * n * curve.pressure(q1)

    if head_at(1.0) < head_bar:
        return None
    lo, hi = 0.05, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if head_at(mid) >= head_bar:
            hi = mid
        else:
            lo = mid
    return hi


def _option(name, hp, curve, eff, q, head_m, min_flow=0.0) -> PumpOption:
    head_bar = head_m * BAR_PER_M
    n_peak = speed_for_duty(curve, q, head_bar)
    n_one = speed_for_duty(curve, ONE_FIXTURE_LPM, head_bar)
    shaft = WATER_DENSITY * G * q / 60000.0 * head_m / 1000.0 / eff
    ok = hp is None or shaft <= hp * 0.7457 * 1.15
    return PumpOption(name, hp, curve, eff, n_peak, n_one, shaft, ok, min_flow)


def design(peak_lpm: float, set_point_bar: float, inp: BoosterInput) -> BoosterDesign:
    q = peak_lpm / inp.duty_pumps
    head_m = set_point_bar / BAR_PER_M - inp.suction_head_m
    hyd = WATER_DENSITY * G * q / 60000.0 * head_m / 1000.0
    warnings: list[str] = []
    opts: list[PumpOption] = []
    if inp.curves:
        for name, pts, eff in inp.curves:
            curve = pumps.PumpCurve.from_head(name, pts)
            opts.append(_option(name, None, curve, eff, q, head_m))
    else:
        for m in altamira_tx.models():
            if not m.q_min_lpm <= q <= m.q_max_lpm * 0.95:
                continue
            curve = m.curve()
            o = _option(f"Altamira {m.code}", m.hp, curve, m.efficiency, q, head_m, m.q_min_lpm)
            if o.speed_at_peak is not None:
                opts.append(o)
    good = [o for o in opts if o.speed_at_peak is not None and o.speed_at_peak <= inp.max_speed_at_peak and o.motor_ok]
    # Smallest motor first; among equals the one running closest to (but under) the speed limit.
    good.sort(key=lambda o: (o.hp or 0, -o.speed_at_peak))
    chosen = good[0] if good else None
    others = [o for o in good[1:4]]
    if chosen is None:
        warnings.append(
            f"No pump delivers {q:.0f} L/min at {head_m:.0f} m within {inp.max_speed_at_peak:.0%} speed: "
            "add a duty pump, give other curves or lower the set point."
        )
    else:
        if chosen.speed_one_fixture is not None and chosen.speed_one_fixture < 0.5:
            warnings.append(
                f"One tap needs only {chosen.speed_one_fixture:.0%} speed: the drive will sleep at low demand; "
                "the pressure tank covers it."
            )
        if chosen.min_flow_lpm and ONE_FIXTURE_LPM < chosen.min_flow_lpm:
            warnings.append(
                f"Below {chosen.min_flow_lpm:.0f} L/min the pump runs under its minimum flow: set the drive's "
                "sleep (no-flow) function so it stops rather than churn."
            )
    rated = chosen.curve.max_flow * 0.6 if chosen else q
    tank = max(8.0, 0.2 * rated)
    return BoosterDesign(peak_lpm, q, set_point_bar, head_m, hyd, chosen, others, tank, 0.7 * set_point_bar, warnings)


def pump_count_label(inp: BoosterInput) -> str:
    total = inp.duty_pumps + (1 if inp.standby else 0)
    if total == 1:
        return "one pump"
    return f"{inp.duty_pumps} duty" + (" + 1 standby" if inp.standby else "") + f" ({total} pumps, alternating)"


def ceil_to(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step
