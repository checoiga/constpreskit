import pytest

from constpreskit.building import booster
from constpreskit.catalogs import altamira_tx, drives, surface, tanks


def test_tx_digitized_curves_match_the_tables():
    ms = altamira_tx.models()
    assert len(ms) == 167
    off = [abs(m.head_m(m.q_nominal_lpm) - m.head_nominal_m) for m in ms]
    assert sorted(off)[len(off) // 2] < 2.0 and max(off) < 8.0
    for m in ms:
        heads = [h for _, h in m.points]
        assert heads == sorted(heads, reverse=True)
        assert 0.45 < m.efficiency < 0.82
    m = altamira_tx.models()[0]
    assert m.amps(220) == 1.7 and m.amps(440) == 1.0  # T0.6 X05: 1/2 HP motor
    assert 0.5 < m.npshr_m(30) < 3


def test_surface_pumps_match_their_tables():
    by = {m.code: m for m in surface.models()}
    assert len(by) == 21
    # LOTUS50-4: shut-off 51 m; 66 L/min at 25 m, 47 L/min at 35 m (datasheet table)
    m = by["LOTUS50-4"]
    c = m.curve()
    assert c.pressure(0) * 10.197 == pytest.approx(51, abs=2)
    assert c.pressure(66) * 10.197 == pytest.approx(25, abs=2.5)
    assert c.pressure(47) * 10.197 == pytest.approx(35, abs=2.5)
    # LOTUS150-5: 255 L/min at 35 m
    assert by["LOTUS150-5"].curve().pressure(255) * 10.197 == pytest.approx(35, abs=2.5)
    assert by["PRISMA25-4"].version(3, 440) == (3, 440, 3.8)
    assert by["PRISMA25-4"].version(1, 230) == (1, 220, 12.0)
    assert by["LOTUS150-4"].version(1, 230) is None  # three-phase only


def test_drive_selection():
    d = drives.select(1, 230, 6.2, 1, 230, pumps=1)[0]
    assert d.max_amps >= 6.2 and d.out_phases == 1
    # A three-phase motor from a single-phase supply needs a 1-in 3-out drive
    d = drives.select(3, 230, 8.6, 1, 230, pumps=1)[0]
    assert (d.in_phases, d.out_phases) == (1, 3)
    # Three pumps coordinated: B-DRIVE (2 max) is out
    assert all(d.max_pumps >= 3 for d in drives.select(3, 230, 8.6, 3, 230, pumps=3))
    assert not drives.select(3, 460, 300, 3, 460)
    # WATER DRIVE only regulates up to 81 m
    assert all(d.family != "WATER DRIVE" for d in drives.select(1, 230, 5, 1, 230, set_head_m=90))


def test_tank_boyle_by_hand():
    # precharge 2.6, restart 2.8, stop 3.5 bar gauge
    f = tanks.drawdown_fraction(2.6, 2.8, 3.5)
    assert f == pytest.approx(3.613 * (1 / 3.813 - 1 / 4.513), rel=1e-6)


def test_tank_is_30_percent_of_the_pump_max_flow():
    s = tanks.size(3.5, 0.7, 120)
    assert s.volume_l == pytest.approx(36)  # 0.30 × 120 L/min
    assert s.tank.litres * s.count >= 36
    assert s.precharge_bar == pytest.approx(2.6)
    assert s.fraction <= s.tank.acceptance
    d = booster.design(80, 3.0, booster.BoosterInput(supply="3x230"))
    q_max = booster.max_flow_at_head(d.chosen.curve, d.head_m * booster.BAR_PER_M)
    assert q_max > d.per_pump_lpm  # full speed gives more than the peak share
    assert d.tank.volume_l == pytest.approx(0.30 * q_max)


def test_booster_npsh_rejects_a_deep_lift():
    inp = booster.BoosterInput(suction_head_m=-7.5, altitude_m=2200, family="tx", supply="3x230", sector="industrial")
    d = booster.design(400, 3.0, inp)
    assert d.chosen is None or (d.chosen.npsh_margin_m is not None and d.chosen.npsh_margin_m >= 0)
    # Self-priming pumps cannot lift 3 m
    d = booster.design(60, 3.0, booster.BoosterInput(suction_head_m=-3, family="lotus"))
    assert d.chosen is None


def test_booster_auto_pump_count_and_supply():
    d = booster.design(600, 4.0, booster.BoosterInput(duty_pumps="auto", supply="3x230"))
    assert d.chosen is not None and 1 <= d.duty_pumps <= 4
    assert d.chosen.drive.max_pumps >= d.duty_pumps
    with pytest.raises(ValueError):
        booster.BoosterInput(supply="2x110")


def test_pump_families_by_sector():
    for sector, allowed, banned in (("residential", ("LOTUS", "PRISMA", "KOR"), "Altamira T"),
                                    ("commercial", ("LOTUS", "PRISMA", "KOR"), "Altamira T"),
                                    ("industrial", ("Altamira T", "KOR"), ("Altamira LOTUS", "Altamira PRISMA"))):
        inp = booster.BoosterInput(sector=sector, supply="3x230")
        opts = booster._evaluate(inp, 100, 35, 1)
        assert opts
        assert all(any(a in o.name for a in allowed) for o in opts)
        assert not any(o.name.startswith(banned) for o in opts)
    with pytest.raises(ValueError):
        booster.BoosterInput(sector="residential", family="tx")
    with pytest.raises(ValueError):
        booster.BoosterInput(sector="industrial", family="lotus")
    # Submersibles everywhere, with their TRUST motor and a drive
    d = booster.design(150, 3.5, booster.BoosterInput(sector="industrial", family="kor", supply="3x230"))
    assert d.chosen.submersible and "MSAT" in d.chosen.name and d.chosen.drive is not None
