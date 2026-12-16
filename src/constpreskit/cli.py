"""constpreskit command line.

    constpreskit report examples/two_storey_house.toml
    constpreskit report examples/office_flush_valves.toml
    constpreskit demand "3 water_closet, 4 lavatory, 3 shower, kitchen_sink, clothes_washer"
    constpreskit demand "16 water_closet_valve, 8 urinal_valve, 16 lavatory" --occupancy public
    constpreskit hotel examples/hotel/hotel_300_rooms.toml
    constpreskit gui            # the same in the browser
"""

from __future__ import annotations

import argparse
import sys

from constpreskit import project
from constpreskit.building.fixtures import FIXTURES, Load, parse_counts
from constpreskit.units import LPM_PER_GPM


def _report(args: argparse.Namespace) -> int:
    res = project.load(args.file).solve()
    print(project.render(res))
    return 0 if res.booster.chosen else 1


def _demand(args: argparse.Namespace) -> int:
    load = Load(parse_counts(args.fixtures), args.occupancy)
    for k, n in load.counts.items():
        f = FIXTURES[k]
        w = f.wsfu_private if args.occupancy == "private" else f.wsfu_public
        print(f"{n:4d} × {f.label:28s} {w:5.1f} wsfu each")
    curve = "flush-valve" if load.has_flush_valves else "flush-tank"
    print(f"Total {load.wsfu:.1f} wsfu → {load.peak_lpm:.0f} L/min ({load.peak_lpm / LPM_PER_GPM:.1f} gpm), {curve} curve")
    return 0


def _hotel(args: argparse.Namespace) -> int:
    from constpreskit.hotel import model

    s = model.summarize(model.load(args.file))
    print(model.render(s))
    if args.hourly:
        for name, hourly in s.hourly_lpm.items():
            print(f"{name}: " + " ".join(f"{h:02d}h {q:.0f}" for h, q in enumerate(hourly)))
    return 0


def _gui(args: argparse.Namespace) -> int:
    from constpreskit.gui import server

    server.run(port=args.port, open_browser=not args.no_browser)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="constpreskit", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    top = parser.add_subparsers(dest="cmd", required=True)
    p = top.add_parser("report", help="network, set point, booster, cistern and water protection from a TOML file")
    p.add_argument("file")
    p.set_defaults(func=_report)
    p = top.add_parser("demand", help="fixture units and Hunter's peak flow for a list of fixtures")
    p.add_argument("fixtures", help='e.g. "3 water_closet, 4 lavatory, 2 shower"')
    p.add_argument("--occupancy", choices=["private", "public"], default="private")
    p.set_defaults(func=_demand)
    p = top.add_parser("hotel", help="hotel model: zones, fixture units, Hunter, expected daily and hourly demand")
    p.add_argument("file")
    p.add_argument("--hourly", action="store_true", help="also print the mean flow of every hour")
    p.set_defaults(func=_hotel)
    p = top.add_parser("gui", help="open the calculator in the browser")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p.set_defaults(func=_gui)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
