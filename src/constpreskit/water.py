"""Properties of liquid water between 0 and 100 °C."""

from __future__ import annotations


def _check(temperature_c: float) -> None:
    if not 0 <= temperature_c <= 100:
        raise ValueError("Liquid water properties are defined here for 0–100 °C")


def density(temperature_c: float) -> float:
    """Density in kg/m³ (Kell 1975, within 0.01 % from 0 to 100 °C)."""
    _check(temperature_c)
    t = temperature_c
    return (
        999.83952
        + 16.945176 * t
        - 7.9870401e-3 * t**2
        - 46.170461e-6 * t**3
        + 105.56302e-9 * t**4
        - 280.54253e-12 * t**5
    ) / (1 + 16.879850e-3 * t)


def viscosity(temperature_c: float) -> float:
    """Dynamic viscosity in Pa·s (Vogel equation)."""
    _check(temperature_c)
    t_k = temperature_c + 273.15
    return 2.414e-5 * 10 ** (247.8 / (t_k - 140.0))


def kinematic_viscosity(temperature_c: float) -> float:
    """Kinematic viscosity in m²/s."""
    return viscosity(temperature_c) / density(temperature_c)


def vapor_pressure_bar(temperature_c: float) -> float:
    """Saturation vapour pressure in bar (Antoine equation, 1–100 °C)."""
    _check(temperature_c)
    p_mmhg = 10 ** (8.07131 - 1730.63 / (233.426 + temperature_c))
    return p_mmhg * 133.322 / 1e5
