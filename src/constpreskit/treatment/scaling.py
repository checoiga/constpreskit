"""Calcium carbonate and silica scaling indices."""

from __future__ import annotations

import math

from constpreskit.treatment.analysis import WaterAnalysis


def saturation_ph(calcium_hardness: float, alkalinity: float, tds: float, temperature_c: float) -> float:
    """pH of CaCO3 saturation, Langelier approximation:
    pHs = (9.3 + A + B) − (C + D), with hardness and alkalinity as CaCO3."""
    if min(calcium_hardness, alkalinity, tds) <= 0:
        raise ValueError("Calcium hardness, alkalinity and TDS must be positive")
    a = (math.log10(tds) - 1.0) / 10.0
    b = -13.12 * math.log10(temperature_c + 273.15) + 34.55
    c = math.log10(calcium_hardness) - 0.4
    d = math.log10(alkalinity)
    return (9.3 + a + b) - (c + d)


def _phs(w: WaterAnalysis) -> float:
    return saturation_ph(w.calcium_hardness, w.alkalinity, w.tds, w.temperature_c)


def langelier_index(w: WaterAnalysis, ph: float | None = None) -> float:
    """LSI = pH − pHs. Positive tends to scale, negative to dissolve CaCO3."""
    return (w.ph if ph is None else ph) - _phs(w)


def langelier_or_none(w: WaterAnalysis, ph: float | None = None) -> float:
    """LSI, or −∞ when there is no calcium or no alkalinity: CaCO3 cannot form."""
    if w.calcium_hardness <= 0 or w.alkalinity <= 0:
        return float("-inf")
    return langelier_index(w, ph)


def ryznar_index(w: WaterAnalysis, ph: float | None = None) -> float:
    """RSI = 2·pHs − pH. Below ~6 scaling, above ~7 corrosive."""
    return 2.0 * _phs(w) - (w.ph if ph is None else ph)


def silica_solubility(temperature_c: float) -> float:
    """Amorphous silica solubility in mg/L SiO2 (Fournier 1977):
    log C = −731/T + 4.52. Valid below pH ≈ 8, conservative above."""
    return 10 ** (-731.0 / (temperature_c + 273.15) + 4.52)


def describe_lsi(lsi: float) -> str:
    if lsi > 0.5:
        return "scale-forming"
    if lsi > 0.0:
        return "slightly scale-forming"
    if lsi > -0.5:
        return "balanced / slightly corrosive"
    return "corrosive"
