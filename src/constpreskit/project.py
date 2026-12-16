"""A whole building: network, booster, cistern and water protection from one file."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from constpreskit.building import booster, network
from constpreskit.building.fixtures import FIXTURES
from constpreskit.treatment import protection
from constpreskit.treatment.analysis import WaterAnalysis
from constpreskit.units import LPM_PER_GPM

BAR_PER_M = network.BAR_PER_M


@dataclass
class Use:
    people: int = 4
    litres_per_person_day: float = 200.0
    storage_days: float = 1.0

    @property
    def daily_m3(self) -> float:
        return self.people * self.litres_per_person_day / 1000.0


@dataclass
class Project:
    name: str
    net: network.Network
    use: Use
    booster_input: booster.BoosterInput
    water: WaterAnalysis | None
    treatment: protection.Settings

    def solve(self) -> "Result":
        if self.net.total.wsfu == 0:
            raise ValueError("No fixtures in the network: list the fixtures at the end of the segments that feed them")
        prot = None
        if self.water is not None:
            prot = protection.protect(self.water, self.net.peak_lpm, self.use.daily_m3, self.treatment)
        crit = self.net.critical
        loss = prot.loss_on_booster_bar if prot else 0.0
        set_point = crit.required_at_booster_bar + loss
        b = booster.design(self.net.peak_lpm, set_point, self.booster_input)
        return Result(self, crit, set_point, loss, b, prot)


@dataclass
class Result:
    project: Project
    critical: network.SegmentResult
    set_point_bar: float
    treatment_loss_bar: float
    booster: booster.BoosterDesign
    protection: protection.Protection | None

    @property
    def cistern_l(self) -> float:
        u = self.project.use
        return u.daily_m3 * 1000.0 * u.storage_days

    def static_bar_at(self, elevation_m: float) -> float:
        """Pressure at zero flow at a height above the booster."""
        return self.set_point_bar - elevation_m * BAR_PER_M  # treatment loses nothing at zero flow

    def running_bar(self, r: network.SegmentResult) -> float:
        return self.set_point_bar - self.treatment_loss_bar - r.path_bar

    @property
    def warnings(self) -> list[str]:
        out = list(self.booster.warnings)
        low = self.project.net.lowest_m
        static = self.static_bar_at(low)
        if static > booster.MAX_STATIC_BAR:
            out.append(f"Static pressure at the lowest fixtures {static:.1f} bar is above "
                       f"{booster.MAX_STATIC_BAR:g} bar (80 psi): put pressure-reducing valves on the lower branches.")
        for r in self.project.net.results:
            if r.velocity_m_s > self.project.net.max_velocity_m_s * 1.25:
                out.append(f"{r.segment.name}: {r.velocity_m_s:.1f} m/s in {r.size} — noisy; use the next size.")
        if self.protection and self.protection.settings.location == "booster" and self.protection.softener:
            if self.set_point_bar < 1.4 + self.protection.loss_bar:
                out.append("The softener valve needs about 1.4 bar (20 psi) at its inlet to regenerate.")
        return out


# ---- input -------------------------------------------------------------------------


def from_dict(cfg: dict) -> Project:
    net_cfg = cfg.get("network", {})
    net = network.from_list(cfg["segments"], cfg.get("occupancy", "private"),
                            float(net_cfg.get("max_velocity_m_s", 2.0)))
    use = Use(**cfg.get("use", {}))
    b = dict(cfg.get("booster", {}))
    if "duty_pumps" in b and str(b["duty_pumps"]).lower() != "auto":
        b["duty_pumps"] = int(b["duty_pumps"])
    curves = [(p.get("name", "pump"), [tuple(x) for x in p["points_lpm_m"]], float(p.get("efficiency", 0.55)))
              for p in b.pop("pumps", [])]
    bi = booster.BoosterInput(curves=curves, **b)
    water = WaterAnalysis.from_dict(cfg["water"]) if cfg.get("water") else None
    treat = protection.Settings(**cfg.get("treatment", {}))
    return Project(cfg.get("name", "building"), net, use, bi, water, treat)


def load(path: str | Path) -> Project:
    with open(path, "rb") as fh:
        return from_dict(tomllib.load(fh))


# ---- report ------------------------------------------------------------------------


def _counts_text(counts: dict[str, int]) -> str:
    return ", ".join(f"{n} {FIXTURES[k].label}" for k, n in counts.items()) or "–"


def render(res: Result) -> str:
    p = res.project
    net = p.net
    total = net.total
    b = res.booster
    lines = [
        f"# Constant-pressure water system — {p.name}",
        "",
        "## Demand (Hunter's method)",
        "",
        f"{_counts_text(total.counts)}.",
        "",
        f"- {total.wsfu:.1f} fixture units ({p.net.occupancy} occupancy)"
        + (", flush-valve curve" if total.has_flush_valves else ", flush-tank curve"),
        f"- **Peak flow {net.peak_lpm:.0f} L/min ({net.peak_lpm / LPM_PER_GPM:.1f} gpm, "
        f"{net.peak_lpm * 0.06:.2f} m³/h)**; daily use {p.use.daily_m3:.2f} m³ "
        f"({p.use.people} people × {p.use.litres_per_person_day:g} L)",
        "",
        "## Pipe network",
        "",
        "| Segment | Fixtures downstream | wsfu | Flow L/min | Size | m/s | Friction bar | Height m | Needs bar | At booster bar | Running bar |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in net.results:
        seg = r.segment
        given = "" if seg.size is None else " (given)"
        need = f"{r.needs_bar:.2f}" if r.needs_bar else "–"
        at_b = f"{r.required_at_booster_bar:.2f}" if r.needs_bar else "–"
        lines.append(
            f"| {seg.name} | {sum(r.downstream.values())} | {r.wsfu:.1f} | {r.flow_lpm:.0f} | {seg.material} {r.size}{given} | "
            f"{r.velocity_m_s:.2f} | {r.friction_bar:.3f} | {r.elevation_m:.1f} | {need} | {at_b} | {res.running_bar(r):.2f} |"
        )
    c = res.critical
    lines += [
        "",
        "Needs: minimum flow pressure of the fixtures at the segment's end. At booster: needs + climb + friction "
        "from the booster. Running: pressure there at the peak flow with the set point below.",
        "",
        "## Set point",
        f"- critical fixtures: **{c.segment.name}** ({_counts_text(c.segment.fixtures)}), {c.elevation_m:.1f} m up",
        f"- {c.needs_bar:.2f} bar minimum + {c.elevation_m * BAR_PER_M:.2f} bar climb + "
        f"{c.path_bar - c.elevation_m * BAR_PER_M:.2f} bar friction = {c.required_at_booster_bar:.2f} bar",
    ]
    if res.treatment_loss_bar:
        lines.append(f"- + {res.treatment_loss_bar:.1f} bar through the treatment after the pumps")
    lines += [
        f"- **Set point {res.set_point_bar:.2f} bar ({res.set_point_bar * 14.5038:.0f} psi)**",
        f"- static pressure with no flow: {res.static_bar_at(net.lowest_m):.2f} bar at the lowest fixtures, "
        f"{res.static_bar_at(net.highest_m):.2f} bar at the highest",
        "",
        "## Booster",
        f"- {booster.pump_count_label(p.booster_input, b.duty_pumps)}: each pump {b.per_pump_lpm:.0f} L/min at "
        f"{b.head_m:.1f} m (suction head {p.booster_input.suction_head_m:+g} m), supply {p.booster_input.supply}; "
        f"hydraulic power {b.hydraulic_kw:.2f} kW per pump",
    ]
    if b.chosen:
        o = b.chosen
        lines.append(
            f"- **{o.name}**" + (f", {o.hp:g} HP" if o.hp else "") + (f", motor {o.motor}" if o.motor else "")
            + f": {o.speed_at_peak:.0%} speed at peak ({o.speed_at_peak * 60:.0f} Hz), "
            + (f"{o.speed_one_fixture:.0%} for one tap, " if o.speed_one_fixture else "")
            + f"shaft {o.shaft_kw:.2f} kW at {o.efficiency:.0%} pump efficiency"
            + (f"; NPSH margin {o.npsh_margin_m:+.1f} m" if o.npsh_margin_m is not None else "")
        )
        if o.drive:
            d = o.drive
            lines.append(f"- drive: **{d.code}** ({d.family}, {d.in_phases}×{d.in_volts} V in, {d.out_phases}×"
                         f"{d.out_volts} V out, up to {d.max_amps:g} A; coordinates up to {d.max_pumps} pumps)"
                         + (" — one per pump" if b.duty_pumps + (1 if p.booster_input.standby else 0) > 1 else ""))
        if b.others:
            lines.append("- also fit: " + "; ".join(
                f"{x.name}" + (f" ({x.hp:g} HP, {x.motor}, {x.speed_at_peak:.0%} at peak"
                               + (f", {x.drive.code}" if x.drive else "") + ")" if x.hp else "") for x in b.others))
    t = b.tank
    if t is not None:
        tank_txt = (f"{t.count} × {t.tank.code} ({t.tank.litres:.0f} L each)" if t.tank else "no catalog tank fits")
        lines += [
            f"- pressure tank: **{tank_txt}**, precharge {t.precharge_bar:.1f} bar ({t.precharge_bar * 14.5:.0f} psi)",
            f"  - stop {t.stop_bar:.2f} bar, restart {t.restart_bar:.2f} bar: each litre of tank gives "
            f"{t.fraction:.3f} L of water (≤ the tank's acceptance factor)",
            f"  - drawdown needed {t.need_l:.1f} L: {t.by_cycles_l:.1f} L so the pump restarts at most "
            f"{p.booster_input.max_starts_per_hour:g} times an hour when water trickles out at its sleep flow "
            f"({p.booster_input.sleep_flow_fraction:.0%} of {b.per_pump_lpm:.0f} L/min), {t.by_rule_l:.1f} L by the "
            f"20 %-of-flow rule → {t.volume_l:.0f} L of tank; worst case with this tank about "
            f"{t.starts_per_hour:.0f} starts an hour",
        ]
    lines += [
        "",
        "## Storage",
        f"- cistern ≥ {res.cistern_l:,.0f} L ({p.use.people} people × {p.use.litres_per_person_day:g} L/day × "
        f"{p.use.storage_days:g} day)",
    ]
    if res.protection:
        lines += [""] + protection.render(res.protection)
    w = res.warnings
    if w:
        lines += ["", "## Warnings"] + [f"- {x}" for x in w]
    return "\n".join(lines)
