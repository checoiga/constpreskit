"""Precharged diaphragm tanks (Altamira ALTAPRO, public datasheets) and their sizing.

ALTAPRO LV: 2.8–38 L, 150 psi, factory precharge 30 psi.
ALTAPRO XLB / XLT (blue / tan, same sizes): 20–119 US gal, 125 psi, factory precharge 38 psi.

A constant-pressure system starts and stops the pump every time water is
drawn; the tank cushions those starts and stops. Sizing rule: tank volume in
litres = 30 % of the pump's maximum flow in L/min at the set pressure (the
flow it gives at full speed against the set-point head). With several pumps
it is the flow of one pump, the one that starts and stops.

Boyle's law with absolute pressures then tells how much water the tank gives
between the set (stop) pressure Ps and the restart pressure Pr:

    ΔV = V · (P0 + Pa) · (1/(Pr + Pa) − 1/(Ps + Pa))

with the precharge P0 0.2 bar (≈ 3 psi) below the restart pressure, as is
usual for hydropneumatic tanks; that fraction of V must not exceed the tank's
maximum acceptance factor.
"""

from __future__ import annotations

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
    fraction: float  # water given per litre of tank between stop and restart
    pump_max_lpm: float  # one pump at full speed at the set pressure
    factor: float
    volume_l: float  # total tank volume needed
    tank: Tank | None
    count: int

    @property
    def drawdown_l(self) -> float:
        return (self.tank.litres * self.count if self.tank else self.volume_l) * self.fraction


def size(stop_bar: float, restart_differential_bar: float, pump_max_lpm: float, factor: float = 0.30) -> TankSizing:
    restart = stop_bar - restart_differential_bar
    if restart <= 0.3:
        raise ValueError("Restart differential too large for the set point")
    pre = max(restart - 0.2, 0.0)
    f = drawdown_fraction(pre, restart, stop_bar)
    volume = factor * pump_max_lpm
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
    return TankSizing(stop_bar, restart, pre, f, pump_max_lpm, factor, volume, t, n)
