"""Ion-exchange softener sizing (strong acid cation resin, NaCl regeneration)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# Typical operating capacity versus salt dose, as on resin data sheets, in the
# units the market uses: (lb NaCl per ft³, grains per ft³).
CAPACITY_TABLE_IMPERIAL = [(6.0, 20_000.0), (10.0, 27_000.0), (15.0, 30_000.0)]

LB_PER_FT3_TO_G_PER_L = 16.0185
GRAIN_PER_FT3_TO_G_PER_L = 0.0647989 / 28.3168
LITERS_PER_FT3 = 28.3168
MAX_SERVICE_BV_PER_H = 40.0


def resin_capacity(salt_dose_g_per_l: float) -> float:
    """Operating capacity in g CaCO3 per litre of resin, interpolated from the table."""
    table = [
        (d * LB_PER_FT3_TO_G_PER_L, c * GRAIN_PER_FT3_TO_G_PER_L) for d, c in CAPACITY_TABLE_IMPERIAL
    ]
    if salt_dose_g_per_l <= table[0][0]:
        return table[0][1]
    if salt_dose_g_per_l >= table[-1][0]:
        return table[-1][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x0 <= salt_dose_g_per_l <= x1:
            return y0 + (y1 - y0) * (salt_dose_g_per_l - x0) / (x1 - x0)
    raise AssertionError("unreachable")


@dataclass
class SoftenerDesign:
    hardness_load_g_per_day: float
    resin_liters: float
    resin_ft3: float
    capacity_g_per_l: float
    days_between_regenerations: float
    salt_per_regeneration_kg: float
    salt_per_month_kg: float
    service_flow_bv_per_h: float | None
    notes: list[str] = field(default_factory=list)


def size_softener(
    hardness_caco3: float,
    flow_m3_per_day: float,
    days_between_regenerations: float = 3.0,
    salt_dose_g_per_l: float = 160.0,
    peak_flow_m3_per_h: float | None = None,
    resin_step_ft3: float = 0.5,
) -> SoftenerDesign:
    """Size a softener for a hardness (mg/L as CaCO3) and a daily flow.

    Resin is sold by the ft³, so the volume is rounded up to resin_step_ft3.
    """
    if hardness_caco3 <= 0 or flow_m3_per_day <= 0:
        raise ValueError("Hardness and flow must be positive")
    notes: list[str] = []
    load = hardness_caco3 * flow_m3_per_day  # mg/L · m³/d = g/d
    capacity = resin_capacity(salt_dose_g_per_l)
    resin_l = load * days_between_regenerations / capacity

    if peak_flow_m3_per_h:
        min_for_flow = peak_flow_m3_per_h * 1000.0 / MAX_SERVICE_BV_PER_H
        if min_for_flow > resin_l:
            notes.append(
                f"Resin raised from {resin_l:.0f} L to {min_for_flow:.0f} L to keep the service "
                f"flow under {MAX_SERVICE_BV_PER_H:.0f} BV/h."
            )
            resin_l = min_for_flow

    resin_ft3 = math.ceil(resin_l / LITERS_PER_FT3 / resin_step_ft3 - 1e-9) * resin_step_ft3
    resin_l = resin_ft3 * LITERS_PER_FT3
    days = resin_l * capacity / load
    salt_regen = salt_dose_g_per_l * resin_l / 1000.0
    if days < 1.0:
        notes.append("Regenerates more than once a day: consider a twin (duplex) unit.")
    return SoftenerDesign(
        hardness_load_g_per_day=load,
        resin_liters=resin_l,
        resin_ft3=resin_ft3,
        capacity_g_per_l=capacity,
        days_between_regenerations=days,
        salt_per_regeneration_kg=salt_regen,
        salt_per_month_kg=salt_regen * 30.0 / days,
        service_flow_bv_per_h=peak_flow_m3_per_h * 1000.0 / resin_l if peak_flow_m3_per_h else None,
        notes=notes,
    )
