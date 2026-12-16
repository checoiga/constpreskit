from pathlib import Path

import pytest

from constpreskit import cli, project
from constpreskit.building import booster, fixtures, network
from constpreskit.hydraulics import pumps
from constpreskit.units import LPM_PER_GPM

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


# ---- fixtures and Hunter ----------------------------------------------------------


def test_hunter_table_points():
    assert fixtures.hunter_gpm(10) == pytest.approx(14.6)
    assert fixtures.hunter_gpm(10, flush_valves=True) == pytest.approx(27.0)
    assert fixtures.hunter_gpm(1000) == fixtures.hunter_gpm(1000, flush_valves=True) == pytest.approx(208)
    assert fixtures.hunter_gpm(0.5) == pytest.approx(1.5)  # below one unit: proportional
    with pytest.raises(ValueError):
        fixtures.hunter_gpm(1200)


def test_hunter_curves_rise_and_flush_valves_need_more():
    for table in (fixtures.HUNTER_TANK_GPM, fixtures.HUNTER_VALVE_GPM):
        assert [y for _, y in table] == sorted(y for _, y in table)
    for w in (5, 20, 100, 300):
        assert fixtures.hunter_gpm(w, True) > fixtures.hunter_gpm(w)


def test_parse_counts_from_text_and_dict():
    assert fixtures.parse_counts("2 lavatory, shower; wc") == {"lavatory": 2, "shower": 1, "water_closet": 1}
    assert fixtures.parse_counts({"Water Closets": 3}) == {"water_closet": 3}
    assert fixtures.parse_counts("lavatory: 2") == {"lavatory": 2}
    with pytest.raises(ValueError):
        fixtures.parse_counts("jacuzzi")


def test_load_by_hand():
    # private bathroom: 2.2 + 0.7 + 1.4 = 4.3 wsfu; public: 5 + 2 + 4 = 11
    bath = {"water_closet": 1, "lavatory": 1, "shower": 1}
    assert fixtures.Load(bath).wsfu == pytest.approx(4.3)
    assert fixtures.Load(bath, "public").wsfu == pytest.approx(11)
    assert fixtures.Load({"water_closet_valve": 1}).has_flush_valves
    assert fixtures.min_pressure_bar(bath) == pytest.approx(20 * 0.0689476)


# ---- network -----------------------------------------------------------------------


def _net():
    return network.from_list([
        {"name": "main", "length_m": 10},
        {"name": "up", "parent": "main", "length_m": 3, "rise_m": 3},
        {"name": "bath", "parent": "up", "length_m": 5, "fixtures": "water_closet, lavatory, shower"},
        {"name": "kitchen", "parent": "main", "length_m": 4, "fixtures": "kitchen_sink"},
    ])


def test_branch_flows_use_hunter_on_the_downstream_load():
    net = _net()
    r = {x.segment.name: x for x in net.results}
    assert r["main"].wsfu == pytest.approx(4.3 + 1.4)
    assert r["main"].flow_lpm == pytest.approx(fixtures.hunter_lpm(5.7))
    assert r["bath"].flow_lpm == pytest.approx(fixtures.hunter_lpm(4.3))
    # Diversity: the main carries less than the sum of the branches
    assert r["main"].flow_lpm < r["bath"].flow_lpm + r["kitchen"].flow_lpm
    assert net.peak_lpm == pytest.approx(r["main"].flow_lpm)


def test_sizes_keep_velocity_under_the_limit_and_path_adds_up():
    net = _net()
    for x in net.results:
        assert x.velocity_m_s <= 2.0
    bath = next(x for x in net.results if x.segment.name == "bath")
    fr = sum(x.friction_bar for x in net.results if x.segment.name in ("main", "up", "bath"))
    assert bath.path_bar == pytest.approx(fr + 3 * network.BAR_PER_M)
    assert bath.elevation_m == 3
    assert net.critical.segment.name == "bath"


