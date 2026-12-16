"""Constant-pressure drives (VFDs with a pressure sensor) from Altamira's public
datasheets. Solar drives are in wellpump, not here.

* B-DRIVE A (air-cooled, wall mount) and B-DRIVE W (water-cooled, in line):
  one pump, or two coordinated pumps in MASTER-FOLLOWER mode (one drive each).
* B-DRIVE 440 V (three-phase): one or two coordinated pumps.
* WATER DRIVE (water-cooled booster): one pump, or a multi-pump system of up
  to 8 pumps; it regulates 2.8–81 m (122 m maximum).
* F-DRIVE (air-cooled): one pump per drive, up to 8 drives in COMBO mode; each
  can also switch two fixed-speed (DOL) pumps.

A drive fits a pump when its output matches the motor (phases and volts), its
input matches the supply and its maximum pump current covers the motor's
full-load current.
"""

from __future__ import annotations

from dataclasses import dataclass

# (code, family, input phases, input V, output phases, output V, max pump A, max pumps coordinated)
DRIVES = [
    ("B-DRIVEAMM12/230", "B-DRIVE A", 1, 230, 1, 230, 12, 2),
    ("B-DRIVEAMT10/230", "B-DRIVE A", 1, 230, 3, 230, 10, 2),
    ("B-DRIVEWMM12/230", "B-DRIVE W", 1, 230, 1, 230, 12, 2),
    ("B-DRIVEWMT10/230", "B-DRIVE W", 1, 230, 3, 230, 10, 2),
    ("BDRIVEWM14A127/230", "B-DRIVE W", 1, 127, 1, 127, 14, 2),
    ("B-DRIVEATT25/440", "B-DRIVE 440", 3, 460, 3, 460, 25, 2),
    ("B-DRIVEATT32/440", "B-DRIVE 440", 3, 460, 3, 460, 32, 2),
    ("W-DRIVEB2M2M/08", "WATER DRIVE", 1, 230, 1, 230, 8, 8),
    ("W-DRIVEB2M2T/10", "WATER DRIVE", 1, 230, 3, 230, 10, 8),
    ("FDRIVE2397-M/MT", "F-DRIVE", 1, 230, 1, 230, 9, 8),
    ("FDRIVE2397-M/MT", "F-DRIVE", 1, 230, 3, 230, 7, 8),
    ("FDRIVE23911-M/MT", "F-DRIVE", 1, 230, 1, 230, 9, 8),
    ("FDRIVE23911-M/MT", "F-DRIVE", 1, 230, 3, 230, 11, 8),
    ("FDRIVE2318-M/T", "F-DRIVE", 1, 230, 3, 230, 18, 8),
    ("FDRIVE2325-M/T", "F-DRIVE", 1, 230, 3, 230, 25, 8),
] + [
    (f"FDRIVE23{a}-TT", "F-DRIVE", 3, 230, 3, 230, a, 8) for a in (18, 25, 30, 38, 48, 65, 75, 85, 118, 158, 185, 215, 268)
] + [
    (f"FDRIVE46{a:02d}-TT", "F-DRIVE", 3, 460, 3, 460, a, 8) for a in (9, 14, 18, 25, 30, 38, 48, 65, 75, 85, 118, 158, 185,
                                                                       215, 268)
]
FAMILY_ORDER = ["B-DRIVE A", "B-DRIVE W", "B-DRIVE 440", "WATER DRIVE", "F-DRIVE"]
WATER_DRIVE_MAX_SET_M = 81.0


@dataclass(frozen=True)
class Drive:
    code: str
    family: str
    in_phases: int
    in_volts: int
    out_phases: int
    out_volts: int
    max_amps: float
    max_pumps: int


def _band(v: int) -> int:
    return 120 if v < 180 else (230 if v < 300 else 460)


def drives() -> list[Drive]:
    return [Drive(*d) for d in DRIVES]


def select(motor_phases: int, motor_volts: int, motor_amps: float, supply_phases: int, supply_volts: int,
           pumps: int = 1, set_head_m: float = 0.0) -> list[Drive]:
    """Drives that can run this motor from this supply, for this many coordinated pumps,
    smallest rating first, then in family order (simplest first)."""
    out = []
    for d in drives():
        if d.out_phases != motor_phases or _band(d.out_volts) != _band(motor_volts):
            continue
        if _band(d.in_volts) != _band(supply_volts):
            continue
        if d.in_phases > supply_phases:  # a single-phase drive also runs from one phase of a 3-phase supply
            continue
        if d.max_amps < motor_amps or d.max_pumps < pumps:
            continue
        if d.family == "WATER DRIVE" and set_head_m > WATER_DRIVE_MAX_SET_M:
            continue
        out.append(d)
    out.sort(key=lambda d: (d.max_amps, FAMILY_ORDER.index(d.family)))
    return out
