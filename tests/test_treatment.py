import pytest

from constpreskit.treatment import filtration, protection, scaling, softener
from constpreskit.treatment.analysis import WaterAnalysis


def _water(**ions) -> WaterAnalysis:
    return WaterAnalysis("test", ph=7.6, temperature_c=25.0, ions=ions)


# ---- analysis and scaling --------------------------------------------------------


def test_hardness_by_hand():
    # 40.08 mg/L Ca = 2 meq/L = 100 mg/L as CaCO3
    assert _water(Ca=40.08).total_hardness == pytest.approx(100.0, rel=1e-3)


def test_ion_balance_and_unknown_ions():
    w = _water(Na=22.99, Cl=35.45)
    assert w.ion_balance_error == pytest.approx(0.0, abs=1e-9)
    with pytest.raises(ValueError):
        _water(Xx=1)


def test_calculated_tds_counts_bicarbonate_as_carbonate():
    w = _water(Ca=40, HCO3=100)
    assert w.tds_calculated == pytest.approx(40 + 100 * 0.4917)


def test_langelier_by_hand():
    # Ca 120 mg/L (300 as CaCO3), HCO3 250 (205 as CaCO3), TDS 800, 25 °C, pH 7.6
    w = WaterAnalysis("lsi", 7.6, 25.0, {"Ca": 120, "HCO3": 250}, tds_measured=800)
    assert scaling.langelier_index(w) == pytest.approx(0.41, abs=0.01)
    assert scaling.ryznar_index(w) == pytest.approx(2 * (7.6 - 0.41) - 7.6, abs=0.02)


def test_no_calcium_means_no_carbonate_scaling():
    assert scaling.langelier_or_none(_water(Na=100, Cl=154)) == float("-inf")


def test_silica_solubility_at_25c():
    assert scaling.silica_solubility(25) == pytest.approx(117, abs=2)


# ---- softener --------------------------------------------------------------------


def test_softener_by_hand():
    # 300 mg/L × 10 m³/d = 3 kg/d; 3 days at ~61.8 g/L → 146 L → 5.5 ft³
    s = softener.size_softener(300, 10, days_between_regenerations=3)
    assert s.hardness_load_g_per_day == pytest.approx(3000)
    assert s.resin_ft3 == 5.5
    assert s.days_between_regenerations >= 3


def test_softener_grows_for_peak_flow():
    small = softener.size_softener(100, 2)
    big = softener.size_softener(100, 2, peak_flow_m3_per_h=10)
    assert big.resin_liters >= 10 * 1000 / softener.MAX_SERVICE_BV_PER_H


def test_media_filter_picks_a_standard_tank():
    f = filtration.media_filter(5.0, service_rate_m_h=12.0)
    assert f.area_m2 >= 5.0 / 12.0
    assert f.tank_diameter_in in filtration.STANDARD_TANKS_IN


# ---- protection train --------------------------------------------------------------


HARD = dict(Ca=112, Mg=31, Na=42, K=3, HCO3=380, SO4=98, Cl=64, NO3=8)


def test_hard_water_gets_a_softener_and_blending():
    w = WaterAnalysis("hard", 7.6, 22, HARD)
    p = protection.protect(w, 80, 1.0, protection.Settings())
    names = [s.name for s in p.steps]
    assert names[0] == "Sediment cartridges" and "Softener with blending valve" in names
    assert p.bypass == pytest.approx(50 / w.total_hardness)
    assert p.lsi_hot > p.lsi_cold  # carbonate scales more when hot
    assert p.lsi_hot_treated < p.lsi_hot
    assert p.scale_kg_year_treated < p.scale_kg_year
    assert p.loss_on_booster_bar == pytest.approx(sum(s.loss_bar for s in p.steps))


def test_scale_bound_by_hand():
    # temporary hardness = min(Ca hardness, alkalinity); 0.3 m³/day of hot water
    w = WaterAnalysis("t", 7.6, 22, {"Ca": 40.08, "HCO3": 300})  # 100 Ca hardness, 246 alkalinity
    assert protection.scale_kg_per_year(w, 0.3) == pytest.approx(100 * 0.3 * 365 / 1000, rel=1e-3)


def test_soft_water_has_no_softener_and_iron_gets_a_filter():
    w = WaterAnalysis("soft", 7.4, 22, dict(Ca=20, Mg=5, Na=20, HCO3=90, Cl=30, Fe=0.8))
    p = protection.protect(w, 60, 1.0, protection.Settings())
    names = [s.name for s in p.steps]
    assert "Softener with blending valve" not in names
    assert "Catalytic iron/manganese filter" in names


def test_corrosive_water_gets_a_neutralizer():
    w = WaterAnalysis("acid", 6.3, 20, dict(Ca=8, Mg=3, Na=15, HCO3=30, Cl=20))
    p = protection.protect(w, 60, 1.0, protection.Settings())
    assert p.lsi_cold < -0.5
    assert any("Neutralizing" in s.name for s in p.steps)


def test_fill_line_is_smaller_and_costs_the_booster_nothing():
    w = WaterAnalysis("hard", 7.6, 22, dict(HARD, Fe=0.5))
    at_booster = protection.protect(w, 120, 2.0, protection.Settings())
    on_fill = protection.protect(w, 120, 2.0, protection.Settings(location="fill", fill_hours=12))
    assert on_fill.flow_lpm == pytest.approx(2000 / 720)
    assert on_fill.loss_on_booster_bar == 0
    assert on_fill.softener.resin_liters < at_booster.softener.resin_liters
    assert any("fill line" in n for n in at_booster.notes)
    with pytest.raises(ValueError):
        protection.Settings(location="roof")
