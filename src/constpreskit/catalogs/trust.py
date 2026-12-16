"""Altamira TRUST submersible motors, three-phase, 4" and 6" (public datasheet
"Motores sumergibles TRUST").

Three-phase motors are the ones a solar pump drive (VFD) can run. Each entry:
HP, kW, service factor, rated current and current at service factor, for
230 V and 460 V. Minimum cooling velocity past the motor: 0.08 m/s for 4",
0.16 m/s for 6". Maximum water temperature 30 °C; at most 20 starts per hour.
"""

from __future__ import annotations

from dataclasses import dataclass

# (diameter in, HP, kW, service factor, volts, amps, amps at service factor)
MOTORS_3PH = [
    (4, 0.5, 0.37, 1.6, 230, 2.4, 2.8), (4, 0.5, 0.37, 1.6, 460, 0.9, 1.3),
    (4, 0.75, 0.55, 1.5, 230, 3.5, 4.3), (4, 0.75, 0.55, 1.5, 460, 1.9, 2.2),
    (4, 1, 0.75, 1.4, 230, 3.6, 4.4), (4, 1, 0.75, 1.4, 460, 2.4, 3.0),
    (4, 1.5, 1.1, 1.3, 230, 4.8, 6.4), (4, 1.5, 1.1, 1.3, 460, 2.5, 3.0),
    (4, 2, 1.5, 1.25, 230, 6.5, 7.5), (4, 2, 1.5, 1.25, 460, 3.7, 4.1),
    (4, 3, 2.2, 1.15, 230, 9.8, 10.6), (4, 3, 2.2, 1.15, 460, 4.9, 5.6),
    (4, 5, 3.7, 1.15, 230, 15.7, 17.3), (4, 5, 3.7, 1.15, 460, 8.7, 9.5),
    (4, 7.5, 5.5, 1.15, 230, 24.7, 26.9), (4, 7.5, 5.5, 1.15, 460, 10.9, 12.1),
    (6, 7.5, 5.5, 1.15, 230, 22.1, 24.2), (6, 7.5, 5.5, 1.15, 460, 11.0, 12.1),
    (6, 10, 7.5, 1.15, 230, 27.9, 31.4), (6, 10, 7.5, 1.15, 460, 14.3, 15.9),
    (6, 15, 11, 1.15, 230, 40.2, 46.1), (6, 15, 11, 1.15, 460, 21.2, 23.9),
    (6, 20, 15, 1.15, 230, 54.0, 63.5), (6, 20, 15, 1.15, 460, 28.6, 31.7),
    (6, 25, 18.5, 1.15, 230, 69.1, 77.8), (6, 25, 18.5, 1.15, 460, 34.0, 38.0),
    (6, 30, 22, 1.15, 230, 81.0, 93.0), (6, 30, 22, 1.15, 460, 37.6, 43.0),
    (6, 40, 30, 1.15, 460, 55.0, 61.7),
    (6, 50, 37, 1.15, 460, 67.8, 77.2),
]


@dataclass(frozen=True)
class Motor:
    diameter_in: int
    hp: float
    kw: float
    service_factor: float
    volts: int
    amps: float
    amps_sf: float

    @property
    def code(self) -> str:
        hp = f"{self.hp:g}".replace("0.5", "1/2").replace("0.75", "3/4")
        return f"MSAT{self.diameter_in} {hp}3{self.volts}"

    @property
    def name(self) -> str:
        return f"TRUST {self.diameter_in}\" {self.hp:g} HP 3×{self.volts} V ({self.code})"

    @property
    def cooling_velocity_m_s(self) -> float:
        return 0.08 if self.diameter_in == 4 else 0.16

    @property
    def outer_diameter_mm(self) -> float:
        return 95.0 if self.diameter_in == 4 else 138.0


def motors() -> list[Motor]:
    return [Motor(*m) for m in MOTORS_3PH]


def for_pump(hp: float, volts: int = 230, pump_diameter_in: int = 4) -> Motor | None:
    """Motor of the pump's nominal HP (the next size up if that one is missing):
    4" up to 7.5 HP (KOR 6" pumps take a 4" NEMA motor up to there), 6" above."""
    diam = 4 if hp <= 7.5 else 6
    cands = [m for m in motors() if m.volts == volts and m.diameter_in == diam and m.hp >= hp - 1e-9]
    return min(cands, key=lambda m: m.hp) if cands else None
