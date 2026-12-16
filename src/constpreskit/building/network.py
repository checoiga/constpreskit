"""The building's supply network as a tree of pipe segments.

    booster ──main──┬── floor 1 riser ──┬── bath 1  (lavatory, shower, water closet)
                    │                   └── kitchen (kitchen sink, dishwasher)
                    └── floor 2 riser ──── bath 2 …

Each segment starts where its parent ends (the first ones start at the
booster's discharge) and may end at fixtures. For every segment:

* load = fixture units of everything downstream; flow = Hunter's peak for that
  load (flush-valve curve when a flush valve is downstream). The peak of a
  branch is less than the sum of its sub-branches' peaks: fixtures rarely run
  all at once, and more fixtures make that even less likely;
* diameter: the one given, or the smallest nominal size that keeps the
  velocity at or below the limit (2 m/s by default: quiet, no water hammer
  trouble);
* friction by Hazen-Williams on the length plus a fittings allowance.

The pressure needed at the booster to serve a fixture group is its minimum flow
pressure plus the climb and the friction along its path. The largest of these
sets the booster's set point; that group is the critical fixture.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from constpreskit.building.fixtures import FIXTURES, Load, min_pressure_bar, parse_counts
from constpreskit.hydraulics.pipes import Pipe
from constpreskit.units import G, WATER_DENSITY

BAR_PER_M = WATER_DENSITY * G / 1e5

# Approximate internal diameters (mm) of common nominal sizes.
NOMINAL_ID_MM = {
    "pvc": {'1/2"': 15.8, '3/4"': 20.9, '1"': 26.6, '1 1/4"': 35.1, '1 1/2"': 40.9, '2"': 52.5,
            '2 1/2"': 62.7, '3"': 77.9, '4"': 102.3},
    "cpvc": {'1/2"': 13.4, '3/4"': 18.8, '1"': 24.4, '1 1/4"': 31.0, '1 1/2"': 37.7, '2"': 48.5},
    "copper": {'1/2"': 13.8, '3/4"': 19.9, '1"': 26.0, '1 1/4"': 32.1, '1 1/2"': 38.2, '2"': 50.4,
               '2 1/2"': 62.6, '3"': 74.8, '4"': 99.2},
    "pex": {'1/2"': 12.0, '3/4"': 17.0, '1"': 22.5, '1 1/4"': 28.0, '1 1/2"': 33.0, '2"': 43.0},
    "galvanized": {'1/2"': 15.8, '3/4"': 20.9, '1"': 26.6, '1 1/4"': 35.1, '1 1/2"': 40.9, '2"': 52.5,
                   '2 1/2"': 62.7, '3"': 77.9, '4"': 102.3},
}
HW_MATERIAL = {"pvc": "pvc", "cpvc": "pvc", "pex": "pvc", "copper": "copper", "galvanized": "galvanized"}


@dataclass
class Segment:
    name: str
    parent: str | None  # None: starts at the booster
    length_m: float
    rise_m: float = 0.0  # end above start (risers up, drops negative)
    material: str = "pvc"
    size: str | None = None  # nominal, e.g. '1"'; None: sized here
    fixtures: dict[str, int] = field(default_factory=dict)  # at the end of the segment
    fittings_allowance: float = 0.3  # extra length for elbows, tees, valves
    min_pressure_bar: float | None = None  # overrides the fixtures' minimum

    def __post_init__(self) -> None:
        if self.length_m < 0:
            raise ValueError(f"Segment {self.name}: negative length")
        if self.material not in NOMINAL_ID_MM:
            raise ValueError(f"Segment {self.name}: material must be one of {', '.join(NOMINAL_ID_MM)}")
        if self.size is not None and self.size not in NOMINAL_ID_MM[self.material]:
            raise ValueError(f"Segment {self.name}: size {self.size} not in the {self.material} table")


@dataclass
class SegmentResult:
    segment: Segment
    downstream: dict[str, int]
    wsfu: float
    flow_lpm: float
    size: str
    inner_mm: float
    velocity_m_s: float
    friction_bar: float
    elevation_m: float  # of the segment's end above the booster
    path_bar: float  # friction + climb from the booster to the end
    needs_bar: float  # minimum pressure of the fixtures at the end (0 if none)

    @property
    def required_at_booster_bar(self) -> float:
        return self.needs_bar + self.path_bar if self.needs_bar else 0.0


@dataclass
class Network:
    segments: list[Segment]
    occupancy: str = "private"
    max_velocity_m_s: float = 2.0
    results: list[SegmentResult] = field(init=False)

    def __post_init__(self) -> None:
        names = [s.name for s in self.segments]
        if len(set(names)) != len(names):
            raise ValueError("Segment names must be unique")
        known = set(names)
        for s in self.segments:
            if s.parent is not None and s.parent not in known:
                raise ValueError(f"Segment {s.name}: parent {s.parent!r} does not exist")
        if not any(s.parent is None for s in self.segments):
            raise ValueError("At least one segment must start at the booster (no parent)")
        self._children: dict[str | None, list[Segment]] = {}
        for s in self.segments:
            self._children.setdefault(s.parent, []).append(s)
        self._check_cycles()
        self.results = self._solve()

    def _check_cycles(self) -> None:
        seen: set[str] = set()
        stack = [(s, 0) for s in self._children.get(None, [])]
        while stack:
            s, depth = stack.pop()
            seen.add(s.name)
            stack += [(c, depth + 1) for c in self._children.get(s.name, [])]
        missing = {s.name for s in self.segments} - seen
        if missing:
            raise ValueError(f"Segments not connected to the booster (a loop?): {', '.join(sorted(missing))}")

    def downstream(self, name: str) -> dict[str, int]:
        seg = next(s for s in self.segments if s.name == name)
        total = dict(seg.fixtures)
        for c in self._children.get(name, []):
            for k, n in self.downstream(c.name).items():
                total[k] = total.get(k, 0) + n
        return total

    def _solve(self) -> list[SegmentResult]:
        out: list[SegmentResult] = []

        def walk(parent: str | None, elev: float, path: float) -> None:
            for s in self._children.get(parent, []):
                down = self.downstream(s.name)
                load = Load(down, self.occupancy)
                q = load.peak_lpm
                table = NOMINAL_ID_MM[s.material]
                if s.size:
                    size, d = s.size, table[s.size]
                else:
                    size, d = pick_size(q, table, self.max_velocity_m_s)
                pipe = Pipe(s.length_m * (1 + s.fittings_allowance), d, HW_MATERIAL[s.material],
                            method="hazen-williams")
                fr = pipe.loss_bar(q) if q > 0 else 0.0
                e = elev + s.rise_m
                p = path + fr + s.rise_m * BAR_PER_M
                needs = s.min_pressure_bar if s.min_pressure_bar is not None else min_pressure_bar(s.fixtures)
                out.append(SegmentResult(s, down, load.wsfu, q, size, d, pipe.velocity(q), fr, e, p, needs))
                walk(s.name, e, p)

        walk(None, 0.0, 0.0)
        return out

    @property
    def total(self) -> Load:
        counts: dict[str, int] = {}
        for s in self.segments:
            for k, n in s.fixtures.items():
                counts[k] = counts.get(k, 0) + n
        return Load(counts, self.occupancy)

    @property
    def peak_lpm(self) -> float:
        """Peak at the booster: Hunter's peak of every fixture in the building."""
        return self.total.peak_lpm

    @property
    def critical(self) -> SegmentResult:
        return max(self.results, key=lambda r: r.required_at_booster_bar)

    @property
    def highest_m(self) -> float:
        return max((r.elevation_m for r in self.results if r.segment.fixtures), default=0.0)

    @property
    def lowest_m(self) -> float:
        return min((r.elevation_m for r in self.results if r.segment.fixtures), default=0.0)


def pick_size(flow_lpm: float, table: dict[str, float], max_velocity_m_s: float) -> tuple[str, float]:
    """Smallest nominal size whose velocity stays at or below the limit."""
    for name, d in table.items():
        if flow_lpm / 60000.0 / (math.pi * (d / 1000) ** 2 / 4) <= max_velocity_m_s:
            return name, d
    raise ValueError(f"{flow_lpm:.0f} L/min is too much for the largest size in the table")


def from_list(items: list[dict], occupancy: str = "private", max_velocity_m_s: float = 2.0) -> Network:
    segs = []
    for it in items:
        it = dict(it)
        parent = it.pop("parent", None) or None
        fixtures = parse_counts(it.pop("fixtures", None))
        size = it.pop("size", None) or None
        mp = it.pop("min_pressure_bar", None)
        segs.append(Segment(parent=parent, fixtures=fixtures, size=size,
                            min_pressure_bar=float(mp) if mp not in (None, "") else None, **it))
    return Network(segs, occupancy, max_velocity_m_s)


def fixture_label(key: str) -> str:
    return FIXTURES[key].label
