"""Pressure losses in pipes, hoses and fittings.

Darcy-Weisbach (any fluid, any regime) is the default. Hazen-Williams is also
provided because well and irrigation catalogues in the Americas use it; it is
valid for water at ordinary temperatures in turbulent flow.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from constpreskit import water
from constpreskit.units import G, PA_PER_BAR, WATER_DENSITY, lpm_to_m3s


def water_viscosity(temperature_c: float) -> float:
    """Dynamic viscosity of water in Pa·s (see constpreskit.water)."""
    return water.viscosity(temperature_c)


def friction_factor(reynolds: float, relative_roughness: float) -> float:
    """Darcy friction factor: laminar 64/Re, turbulent Swamee-Jain."""
    if reynolds <= 0:
        return 0.0
    if reynolds < 2300:
        return 64.0 / reynolds
    return 0.25 / math.log10(relative_roughness / 3.7 + 5.74 / reynolds**0.9) ** 2


# Absolute roughness in mm for common materials.
ROUGHNESS_MM = {
    "pvc": 0.0015,
    "hdpe": 0.007,
    "stainless": 0.015,
    "steel": 0.045,
    "galvanized": 0.15,
    "rubber_hose": 0.01,
}

# Hazen-Williams C for new pipe (older pipe is lower).
HAZEN_WILLIAMS_C = {
    "pvc": 150,
    "hdpe": 150,
    "stainless": 140,
    "steel": 120,
    "galvanized": 120,
    "rubber_hose": 140,
}


def hazen_williams_loss_m(flow_lpm: float, diameter_mm: float, length_m: float, c: float) -> float:
    """Head loss in metres: h = 10.67 · L · Q^1.852 / (C^1.852 · D^4.87), SI units."""
    if flow_lpm <= 0:
        return 0.0
    q = lpm_to_m3s(flow_lpm)
    d = diameter_mm / 1000.0
    return 10.67 * length_m * q**1.852 / (c**1.852 * d**4.87)


@dataclass
class Pipe:
    length_m: float
    diameter_mm: float
    material: str = "pvc"
    fittings_k: float = 0.0  # sum of minor-loss coefficients
    rated_pressure_bar: float | None = None
    temperature_c: float = 20.0
    notes: list[str] = field(default_factory=list)

    def velocity(self, flow_lpm: float) -> float:
        area = math.pi * (self.diameter_mm / 1000.0) ** 2 / 4.0
        return lpm_to_m3s(flow_lpm) / area

    method: str = "darcy"  # or "hazen-williams"
    hw_c: float | None = None  # Hazen-Williams C; default from the material

    def loss_m(self, flow_lpm: float) -> float:
        """Head loss in metres of water at a given flow."""
        return self.loss_bar(flow_lpm) * PA_PER_BAR / (WATER_DENSITY * G)

    def loss_bar(self, flow_lpm: float) -> float:
        """Pressure loss in bar at a given flow."""
        if flow_lpm <= 0:
            return 0.0
        if self.method == "hazen-williams":
            c = self.hw_c or HAZEN_WILLIAMS_C.get(self.material, 130)
            v = self.velocity(flow_lpm)
            minor_m = self.fittings_k * v**2 / (2 * G)
            h = hazen_williams_loss_m(flow_lpm, self.diameter_mm, self.length_m, c) + minor_m
            return h * WATER_DENSITY * G / PA_PER_BAR
        d = self.diameter_mm / 1000.0
        v = self.velocity(flow_lpm)
        re = WATER_DENSITY * v * d / water_viscosity(self.temperature_c)
        eps = ROUGHNESS_MM.get(self.material, 0.05) / self.diameter_mm
        f = friction_factor(re, eps)
        dynamic = WATER_DENSITY * v**2 / 2.0
        return (f * self.length_m / d + self.fittings_k) * dynamic / PA_PER_BAR
