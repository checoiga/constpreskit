"""Constant-pressure booster: pumps on variable frequency drives that hold a set
point at the discharge whatever the demand.

    cistern ──> pump(s) + drive(s) ──> [treatment, if after the booster] ──> network

Set point at the pump discharge = what the critical fixture group needs at the
booster (network.py) + the pressure lost in any treatment downstream of the
pumps. Pump head = set point − suction head (cistern level above the pump inlet).

Which pumps: LOTUS, PRISMA and submersibles (KOR in the cistern) for homes and
commercial buildings; TX vertical multistage for industry, also submersibles.

Pumps: n duty pumps share the peak flow (each on its own drive, coordinated:
B-DRIVE master-follower up to 2, WATER DRIVE up to 8, F-DRIVE COMBO up to 8),
plus an optional standby; the drives alternate them so they wear evenly.
Candidates come from the Altamira catalogs (TX vertical multistage, LOTUS and
PRISMA horizontal multistage) with every motor version that the supply can
feed, or from curves you give. For each the checks are:

* speed needed at the peak by the affinity laws, n²·H₁(Q/n) = H (≤ 95 % by
  default, to keep a margin) and inside the curve drawn on the datasheet;
* suction: TX pumps against their NPSH-required curve (with 0.5 m margin);
  LOTUS and PRISMA prime themselves up to 2 m of lift only;
* motor load from the published efficiency curve (TX) or 45 % (others);
* a drive whose output matches the motor (phases, volts), whose input matches
  the supply and whose current rating covers the motor's full-load current,
  for this many coordinated pumps.

The cheapest workable option in installed power wins (smallest motors × pumps,
then the least shaft power at the peak).

Pressure tank (tanks.py): the pump starts and stops every time water is drawn;
the tank cushions it. Its volume in litres is 30 % of one pump's maximum flow in
L/min at the set pressure (full speed against the set-point head).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from constpreskit.catalogs import altamira_tx, drives, kor, surface, tanks, trust
from constpreskit.hydraulics import pumps
from constpreskit.units import G, LPM_PER_GPM, WATER_DENSITY

BAR_PER_M = WATER_DENSITY * G / 1e5
ONE_FIXTURE_LPM = 1.5 * LPM_PER_GPM  # a lavatory tap
MAX_STATIC_BAR = 5.5  # 80 psi: above this a pressure-reducing valve is required (IPC 604.8)
NPSH_MARGIN_M = 0.5
# Which pumps go where: LOTUS, PRISMA and submersibles for homes and commercial
# buildings; TX vertical multistage for industry; submersibles (KOR in the
# cistern) everywhere.
SECTOR_FAMILIES = {
    "residential": ("lotus", "prisma", "kor"),
    "commercial": ("lotus", "prisma", "kor"),
    "industrial": ("tx", "kor"),
}


@dataclass
class BoosterInput:
    suction_head_m: float = 0.0  # cistern level above the pump inlet (negative: lift)
    duty_pumps: int | str = 1  # or "auto"
    standby: bool = False
    supply: str = "1x230"  # 1x127, 1x230, 3x230 or 3x460
    family: str = "all"  # all (those of the sector), tx, lotus, prisma, kor
    sector: str = "residential"  # residential, commercial or industrial
    efficiency: float = 0.55  # for pumps given as curves
    max_speed_at_peak: float = 0.95
    altitude_m: float = 0.0
    suction_loss_m: float = 0.3
    water_temp_c: float = 25.0
    restart_differential_bar: float = 0.5
    tank_factor: float = 0.30  # tank litres = factor × one pump's maximum L/min at the set pressure
    curves: list[tuple[str, list[tuple[float, float]], float]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.duty_pumps != "auto" and not 1 <= int(self.duty_pumps) <= 8:
            raise ValueError("Duty pumps must be between 1 and 8, or 'auto'")
        if self.supply not in ("1x127", "1x230", "3x230", "3x460"):
            raise ValueError("Supply must be 1x127, 1x230, 3x230 or 3x460")
        if self.family not in ("all", "tx", "lotus", "prisma", "kor"):
            raise ValueError("Pump family must be all, tx, lotus, prisma or kor")
        if self.sector not in SECTOR_FAMILIES:
            raise ValueError("Sector must be residential, commercial or industrial")
        if self.family != "all" and self.family not in SECTOR_FAMILIES[self.sector]:
            raise ValueError(f"{self.family.upper()} pumps are not used for {self.sector} systems "
                             f"(use {', '.join(f.upper() for f in SECTOR_FAMILIES[self.sector])})")

    @property
    def families(self) -> tuple[str, ...]:
        return SECTOR_FAMILIES[self.sector] if self.family == "all" else (self.family,)

    @property
    def supply_phases(self) -> int:
        return int(self.supply[0])

    @property
    def supply_volts(self) -> int:
        return int(self.supply[2:])


@dataclass
class PumpOption:
    name: str
    hp: float | None
    curve: pumps.PumpCurve
    efficiency: float
    speed_at_peak: float | None
    speed_one_fixture: float | None
    shaft_kw: float
    motor_ok: bool
    motor: str = ""  # e.g. "3×230 V, 8.6 A"
    drive: drives.Drive | None = None
    npsh_margin_m: float | None = None
    problems: list[str] = field(default_factory=list)
    submersible: bool = False

    @property
    def workable(self) -> bool:
        return not self.problems


@dataclass
class BoosterDesign:
    peak_lpm: float
    duty_pumps: int
    per_pump_lpm: float
    set_point_bar: float
    head_m: float
    hydraulic_kw: float
    chosen: PumpOption | None
    others: list[PumpOption]
    tank: tanks.TankSizing | None
    warnings: list[str] = field(default_factory=list)
    rejected: int = 0

    @property
    def tank_l(self) -> float:
        return self.tank.volume_l if self.tank else 0.0

    @property
    def tank_precharge_bar(self) -> float:
        return self.tank.precharge_bar if self.tank else 0.0


def speed_for_duty(curve: pumps.PumpCurve, flow_lpm: float, head_bar: float) -> float | None:
    """Speed ratio n with n²·H₁(Q/n) = H; None if full speed is not enough."""
    def head_at(n: float) -> float:
        q1 = flow_lpm / n
        if q1 > curve.max_flow:
            return -1.0
        return n * n * curve.pressure(q1)

    if head_at(1.0) < head_bar:
        return None
    lo, hi = 0.05, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if head_at(mid) >= head_bar:
            hi = mid
        else:
            lo = mid
    return hi


def max_flow_at_head(curve: pumps.PumpCurve, head_bar: float) -> float:
    """Flow at full speed where the curve meets the head (end of the curve if it never drops that low)."""
    if curve.pressure(curve.max_flow) >= head_bar:
        return curve.max_flow
    lo, hi = 0.0, curve.max_flow
    for _ in range(60):
        mid = (lo + hi) / 2
        if curve.pressure(mid) >= head_bar:
            lo = mid
        else:
            hi = mid
    return lo


def _npsh_available(inp: BoosterInput) -> float:
    p_atm = pumps.atmospheric_pressure_bar(inp.altitude_m)
    return pumps.npsh_available_m(p_atm, inp.suction_head_m, inp.suction_loss_m, inp.water_temp_c)


def _candidates(inp: BoosterInput, n_pumps: int):
    """(name, hp, curve, eff_fn, (phases, volts, amps), npshr_fn or None, self_priming)."""
    total = n_pumps + (1 if inp.standby else 0)
    out = []
    if inp.curves:
        for name, pts, eff in inp.curves:
            out.append((name, None, pumps.PumpCurve.from_head(name, pts), (lambda q, e=eff: e), None, None, False))
        return out, total
    fams = inp.families
    if "tx" in fams:
        for m in altamira_tx.models():
            for v in (230, 460):
                if v == 460 and inp.supply_volts != 460:
                    continue
                if v == 230 and inp.supply_volts == 460:
                    continue
                out.append((f"Altamira {m.code}", m.hp, m.curve(), m.efficiency_at, (3, v, m.amps(v)), m.npshr_m,
                            False))
    for m in surface.models():
        if m.series.lower().startswith("lotus") and "lotus" not in fams:
            continue
        if m.series.lower().startswith("prisma") and "prisma" not in fams:
            continue
        for p, v, a in m.versions:
            out.append((f"Altamira {m.code}", m.hp, m.curve(), (lambda q: surface.ASSUMED_EFFICIENCY),
                        (p, v, a), None, True))
    if "kor" in fams:
        # Submersible in the cistern: flooded suction, three-phase TRUST motor (sized at its
        # service-factor current), driven like any other three-phase motor.
        v = 460 if inp.supply_volts == 460 else 230
        for m in kor.models():
            mot = trust.for_pump(m.hp, v)
            if mot is None:
                continue
            out.append((f"Altamira {m.code} + {mot.code}", m.hp, m.curve(), m.efficiency_at, (3, v, mot.amps_sf),
                        None, "submersible"))
    return out, total


def _evaluate(inp: BoosterInput, q: float, head_m: float, n_pumps: int) -> list[PumpOption]:
    head_bar = head_m * BAR_PER_M
    npsha = _npsh_available(inp)
    cands, total = _candidates(inp, n_pumps)
    opts = []
    for name, hp, curve, eff_fn, motor, npshr_fn, self_priming in cands:
        n_peak = speed_for_duty(curve, q, head_bar)
        if n_peak is None or n_peak > inp.max_speed_at_peak:
            continue
        q1 = q / n_peak  # equivalent full-speed flow: stay inside the drawn curve
        if q1 > curve.max_flow:
            continue
        n_one = speed_for_duty(curve, ONE_FIXTURE_LPM, head_bar)
        eta = max(eff_fn(q1), 0.2)
        shaft = WATER_DENSITY * G * q / 60000.0 * head_m / 1000.0 / eta
        motor_ok = hp is None or shaft <= hp * 0.7457 * 1.15
        o = PumpOption(name, hp, curve, eta, n_peak, n_one, shaft, motor_ok)
        if not motor_ok:
            o.problems.append("motor overloaded")
        if npshr_fn is not None:
            o.npsh_margin_m = npsha - npshr_fn(q1) - NPSH_MARGIN_M
            if o.npsh_margin_m < 0:
                o.problems.append(f"NPSH: {npsha:.1f} m available, {npshr_fn(q1):.1f} m required + 0.5")
        if self_priming is True and inp.suction_head_m < -surface.SELF_PRIMING_LIFT_M:
            o.problems.append(f"lift {-inp.suction_head_m:g} m above its 2 m self-priming limit")
        if motor is not None:
            p, v, a = motor
            o.motor = f"{p}×{v} V, {a:g} A"
            ds = drives.select(p, v, a, inp.supply_phases, inp.supply_volts, total, head_m)
            if ds:
                o.drive = ds[0]
            else:
                o.problems.append(f"no drive for {p}×{v} V {a:g} A from {inp.supply} with {total} pumps")
        if self_priming == "submersible":
            o.submersible = True
        opts.append(o)
    return opts


def _rank(o: PumpOption) -> tuple:
    return (o.hp or 0, o.shaft_kw, o.drive.max_amps if o.drive else 0)


def design(peak_lpm: float, set_point_bar: float, inp: BoosterInput) -> BoosterDesign:
    head_m = set_point_bar / BAR_PER_M - inp.suction_head_m
    counts = range(1, 5) if inp.duty_pumps == "auto" else [int(inp.duty_pumps)]
    best = None
    for n in counts:
        q = peak_lpm / n
        opts = _evaluate(inp, q, head_m, n)
        good = sorted([o for o in opts if o.workable], key=_rank)
        if not good:
            if best is None:
                best = (n, q, None, [], len(opts))
            continue
        installed = n * (good[0].hp or 0)
        if best is None or best[2] is None or installed < best[0] * (best[2].hp or 0) - 1e-9:
            best = (n, q, good[0], good[1:4], len(opts) - len(good))
    n, q, chosen, others, rejected = best
    hyd = WATER_DENSITY * G * q / 60000.0 * head_m / 1000.0
    warnings: list[str] = []
    tank = None
    if chosen is None:
        warnings.append(
            f"No pump delivers {q:.0f} L/min at {head_m:.0f} m within {inp.max_speed_at_peak:.0%} speed with a "
            f"drive for a {inp.supply} supply: add duty pumps, change the supply or the family, give other curves "
            "or lower the set point."
        )
    else:
        if chosen.submersible:
            warnings.append("Submersible pump in the cistern: install it in a flow sleeve so water passes the motor "
                            "(0.08 m/s for 4\" motors, 0.16 m/s for 6\"), with the intake above the cistern floor.")
        if chosen.speed_one_fixture is not None and chosen.speed_one_fixture < 0.5:
            warnings.append(
                f"One tap needs only {chosen.speed_one_fixture:.0%} speed: the drive sleeps at low demand and "
                "the pressure tank covers it."
            )
        tank = tanks.size(set_point_bar, inp.restart_differential_bar,
                          max_flow_at_head(chosen.curve, head_m * BAR_PER_M), inp.tank_factor)
        if tank.tank is None:
            warnings.append("No ALTAPRO tank combination up to 4 tanks covers the volume: use a larger tank.")
    return BoosterDesign(peak_lpm, n, q, set_point_bar, head_m, hyd, chosen, others, tank, warnings, rejected)


def pump_count_label(inp: BoosterInput, n: int | None = None) -> str:
    n = n if n is not None else int(inp.duty_pumps)
    total = n + (1 if inp.standby else 0)
    if total == 1:
        return "one pump"
    return f"{n} duty" + (" + 1 standby" if inp.standby else "") + f" ({total} pumps, alternating)"
