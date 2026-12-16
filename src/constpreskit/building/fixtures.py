"""Plumbing fixtures: load in water supply fixture units, Hunter's peak flow and
the minimum pressure each fixture needs while it runs.

Fixture units (wsfu, total load cold + hot) are typical values of Hunter's
method: "private" for dwellings and private bathrooms, "public" for offices,
schools, hotels' common areas and the like. Peak flow from the load follows
Hunter's probability curves (R. B. Hunter, "Methods of Estimating Loads in
Plumbing Systems", National Bureau of Standards, 1940), with one curve for
systems with mostly flush tanks and another for flush valves (flushometers),
which draw a large flow for a few seconds.

Minimum flow pressures are typical values for each fixture type. Local codes
may use other tables (e.g. "unidades mueble" in Mexican municipal
regulations): every value can be overridden in the input file.
"""

from __future__ import annotations

from dataclasses import dataclass

from constpreskit.units import BAR_PER_PSI, LPM_PER_GPM


@dataclass(frozen=True)
class FixtureType:
    label: str
    wsfu_private: float
    wsfu_public: float
    min_pressure_psi: float
    flush_valve: bool = False


FIXTURES: dict[str, FixtureType] = {
    "water_closet": FixtureType("water closet, flush tank", 2.2, 5.0, 20),
    "water_closet_valve": FixtureType("water closet, flush valve", 5.0, 10.0, 25, flush_valve=True),
    "urinal_valve": FixtureType("urinal, flush valve", 5.0, 5.0, 15, flush_valve=True),
    "lavatory": FixtureType("lavatory", 0.7, 2.0, 8),
    "shower": FixtureType("shower (balancing valve)", 1.4, 4.0, 20),
    "bathtub": FixtureType("bathtub", 1.4, 4.0, 20),
    "kitchen_sink": FixtureType("kitchen sink", 1.4, 4.0, 8),
    "dishwasher": FixtureType("dishwasher", 1.4, 1.4, 8),
    "clothes_washer": FixtureType("clothes washer", 1.4, 4.0, 8),
    "laundry_sink": FixtureType("laundry sink", 1.4, 4.0, 8),
    "service_sink": FixtureType("service (mop) sink", 3.0, 3.0, 8),
    "hose_bibb": FixtureType("hose bibb", 2.5, 2.5, 8),
}

ALIASES = {
    "wc": "water_closet", "toilet": "water_closet", "flush": "water_closet", "wc_valve": "water_closet_valve",
    "flushometer": "water_closet_valve", "urinal": "urinal_valve", "lav": "lavatory", "basin": "lavatory",
    "sink": "kitchen_sink", "washer": "clothes_washer", "tub": "bathtub", "hose": "hose_bibb",
    "sillcock": "hose_bibb",
}

# Hunter's curve, (wsfu, gpm), for systems predominantly with flush tanks…
HUNTER_TANK_GPM = [
    (1, 3.0), (2, 5.0), (3, 6.5), (4, 8.0), (5, 9.4), (6, 10.7), (7, 11.8), (8, 12.8), (9, 13.7), (10, 14.6),
    (11, 15.4), (12, 16.0), (13, 16.5), (14, 17.0), (15, 17.5), (16, 18.0), (17, 18.4), (18, 18.8), (19, 19.2),
    (20, 19.6), (25, 21.5), (30, 23.3), (35, 24.9), (40, 26.3), (45, 27.7), (50, 29.1), (60, 32.0), (70, 35.0),
    (80, 38.0), (90, 41.0), (100, 43.5), (120, 48.0), (140, 52.5), (160, 57.0), (180, 61.0), (200, 65.0),
    (225, 70.0), (250, 75.0), (275, 80.0), (300, 85.0), (400, 105.0), (500, 124.0), (750, 170.0), (1000, 208.0),
]
# …and predominantly with flush valves (the curve starts at 5 wsfu, one valve).
HUNTER_VALVE_GPM = [
    (5, 15.0), (6, 17.4), (7, 19.8), (8, 22.2), (9, 24.6), (10, 27.0), (11, 27.8), (12, 28.6), (13, 29.4),
    (14, 30.2), (15, 31.0), (16, 31.8), (17, 32.6), (18, 33.4), (19, 34.2), (20, 35.0), (25, 38.0), (30, 42.0),
    (35, 44.0), (40, 46.0), (45, 48.0), (50, 50.0), (60, 54.0), (70, 58.0), (80, 61.2), (90, 64.3), (100, 67.5),
    (120, 73.0), (140, 77.0), (160, 81.0), (180, 85.5), (200, 90.0), (225, 95.5), (250, 101.0), (275, 104.5),
    (300, 108.5), (400, 127.0), (500, 143.0), (750, 177.0), (1000, 208.0),
]


