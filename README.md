# constpreskit

Design the constant-pressure water system of a building, together with the filtration and softening that make the installation last.

You list the pipe network as a tree of segments and the fixtures each one feeds (water closets, lavatories, showers, flush valves…), and give a water analysis. constpreskit computes the peak flow of every branch, sizes each pipe, finds the critical fixture and the set point, picks pumps on variable frequency drives from a real catalog, sizes the pressure tank and the cistern, and proposes the sediment filters, iron filter, softener or neutralizer the water needs to protect valves, water heaters and appliances.

Python 3.11+, standard library only. A local web interface runs in the browser; nothing leaves the computer. All examples use made-up data.

## Install

```
python -m pip install .
constpreskit gui            # or: python -m constpreskit.cli gui
```

Tests: `python -m pip install ".[dev]"` then `pytest -q`.

## Command line

```
constpreskit report examples/two_storey_house.toml
constpreskit report examples/office_flush_valves.toml
constpreskit demand "3 water_closet, 4 lavatory, 3 shower, kitchen_sink, clothes_washer"
constpreskit demand "16 water_closet_valve, 8 urinal_valve, 16 lavatory" --occupancy public
```

## How it works

### Demand: Hunter's method

Each fixture weighs some water supply fixture units (wsfu), private or public occupancy (IPC Appendix E, Table E103.3(2)). The load of a branch converts to its probable peak flow through Hunter's curves (Table E103.3(3)): one curve for systems with flush tanks, another, steeper at low loads, as soon as a flush valve is downstream. Because fixtures rarely run together, a branch carries less than the sum of its sub-branches' peaks.

Fixtures: `water_closet`, `water_closet_valve`, `urinal_valve`, `lavatory`, `shower`, `bathtub`, `kitchen_sink`, `dishwasher`, `clothes_washer`, `laundry_sink`, `service_sink`, `hose_bibb`. Write them as `"2 lavatory, shower, water_closet"` or as a table.

### Pipe network

The network is a tree: every segment starts where its parent ends, the first ones at the pumps.

```toml
[[segments]]
name = "riser"
parent = "main"
length_m = 4
rise_m = 3.2                 # climbs 3.2 m

[[segments]]
name = "master bath"
parent = "riser"
length_m = 9
rise_m = 1.8                 # up to the shower head
material = "pvc"             # pvc, cpvc, pex, copper, galvanized
size = '3/4"'                # optional: leave it out and constpreskit sizes it
fixtures = "water_closet, 2 lavatory, shower"
```

For each segment: downstream load → peak flow → the smallest nominal size that keeps the velocity at or below 2 m/s (or the size given) → Hazen-Williams friction on the length plus 30 % for fittings.

### Set point and critical fixture

The pressure needed at the pumps to serve a fixture group is its minimum flow pressure (IPC Table 604.3: 20 psi for showers and tank water closets, 25 psi for flush valves, 8 psi for taps) plus the climb and the friction along its path. The largest sets the booster's set point, plus the pressure lost in any treatment downstream of the pumps. The report gives, for every segment, the pressure needed and the pressure it gets at the peak, and warns when the static pressure on the lowest fixtures goes above 5.5 bar (80 psi): pressure-reducing valves.

### Booster

Pump head = set point − suction head. With n duty pumps (and an optional standby, alternating) each one carries 1/n of the peak. Every Altamira TX vertical multistage model (public datasheet, 167 models) whose range covers that flow is checked with the affinity laws: the speed it needs at the peak (≤ 95 % by default, to keep a margin), the speed for one tap, and the motor load. The smallest motor wins. You can give your own pump curves instead.

Pressure tank: at least 20 % of one pump's rated flow (litres per L/min), precharged to about 70 % of the set point, as drive manuals recommend; the drive sleeps at very low demand and the tank holds the pressure. Cistern: people × litres per person × days.

### Protection of the installation

From the water analysis (ions in mg/L, pH, temperature, silica, turbidity):

| Step | When |
|---|---|
| Sediment cartridges 50 → 20 µm | always |
| Multimedia filter | turbidity > 5 NTU or suspended solids > 10 mg/L |
| Catalytic iron/manganese filter | Fe > 0.3 mg/L or Mn > 0.05 mg/L (stains, fouls resin) |
| Softener with blending valve | hardness above 120 mg/L as CaCO₃, or Langelier index at the heater temperature above +0.5 |
| Neutralizing (calcite) filter | corrosive water (LSI < −0.5, pH < 7) not being softened |

- The Langelier index is computed cold and at the water heater's temperature (60 °C by default): carbonate that stays dissolved in the cistern scales in the heater.
- The softener blends hard water back to a residual hardness (50 mg/L as CaCO₃ by default): fully soft water is aggressive to metals, and the resin gets smaller. Resin, regeneration interval and salt come from the hardness load; the resin also grows to keep the service flow under 40 bed volumes per hour.
- The report gives an upper bound of the scale a water heater could collect per year, before and after.
- **Where the equipment goes.** After the pumps it must pass the peak flow and its pressure loss adds to the set point. On the cistern's fill line it works at a steady flow (daily volume ÷ fill hours): much smaller tanks and no loss on the booster. The report sizes both and says what the fill line would need.

This is protection of the installation, not drinking-water treatment.

## Roadmap

- Read the fixtures and pipe runs from the drawings: count fixture blocks per room in a DXF of the architectural plan, and take segment lengths and heights from the hydraulic plan's polylines.
- Hot-water branch and recirculation loop, with the heater's own pressure loss.
- Pump selection by life-cycle energy, not only motor size, with a daily demand profile.
- Local fixture-unit tables (Mexican "unidades mueble") as an option.
- Water hammer check on quick-closing valves.

## Data and privacy

All examples are made up. Pump data come from the manufacturer's public datasheet; check the current datasheet before buying.

## License

Apache-2.0
