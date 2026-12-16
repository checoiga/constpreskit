"""Precharged diaphragm tanks (Altamira ALTAPRO, public datasheets) and their sizing.

ALTAPRO LV: 2.8–38 L, 150 psi, factory precharge 30 psi.
ALTAPRO XLB / XLT (blue / tan): 20–119 US gal, 125 psi, factory precharge 38 psi.

Boyle's law with absolute pressures: a tank of total volume V precharged to P0
holds, at gauge pressure P, a water volume V·(1 − (P0 + Pa)/(P + Pa)). The
drawdown between the stop (set) pressure Ps and the restart pressure Pr is

    ΔV = V · (P0 + Pa) · (1/(Pr + Pa) − 1/(Ps + Pa))

and that fraction of V must not exceed the tank's maximum acceptance factor.
Precharge: 0.2 bar (≈ 3 psi) below the restart pressure, as is usual for
hydropneumatic tanks.

Why the tank: with a drive the pump sleeps when nobody draws water; a leak or
one tap then empties the tank down to the restart pressure and the pump runs
again to refill it at about its sleep (minimum) flow Qr. The number of starts
per hour is highest when the demand is Qr/2 and is then 60·Qr/(4·ΔV), so

    ΔV ≥ 15 · Qr / N   (L, with Qr in L/min and N the allowed starts per hour).

A drive-manual rule also asks for at least 20 % of one pump's rated flow
(litres per L/min); the larger of the two sets the tank.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

PA_BAR = 1.013
PSI_PER_BAR = 14.5038

# (code, litres, max working psi, max acceptance factor, factory precharge psi)
TANKS = [
    ("ALTAPRO 2.8LV", 2.8, 150, 0.65, 30), ("ALTAPRO 8LV", 8, 150, 0.63, 30),
    ("ALTAPRO 18LV", 18, 150, 0.60, 30), ("ALTAPRO 24LV", 24, 150, 0.69, 30), ("ALTAPRO 38LV", 38, 150, 0.54, 30),
    ("ALTAPRO XLB20", 20 * 3.785, 125, 0.61, 38), ("ALTAPRO XLB26", 26 * 3.785, 125, 0.53, 38),
    ("ALTAPRO XLB45", 45 * 3.785, 125, 0.61, 38), ("ALTAPRO XLB65", 65 * 3.785, 125, 0.60, 38),
    ("ALTAPRO XLB86", 86 * 3.785, 125, 0.59, 38), ("ALTAPRO XLB119", 119 * 3.785, 125, 0.59, 38),
]


@dataclass(frozen=True)
class Tank:
    code: str
    litres: float
    max_psi: float
    acceptance: float
    factory_precharge_psi: float


def tanks() -> list[Tank]:
    return [Tank(*t) for t in TANKS]


def drawdown_fraction(precharge_bar: float, restart_bar: float, stop_bar: float) -> float:
    return (precharge_bar + PA_BAR) * (1 / (restart_bar + PA_BAR) - 1 / (stop_bar + PA_BAR))


@dataclass
class TankSizing:
    stop_bar: float
    restart_bar: float
    precharge_bar: float
    fraction: float
    need_l: float  # drawdown needed
    by_cycles_l: float
    by_rule_l: float
    volume_l: float  # total tank volume needed
    tank: Tank | None
    count: int
    starts_per_hour: float  # worst case with the chosen tanks


def size(stop_bar: float, restart_differential_bar: float, rated_flow_lpm: float, sleep_flow_lpm: float,
         max_starts_per_hour: float) -> TankSizing:
    restart = stop_bar - restart_differential_bar
    if restart <= 0.3:
        raise ValueError("Restart differential too large for the set point")
    pre = max(restart - 0.2, 0.0)
    f = drawdown_fraction(pre, restart, stop_bar)
    by_cycles = 15.0 * sleep_flow_lpm / max_starts_per_hour
    by_rule = 0.2 * rated_flow_lpm * f  # 20 % of rated flow as total volume → its drawdown
    need = max(by_cycles, by_rule)
    volume = need / f
    best = None
    for n in (1, 2, 3, 4):
        for t in tanks():
            if t.max_psi < stop_bar * 1.1 * PSI_PER_BAR or t.acceptance < f:
                continue
            if t.litres * n >= volume:
                best = (t, n)
                break
        if best:
            break
    t, n = best if best else (None, 0)
    dv = (t.litres * n * f) if t else need
    starts = 60.0 * sleep_flow_lpm / (4 * dv) if dv > 0 else math.inf
    return TankSizing(stop_bar, restart, pre, f, need, by_cycles, by_rule, volume, t, n, starts)
