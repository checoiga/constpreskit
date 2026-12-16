"""Altamira Serie TX vertical multistage pumps, 60 Hz / 3500 rpm.

Data read from the manufacturer's datasheet ("Ficha técnica Serie TX"):
for every model the head at the best-efficiency flow (nominal flow of the
series) and the shut-off pressure. Each curve is rebuilt as
H(Q) = H0 − (H0 − Hn)·(Q/Qn)², which follows the published curves closely
inside the operating range. Efficiencies are the series' best values (read
from the curves for T0.6X and T1X, typical values for the others), used only
for the shaft-power check. Always
confirm the final selection with the manufacturer's curve.

All twelve series are loaded: T0.6X to T41X, 12 to 3000 L/min, up to about
24 bar at shut-off, motors from 0.5 to 100 HP.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..hydraulics.pumps import PumpCurve

# series: (nominal L/min, min L/min, max L/min, best efficiency, models)
# model: (code suffix, HP, head at nominal flow m, shut-off head m)
SERIES: dict[str, tuple[float, float, float, float, list[tuple[str, float, float, float]]]] = {
    "T0.6": (36, 12, 48, 0.48, [
        ("X05-2", 0.5, 12, 15), ("X05-3", 0.5, 19, 24), ("X05-4", 0.5, 25, 34), ("X07-5", 0.75, 32, 42),
        ("X07-6", 0.75, 38, 49), ("X10-7", 1, 46, 60), ("X10-8", 1, 52, 70), ("X10-9", 1, 59, 78),
        ("X15-10", 1.5, 66, 87), ("X15-11", 1.5, 72, 95), ("X15-12", 1.5, 79, 104), ("X15-13", 1.5, 85, 109),
        ("X20-15", 2, 101, 128), ("X20-17", 2, 114, 149), ("X30-19", 3, 131, 167), ("X30-21", 3, 142, 186),
        ("X30-23", 3, 156, 202), ("X30-25", 3, 169, 220), ("X40-27", 4, 185, 240)]),
    "T1": (60, 24, 90, 0.57, [
        ("X05-2", 0.5, 12, 18), ("X07-3", 0.75, 19, 26), ("X07-4", 0.75, 26, 35), ("X10-5", 1, 33, 46),
        ("X15-6", 1.5, 41, 54), ("X15-7", 1.5, 47, 64), ("X15-8", 1.5, 53, 73), ("X20-9", 2, 62, 83),
        ("X20-10", 2, 71, 93), ("X20-11", 2, 76, 103), ("X30-12", 3, 82, 112), ("X30-13", 3, 91, 122),
        ("X30-15", 3, 105, 140), ("X30-17", 3, 118, 160), ("X40-19", 4, 135, 180), ("X40-21", 4, 148, 199),
        ("X40-23", 4, 161, 218), ("X55-25", 5.5, 179, 238)]),
    "T2": (120, 48, 162, 0.60, [
        ("X07-2", 0.75, 9, 17), ("X15-3", 1.5, 16, 27), ("X15-4", 1.5, 23, 37), ("X20-5", 2, 31, 47),
        ("X30-6", 3, 40, 57), ("X30-7", 3, 47, 68), ("X30-8", 3, 53, 77), ("X30-9", 3, 61, 85),
        ("X40-10", 4, 69, 97), ("X40-11", 4, 76, 106), ("X40-12", 4, 84, 115), ("X55-13", 5.5, 94, 125),
        ("X55-14", 5.5, 100, 135), ("X55-15", 5.5, 106, 145), ("X55-16", 5.5, 115, 154), ("X75-18", 7.5, 131, 175),
        ("X75-20", 7.5, 144, 195), ("X75-22", 7.5, 160, 214), ("X100-24", 10, 176, 235)]),
    "T3.5": (210, 96, 258, 0.64, [
        ("X10-1", 1, 9, 12), ("X20-2", 2, 19, 28), ("X30-3", 3, 31, 41), ("X40-4", 4, 43, 57),
        ("X40-5", 4, 53, 71), ("X55-6", 5.5, 66, 87), ("X75-7", 7.5, 79, 101), ("X75-8", 7.5, 90, 118),
        ("X75-9", 7.5, 101, 130), ("X100-10", 10, 113, 146), ("X100-12", 10, 135, 175), ("X150-14", 15, 161, 205),
        ("X150-16", 15, 184, 235), ("X150-17", 15, 195, 250)]),
    "T6": (360, 180, 420, 0.68, [
        ("X20-1", 2, 11, 19), ("X40-2", 4, 29, 39), ("X55-3", 5.5, 44, 61), ("X75-4", 7.5, 60, 80),
        ("X100-5", 10, 76, 101), ("X150-6", 15, 93, 121), ("X150-7", 15, 108, 140), ("X150-8", 15, 122, 160),
        ("X200-9", 20, 140, 181), ("X200-10", 20, 156, 201), ("X250-12", 25, 189, 242)]),
    "T7.5": (450, 180, 540, 0.70, [
        ("X30-1", 3, 12, 19), ("X55-2", 5.5, 29, 41), ("X75-3", 7.5, 46, 61), ("X100-4", 10, 61, 78),
        ("X150-5", 15, 79, 104), ("X150-6", 15, 96, 125), ("X200-7", 20, 112, 147), ("X200-8", 20, 129, 167),
        ("X250-10", 25, 163, 211)]),
    "T10": (600, 300, 780, 0.70, [
        ("X30-1-1", 3, 14, 22), ("X40-1", 4, 20, 28), ("X75-2-2", 7.5, 32, 44), ("X75-2-1", 7.5, 37, 51),
        ("X100-2", 10, 42, 56), ("X150-3-2", 15, 53, 72), ("X150-3", 15, 65, 85), ("X150-4-2", 15, 78, 100),
        ("X200-4", 20, 87, 112), ("X200-5-2", 20, 99, 128), ("X250-5", 25, 109, 140), ("X250-6-2", 25, 120, 156),
        ("X250-6", 25, 130, 168), ("X300-7-2", 30, 145, 184), ("X300-7", 30, 152, 196), ("X400-8-2", 40, 169, 212),
        ("X400-8", 40, 178, 225), ("X400-9-2", 40, 191, 240), ("X400-9", 40, 200, 252), ("X400-10-2", 40, 212, 268)]),
    "T13": (780, 420, 1140, 0.72, [
        ("X75-1-1", 7.5, 24, 30), ("X100-1", 10, 30, 38), ("X150-2-2", 15, 51, 59), ("X150-2-1", 15, 56, 66),
        ("X200-2", 20, 61, 73), ("X250-3-2", 25, 82, 95), ("X250-3-1", 25, 87, 103), ("X250-3", 25, 92, 110),
        ("X300-4-2", 30, 112, 130), ("X400-4-1", 40, 121, 139), ("X400-4", 40, 126, 146), ("X400-5-2", 40, 147, 168),
        ("X400-5-1", 40, 152, 176), ("X400-5", 40, 157, 183), ("X500-6-2", 50, 178, 204), ("X500-6-1", 50, 186, 210),
        ("X500-6", 50, 190, 218), ("X600-7-2", 60, 215, 242), ("X600-7-1", 60, 220, 249), ("X600-7", 60, 226, 257)]),
    "T21": (1260, 600, 1680, 0.74, [
        ("X100-1-1", 10, 20, 31), ("X150-1", 15, 31, 46), ("X200-2-2", 20, 43, 58), ("X250-2-1", 25, 54, 73),
        ("X300-2", 30, 64, 88), ("X300-3-2", 30, 76, 100), ("X400-3-1", 40, 89, 115), ("X400-3", 40, 98, 130),
        ("X500-4-2", 50, 112, 143), ("X500-4-1", 50, 123, 157), ("X600-4", 60, 135, 171), ("X600-5-2", 60, 150, 178)]),
    "T29": (1740, 900, 2400, 0.76, [
        ("X150-1-1", 15, 22, 37), ("X200-1", 20, 29, 51), ("X250-2-2", 25, 44, 69), ("X300-2-1", 30, 53, 85),
        ("X400-2", 40, 64, 100), ("X500-3-2", 50, 78, 117), ("X500-3-1", 50, 87, 134), ("X600-3", 60, 98, 151),
        ("X600-4-2", 60, 113, 167)]),
    "T33": (2100, 960, 2640, 0.77, [
        ("X250-1", 25, 31, 39), ("X400-2-2", 40, 47, 58), ("X400-2-1", 40, 56, 69), ("X500-2", 50, 66, 81),
        ("X600-3-1", 60, 90, 110), ("X750-3", 75, 100, 123), ("X1000-4-1", 100, 125, 152), ("X1000-5-2", 100, 149, 180)]),
    "T41": (2460, 1260, 3000, 0.78, [
        ("X250-1-1", 25, 21, 39), ("X300-1", 30, 29, 41), ("X400-2-2", 40, 44, 58), ("X500-2-1", 50, 53, 70),
        ("X600-2", 60, 63, 84), ("X750-3-2", 75, 78, 101), ("X1000-3", 100, 98, 127), ("X1000-4-2", 100, 112, 143)]),
}

BAR_TO_M = 10.197  # metres of water per bar


@dataclass
class Model:
    code: str
    series: str
    hp: float
    q_nominal_lpm: float
    q_min_lpm: float
    q_max_lpm: float
    head_nominal_m: float
    head_shutoff_m: float
    efficiency: float

    def head_m(self, q_lpm: float) -> float:
        a = (self.head_shutoff_m - self.head_nominal_m) / self.q_nominal_lpm ** 2
        return self.head_shutoff_m - a * q_lpm ** 2

    def curve(self) -> PumpCurve:
        pts = [(q, max(self.head_m(q), 0.0)) for q in
               [self.q_max_lpm * i / 8 for i in range(9)]]
        return PumpCurve.from_head(f"Altamira {self.code}", pts)


def models() -> list[Model]:
    out = []
    for s, (qn, qmin, qmax, eff, items) in SERIES.items():
        for suffix, hp, hn, h0 in items:
            out.append(Model(f"{s} {suffix}", s, hp, qn, qmin, qmax, hn, h0, eff))
    return out


@dataclass
class Candidate:
    model: Model
    duty_flow_lpm: float
    duty_head_m: float
    head_at_duty_m: float
    run_flow_lpm: float  # where it really runs with fixed nozzles (system curve ∝ Q²)
    run_head_m: float
    shaft_kw: float
    motor_ok: bool

    @property
    def run_pressure_bar(self) -> float:
        return self.run_head_m / BAR_TO_M


def select(flow_lpm: float, pressure_bar: float, count: int = 3,
           static_m: float = 0.0) -> list[Candidate]:
    """Models whose curve passes at or above the duty point, inside the series'
    operating range, smallest motor first. The duty pressure is at the pump
    outlet; static_m is the suction lift (negative = flooded suction)."""
    if flow_lpm <= 0 or pressure_bar <= 0:
        return []
    h_req = pressure_bar * BAR_TO_M + static_m
    out = []
    for m in models():
        if not (m.q_min_lpm <= flow_lpm <= m.q_max_lpm):
            continue
        h = m.head_m(flow_lpm)
        if h < h_req:
            continue
        # Fixed nozzles and pipe: system head ∝ Q², so the pump settles where
        # H0 − a·Q² = h_req·(Q/Q_req)².
        a = (m.head_shutoff_m - m.head_nominal_m) / m.q_nominal_lpm ** 2
        q_run = math.sqrt(m.head_shutoff_m / (a + h_req / flow_lpm ** 2))
        q_run = min(q_run, m.q_max_lpm)
        h_run = m.head_m(q_run)
        shaft = 1000 * 9.81 * (q_run / 60000) * h_run / m.efficiency / 1000
        out.append(Candidate(m, flow_lpm, h_req, h, q_run, h_run, shaft, shaft <= m.hp * 0.746 * 1.15))
    out.sort(key=lambda c: (not c.motor_ok, c.model.hp, c.head_at_duty_m - h_req))
    return out[:count]


def render_candidates(flow_lpm: float, pressure_bar: float, nozzle_pressure_bar: float | None = None) -> list[str]:
    cands = select(flow_lpm, pressure_bar)
    lines = ["## Catalog pumps that fit (Altamira Serie TX, 3500 rpm)"]
    if not cands:
        top = max((m.head_shutoff_m for m in models()), default=0) / BAR_TO_M
        lines += [f"- No TX model reaches {flow_lpm:.0f} L/min at {pressure_bar:.1f} bar "
                  f"(the series goes up to about {top:.0f} bar at shut-off): this duty needs a plunger pump (see the Comet table).", ""]
        return lines
    lines += ["| Model | Motor | Head at duty | Runs at (fixed nozzles) | Shaft power | Motor OK |",
              "|---|---|---|---|---|---|"]
    for c in cands:
        run = f"{c.run_flow_lpm:.0f} L/min, {c.run_pressure_bar:.1f} bar"
        if nozzle_pressure_bar:
            ratio = (c.run_flow_lpm / c.duty_flow_lpm) ** 2
            run += f" (nozzles ≈ {nozzle_pressure_bar * ratio:.1f} bar)"
        lines.append(f"| {c.model.code} | {c.model.hp:g} HP | {c.head_at_duty_m:.0f} m vs {c.duty_head_m:.0f} m needed | "
                     f"{run} | {c.shaft_kw:.1f} kW | {'yes' if c.motor_ok else 'no – check'} |")
    lines += ["",
              "Curves rebuilt from the datasheet (head at best efficiency and shut-off). With fixed nozzles the pump "
              "settles above the duty point: more flow and pressure than designed; trim it with a variable-speed "
              "drive or a bypass valve, or accept the extra. Confirm with the manufacturer's curve.", ""]
    return lines
