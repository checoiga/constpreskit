from pathlib import Path

import pytest

from constpreskit import cli
from constpreskit.building.fixtures import FIXTURES
from constpreskit.hotel import model, profiles

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "hotel" / "hotel_300_rooms.toml"


def test_profiles_are_consistent():
    for kind in profiles.SHAPES:
        sh = profiles.shape(kind)
        assert len(sh) == 24 and sum(sh) == pytest.approx(1.0)
    for u in profiles.GUEST_ROOM_USAGE + tuple(x for v in profiles.AREA_USAGE.values() for x in v):
        assert u.fixture in FIXTURES
        assert u.flow_lpm > 0 and u.duration_s > 0 and u.uses_per_day > 0
    assert profiles.litres_per_use(profiles.Usage("shower", 9.0, 480.0, 1.0)) == pytest.approx(72.0)
    with pytest.raises(ValueError):
        profiles.shape("nightclub")


def test_example_hotel_inventory():
    h = model.load(EXAMPLE)
    assert h.floors == 12 and h.total_rooms == 300
    assert h.rooms_on(0) == {} and h.rooms_on(3) == {"standard": 28, "suite": 2}
    assert h.zone_of(7).name == "high"
    assert h.elevation(0) == pytest.approx(5.1)


def test_zone_numbers():
    s = model.summarize(model.load(EXAMPLE))
    low, high = s.zones
    assert low.rooms == 150 and high.rooms == 150
    # 10 floors of rooms: standard room 4.3 wsfu (private), suite 5.4
    assert high.guest_fixtures["shower"] == 150
    assert low.wsfu > high.wsfu            # common areas sit in the low zone
    assert low.flush_valves and not high.flush_valves
    assert high.top_pressure_needed_bar > low.top_pressure_needed_bar
    # the top floor of each zone gets exactly the fixture minimum plus the allowance
    h = s.hotel
    top_static = h.elevation(11) * model.BAR_PER_M
    assert high.top_pressure_needed_bar == pytest.approx(top_static + 20 * 0.0689476 + 0.7, rel=1e-6)
    assert s.total_hunter_lpm is None      # 1,573 wsfu is beyond the table
    assert not any("zone" in p and "beyond" in p for p in s.problems)


def test_expected_demand_scales_with_occupancy():
    s = model.summarize(model.load(EXAMPLE))
    full, low = s.daily_m3["full"], s.daily_m3["low_season"]
    assert 60 < full < 150                 # roughly 200-500 L per room per day
    assert low < full and low > 0.4 * full * 0.9
    hourly = s.hourly_lpm["full"]
    assert max(range(24), key=lambda i: hourly[i]) in (7, 8)
    # the mean of the busiest hour is far below Hunter's probable peak
    assert hourly[8] < 0.5 * sum(z.hunter_lpm for z in s.zones)


def test_prv_flag_and_validation():
    data = {
        "floors": 20, "floor_height_m": 3.0,
        "room_type": [{"name": "std", "fixtures": "water_closet, lavatory, shower"}],
        "floor_group": [{"floors": [1, 19], "rooms": {"std": 10}}],
        "zone": [{"name": "all", "floors": [0, 19]}],
    }
    s = model.summarize(model.from_dict(data))
    assert s.zones[0].needs_prv and any("pressure-reducing" in p for p in s.problems)
    bad = dict(data, zone=[{"name": "a", "floors": [0, 10]}])
    with pytest.raises(ValueError):
        model.from_dict(bad)
    with pytest.raises(ValueError):
        model.from_dict(dict(data, floor_group=[{"floors": [1, 2], "rooms": {"nope": 1}}]))


def test_cli(capsys):
    assert cli.main(["hotel", str(EXAMPLE), "--hourly"]) == 0
    out = capsys.readouterr().out
    assert "300 rooms" in out and "08h" in out
