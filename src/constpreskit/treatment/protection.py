"""Protect the installation: filtration and softening chosen from the water analysis.

The aim is durability of pipes, valves, flush valves, water heaters, shower
heads and appliances, not drinking-water treatment. The steps, in flow order:

1. Sediment cartridges (always): keep sand and scale flakes out of valves and
   flush valves.
2. Media filter, if turbidity > 5 NTU or suspended solids > 10 mg/L.
3. Catalytic iron/manganese filter, if Fe > 0.3 mg/L or Mn > 0.05 mg/L:
   above these they stain fixtures and foul softener resin. The media needs
   dissolved oxygen (an air injector ahead of it).
4. Softener, if total hardness is above the target or calcium carbonate would
   scale in the water heater (Langelier index at the heater temperature above
   +0.5). A bypass blends hard water back to a residual hardness (50 mg/L as
   CaCO₃ by default): fully soft water is aggressive to metals, so the blend
   protects both ways and also makes the resin smaller.
5. Neutralizing (calcite) filter, if the water is corrosive (LSI < −0.5 and
   pH < 7) and is not being softened.

Where the equipment goes:

* ``booster`` (default for houses): after the pumps, at the peak flow. Its
  pressure loss adds to the set point.
* ``fill``: on the line that fills the cistern, at a steady flow
  (daily volume ÷ fill hours). Much smaller equipment and no loss on the
  booster, but it needs the supply pressure to push through it.

Scale load: the calcium carbonate the heater could collect in a year is at most
the temporary hardness (the smaller of calcium hardness and alkalinity) times
the hot water used. An upper bound, to compare before and after softening.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from constpreskit.treatment import filtration, scaling, softener
from constpreskit.treatment.analysis import WaterAnalysis

LOSS_BAR = {"sediment": 0.2, "media": 0.4, "iron": 0.4, "softener": 0.6, "neutralizer": 0.3}


@dataclass
class Settings:
    location: str = "booster"  # or "fill"
    fill_hours: float = 12.0
    turbidity_ntu: float | None = None
    tss_mg_l: float | None = None
    heater_temp_c: float = 60.0
    hot_fraction: float = 0.3  # share of the daily water that is heated
    target_hardness: float = 50.0  # mg/L as CaCO3 after blending
    soften_above: float = 120.0  # mg/L as CaCO3
    cartridge_lpm: float = 60.0  # rated flow of one 20" sediment cartridge housing
    days_between_regenerations: float = 3.0

    def __post_init__(self) -> None:
        if self.location not in ("booster", "fill"):
            raise ValueError("Treatment location must be 'booster' or 'fill'")


@dataclass
class Step:
    name: str
    why: str
    details: list[str]
    loss_bar: float


@dataclass
class Protection:
    water: WaterAnalysis
    settings: Settings
    flow_lpm: float  # flow the equipment is sized for
    daily_m3: float
    steps: list[Step]
    lsi_cold: float
    lsi_hot: float
    lsi_hot_treated: float | None
    scale_kg_year: float
    scale_kg_year_treated: float
    softener: softener.SoftenerDesign | None = None
    bypass: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def loss_bar(self) -> float:
        return sum(s.loss_bar for s in self.steps)

    @property
    def loss_on_booster_bar(self) -> float:
        return self.loss_bar if self.settings.location == "booster" else 0.0


def _hot(w: WaterAnalysis, t: float) -> WaterAnalysis:
    return WaterAnalysis(w.name, w.ph, t, dict(w.ions), w.silica, w.tds_measured)


def _soft(w: WaterAnalysis, hardness_left: float) -> WaterAnalysis:
    """Water after softening and blending: Ca and Mg exchanged for Na, keeping
    the same share of Ca to Mg as the raw water."""
    th = w.total_hardness
    f = hardness_left / th if th else 0.0
    ions = dict(w.ions)
    removed_meq = (w.meq("Ca") + w.meq("Mg")) * (1 - f)
    ions["Ca"] = w.get("Ca") * f
    ions["Mg"] = w.get("Mg") * f
    ions["Na"] = w.get("Na") + removed_meq * 22.99
    return WaterAnalysis(w.name + " (softened)", w.ph, w.temperature_c, ions, w.silica, None)


def scale_kg_per_year(w: WaterAnalysis, hot_m3_day: float) -> float:
    temporary = min(w.calcium_hardness, w.alkalinity)  # mg/L as CaCO3
    return temporary * hot_m3_day * 365 / 1000.0


def protect(w: WaterAnalysis, peak_lpm: float, daily_m3: float, s: Settings) -> Protection:
    flow = peak_lpm if s.location == "booster" else daily_m3 * 1000.0 / (s.fill_hours * 60.0)
    q_m3h = flow * 0.06
    steps: list[Step] = []
    notes: list[str] = []

    n = max(1, math.ceil(flow / s.cartridge_lpm))
    steps.append(Step("Sediment cartridges", "protect valves, flush valves and the softener's control valve",
                      [f"{n} housing(s) of 20\" cartridges in parallel ({s.cartridge_lpm:g} L/min each), "
                       "50 µm then 20 µm; change at 0.7 bar of pressure drop"], LOSS_BAR["sediment"]))

    if (s.turbidity_ntu or 0) > 5 or (s.tss_mg_l or 0) > 10:
        f = filtration.media_filter(q_m3h, service_rate_m_h=12.0)
        steps.append(Step("Multimedia filter", f"turbidity {s.turbidity_ntu or 0:g} NTU / TSS {s.tss_mg_l or 0:g} mg/L",
                          [f"{f.tanks} × {f.tank_diameter_in}\" tank(s), {f.service_rate_m_h:.1f} m/h; "
                           f"backwash {f.backwash_m3h:.1f} m³/h"], LOSS_BAR["media"]))

    fe, mn = w.get("Fe"), w.get("Mn")
    if fe > 0.3 or mn > 0.05:
        f = filtration.media_filter(q_m3h, service_rate_m_h=10.0)
        steps.append(Step("Catalytic iron/manganese filter", f"Fe {fe:g} mg/L, Mn {mn:g} mg/L (stains, fouls resin)",
                          [f"{f.tanks} × {f.tank_diameter_in}\" tank(s), {f.service_rate_m_h:.1f} m/h, "
                           f"backwash {f.backwash_m3h:.1f} m³/h; air injection ahead of it"], LOSS_BAR["iron"]))

    lsi_cold = scaling.langelier_or_none(w)
    hot = _hot(w, s.heater_temp_c)
    lsi_hot = scaling.langelier_or_none(hot)
    th = w.total_hardness
    hot_m3 = daily_m3 * s.hot_fraction
    scale = scale_kg_per_year(w, hot_m3)
    sd = None
    bypass = 0.0
    lsi_hot_t = None
    scale_t = scale
    if th > s.soften_above or (th > s.target_hardness and lsi_hot > 0.5):
        bypass = min(s.target_hardness / th, 0.9) if th else 0.0
        treated_frac = 1 - bypass
        sd = softener.size_softener(
            th, daily_m3 * treated_frac, s.days_between_regenerations,
            peak_flow_m3_per_h=q_m3h * treated_frac,
        )
        blended = _soft(w, th * bypass)
        lsi_hot_t = scaling.langelier_or_none(_hot(blended, s.heater_temp_c))
        scale_t = scale_kg_per_year(blended, hot_m3)
        details = [
            f"resin {sd.resin_ft3:g} ft³ ({sd.resin_liters:.0f} L), regenerates every "
            f"{sd.days_between_regenerations:.1f} days",
            f"salt {sd.salt_per_regeneration_kg:.1f} kg per regeneration, about {sd.salt_per_month_kg:.0f} kg a month",
            f"bypass blend {bypass:.0%} raw water → about {th * bypass:.0f} mg/L as CaCO₃ at the taps",
        ] + sd.notes
        why = f"hardness {th:.0f} mg/L as CaCO₃; LSI at {s.heater_temp_c:g} °C {lsi_hot:+.2f}"
        steps.append(Step("Softener with blending valve", why, details, LOSS_BAR["softener"]))
        if w.get("Na") + (w.meq("Ca") + w.meq("Mg")) * (1 - bypass) * 22.99 > 200:
            notes.append("Softening raises sodium above 200 mg/L: keep a hard-water tap for drinking or "
                         "use potassium chloride for regeneration.")
    elif lsi_cold < -0.5 and w.ph < 7.0:
        f = filtration.media_filter(q_m3h, service_rate_m_h=8.0)
        steps.append(Step("Neutralizing (calcite) filter", f"corrosive water: LSI {lsi_cold:+.2f}, pH {w.ph:g}",
                          [f"{f.tanks} × {f.tank_diameter_in}\" tank(s), {f.service_rate_m_h:.1f} m/h; "
                           "top up the calcite as it dissolves"], LOSS_BAR["neutralizer"]))

    sol = scaling.silica_solubility(s.heater_temp_c)
    if w.silica > 0.5 * sol:
        notes.append(f"Silica {w.silica:g} mg/L is above half its solubility at {s.heater_temp_c:g} °C "
                     f"({sol:.0f} mg/L): glassy deposits in the heater are possible; a softener does not remove it.")
    if w.tds > 1000:
        notes.append(f"TDS {w.tds:.0f} mg/L: salty water; softening does not lower it.")
    if sd is not None and sd.days_between_regenerations > 14:
        notes.append(f"The resin would wait {sd.days_between_regenerations:.0f} days between regenerations: "
                     "set the valve to regenerate at least every 7–14 days so the bed does not compact or foul.")
    if s.location == "booster":
        alt = protect(w, peak_lpm, daily_m3, replace(s, location="fill"))
        big = [st for st in steps if st.name not in ("Sediment cartridges",) and "tank" in " ".join(st.details)]
        if big or (sd is not None and sd.notes):
            notes.append(
                f"Sized for the peak flow ({flow:.0f} L/min). On the cistern fill line, at "
                f"{alt.flow_lpm:.1f} L/min over {s.fill_hours:g} h, the same steps would need: "
                + "; ".join(f"{st.name.lower()} — {st.details[0]}" for st in alt.steps[1:])
                + (" and nothing would be lost on the booster." if alt.steps[1:] else ".")
            )
    notes += w.quality_warnings()
    return Protection(w, s, flow, daily_m3, steps, lsi_cold, lsi_hot, lsi_hot_t, scale, scale_t, sd, bypass, notes)


def render(p: Protection) -> list[str]:
    w, s = p.water, p.settings
    where = ("after the booster, at the peak flow" if s.location == "booster"
             else f"on the cistern fill line, {p.flow_lpm:.0f} L/min over {s.fill_hours:g} h")
    lines = [
        "## Water and protection of the installation",
        "",
        f"Water: total hardness {w.total_hardness:.0f} mg/L as CaCO₃, alkalinity {w.alkalinity:.0f}, "
        f"pH {w.ph:g}, TDS {w.tds:.0f} mg/L, Fe {w.get('Fe'):g}, Mn {w.get('Mn'):g}, SiO₂ {w.silica:g}.",
        f"- Langelier index: {p.lsi_cold:+.2f} cold ({scaling.describe_lsi(p.lsi_cold)}), "
        f"{p.lsi_hot:+.2f} at {s.heater_temp_c:g} °C ({scaling.describe_lsi(p.lsi_hot)})",
        f"- Scale the heater could collect: up to {p.scale_kg_year:.1f} kg of CaCO₃ a year "
        f"({p.daily_m3 * s.hot_fraction:.2f} m³ of hot water a day)"
        + (f"; after softening up to {p.scale_kg_year_treated:.1f} kg, LSI at {s.heater_temp_c:g} °C "
           f"{p.lsi_hot_treated:+.2f}" if p.lsi_hot_treated is not None else ""),
        "",
        f"Equipment {where}:",
        "",
        "| Step | Why | Sizing | Loss |",
        "|---|---|---|---|",
    ]
    for st in p.steps:
        lines.append(f"| {st.name} | {st.why} | {'; '.join(st.details)} | {st.loss_bar:.1f} bar |")
    lines.append(f"| **total** | | | **{p.loss_bar:.1f} bar** |")
    if p.notes:
        lines += [""] + [f"- {n}" for n in p.notes]
    return lines