def test_bad_networks_are_rejected():
    with pytest.raises(ValueError):
        network.from_list([{"name": "a", "parent": "b", "length_m": 1}])
    with pytest.raises(ValueError):
        network.from_list([{"name": "a", "length_m": 1}, {"name": "a", "length_m": 2}])
    with pytest.raises(ValueError):
        network.from_list([{"name": "x", "length_m": 1},
                           {"name": "a", "parent": "b", "length_m": 1}, {"name": "b", "parent": "a", "length_m": 1}])
    with pytest.raises(ValueError):
        network.from_list([{"name": "a", "length_m": 1, "size": '7/8"'}])


def test_given_size_is_kept():
    net = network.from_list([{"name": "a", "length_m": 10, "size": '1/2"', "fixtures": "3 shower"}])
    assert net.results[0].size == '1/2"' and net.results[0].velocity_m_s > 2


# ---- booster -----------------------------------------------------------------------


def test_speed_for_duty_obeys_affinity_laws():
    curve = pumps.PumpCurve.from_head("p", [(0, 60), (100, 40), (150, 20)])
    n = booster.speed_for_duty(curve, 50, 25 * network.BAR_PER_M)
    assert n * n * curve.pressure(50 / n) == pytest.approx(25 * network.BAR_PER_M, rel=1e-4)
    assert booster.speed_for_duty(curve, 140, 60 * network.BAR_PER_M) is None


def test_catalog_pump_meets_the_duty_with_margin():
    d = booster.design(120, 3.0, booster.BoosterInput(suction_head_m=0.5))
    assert d.chosen is not None and d.chosen.speed_at_peak <= 0.95
    assert d.head_m == pytest.approx(3.0 / network.BAR_PER_M - 0.5)
    assert d.chosen.motor_ok
    # Two duty pumps share the flow
    d2 = booster.design(120, 3.0, booster.BoosterInput(duty_pumps=2))
    assert d2.per_pump_lpm == 60 and d2.chosen.hp <= d.chosen.hp


def test_given_curve_too_weak_is_flagged():
    inp = booster.BoosterInput(curves=[("tiny", [(0, 20), (50, 10)], 0.5)])
    d = booster.design(100, 3.0, inp)
    assert d.chosen is None and d.warnings


# ---- whole project -------------------------------------------------------------------


def test_house_example():
    res = project.load(EXAMPLES / "two_storey_house.toml").solve()
    assert res.critical.segment.name == "bath 3"
    assert res.set_point_bar == pytest.approx(res.critical.required_at_booster_bar + res.treatment_loss_bar)
    assert res.treatment_loss_bar > 0  # equipment after the pumps
    assert res.booster.chosen is not None
    for r in res.project.net.results:
        if r.needs_bar:
            assert res.running_bar(r) >= r.needs_bar - 1e-9
    assert res.cistern_l == pytest.approx(5 * 200 * 1.5)


def test_office_example_uses_flush_valve_curve_and_fill_line():
    res = project.load(EXAMPLES / "office_flush_valves.toml").solve()
    assert res.project.net.total.has_flush_valves
    assert res.treatment_loss_bar == 0
    assert res.booster.per_pump_lpm == pytest.approx(res.project.net.peak_lpm / 2)
    assert res.critical.segment.name == "floor 4 toilets"


def test_prv_warning_for_tall_static_pressure():
    cfg = {
        "segments": [{"name": "basement", "length_m": 5, "rise_m": -40, "fixtures": "lavatory"},
                     {"name": "top", "length_m": 5, "rise_m": 20, "fixtures": "shower"}],
    }
    res = project.from_dict(cfg).solve()
    assert any("pressure-reducing" in w for w in res.warnings)


def test_cli(capsys):
    assert cli.main(["report", str(EXAMPLES / "two_storey_house.toml")]) == 0
    out = capsys.readouterr().out
    assert "Set point" in out and "Softener" in out
    assert cli.main(["demand", "3 water_closet, 4 lavatory, 3 shower"]) == 0
    assert "wsfu" in capsys.readouterr().out


def test_network_without_fixtures_is_an_input_error():
    with pytest.raises(ValueError, match="No fixtures"):
        project.from_dict({"segments": [{"name": "a", "length_m": 3}]}).solve()
