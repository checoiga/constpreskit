"""Hotel description (TOML) and its static reference numbers.

A hotel is a stack of floors with guest rooms, plus common areas (kitchen,
laundry, public restrooms, pool, garden) and pressure zones. From that this
module derives what the dynamic simulation will need and be checked against:

- the fixture inventory and water supply fixture units per zone;
- Hunter's probable peak per zone and for the whole building (when inside the
  table);
- the expected daily volume and the expected hourly demand curve from the
  usage profiles (averages, no randomness yet);
- static pressures: what the pump must deliver for each zone's top floor and
  what the zone's bottom floor would then see.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from constpreskit.building.fixtures import FIXTURES, Load, min_pressure_bar, parse_counts
from constpreskit.units import G, PA_PER_BAR, WATER_DENSITY

from . import profiles

BAR_PER_M = WATER_DENSITY * G / PA_PER_BAR


@dataclass(frozen=True)
class RoomType:
    name: str
    fixtures: dict[str, int]
    guests: float


@dataclass(frozen=True)
class FloorGroup:
    first: int
    last: int
    rooms: dict[str, int]

    def floors(self) -> range:
        return range(self.first, self.last + 1)


@dataclass(frozen=True)
class Area:
    name: str
    kind: str
    floor: int
    fixtures: dict[str, int]


@dataclass(frozen=True)
class Zone:
    name: str
    first: int
    last: int
    max_pressure_bar: float = 5.5

    def contains(self, floor: int) -> bool:
        return self.first <= floor <= self.last


@dataclass
class Hotel:
    name: str
    floors: int
    floor_height_m: float
    fixture_height_m: float
    pump_level_m: float
    friction_allowance_bar: float
    room_types: dict[str, RoomType]
    groups: list[FloorGroup]
    areas: list[Area]
    zones: list[Zone]
    occupancy: dict[str, float]

    def rooms_on(self, floor: int) -> dict[str, int]:
        out: dict[str, int] = {}
        for g in self.groups:
            if g.first <= floor <= g.last:
                for k, n in g.rooms.items():
                    out[k] = out.get(k, 0) + n
        return out

    @property
    def total_rooms(self) -> int:
        return sum(sum(self.rooms_on(f).values()) for f in range(self.floors))

    def zone_of(self, floor: int) -> Zone:
        for z in self.zones:
            if z.contains(floor):
                return z
        raise ValueError(f"floor {floor} is in no zone")

    def elevation(self, floor: int) -> float:
        """Height of the fixtures on a floor above the pump, metres."""
        return floor * self.floor_height_m + self.fixture_height_m - self.pump_level_m


@dataclass(frozen=True)
class ZoneSummary:
    zone: Zone
    rooms: int
    guest_fixtures: dict[str, int]
    area_fixtures: dict[str, int]
    wsfu: float
    hunter_lpm: float | None          # None when beyond the table
    flush_valves: bool
    # each zone is assumed to have its own booster (or its own outlet pressure)
    top_pressure_needed_bar: float    # at the pump, to serve the zone's top floor
    bottom_pressure_bar: float        # what the zone's lowest floor sees at that pump pressure
    needs_prv: bool


@dataclass(frozen=True)
class Summary:
    hotel: Hotel
    zones: list[ZoneSummary]
    total_wsfu: float
    total_hunter_lpm: float | None
    daily_m3: dict[str, float]                       # per occupancy scenario
    hourly_lpm: dict[str, tuple[float, ...]]         # mean flow in each hour
    problems: list[str] = field(default_factory=list)


def _counts(spec) -> dict[str, int]:
    return parse_counts(spec)


def from_dict(data: dict) -> Hotel:
    rts = {}
    for r in data.get("room_type", []):
        rts[r["name"]] = RoomType(r["name"], _counts(r["fixtures"]), float(r.get("guests", 2)))
    groups = []
    for g in data.get("floor_group", []):
        first, last = g["floors"]
        for k in g["rooms"]:
            if k not in rts:
                raise ValueError(f"floor_group {first}-{last}: unknown room type {k!r}")
        groups.append(FloorGroup(int(first), int(last), {k: int(v) for k, v in g["rooms"].items()}))
    areas = []
    for a in data.get("area", []):
        if a["kind"] not in profiles.AREA_USAGE:
            raise ValueError(f"area {a['name']}: unknown kind {a['kind']!r}")
        areas.append(Area(a["name"], a["kind"], int(a.get("floor", 0)), _counts(a["fixtures"])))
    floors = int(data["floors"])
    zones = [Zone(z["name"], int(z["floors"][0]), int(z["floors"][1]),
                  float(z.get("max_pressure_bar", 5.5))) for z in data.get("zone", [])]
    if not zones:
        zones = [Zone("all", 0, floors - 1)]
    covered = sorted(f for z in zones for f in range(z.first, z.last + 1))
    if covered != list(range(floors)):
        raise ValueError("zones must cover every floor exactly once")
    occ = {k: float(v) for k, v in data.get("occupancy", {"full": 1.0}).items()}
    if any(not 0 <= v <= 1 for v in occ.values()):
        raise ValueError("occupancy shares must be between 0 and 1")
    return Hotel(
        name=data.get("name", "hotel"), floors=floors,
        floor_height_m=float(data.get("floor_height_m", 3.2)),
        fixture_height_m=float(data.get("fixture_height_m", 2.1)),
        pump_level_m=float(data.get("pump_level_m", 0.0)),
        friction_allowance_bar=float(data.get("friction_allowance_bar", 0.7)),
        room_types=rts, groups=groups, areas=areas, zones=zones, occupancy=occ,
    )


def load(path: str | Path) -> Hotel:
    with open(path, "rb") as fh:
        return from_dict(tomllib.load(fh))


def _add(into: dict[str, int], counts: dict[str, int], times: int = 1) -> None:
    for k, n in counts.items():
        into[k] = into.get(k, 0) + n * times


def _hunter(wsfu: float, valves: bool) -> float | None:
    from constpreskit.building.fixtures import hunter_lpm
    try:
        return hunter_lpm(wsfu, valves)
    except ValueError:
        return None


def expected_hourly_lpm(hotel: Hotel, share: float) -> tuple[float, ...]:
    """Mean flow (L/min) in each hour of the day for an occupancy share."""
    litres = [0.0] * 24
    guests = sum(
        hotel.room_types[k].guests * n
        for f in range(hotel.floors) for k, n in hotel.rooms_on(f).items()
    ) * share
    room_shape = profiles.shape("guest_room")
    for u in profiles.GUEST_ROOM_USAGE:
        per_day = guests * u.uses_per_day * profiles.litres_per_use(u)
        for h in range(24):
            litres[h] += per_day * room_shape[h]
    for a in hotel.areas:
        sh = profiles.shape(a.kind)
        # common areas scale with occupancy too, except the garden
        k = 1.0 if a.kind == "garden" else share
        for u in profiles.AREA_USAGE[a.kind]:
            if a.fixtures.get(u.fixture, 0) == 0:
                continue
            per_day = u.uses_per_day * profiles.litres_per_use(u) * k
            for h in range(24):
                litres[h] += per_day * sh[h]
    return tuple(x / 60.0 for x in litres)


def summarize(hotel: Hotel) -> Summary:
    problems = []
    zone_sums = []
    total: dict[str, int] = {}
    total_wsfu = 0.0
    valves_any = False
    for z in hotel.zones:
        guest: dict[str, int] = {}
        rooms = 0
        for f in range(z.first, z.last + 1):
            for k, n in hotel.rooms_on(f).items():
                rooms += n
                _add(guest, hotel.room_types[k].fixtures, n)
        area: dict[str, int] = {}
        for a in hotel.areas:
            if z.contains(a.floor):
                _add(area, a.fixtures)
        # guest bathrooms are private use; common areas are public use
        wsfu = Load(guest, "private").wsfu + Load(area, "public").wsfu
        valves = Load(area, "public").has_flush_valves
        both = dict(guest)
        _add(both, area)
        _add(total, both)
        total_wsfu += wsfu
        valves_any = valves_any or valves
        min_p = min_pressure_bar(both) if both else 0.0
        top = hotel.elevation(z.last) * BAR_PER_M + min_p + hotel.friction_allowance_bar
        bottom_static = top - max(0.0, hotel.elevation(z.first)) * BAR_PER_M
        needs_prv = bottom_static > z.max_pressure_bar
        if needs_prv:
            problems.append(f"zone {z.name}: {bottom_static:.1f} bar at floor {z.first} "
                            f"exceeds {z.max_pressure_bar} bar; add a pressure-reducing valve or split the zone")
        hl = _hunter(wsfu, valves)
        if hl is None:
            problems.append(f"zone {z.name}: {wsfu:.0f} wsfu is beyond Hunter's table")
        zone_sums.append(ZoneSummary(z, rooms, guest, area, wsfu, hl, valves, top,
                                     bottom_static, needs_prv))
    total_h = _hunter(total_wsfu, valves_any)
    daily = {}
    hourly = {}
    for name, share in hotel.occupancy.items():
        hourly[name] = expected_hourly_lpm(hotel, share)
        daily[name] = sum(hourly[name]) * 60.0 / 1000.0
    return Summary(hotel, zone_sums, total_wsfu, total_h, daily, hourly, problems)


def render(s: Summary) -> str:
    h = s.hotel
    lines = [f"{h.name}: {h.floors} floors, {h.total_rooms} rooms, {len(h.areas)} common areas"]
    for z in s.zones:
        hl = f"{z.hunter_lpm:,.0f} L/min" if z.hunter_lpm is not None else "beyond table"
        lines.append(
            f"zone {z.zone.name:<8} floors {z.zone.first}-{z.zone.last}: {z.rooms} rooms, "
            f"{z.wsfu:,.0f} wsfu, Hunter {hl}; pump needs {z.top_pressure_needed_bar:.2f} bar, "
            f"floor {z.zone.first} sees {z.bottom_pressure_bar:.2f} bar" + (" (PRV)" if z.needs_prv else ""))
    th = f"{s.total_hunter_lpm:,.0f} L/min" if s.total_hunter_lpm is not None else "beyond table"
    lines.append(f"building: {s.total_wsfu:,.0f} wsfu, Hunter {th}")
    for name in s.daily_m3:
        hourly = s.hourly_lpm[name]
        peak_h = max(range(24), key=lambda i: hourly[i])
        lines.append(f"occupancy {name:<6} {s.daily_m3[name]:,.1f} m3/day; busiest hour {peak_h:02d}:00 "
                     f"averages {hourly[peak_h]:,.0f} L/min")
    for p in s.problems:
        lines.append(f"NOTE: {p}")
    return "\n".join(lines)