def _interp(table: list[tuple[float, float]], x: float) -> float:
    if x > table[-1][0]:
        raise ValueError(f"Above {table[-1][0]:g} wsfu: use a diversity study or a demand simulation")
    if x <= table[0][0]:
        return table[0][1] * x / table[0][0] if table is HUNTER_TANK_GPM else table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    raise AssertionError("unreachable")


def hunter_gpm(wsfu: float, flush_valves: bool = False) -> float:
    """Probable peak flow (US gpm) for a load in wsfu."""
    if wsfu <= 0:
        return 0.0
    return _interp(HUNTER_VALVE_GPM if flush_valves else HUNTER_TANK_GPM, wsfu)


def hunter_lpm(wsfu: float, flush_valves: bool = False) -> float:
    return hunter_gpm(wsfu, flush_valves) * LPM_PER_GPM


def canonical(name: str) -> str:
    key = name.strip().lower().replace(" ", "_").replace("-", "_")
    key = ALIASES.get(key, key)
    if key.endswith("s") and key[:-1] in FIXTURES:
        key = key[:-1]
    if key not in FIXTURES:
        raise ValueError(f"Unknown fixture {name!r}; known: {', '.join(sorted(FIXTURES))}")
    return key


def parse_counts(spec) -> dict[str, int]:
    """Fixture counts from a dict ({"lavatory": 2}) or a text ("2 lavatory, shower")."""
    if not spec:
        return {}
    out: dict[str, int] = {}
    if isinstance(spec, dict):
        items = spec.items()
    else:
        items = []
        for part in str(spec).replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            words = part.replace(":", " ").replace("×", " ").replace(" x ", " ").split()
            nums = [w for w in words if w.isdigit()]
            name = "_".join(w for w in words if not w.isdigit())
            items.append((name, int(nums[0]) if nums else 1))
    for name, n in items:
        n = int(n)
        if n < 0:
            raise ValueError(f"Negative count for {name}")
        if n:
            k = canonical(name)
            out[k] = out.get(k, 0) + n
    return out


@dataclass
class Load:
    """Fixtures downstream of a point of the network."""

    counts: dict[str, int]
    occupancy: str = "private"

    def __post_init__(self) -> None:
        if self.occupancy not in ("private", "public"):
            raise ValueError("Occupancy must be 'private' or 'public'")

    @property
    def wsfu(self) -> float:
        attr = "wsfu_private" if self.occupancy == "private" else "wsfu_public"
        return sum(getattr(FIXTURES[k], attr) * n for k, n in self.counts.items())

    @property
    def has_flush_valves(self) -> bool:
        return any(FIXTURES[k].flush_valve and n for k, n in self.counts.items())

    @property
    def peak_lpm(self) -> float:
        return hunter_lpm(self.wsfu, self.has_flush_valves)


def min_pressure_bar(counts: dict[str, int], overrides: dict[str, float] | None = None) -> float:
    """Highest minimum flow pressure among the fixtures present."""
    overrides = overrides or {}
    vals = [overrides.get(k, FIXTURES[k].min_pressure_psi * BAR_PER_PSI) for k, n in counts.items() if n]
    return max(vals, default=0.0)
