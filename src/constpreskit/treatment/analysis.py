"""Raw water analysis: unit conversions, ion balance and derived parameters.

All concentrations are in mg/L of the ion itself (Ca as Ca, not as CaCO3).
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Equivalent weights in g/eq (molar mass / |charge|).
EQUIVALENT_WEIGHT = {
    # cations
    "Ca": 20.04,
    "Mg": 12.15,
    "Na": 22.99,
    "K": 39.10,
    "Fe": 27.92,  # Fe2+
    "Mn": 27.47,  # Mn2+
    # anions
    "HCO3": 61.02,
    "CO3": 30.00,
    "SO4": 48.03,
    "Cl": 35.45,
    "NO3": 62.00,
    "F": 19.00,
}

CATIONS = ("Ca", "Mg", "Na", "K", "Fe", "Mn")
ANIONS = ("HCO3", "CO3", "SO4", "Cl", "NO3", "F")

CACO3_EQ = 50.04  # g/eq, to express hardness and alkalinity as CaCO3

# On evaporation bicarbonate converts to carbonate; calculated TDS counts
# HCO3 times this factor (Standard Methods).
HCO3_TO_TDS = 0.4917


@dataclass
class WaterAnalysis:
    name: str
    ph: float
    temperature_c: float
    ions: dict[str, float] = field(default_factory=dict)
    silica: float = 0.0  # SiO2 mg/L
    tds_measured: float | None = None

    def __post_init__(self) -> None:
        unknown = set(self.ions) - set(EQUIVALENT_WEIGHT)
        if unknown:
            raise ValueError(f"Unknown ions in analysis: {sorted(unknown)}")
        for ion, value in self.ions.items():
            if value < 0:
                raise ValueError(f"Negative concentration for {ion}: {value}")
        if not 0 < self.ph < 14:
            raise ValueError(f"pH out of range: {self.ph}")

    # ---- loading ----------------------------------------------------------

    @classmethod
    def from_dict(cls, data: dict) -> "WaterAnalysis":
        return cls(
            name=data.get("name", "unnamed"),
            ph=float(data["pH"]),
            temperature_c=float(data.get("temperature_c", 25.0)),
            ions={k: float(v) for k, v in data.get("ions", {}).items()},
            silica=float(data.get("SiO2", 0.0)),
            tds_measured=float(data["TDS"]) if data.get("TDS") is not None else None,
        )

    @classmethod
    def from_toml(cls, path: str | Path) -> "WaterAnalysis":
        with open(path, "rb") as fh:
            return cls.from_dict(tomllib.load(fh))

    # ---- conversions -----------------------------------------------------

    def get(self, ion: str) -> float:
        return self.ions.get(ion, 0.0)

    def meq(self, ion: str) -> float:
        return self.get(ion) / EQUIVALENT_WEIGHT[ion]

    def as_caco3(self, ion: str) -> float:
        return self.meq(ion) * CACO3_EQ

    def scaled(self, factor: float, name: str | None = None) -> "WaterAnalysis":
        """Every dissolved species multiplied by factor (e.g. a concentrate)."""
        return WaterAnalysis(
            name=name or f"{self.name} ×{factor:.2f}",
            ph=self.ph,
            temperature_c=self.temperature_c,
            ions={k: v * factor for k, v in self.ions.items()},
            silica=self.silica * factor,
            tds_measured=self.tds_measured * factor if self.tds_measured else None,
        )

    # ---- derived parameters ----------------------------------------------

    @property
    def cations_meq(self) -> float:
        return sum(self.meq(i) for i in CATIONS)

    @property
    def anions_meq(self) -> float:
        return sum(self.meq(i) for i in ANIONS)

    @property
    def ion_balance_error(self) -> float:
        """(cations − anions)/(cations + anions), in percent."""
        total = self.cations_meq + self.anions_meq
        return 0.0 if total == 0 else 100.0 * (self.cations_meq - self.anions_meq) / total

    @property
    def total_hardness(self) -> float:
        """mg/L as CaCO3."""
        return self.as_caco3("Ca") + self.as_caco3("Mg")

    @property
    def calcium_hardness(self) -> float:
        return self.as_caco3("Ca")

    @property
    def alkalinity(self) -> float:
        """Total alkalinity, mg/L as CaCO3."""
        return self.as_caco3("HCO3") + self.as_caco3("CO3")

    @property
    def tds_calculated(self) -> float:
        total = sum(v for k, v in self.ions.items() if k != "HCO3")
        return total + self.get("HCO3") * HCO3_TO_TDS + self.silica

    @property
    def tds(self) -> float:
        return self.tds_measured if self.tds_measured is not None else self.tds_calculated

    def quality_warnings(self, max_balance_error: float = 5.0) -> list[str]:
        """Checks that point to an incomplete or inconsistent lab report."""
        out = []
        if abs(self.ion_balance_error) > max_balance_error:
            out.append(
                f"Ion balance error {self.ion_balance_error:+.1f}% (limit ±{max_balance_error:.0f}%): "
                "an ion may be missing or misreported."
            )
        if self.tds_measured is not None and self.tds_calculated > 0:
            ratio = self.tds_measured / self.tds_calculated
            if not 1.0 <= ratio <= 1.2:
                out.append(f"Measured/calculated TDS ratio {ratio:.2f} (expected 1.0–1.2).")
        return out
