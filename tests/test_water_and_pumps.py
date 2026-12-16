import pytest

from constpreskit import water
from constpreskit.hydraulics import pumps


# ---- water properties -----------------------------------------------------------


def test_density_reference_points():
    assert water.density(4) == pytest.approx(999.97, abs=0.02)
    assert water.density(20) == pytest.approx(998.21, abs=0.02)
    assert water.density(80) == pytest.approx(971.8, abs=0.1)


def test_vapor_pressure_reference_points():
    assert water.vapor_pressure_bar(20) == pytest.approx(0.02339, rel=0.01)
    assert water.vapor_pressure_bar(100) == pytest.approx(1.0133, rel=0.005)


def test_kinematic_viscosity_at_20c():
    assert water.kinematic_viscosity(20) == pytest.approx(1.004e-6, rel=0.01)


def test_out_of_range_temperature():
    with pytest.raises(ValueError):
        water.density(120)


# ---- pump combinations ----------------------------------------------------------


LINEAR = pumps.PumpCurve("linear", [(0, 10.0), (100, 0.0)])


def test_series_adds_pressure():
    two = pumps.in_series("2 in series", LINEAR, LINEAR)
    assert two.pressure(50) == pytest.approx(10.0)
    assert two.pressure(0) == pytest.approx(20.0)


def test_parallel_adds_flow():
    two = pumps.in_parallel("2 in parallel", LINEAR, LINEAR)
    # each pump gives 50 L/min at 5 bar, together 100 L/min
    assert two.pressure(100) == pytest.approx(5.0, abs=0.05)


def test_parallel_weak_pump_adds_nothing_above_its_shutoff():
    weak = pumps.PumpCurve("weak", [(0, 4.0), (50, 0.0)])
    both = pumps.in_parallel("strong + weak", LINEAR, weak)
    assert both.pressure(30) == pytest.approx(LINEAR.pressure(30), abs=0.1)


def test_affinity_laws():
    half = pumps.affinity(LINEAR, 0.5)
    assert half.max_flow == pytest.approx(50)
    assert half.pressure(0) == pytest.approx(2.5)
    with pytest.raises(ValueError):
        pumps.affinity(LINEAR, 0)


# ---- NPSH -------------------------------------------------------------------------


def test_npsh_available_by_hand():
    # 1.01325 bar → 10.351 m; −3 m lift; −0.5 m losses; vapour 0.239 m at 20 °C
    a = pumps.npsh_available_m(1.01325, -3.0, 0.5, 20.0)
    assert a == pytest.approx(6.61, abs=0.02)


def test_altitude_reduces_npsh():
    p_1600 = pumps.atmospheric_pressure_bar(1600)
    assert p_1600 == pytest.approx(0.835, abs=0.005)
    assert pumps.npsh_available_m(p_1600, -3, 0.5) < pumps.npsh_available_m(1.01325, -3, 0.5)


def test_hot_water_reduces_npsh():
    assert pumps.npsh_available_m(1.01325, 0, 0, 80) < pumps.npsh_available_m(1.01325, 0, 0, 20) - 4


def test_cavitation_margin():
    assert pumps.cavitation_margin_m(6.0, 4.0) == pytest.approx(1.5)
    assert pumps.cavitation_margin_m(4.2, 4.0) < 0
