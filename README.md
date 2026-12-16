# constpreskit

Design the constant-pressure water system of a building, together with the filtration and softening that make the installation last.

You list the pipe network as a tree of segments and the fixtures each one feeds (water closets, lavatories, showers, flush valves…), and give a water analysis. constpreskit computes the peak flow of every branch, sizes each pipe, finds the critical fixture and the set point, picks pumps, their motor version and the drive for your electrical supply from real catalogs (one or several pumps working together and alternating), sizes the precharged tank that keeps starts and stops in check and the cistern, and proposes the sediment filters, iron filter, softener or neutralizer the water needs to protect valves, water heaters and appliances.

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
constpreskit hotel examples/hotel/hotel_300_rooms.toml --hourly
```

## How it works

### Demand: Hunter's method

Each fixture weighs some water supply fixture units (wsfu), private or public occupancy (typical values of Hunter's method). The load of a branch converts to its probable peak flow through Hunter's probability curves (R. B. Hunter, National Bureau of Standards, 1940): one curve for systems with flush tanks, another, steeper at low loads, as soon as a flush valve is downstream. Because fixtures rarely run together, a branch carries less than the sum of its sub-branches' peaks.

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

The pressure needed at the pumps to serve a fixture group is its minimum flow pressure (typical values: 20 psi for showers and tank water closets, 25 psi for flush valves, 8 psi for taps; all configurable) plus the climb and the friction along its path. The largest sets the booster's set point, plus the pressure lost in any treatment downstream of the pumps. The report gives, for every segment, the pressure needed and the pressure it gets at the peak, and warns when the static pressure on the lowest fixtures goes above 5.5 bar (80 psi): pressure-reducing valves.

### Booster: pumps, drives and pressure tank

Which pumps by sector: **residential and commercial** use LOTUS, PRISMA and KOR submersibles (in the cistern, with their TRUST motor); **industrial** uses TX vertical multistage and KOR submersibles. `sector` defaults to residential for private occupancy and commercial for public.

Pump head = set point − suction head. With n duty pumps (and an optional standby; the drives alternate them) each one carries 1/n of the peak; `duty_pumps = "auto"` tries 1 to 4 and keeps the least installed power. Every catalog pump and every motor version the supply can feed is checked:

- **speed at the peak** by the affinity laws, n²·H₁(Q/n) = H, at most 95 % by default and inside the curve drawn on the datasheet; also the speed for one tap;
- **suction**: TX pumps against their NPSH-required curve with 0.5 m margin (atmospheric pressure from the altitude, vapour pressure from the water temperature); LOTUS and PRISMA prime themselves up to 2 m of lift only;
- **motor load** from the published efficiency curve (TX) or 45 % (LOTUS, PRISMA: no curve published);
- a **drive** whose output matches the motor (phases, volts), whose input matches the supply (a single-phase supply can run a 3 × 230 V motor through a 1-in/3-out drive) and whose current rating covers the motor's full-load current, for this many coordinated pumps.

The smallest motors win, then the least shaft power at the peak.

**Pressure tank.** A constant-pressure system starts and stops the pump every time water is drawn; the tank cushions those starts and stops. Its volume in litres is **30 % of the pump's maximum flow in L/min at the set pressure** (the flow one pump gives at full speed against the set-point head; `tank_factor` changes the 30 %). Boyle's law with absolute pressures gives how much water the tank delivers between the set point and the restart pressure (0.5 bar below by default), with the precharge 0.2 bar below the restart pressure; that fraction must stay under the tank's maximum acceptance factor. The report names the ALTAPRO tank (or how many) and its precharge.

Cistern: people × litres per person × days.

### Catalogs

All from Altamira's public datasheets (the PDFs are not in this repository):

| Catalog | What |
|---|---|
| TX vertical multistage | 167 models, T0.6X to T41X; head curve of every model, efficiency and NPSH-required curves of each series **digitized from the datasheet charts** (vector drawings, axes calibrated from the printed ticks; checked against the tables, median difference about 2 m); motor currents at 3 × 220 V and 3 × 440 V |
| LOTUS (stainless) and PRISMA horizontal multistage | 21 models with their motor versions (1 × 115/127 V, 1 × 220/230 V, 3 × 220/440 V) and currents; head curves digitized from the charts, within about 2 m of the tables |
| KOR submersibles + TRUST motors | same data as wellpump: head and efficiency curves digitized from the charts; three-phase TRUST motor sized at its service-factor current |
| Drives for constant pressure | B-DRIVE A and W (1 or 2 pumps, master-follower), B-DRIVE 440 V (1 or 2), WATER DRIVE (up to 8 pumps, regulates up to 81 m), F-DRIVE (single- and three-phase, 230 / 460 V, up to 8 in COMBO). Solar drives are not used here |
| ALTAPRO precharged tanks | LV 2.8–38 L (150 psi) and XLB / XLT 20–119 gal (125 psi): volume, maximum acceptance factor, pressure rating |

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

## Hotel model (v0.3.0): input for the dynamic simulation

`constpreskit hotel` reads a hotel described floor by floor: room types and
their fixtures, guests per room, common areas (kitchen, laundry, public
restrooms, pool, garden) and pressure zones. It reports, per zone, the fixture
units, Hunter's probable peak and the pressure the booster needs for the zone's
top floor (with a PRV warning when the lowest floor would get too much). From
the usage profiles in `constpreskit.hotel.profiles` (flow, duration and uses
per day of every fixture, hourly shapes with morning and evening peaks) it
gives the expected daily volume and the mean flow of every hour for each
occupancy scenario.

These are averages. In the example hotel (300 rooms, invented) the busiest
hour averages about 170 L/min while Hunter gives several times that per zone,
and the whole building is beyond Hunter's table. Explaining that gap with a
real simulation is the next stage.

## Roadmap

**Next: dynamic simulation of a large hotel, second by second.**

1. **Stochastic demand**: every fixture opens and closes at random from its
   usage profile (Monte Carlo over guests, hours and occupancy); the simulated
   peak per zone is compared with Hunter's curve at 20, 100 and 300+ rooms.
2. **Hydraulic network**: flows and pressures in the whole pipe network of the
   hotel at every time step, loops included (iterative network solver).
3. **Control**: drive PID holding the set point, multi-pump staging and
   alternation, low-flow stop, precharged tank (Boyle) absorbing starts and
   stops; one booster per pressure zone or PRVs.
4. **Results**: starts per hour per pump, run hours and wear balance, pressure
   swings at the critical fixture, energy per day and per year, whether the
   30 % tank prevents short cycling.
5. **Checks**: fixed demand reproduces the static design; tank cycles against
   the Boyle closed form; simulated peaks against Hunter; a year simulated in a
   bounded run time.

Other ideas:

- Read the fixtures and pipe runs from the drawings: count fixture blocks per room in a DXF of the architectural plan, and take segment lengths and heights from the hydraulic plan's polylines.
- Hot-water branch and recirculation loop, with the heater's own pressure loss.
- Pump selection by life-cycle energy, not only motor size, with a daily demand profile.
- Efficiency curves for LOTUS and PRISMA when they are published.
- Local fixture-unit tables (Mexican "unidades mueble") as an option.
- Water hammer check on quick-closing valves.

## Data and privacy

All examples are made up. Catalog data come from the manufacturer's public datasheets; check the current datasheet before buying.

## License

Apache-2.0
