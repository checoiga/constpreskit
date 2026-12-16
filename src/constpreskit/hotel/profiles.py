"""Fixture usage profiles: how often, how long and how hard each fixture draws.

These are engineering assumptions written down as data, not measurements:
typical flow rates of low-flow fixtures, typical durations, and how many
times a guest (or a kitchen, a laundry) uses each fixture per day. The hourly
shapes put guests' showers in the morning and evening peaks. Every value can be
overridden from the hotel file; the dynamic simulation will draw individual
uses from these numbers, and its peak must be compared with Hunter's curve.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Usage:
    fixture: str           # key in constpreskit.building.fixtures.FIXTURES
    flow_lpm: float        # flow while open
    duration_s: float      # mean duration of one use
    uses_per_day: float    # per guest for rooms, per area for common areas


# hourly weights (24 values, local time); normalised on use
SHAPES: dict[str, tuple[float, ...]] = {
    "guest_room": (0.5, 0.3, 0.2, 0.2, 0.3, 1.0, 3.0, 6.0, 7.0, 5.0, 3.0, 2.0,
                   2.0, 2.0, 2.0, 2.0, 2.5, 3.5, 4.5, 5.0, 5.0, 4.0, 2.5, 1.0),
    "kitchen": (0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 4.0, 6.0, 6.0, 4.0, 3.0, 4.0,
                6.0, 6.0, 5.0, 3.0, 2.0, 3.0, 5.0, 6.0, 6.0, 4.0, 2.0, 0.5),
    "laundry": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 3.0, 5.0, 6.0, 6.0, 6.0,
                5.0, 5.0, 5.0, 4.0, 3.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    "public_restrooms": (0.3, 0.2, 0.1, 0.1, 0.1, 0.5, 2.0, 4.0, 5.0, 5.0, 4.0, 4.0,
                         5.0, 5.0, 4.0, 4.0, 4.0, 4.0, 5.0, 5.0, 5.0, 4.0, 2.0, 1.0),
    "pool": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0,
             6.0, 6.0, 6.0, 6.0, 5.0, 4.0, 2.0, 1.0, 0.0, 0.0, 0.0, 0.0),
    "garden": (0.0, 0.0, 0.0, 0.0, 0.0, 6.0, 6.0, 4.0, 0.0, 0.0, 0.0, 0.0,
               0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 4.0, 6.0, 6.0, 0.0, 0.0),
}

# per guest per day, in a guest room
GUEST_ROOM_USAGE: tuple[Usage, ...] = (
    Usage("water_closet", 12.0, 45.0, 5.0),     # tank refill: 6 L in ~45 s
    Usage("lavatory", 5.0, 25.0, 6.0),
    Usage("shower", 9.0, 480.0, 1.0),
    Usage("bathtub", 15.0, 600.0, 0.05),
)

# per common area per day, by area kind (counts of fixtures come from the hotel file)
AREA_USAGE: dict[str, tuple[Usage, ...]] = {
    "kitchen": (
        Usage("kitchen_sink", 10.0, 60.0, 120.0),
        Usage("dishwasher", 12.0, 120.0, 40.0),
    ),
    "laundry": (
        Usage("clothes_washer", 40.0, 300.0, 24.0),
        Usage("laundry_sink", 10.0, 60.0, 10.0),
    ),
    "public_restrooms": (
        Usage("water_closet_valve", 90.0, 6.0, 150.0),
        Usage("urinal_valve", 60.0, 4.0, 80.0),
        Usage("lavatory", 5.0, 20.0, 250.0),
    ),
    "pool": (
        Usage("shower", 9.0, 90.0, 80.0),
        Usage("hose_bibb", 20.0, 600.0, 2.0),
    ),
    "garden": (
        Usage("hose_bibb", 20.0, 1800.0, 4.0),
    ),
}


def shape(kind: str) -> tuple[float, ...]:
    """Hourly shares (sum 1) for an area kind."""
    if kind not in SHAPES:
        raise ValueError(f"unknown profile {kind!r}; known: {', '.join(SHAPES)}")
    raw = SHAPES[kind]
    total = sum(raw)
    return tuple(x / total for x in raw)


def litres_per_use(u: Usage) -> float:
    return u.flow_lpm * u.duration_s / 60.0
