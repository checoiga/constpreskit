"""Hydraulic, shaft and motor power."""

from __future__ import annotations

from constpreskit.units import KW_PER_HP, bar_to_pa, lpm_to_m3s

STANDARD_MOTORS_HP = (
    0.5, 0.75, 1, 1.5, 2, 3, 5, 7.5, 10, 15, 20, 25, 30, 40, 50, 60, 75, 100,
)


def hydraulic_power_kw(flow_lpm: float, pressure_bar: float) -> float:
    """P = Δp · Q."""
    return bar_to_pa(pressure_bar) * lpm_to_m3s(flow_lpm) / 1000.0


def shaft_power_kw(flow_lpm: float, pressure_bar: float, pump_efficiency: float) -> float:
    if not 0 < pump_efficiency <= 1:
        raise ValueError("Pump efficiency must be in (0, 1]")
    return hydraulic_power_kw(flow_lpm, pressure_bar) / pump_efficiency


def select_motor_hp(shaft_kw: float, service_factor: float = 1.15) -> float:
    """Smallest standard motor (HP) covering shaft power times a margin."""
    required_hp = shaft_kw * service_factor / KW_PER_HP
    for hp in STANDARD_MOTORS_HP:
        if hp >= required_hp:
            return hp
    raise ValueError(f"Required {required_hp:.0f} HP exceeds the standard motor table")
