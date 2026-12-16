import math
from dataclasses import dataclass

import pytest

from constpreskit.hydraulics import power, pumps


@dataclass(frozen=True)
class Orifice:
    """An orifice, Q = K·√P, from one point (L/min, bar)."""

    name: str
    flow_lpm: float
    pressure_bar: float

    @property
    def k(self) -> float:
        return self.flow_lpm / math.sqrt(self.pressure_bar)

from constpreskit.hydraulics.pipes import Pipe, friction_factor, water_viscosity


def test_water_viscosity_at_20c():
    assert water_viscosity(20) == pytest.approx(1.002e-3, rel=0.01)


def test_friction_factor_laminar_and_turbulent():
    assert friction_factor(1000, 0) == pytest.approx(0.064)
    # Smooth pipe, Re = 1e5: Moody chart ≈ 0.018
    assert friction_factor(1e5, 0) == pytest.approx(0.018, rel=0.03)


def test_pipe_loss_grows_about_with_flow_squared():
    pipe = Pipe(length_m=10, diameter_mm=20, material="pvc")
    ratio = pipe.loss_bar(40) / pipe.loss_bar(20)
    assert 3.3 < ratio < 4.0  # turbulent: slightly below 4 because f drops with Re


def test_pump_curve_interpolation_and_validation():
    curve = pumps.PumpCurve("p", [(0, 7.0), (50, 0.0)])
    assert curve.pressure(25) == pytest.approx(3.5)
    with pytest.raises(ValueError):
        pumps.PumpCurve("bad", [(0, 1.0), (10, 2.0)])


def test_curve_from_head():
    curve = pumps.PumpCurve.from_head("p", [(0, 70), (50, 0)])
    assert curve.pressure(0) == pytest.approx(6.86, rel=1e-2)


def test_operating_point_balances_pump_and_orifices():
    curve = pumps.PumpCurve("p", [(0, 7.0), (50, 0.0)])
    orf = [Orifice("s", 2.0, 3.0)] * 3  # K = 2/√3 each
    op = pumps.operating_point(curve, orf)
    assert curve.pressure(op.flow_lpm) == pytest.approx(
        pumps.nozzle_system_pressure(orf, op.flow_lpm), abs=1e-4
    )
    # Hand check: Q = 3K√P and P = 7 − 0.14 Q → about 8.4 L/min at 5.8 bar
    assert op.flow_lpm == pytest.approx(8.4, abs=0.1)


def test_more_orifices_lower_pressure_on_a_centrifugal_curve():
    curve = pumps.PumpCurve("p", [(0, 7.0), (50, 0.0)])
    s = Orifice("s", 3.0, 3.0)
    assert pumps.operating_point(curve, [s] * 9).nozzle_pressure_bar < pumps.operating_point(curve, [s] * 3).nozzle_pressure_bar


def test_pump_too_weak_gives_zero_flow():
    curve = pumps.PumpCurve("p", [(0, 2.0), (10, 0.0)])
    op = pumps.operating_point(curve, [Orifice("s", 2.0, 3.0)], static_bar=3.0)
    assert op.flow_lpm == 0


def test_power_by_hand():
    # 100 bar × 40 L/min = 1e7 Pa × 6.667e-4 m³/s = 6.67 kW
    assert power.hydraulic_power_kw(40, 100) == pytest.approx(6.667, rel=1e-3)
    assert power.select_motor_hp(6.667 / 0.85) == 15
