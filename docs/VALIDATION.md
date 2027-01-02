# Backend verification — 2026-10-25

## Separation physics (2026-12-31)

These checks compare equations and conservation laws. No multi-stage flight record was used.

**RocketPy equations of motion.** `Flight.u_dot_generalized` in RocketPy 1.13.0 measures
the center of mass from the wrong side of the dry-mass point while propellant is aboard.
For the two-stage test design at 3° incidence it gave −20.75 rad/s² where Euler's equations
give −17.33 rad/s². Both agree once the propellant is gone. UARC corrects this for single-
and multi-stage flights in `app/simulation/flight_dynamics.py`; with propellant, spin and
air loads the result now matches to 2 × 10⁻⁶. The flights below were calculated again: the
standard deviation of the apogee error went from 9.2% to 9.0% and the largest error from
−18.5% to −16.6%. The recovery and motor-fit audits were repeated on 2027-01-03.

**Mass.** For computed and measured mass properties, two and three stages, the mass, first
moment and inertia of the separated bodies equal those of the joined body to 1 × 10⁻⁹.

**Tether.** `tests/test_tether_physics.py` compares:

| Check | Agreement |
| --- | --- |
| Peak tension, stretch and impulse of a damped spring, ζ = 0.05–0.8 | 0.5%, 0.5%, 2% |
| Linear and angular momentum of two tumbling stages with offset cords | 10⁻⁵ m/s, 0.01% |
| Energy without damping; with damping it never increases | 0.01% |
| Two cords in a chain below a canopy against the weight they carry | 1% |
| Snatch below a canopy against a separate DOP853 solution | 0.5% |
| Peak tension at tolerances 10⁻⁶ and 10⁻¹⁰ | 0.3% |

They found two errors, now fixed: the reported impulse of a damped cord included a false
ramp before it became taut, and a cord turned a fueled stage about a mirrored center of
mass.

**Ejection charge.** `tests/test_ejection.py` compares the closed-bay pressure with the
ideal gas law and the exit speed with the work of an adiabatic expansion (1%).

## Published student rocket flights (2026-12-29)

Eleven rockets from the MIT-licensed examples of
[RocketPy](https://github.com/RocketPy-Team/RocketPy) were flown through UARC's
engine. The airframe, masses, motor, rail and parachutes are the teams' own; the
weather is ERA5 except where noted. Drag comes from `transonic_v1`, not from the
team. The data is not bundled. With a clone of that repository, reproduce the
[audit](validation/team_flights_audit.json) from `backend/`:

```bash
uv run python scripts/validate_team_flights.py --rocketpy ../../RocketPy --output ../docs/validation/team_flights_audit.json
```

| Rocket | Max Mach | Altimeter apogee, m | UARC reading, m | Error | Error with team drag | Apogee time error, s | 90% range, m | Converted height, m |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Andromeda | 1.01 | 3443 | 3658 | +6.2% | +0.3% | −0.4 | 3422–4278 | 3609 ✓ |
| Astra | 0.91 | 3250 | 3028 | −6.8% | −10.9% | −0.5 | 2773–3629 | 3418 ✓ |
| Cavour | 0.91 | 2789 | 2707 | −2.9% | −3.1% | −1.6 | 2463–3249 | 2911 ✓ |
| Erebus | 0.86 | 3020 | 2632 | −12.9% | −12.0% | −1.4 | 2384–3140 | 3128 ✓ |
| Genesis | 0.84 | 2916 | 2698 | −7.5% | −0.1% | −1.1 | 2457–3236 | 3056 ✓ |
| Halcyon | 0.81 | 3450 | 3064 | −11.2% | −10.8% | −3.1 | 2752–3712 | 3612 ✓ |
| Lince | 0.98 | 3587 | 3559 | −0.8% | −12.4% | +0.3 | 3279–4191 | 3760 ✓ |
| Juno III | 0.72 | 3213 | 2652 | −17.5% | −11.8% | −1.3 | 2450–3305 | 3494 ✗ |
| Prometheus | 0.95 | 3904 | 3657 | −6.3% | – | −1.0 | 3326–4376 | 4117 ✓ |
| NDRT 2020 | 0.54 | 1317 | 1456 | +10.6% | +0.3% | +0.7 | 1227–1639 | 1294 ✓ |
| Bella Lui | 0.25 | 459 | 459 | +0.1% | +0.2% | −0.1 | 384–528 | 460 ✓ |

**Calculated again on 2027-01-03.** The v0.14.1 code still reproduced its stored table
exactly, so every change comes from later corrections: the fin wave drag uses the aspect
ratio of a whole wing, base drag during the burn leaves out the nozzle, and boattails
steeper than 10° count as separated, as in the app: NDRT 2020 (10.7°), Bella Lui (11.9°)
and, only just, Juno III (10.01°). The mean absolute error went from 8.1% to 7.5%. NDRT
2020 improved from +14.7% to +10.6%, while Juno III went from −16.6% to −17.5%. The app
itself does not accept every one of these airframes, for example a tube behind a boattail,
so the script builds their drag geometry without the app's shape checks.

**Apogee.** The signed error averages −4.5% with a standard deviation of 8.3%.
The mean absolute percentage error is 7.5%, with 7 of 11 flights within ±10%.
On the ten flights with team drag data, the mean absolute percentage error is
7.7% with `transonic_v1` and 6.2% with team drag. See the
[v0.7.1 assessment in Korean](SIMULATION_ASSESSMENT_KO.md) for the time step check. Juno III
uses a student-built motor, and its error stays at −11.8% with the team's drag, so drag
alone does not explain it. The notebook results of the seven EuRoC teams are reproduced within 12 m.

**Altimeters.** Official heights are barometric. An altimeter assumes the standard
atmosphere and reads low on a warm day: Prometheus logged 3904 m against 4133 m from
satellite navigation, Juno III 3190 m against 3369 m. The comparison therefore uses the
height the altimeter would show (`apogee_barometric_agl_m`). The conversion gives
5234 m for Hedy's logged pressures, and its altimeter showed 5230 m.

**Fin construction.** The teams do not publish fin sections or finish. The nominal case
is a 3 mm rounded fin with production paint, fixed before the first run. A streamlined
section with smooth paint gives +5.9% on average, a 4 mm square section with rough
paint −17.0%. Enter the real section: it matters more than any other input here.

**Uncertainty.** Sixty Monte Carlo trials per rocket used standard deviations of
15% drag, 5% thrust, 1% mass, 1° rail angle and 2 m/s for each wind component.
The audit converts each altimeter record to a height estimate by multiplying it
by the nominal flight's ratio of geometric to barometric apogee. Ten of eleven
estimates fall within the 5th–95th percentile range. The spreads were chosen
after seeing the errors above. Coverage on new flights remains untested.

**Apogee time.** Counted from the moment the rocket passes 1% of its apogee, UARC
reaches apogee 3.1 s early to 0.7 s late, 0.9 s early on average. Do not use a predicted
time as the only parachute trigger. An earlier version of this section gave 4.8 s early
to 0.8 s late: it read the Juno III log in feet although it is in metres, and took one
corrupt last row as the apogee. The apogee errors do not use that log and did not change.

**Recovery.** The [recovery audit](validation/recovery_audit.json) separates
inferred touchdown from truncated tracks. Earlier figures of 2,100 m for Halcyon
and 937 m for Juno III compared airborne fixes with simulated touchdown. Both
tracks end in descent. Their new scores compare horizontal positions at the
last common height. Genesis has an inferred touchdown about 188 m from the
nominal simulation. A separate Prometheus run uses an archived sounding instead
of the still-air approximation used for its climb. The ground station sensitivity,
prefix-only replay and joint coverage checks are in the
[recovery report](RECOVERY_VALIDATION_KO.md). Two inferred touchdowns cannot
establish the coverage of a predicted landing region.

**Not covered.** Static margin has no flight measurement here. Air brakes (Camoes), a
liquid engine without a thrust time base (Hedy) and rockets without a log (Valetudo,
Defiance) were left out. Prometheus used the standard atmosphere scaled to its logged
pressure and heights, without wind. Its air temperature therefore comes from the same
flight log as its apogee, so that flight is not a fully independent check.

## Drag and thrust fitted to a flight record (2026-12-29)

A flight with a [record](FLIGHT_ANALYSIS.md#comparing-with-a-flight-record) yields one
drag and one thrust multiplier. The [audit](validation/calibration_audit.json) uses the
same eleven flights:

```bash
uv run python scripts/validate_calibration.py --rocketpy ../../RocketPy --output ../docs/validation/calibration_audit.json
```

| Rocket | Drag × | Thrust × | Apogee error before | After | After, from the first 60% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Andromeda | 0.98 ± 0.05 | 0.91 ± 0.02 | +6.4% | −0.2% | −1.2% |
| Astra | 0.94 ± 0.06 | 1.04 ± 0.02 | −6.8% | +0.4% | +0.9% |
| Cavour | 0.92 ± 0.08 | 0.98 ± 0.03 | −2.8% | −1.2% | −5.2% |
| Erebus | 0.92 ± 0.04 | 1.09 ± 0.02 | −12.3% | −0.1% | +0.9% |
| Genesis | 1.04 ± 0.05 | 1.08 ± 0.02 | −7.5% | 0.0% | +0.4% |
| Halcyon | 0.84 ± 0.06 | 1.05 ± 0.02 | −11.7% | +0.2% | +0.2% |
| Lince | 1.11 ± 0.05 | 1.07 ± 0.02 | −0.8% | +0.1% | +1.6% |
| Juno III | 0.98 ± 0.10 | 1.11 ± 0.02 | −16.9% | −0.5% | +0.8% |
| Prometheus | 1.02 ± 0.07 | 1.07 ± 0.02 | −6.1% | 0.0% | +1.8% |
| NDRT 2020 | 0.87 ± 0.07 | 0.92 ± 0.01 | +10.3% | −0.1% | −1.1% |
| Bella Lui | 0.94 ± 0.13 | 0.99 ± 0.01 | +0.1% | −0.2% | −1.0% |

**Why two multipliers.** In a trial that the audit does not include, a drag multiplier
alone was set to match each apogee. For the ten flights except Juno III it ranged from
0.67 to 1.55, because it also absorbed thrust and mass errors. With both, drag stays between 0.84 and 1.11 and thrust between 0.91
and 1.11. The thrust multiplier is not a motor measurement: it includes mass and launch
angle errors.

**Prediction inside a flight.** "After" is a fit, not a prediction. The last column uses
only the first 60% of the climb time and predicts the apogee. Its error has a mean of
−0.2% and a standard deviation of 2.0%, against −4.4% and 8.1% before. By then the rocket
has already covered most of the height, so this checks the coast, not the next flight.

**The next flight.** No published rocket here has two usable flights. Sixty invented
pairs stand in: the rocket keeps its own errors (15% drag, 4% thrust, 1% mass), and
each flight adds 3% thrust, 2 m/s wind and 1° rail angle. The first flight is fitted from
a noisy altimeter log and the second is predicted:

| Prediction of the second apogee | Mean error | Standard deviation |
| --- | ---: | ---: |
| No fit | +0.1% | 10.3% |
| Drag multiplier only | −1.1% | 8.0% |
| Both multipliers | −0.9% | 6.0% |

The true drag was within two reported deviations in 57 of 60 cases. The result depends on
these assumed errors, and both flights come from the same equations of motion as the fit.
A real second flight remains the test that is missing.

**Slow or short flights.** Bella Lui (459 m) leaves the drag multiplier 14% uncertain, close
to the 15% it starts with, and Juno III 10%. Above 10% UARC warns that the flight does
not show the drag.

## SU2 wall layers and turbulence models (2026-12-28)

The [paired calculations](SU2_BODY_VALIDATION_KO.md) use SU2 8.6.0 and
Gmsh 5.0.0. Compare total drag with [NACA RM L53I01](https://ntrs.nasa.gov/citations/19930087913)
and local edge pressure with [NACA TN 3372](https://ntrs.nasa.gov/citations/19930084618).
The [audit](validation/su2_layers_audit.json) records the control grids,
SA and SST diagnostics and the failed 3D reference for configuration A at
Mach 1.05. The [reproduction script](../backend/scripts/validate_su2_layers.py)
compares only matched points. No test measures the complete disk force.

The [mesh and pressure tests](../backend/tests/test_su2_body.py) cover
connectivity, normal spacing, signed disk integration, both turbulence
histories and rejection of inconsistent saved data. The optional
[solver test](../backend/tests/test_su2.py) saves a layered SST table and
reruns flight without access to the solver or the mesh folder.

## Angle of attack drag (2026-12-28)

Windows x64, Python 3.13.18 and RocketPy 1.13.0. The
[incidence tests](../backend/tests/test_incidence_drag.py) check the
[axial multiplier](AERODYNAMICS.md#angle-of-attack-in-flight), mixed wind
directions, manual data, old run inputs and the actual axial force on
both sides of rail exit. Zero-angle callbacks reproduce the existing
powered and coasting coefficients exactly. The
[SU2 tests](../backend/tests/test_su2.py) cover both stored total drag and
pressure plus local friction. These are numerical regressions. They do
not measure accuracy against flight data.

For a separate comparison against tag `v0.5.0` (`a0bdc0e`), set inclination
to 90°, heading to 0°, the maximum time step to 0.01 s and stop at apogee.
Use a custom atmosphere with zero wind and set the test environment's
`earth_rotation_vector` to zero to suppress lateral Coriolis motion.
Every time, position, velocity, quaternion and angular rate sample before
the apogee event matched exactly across all three models. The final
interpolated event can bracket a reversal of the airflow.

| Baseline | Identical ascent samples | Absolute apogee difference |
| --- | ---: | ---: |
| [design.json](../examples/design.json) with `subsonic_v1` | 416 | 2.65 × 10⁻¹¹ m |
| [rocket.uarc](../examples/rocket.uarc) with `compressible_v1` | 419 | 1.61 × 10⁻¹¹ m |
| [rocket.step](../examples/rocket.step) with a saved SU2 8.6.0 table (17,331 cells, Mach 0.1, 0.3, 0.5) | 419 | 4.77 × 10⁻¹² m |

With normal Earth rotation and a constant 2 m/s eastward wind, the
subsonic example left the rail at 0.317200 s. At the first free-flight
sample (0.318085 s), incidence was 12.3446°. At the same Mach and Reynolds
number, `Cd0 = 0.587902` and `CA = −Fz/(q A_ref) = 0.731837` (+24.48%).
The apogee decreased from 57.980 to 57.964 m above ground. The coefficient
change is instantaneous and specific to the axial force.

The desktop starter uses synthetic constants with the correction enabled.
At the same wind and launch angles its first off-rail sample gave
`CA = 0.49791` from `Cd0 = 0.4`. At 1.209 s, during coast, the smaller
1.23° incidence gave `CA = 0.50224` from `Cd0 = 0.5`.

As a compatibility check, selecting `off` and serializing then reloading
each of the three configurations reproduced the full `v0.5.0` state arrays
exactly, including apogee, in both calm air and the 2 m/s wind with normal
Earth rotation.

## Subsonic SU2 result warnings (2026-12-28)

On Windows x64, the [report tests](../backend/tests/test_su2.py) check a
constant-diameter body and a body with both a transition and a boattail.
Subsonic and mixed tables each produce one subsonic warning. Tables starting
at Mach 1 or higher omit it. The separate boattail warning still depends on
geometry. CLI, desktop bridge and reopened design reports agree.
The [rendering test](../frontend/scripts/su2-results.test.mjs) checks that the
warning appears above the table with or without a loaded preview.

The three live mesh, SU2 and flight tests passed with Gmsh 5.0.0 and SU2 8.6.0.
Gmsh reported some ill-shaped tetrahedra in preview meshes. These tests check
execution and replay. The warning percentages come from the existing
[free-flight comparison](AERODYNAMICS.md#5-boattailed-bodies--naca-rm-l53i01).

## Boattails and transitions in SU2 (2026-12-27)

- **Convergence:** all 36 solves of [validate_su2_boattail.py](../backend/scripts/validate_su2_boattail.py)
  met the unchanged criteria. A failed Mach number is retried once with smaller,
  fixed time steps; this recovered a transition-plus-boattail body at Mach 1.05.
- **SU2 against NACA RM L53I01:** boattail savings are overestimated in every case
  and subsonic totals are 25–87% high on `fine` meshes. See
  [the tables and causes](AERODYNAMICS.md#5-boattailed-bodies--naca-rm-l53i01) and
  [the retained results](validation/su2_boattail_audit.json).
- **`subsonic_v1` against the same tests:** six bodies match within `±0.017` Cd with
  no change to the equations; a regression test pins the comparison.
- **Regression:** constant-diameter meshes were byte-identical before and after the
  change for the example rocket (Gmsh 5.0.0, `square` and `double_wedge` fins).

## On-demand SU2 installation (2026-12-26)

On Windows without SU2, `uarc-data su2-rocket` downloaded and verified the
official SU2 8.6.0 archive into an empty data directory, meshed
`examples/rocket.step` and converged at Mach 0.3 and 0.8. Hermetic tests cover
corrupt, truncated, oversized and offline downloads, cancellation and repair of a
damaged executable. The Linux and macOS archives were checked for layout and
digests only; they were not run.

## CAD assembly and extended STEP recognition (2026-12-26)

- **Off-axis mass:** the airframe tensor and RocketPy's dry tensor (with an axial
  motor) match an independent 3×3 parallel-axis sum. In a no-wind vertical launch
  the nose turns toward the heavy side, with equal and opposite rates for
  mirrored offsets.
- **Per-solid materials and joints:** a 1:3 density pair moves only the CG;
  chained joints reproduce the flight inputs of directly entered positions.
- **Interference:** coaxial, contained and box overlaps match analytic volumes
  after the tolerance shrink; flush faces and a 0.05 mm overlap are not reported,
  0.2 mm is. This verifies synthetic primitives, not large CAD assemblies.
- **STEP recognition:** generated boattail, transition, airfoil, compound-bevel
  and tapered-fin solids, split and fused, are recovered with material-volume
  differences of at most 0.2%. Steps and one-sided bevels are rejected. No STEP
  file from an external CAD tool has been tested.
- **Drag:** tests check the documented boattail and shoulder equations. The later
  comparison above covers boattails; shoulders remain unvalidated.

## High-speed transonic and supersonic SU2 CFD upgrade and literature validation (2026-12-25)

Windows x64, Python 3.13.18, RocketPy 1.13.0, `cadquery-ocp-novtk` 8.0.1.1.0,
Gmsh 4.15.2 and SU2 8.6.0 (`SU2_v8.6.0_win64-omp`). Auditing the initial
whole-rocket SU2 pipeline across `Mach 0.30–2.50` exposed three physical and
numerical gaps: failed convergence at `Mach 0.60, 0.95, 2.50`, negligible
coarse-tetrahedral laminar wall shear (`Cd_viscous = 0.00026`, underpredicting
subsonic total drag by `−16.8%`), and blunt `square`-plate fin bow shocks
overpredicting supersonic wave drag by `+18.8%` to `+56.6%`.

`su2_rans_sa_v1` now recognizes and meshes 3D `square`, `double_wedge`, and
`hexagonal` fin cross-sections (with nose-apex, forebody, fin, and near-wake
grading), stabilizes transonic/supersonic Roe + Venkatakrishnan + adaptive-CFL
solves (`ENTROPY_FIX_COEFF= 0.05`, `CONV_STARTITER= 550`, `CONV_CAUCHY_EPS= 3E-5`
for `M ≥ 0.5`), extracts converged 3D pressure drag from `forces_breakdown.dat`,
and combines it with NACA-793 / Barrowman compressible turbulent skin friction
evaluated dynamically at local flight-altitude `Re_D(t)` inside `Su2Function`
(preserving backward compatibility for legacy `.uarc` files with `surfaces=[]`).

Executing [validate_su2_highspeed.py](../backend/scripts/validate_su2_highspeed.py)
converged all **85/85** live 3D RANS-SA runs across `Mach 0.05–3.00` and saved
[validation/su2_highspeed_audit.json](validation/su2_highspeed_audit.json):

- **Canonical conical + double-wedge rocket (`examples/rocket.uarc`):** agrees
  with `compressible_v1` within `−10.07%` to `+6.39%` from `Mach 0.30` to `3.00`
  (`−2.30%` at `M = 0.60`, `−6.74%` at `M = 1.05`, `±2.80%` at `M = 1.50–2.00`),
  with `standard` (`40,471` cells) vs `fine` (`89,040` cells) grid differences of
  `+1.00%` (`M = 1.05`), `+1.54%` (`M = 1.50`), and `+2.96%` (`M = 2.50`).
- **[NACA RM A53D02](https://ntrs.nasa.gov/citations/19930087740) free-flight model (`D = 6.35 mm`,
  `L/D = 10`, tangent-ogive nose, 4 cruciform 4%-thick fins, `Mach 0.60–2.91`):**
  the STEP models use [approximate fin sections](AERODYNAMICS.md#transonic-and-supersonic-validation-audit-2026-12-25).
  Import automatically detected `hexagonal` vs `square` fins.
  Transonic/supersonic `Cd0` differed from the free-flight measurements by `−1.63%`
  (`M = 1.06`), `−7.39%` (`M = 1.32`), `−4.07%` (`M = 1.58`), `−11.14%`
  (`M = 2.30`), and `−9.33%` (`M = 2.91`), while reproducing Fig. 17's blunt
  vs beveled fin leading-edge wave-drag increment (`+0.0272` vs `+0.035` at
  `M = 2.30`; `+0.0223` vs `+0.020` at `M = 2.91`). Subsonic differences
  (`+10.5%` to `+14.3%`) reflect documented laminar flow (`Re_L < Re_T ≈ 1.6×10⁶`)
  on the 2.5-inch tunnel model versus UARC's fully turbulent model.
- **NACA RM L53K17 & RM A52H28 fineness-3 noses (`Re_L ≈ 10⁷`, `M = 0.80–1.96`):**
  isolated forebody surface-pressure integration reproduced the transonic
  wave-drag ordering `Von Kármán (0.1058) < LV-Haack (0.1062) < Ogive (0.1173) <
  Parabolic (0.1190) << Conical (0.1461)` at `M = 1.05` and kept `Von Kármán`
  lowest through `M = 1.44`; unstructured bow-tip smearing on infinite-slope
  Haack tips at `M = 1.96` (`+0.0064` above `conical`) is disclosed in
  [AERODYNAMICS.md](AERODYNAMICS.md).
- **RASAero II (`LOC/Precision Caliber ISP`) & NASA TN D-4013/4014 (`ARCAS-Long`):**
  matched RASAero II subsonic `CP` to `0.06%` (`46.28 in` vs `46.25 in`) and
  tracked supersonic `ARCAS-Long` RASAero II Power-Off `Cd0` within `−4.01%` to
  `−9.00%` across `M = 1.05, 1.80, 2.30, 2.96`, with explicit disclosures for
  unmodeled rail guides, fin-anchor brackets, aft boattail, exhaust plume,
  natural transition, and non-zero angle of attack.

The Windows x64 regression suite ran 362 backend tests (`344` passed, `0`
failed, `18` POSIX or local-firmware-bench skips), including all 18 live and
hermetic [STEP](../backend/tests/test_step_rocket.py) and
[SU2](../backend/tests/test_su2.py) tests with Open CASCADE, Gmsh and SU2
enabled, plus all 90 frontend tests, Ruff lint/format, Prettier, Biome,
TypeScript, DTO regeneration and the production Vite bundle.

## Whole-rocket STEP to SU2 CFD and 6-DOF flight simulation (2026-12-24)

Windows x64, Python 3.13.18, RocketPy 1.13.0, `cadquery-ocp-novtk` 8.0.1.1.0,
Gmsh 4.15.2 and SU2 8.6.0 (`SU2_v8.6.0_win64-omp`), based on `43f95dc`.
[STEP recognition](STEP_ROCKET_KO.md) converts closed multi-solid or fused
airframes into editable cylindrical tubes, a fitted nose cone and radial fin
sets; the optional local Gmsh/SU2 pipeline generates a `1/(2n)` symmetry-sector
3D tetrahedral mesh, solves zero-incidence 3D RANS-SA whole-airframe drag across
2–16 ascending Mach numbers (`0.05–3`), checks 60-iteration Cauchy/residual
convergence, and serializes `su2_drag` (`su2_rans_sa_v1`) into `.uarc` and
spawned flight workers so replaying flights requires no CAD or CFD runtime.

On [examples/rocket.step](../examples/rocket.step) (`919ceda0...7ce12`) with
[examples/design.json](../examples/design.json), `uarc-data su2-rocket` built
the standard 1/8-sector mesh (`4,583` nodes, `17,331` cells, `min_sicn`
`0.00202`) and converged all four default Mach points (`0.05, 0.1, 0.3, 0.5`)
to `Cd = 0.71434, 0.51970, 0.36292, 0.33946` (`701, 701, 451, 451` iterations;
`log10 RMS(rho)` `-7.32` to `-6.55`), retaining RocketPy `CP = 0.1678–0.1664 m`
and `C_Lalpha = 17.473–17.853 /rad`. Running `uarc --simulate ... --design`
(`run_id = 2855ed6836e547c0b99a760652bea258`) reached `59.1806 m` AGL apogee
(`30.0030 m/s` peak speed) and landed at `12.5420 s` after parachute deployment
at `3.99 s` (compared with `59.4810 m` AGL and `12.5946 s` using
`compressible_v1`).

A native Windows Edge WebView2 UI acceptance run (`--check-ui`) imported
`examples/rocket.step`, started a preview solve, polled `su2_status()`,
cancelled the active subprocess cleanly without submitting a run, then ran
**SU2 해석 후 비행 실행** end to end, verified the `su2_rans_sa_v1` CP table,
2D SVG CP marker, live WebGL 2 3D rendering (`752×592`), persistent design save
and reload with matching `step_airframe` and `su2_drag` SHA-256 digests, and
normal process shutdown.

The backend suite ran 359 tests (`341` passed, `0` failed, `18` platform or
local-firmware-bench skips), including all 15 [STEP](../backend/tests/test_step_rocket.py)
and [SU2](../backend/tests/test_su2.py) tests with live Open CASCADE, Gmsh and
SU2 enabled. Without those optional tools, the 8 live CAD/CFD cases skip
cleanly while hermetic schema, moldline, history, geometry-hash invalidation,
Monte Carlo drag-scaling and trajectory tests still execute. All 90 frontend
tests, Ruff lint/format, Prettier, Biome, TypeScript, DTO synchronization,
`workspace_check` and the production Vite build passed. Unstructured tetrahedral
meshes without prism boundary layers, plume modeling or wind-tunnel/flight data
remain preliminary engineering CFD rather than physical drag validation.

## Virtual hardware and library manager (2026-12-22)

The [virtual hardware run](VIRTUAL_HARDWARE_KO.md) verified four Arduino
archives, downloaded Adafruit BusIO from a GitHub tag, and imported its ZIP
locally. In a separate Windows WebView2 data directory the desktop UI
installed the four packages, searched for MPU9250 and installed the GitHub
tag. A standalone C++17 check exercised actual I²C and SPI driver calls,
disconnection and recovery, and two in-memory UARTs.

The 146-case offline comparison used identical driver archives for the
original and candidate. The candidate passed all 37 fixed-input cases and
accepted one command within 250 ms after apogee in all 20 seeded draws.
Landing, PC response and original configuration checks still failed.
Register quantization also changed numerical fields in two reference
replays of the original. Windows passed 314 backend and 86 frontend tests,
with seven platform-specific backend skips.

## P0 follow-up on the PC candidate (2026-12-22)

The [revised offline candidate](AVIONICS_P0_KO.md) passed all 37 scripted
cases. The simulated receiver retained a separate receipt during controller
reboots. The candidate detected and recovered from both frozen sensor
streams when injected individually. It accepted one command per flight
within 0–250 ms after apogee in all 40 draws across seeds 42 and 314159.
The original accepted 11 of those commands before apogee. Both builds
retained the early emergency response to simultaneous loss of both sensors.

Both comparisons (146 cases and 136 cases, including repeated scenarios)
finished with unmet criteria. Firmware landing, host deadlines and source
configuration isolation remain open. Windows regression tests passed 304
cases with seven platform-specific skips. The external checkout and physical
hardware were unchanged.

## Offline avionics comparison (2026-12-22)

The [PC-only verification suite](AVIONICS_OFFLINE_KO.md) completed 73 cases
per build. Neither build met all selected checks. The unmodified controller
passed 20 of 37 scripted cases and reproduced the four earlier recordings
across 7,064 ticks. The experimental copy passed 35 scripted cases. It still
accepted a second recovery command after loss or corruption of a checkpoint.
Both variants ended the enabled flights in DEPLOYED and missed PC response
deadlines. Three of the candidate's 20 seeded trials commanded recovery
before simulated apogee. The criteria are provisional.

Both variants used the same revised sensor sampling at burnout and during
fixed-attitude descent. Under this model the nominal EKF height RMSE was
26.84 m for the original and 2.91 m for the candidate. These values describe
the simulated flight. The binary and CSV paths also matched across 599 ticks
from 300 synthetic SD v6 records using the original conversion tool.
The Windows regression run passed 299 tests with seven platform-specific
skips. Physical equipment and the external firmware checkout were unchanged.

## Radio telemetry (2026-12-22)

The [radio CLI](RADIO_TELEMETRY.md) replayed the nominal control CSV from
the [200 Hz bench](#avionics-bench-2026-12-20). The six examples emitted
426 simulated packets after warmup. All six passed receive decoding without
loss injection. These are software observations. The example service times
and loss rates describe synthetic channels.

| Profile | Sampling interval | Simulated receive count |
| --- | ---: | ---: |
| SX1262 and SX1276, each | 200 ms | 63 |
| Transparent UART and RYLR998, each | 500 ms | 25 |
| XBee 3 PRO 802.15.4 and Zigbee, each | 100 ms | 125 |

With a 32-byte LoRa packet, 125 kHz bandwidth and 4/5 coding rate, the model
gave 71.936 ms airtime at SF7 and 1,810.432 ms at SF12. Keeping the 200 ms
period at SF12 skipped 56 of 63 opportunities. A separate Zigbee simulation
with loss probability 0.10 and seed 42 dropped 15 of 125 packets.

The native integration and an additional paced run with a mocked XBee port
matched the earlier control CSV across all 2,885 ticks except timing columns.
The paced test delayed the third serial write by 230 ms and disconnected
the port at frame ID 10. It logged seven successful mock statuses, two busy
ticks, one failure and 115 skipped offline samples. The recovery command
remained at 4.000 s. The paced test missed 25 deadlines and retained the
known IMU health failure. The downlink tests do not certify real-time operation.

Both ESP32-S3 USB/SPI application images built with RadioLib 7.4.0. Each
binary contained the intended chip identity. No flight controller was linked.
Windows exposed only Bluetooth serial ports. There was no physical transmission,
range test or confirmation of reception over RF. The backend suite passed 279
tests with seven platform-specific skips. A subsequent targeted run passed
all 14 [radio tests](../backend/tests/test_radio.py), including incremental
JSON Lines capture with a mock serial connection.

## USB board builds (2026-12-22)

The [isolated USB bench](AVIONICS_BENCH.md#isolated-usb-boards) compiled all
four targets on Windows x64 with PlatformIO Core 6.2.0 and `--board all`.
The same 40 original `ESP32S3_FLIGHT_SINGLE` files matched the controller
source identifier in the [native runs](#avionics-bench-2026-12-20).
All four ELF files contained the control step and the expected USB greeting.

| Target | Container | File bytes | Artifact inspection |
| --- | --- | ---: | --- |
| ESP32-S3 DevKitC-1 | BIN | 281,712 | Image magic and board identity |
| Teensy 4.1 | Intel HEX | 112,397 | Record lengths, checksums, EOF and board identity |
| Teensy 4.0 | Intel HEX | 109,517 | Record lengths, checksums, EOF and board identity |
| Raspberry Pi Pico | UF2 | 204,800 | Block order, RP2040 family, flash addresses, binary payload and board identity |

Each decoded image contained exactly its expected model and source greeting.
The four file hashes and sizes matched `bench.json`. The Mbed build emitted
three ignored-qualifier warnings from the RP2040 SDK's `addressmap.h`.
The [transport tests](../backend/tests/test_avionics.py) cover all board
identities, DTR selection, mismatched boards and revisions, and the legacy
ESP32-S3 pairing. The PC checks use a mocked serial port and a native
executable. Windows exposed only Bluetooth ports. There was no hardware
upload, USB round trip, board timing measurement or dual-board test.
The Windows suite passed 266 backend tests including all 14 avionics tests
with seven platform-specific skips. Ruff lint and formatting checks passed.

## Avionics bench (2026-12-20)

**The 200 Hz closed-loop verification did not pass.** All three native
runs completed. Each had a gap in the IMU health flag. The nominal and
inhibited cases also missed the 5 ms response deadline.

The [bench](AVIONICS_BENCH.md) used a clean `ESP32S3_FLIGHT_SINGLE`
checkout at `995cddd7ff0acc1f74cc411bc277a79dd0653728`.
All 40 staged files matched the originals byte for byte. The native executable
and ESP32-S3 test image contain the source subset identifier
`098b52c5a4d0a92abe1dcf43ef57fb7ef3f0167b8f6a086d9552b2d6d3b2ed1e`.
The ESP32-S3 image compiled with PlatformIO's espressif32 6.12.0 platform.
Only Bluetooth serial ports were present. No board was opened or flashed.

### Paced native results

Windows x64, Python 3.13.18, RocketPy 1.13.0, `OPENBLAS_NUM_THREADS=1`
and `OMP_NUM_THREADS=1`. The synthetic [design](../examples/design.json)
used a flat 120 m local terrain grid and [sensor settings](../examples/avionics-sensors.json)
with seed 42. The short case changed the payload component from 1.00 to
1.58 kg. The inhibited case kept the nominal design with `--unarmed`.
Each measured run includes 400 stationary ticks followed by the entire
simulated trajectory. Times and counts describe individual runs.

| Case | Accepted command | Offset from peak | Cycles | Responses >5 ms | p99 / max response (ms) | Max controller (ms) | IMU flag off in flight |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nominal | Timer at 4.000 s | +22.5 ms | 2,885 | 9 | 2.045 / 12.787 | 0.597 | 775 |
| Short | Vertical velocity at 3.240 s | +393.6 ms | 1,679 | 0 | 1.582 / 4.467 | 0.246 | 701 |
| Inhibited | None | — | 1,899 | 6 | 2.185 / 6.791 | 0.472 | 863 |

Both enabled runs recorded one accepted command and one matching simulated
recovery event. The inhibited run stayed SAFE. No flight tick was omitted or
repeated. No controller step or request round trip exceeded 5 ms. In the
nominal run all nine missed deadlines had already elapsed before transmission.
Replaying the 2,885 nominal input packets from memory without the physics
solver reproduced every response field except the measured duration, with
five missed deadlines and a 7.465 ms maximum response. The host also missed
deadlines in isolation. These timings cannot predict a flight board's scheduler.

### Sensor diagnostics

- At 1.000 s the solver produced a one-tick acceleration spike at motor
  burnout. The nominal Z input was −67.51 g before limiting and −16 g
  at the simulated MPU driver. All runs clipped once. The physical origin of
  the simulated spike has not been established.
- The nominal run had 540 samples below 0.03 g. In `sensors.cpp` the fault
  counter rises on a rejected sample, falls by one on a valid sample and
  saturates at 255. The IMU health bit clears at a count of five. Replaying
  this counter with the low-acceleration test reproduced every reported
  health bit in all three traces. In the nominal case the flag was off
  from 1.480 through 5.350 s. The barometer health bit stayed set in flight.
- At the nominal simulated peak of 58.58 m AGL the nearest reading was
  57.67 m from the barometer and −2.86 m from the log-only EKF. A separate
  stationary probe supplied 101,325 Pa, (0, 0, 1) g and zero angular rate for
  400 warmup ticks and one further second after virtual launch. The barometric
  velocity stayed at zero. EKF velocity reached −1.96 m/s at 0.1 s and
  −12.29 m/s at 1 s. Check the axis and gravity conventions in
  `quaternionFromStaticAccel()` and `verticalAccelerationMps2()` before
  interpreting the EKF. The firmware uses barometric velocity for the
  velocity-based recovery decision. Its TVC service has no control loop.

The [adapter tests](../backend/tests/test_avionics.py) exercise packet
validation, USB identification, per-axis limits, late responses, the
controlled trajectory and both virtual interlock states. They check the
adapter's behavior, including how it reports failures. Real sensor, servo,
USB transport and onboard timing tests remain open.

The final Windows run passed 262 backend tests, including all ten bench
tests with the native executable enabled. Seven platform-specific tests
were skipped. All 85 frontend tests, Ruff checks and the offline lockfile
check passed. Separate corrupt-CRC and out-of-order probes both stopped the
native adapter. The catalogue now covers 15 channels across ten models.

## Sensor presets and manual overrides (2026-12-19)

The Windows source build passed 252 backend tests with seven Unix-only
skips and all 85 frontend tests. [Sensor tests](../backend/tests/test_sensor_presets.py)
check 12 channel configurations, SI conversions, invalid combinations,
registered source links and design round trips. Tests compare simulated
samples at 100 and 200 Hz against the same seeded noise draws with known
amplitude and signed bias.

The WebView2 check selected each model, edited and restored pressure noise,
detached the pressure preset and checked that the mount position survived.
The saved run retained a custom accelerometer Z density and gyroscope Y bias.
Running [the preset input](../examples/sensor-presets.json) and its resolved
portable design produced byte-identical 2,485-row sensor CSVs on a synthetic
flight. These tests cover the software model. Device calibration, filter
timing and hardware comparisons remain open.

## Monte Carlo and passive sensor replay (2026-12-19)

Local source check on Windows x64, Python 3.13.18 and RocketPy 1.13.0, using
the working tree based on `e54774ef8d5d569c6daace9eab8412578cbdd7be`.
The backend suite ran 254 tests with 247 passes, zero failures and seven
Unix-only skips. All 82 frontend tests passed. Ruff, Biome, TypeScript,
generated DTO comparison and the production build passed. The Windows
checkout used separate locked development environments and LF normalization
of the copied package manifest for the formatter check.

The native WebView2 check selected three sensors, changed the sample count,
ran the synthetic design on a local terrain grid and displayed four landing
points, distribution rows and all three CSV controls. The app closed normally
and the saved summary reopened. The [headless example](FLIGHT_ANALYSIS.md)
completed all 20 trials. Replaying its settings in a portable design produced
byte-identical telemetry, sensor and trial CSVs on this machine.

These checks cover the source build and synthetic cases. Hardware calibration,
club firmware, other OS targets and packaged release artifacts remain unverified
for this change.

## Release-integrated final archive acceptance option (2026-10-30)

Release UARC now has a Boolean `desktop_acceptance` input, enabled by default.
After native packaging, each supported OS runs the same `smoke_desktop.py`
scenario as the standalone acceptance workflow against its final release
archive. The archive is uploaded only after successful verification. The
publish job still requires successful prepare/build jobs, so any required
acceptance failure blocks GitHub publication and the downstream PyPI job.
No rebuild occurs between archive verification and publication.

Disabling the input skips only the complete archive scenario. Existing source,
worker/file, fresh-wheel and native-webview checks remain required. The skip is
visible as a warning and job summary, and the published notes explicitly say
whether archive acceptance passed or was skipped. Full-scenario diagnostics
are retained on failure when available under `release-acceptance-<target>`;
these do not match the publish job's `desktop-*` archive download pattern.
The standalone workflow remains available without a version change or release.

Local verification passed all 12 desktop-acceptance and eight release tests,
Ruff lint/format, Biome and TypeScript. YAML checks confirmed the default-on
Boolean input, required-job dependencies, unchanged baseline checks and
archive/test/upload order. A shell harness with mocked external tools tested
six OS-branch success/failure outcomes, both published-note selections, the
skip summary and temporary-note cleanup. Those branch tests ran on Linux and
did not execute real Git/GitHub publication. The new release integration has
not yet run on GitHub Actions; no version bump or release was performed here.

## Supported desktop matrix reduced to three platforms (2026-10-30)

The user chose to exclude Intel Mac from official support after the native
WebGL failures below and the lack of a capable Intel verification environment.
This supersedes the earlier decision to retain native Intel 3D as a required
target. Supported platforms are now Windows x64, Linux x64 and macOS Apple
Silicon (arm64).

Both acceptance and release matrices remove Intel Mac; the Rosetta job and
Intel-only diagnostics/archive transfer are removed as well. The original
WebGL pixel-readback, shipping UI, 3D, normal-exit and persistence checks remain
required on every supported acceptance target. Release wheel/native GUI and
worker/file checks also remain required for all three targets.

The shared release target list contains only the three supported platforms.
Publication requires those three native archives, the wheel and the sdist;
unexpected files, including a retired Intel archive, are rejected. Documentation
and the PyPI/release descriptions state the new support scope. No version bump,
release publication or deletion of existing release assets is part of this change.
Earlier Intel/Rosetta records below remain historical evidence for their commits.

All eight release regressions passed locally, including exact five-distribution
checksum contents, rejection of Intel platform/archive publication, partial and
empty release-set rejection, archive permissions/links and no-overwrite behavior.
Ruff lint/format, Biome and TypeScript passed. Both workflow YAML matrices match
the shared release target list; comparison with the previous YAML confirms that
all remaining checks are unchanged. Bash syntax, workflow Prettier and whitespace
checks passed. Changed documentation lines satisfy Prettier; unrelated existing
table formatting is preserved. The updated three-platform workflow has not yet
run on GitHub Actions.

## Intel archive passes Rosetta; native Intel 3D remains required (2026-10-30)

[Run 41005476809](https://github.com/amuileum07/UARC/actions/runs/41005476809)
at `eee10ed` passed prepare, Windows, Linux, Mac arm64 and the added Rosetta job.
The [Rosetta job](https://github.com/amuileum07/UARC/actions/runs/41005476809/job/123901361247)
downloaded the archive built by the native Intel job and verified its exclusively
`x86_64` launcher, the arm64 host and translated execution. It did not rebuild
the application. The independent WebGL 2 probe read back `[255, 0, 0, 255]`.
Both actual UI launches rendered the rocket and terrain through `Apple GPU`,
with antialiasing disabled and Cesium samples equal to one. Their run ID
`08cd477906f64e0b8ef68460da81ec30` and complete result summaries matched.
All three UI processes closed normally and completed simulation-job cleanup.

The [native Intel job](https://github.com/amuileum07/UARC/actions/runs/41005476809/job/123899781734)
again built the archive and passed the relocated CLI checks, then failed before
the shipping UI loaded: the independent context was lost with error `37442`.
Its model and graphics diagnostics again showed `Macmini6,2` and a 64 MB Apple
Paravirtualized Graphics Device. This comparison confirms x64 archive execution
and rendering on the Apple GPU stack; it does not establish physical Intel GPU
compatibility or locate the failing native driver operation.

The user explicitly retained the native Intel 3D requirement. No check was
skipped, made optional or reclassified as success. The overall run therefore
remains failed, and native Intel UI/3D acceptance remains unmet. A capable Intel
graphics environment is needed to complete that requirement. An OS-label change
alone is not a verified fix: maintainers also reproduced the related virtual-GPU
fault on `macos-26-intel` in
[runner-images issue 14836](https://github.com/actions/runner-images/issues/14836).
The native WebKit limitation is separately documented in
[WebKit bug 278277](https://bugs.webkit.org/show_bug.cgi?id=278277).

Downloaded reports/logs are under `/tmp/uarc-run41005476809`. Direct assertions
confirmed the real pixel, both 3D reports, identical saved results and normal
shutdown, and the native Intel pre-frontend failure. This turn changes only
verification documentation; the workflow, application and release remain
unchanged.

## Native Intel WebKit fails before the application UI (2026-10-30)

[Run 41002063900](https://github.com/amuileum07/UARC/actions/runs/41002063900)
at `f2358a5` passed prepare and the complete Windows, Linux and Mac arm64 jobs.
The [Intel job](https://github.com/amuileum07/UARC/actions/runs/41002063900/job/123889108036)
built its archive and passed the relocated CLI/worker/file checks. Its independent
WebGL 2 probe then failed with `context_lost=true` and error `37442`
(`0x9242`, `CONTEXT_LOST_WEBGL`), before the shipping frontend, Three.js or Cesium
loaded. Single-sample rendering did not resolve this native graphics failure.
The process closed normally and completed simulation-job cleanup.

Read-only diagnostics identified `Macmini6,2`, an Apple Paravirtualized Graphics
Device with 64 MB VRAM, image `20260824.0482.1` and macOS 15.7.9. The model and
virtual GPU match the environment in
[WebKit bug 278277](https://bugs.webkit.org/show_bug.cgi?id=278277), which
documents an Intel hosted-runner WebGL limitation and is closed as WONTFIX.
This supports changing the graphics verification environment; it does not show
that every physical Intel Mac has the same limitation.

The user has no Intel Mac available for a physical-GPU check. The workflow now
uploads the native Intel archive before its GUI check and adds a separate
Apple Silicon/Rosetta job using that exact archive, without rebuilding it.
The job requires an arm64 host, a translated x64 process and an exclusively
`x86_64` launcher identified by `lipo`. It reuses the complete archive, WebGL
pixel-readback, shipping UI, 3D, normal-close and saved-result/relaunch checks.
It runs even if the native Intel job fails, and uploads separate diagnostics.

The original Intel 3D check remains required and still fails the workflow when
its context is unusable. Rosetta checks x64 code against the Apple GPU stack;
it cannot establish compatibility with physical Intel GPUs. This new job has
not yet run on GitHub Actions. No release, version bump or publishing is part
of this change.

Local verification passed all 12 desktop-acceptance unit tests, Ruff lint/format,
Biome and TypeScript. YAML parsing, Bash syntax, artifact handoff and five
mocked Rosetta-prerequisite cases passed, including rejection of the wrong host,
untranslated execution and non-x64 launchers, with temporary-file cleanup.
The workflow passed Prettier and the diff passed whitespace checks. Changed
documentation lines need no Prettier fixes; existing table-alignment warnings
were left untouched. These checks validate wiring, not native Rosetta execution.

## Intel Mac: avoid MSAA before the first GPU fault (2026-10-30)

[Run 40997785694](https://github.com/amuileum07/UARC/actions/runs/40997785694)
at `872f053` passed prepare and the complete Windows, Linux and Mac arm64 jobs.
This confirms the Linux native-close changes in the hosted Xvfb environment.
Intel Mac alone failed: both the initial and non-MSAA retry contexts were
already lost during creation. The process then closed normally, with job cleanup
logged, instead of waiting for the old GUI deadline.

The Intel job used image `20260824.0482.1` and macOS 15.7.9. That exact image is
covered by [runner-images issue 14836](https://github.com/actions/runner-images/issues/14836),
where maintainers reproduced virtual-GPU hangs/wrong results with MSAA. The
report notes that subsequent requests can remain broken after a fault. UARC
still requested MSAA before its fallback, and Cesium separately defaulted to
4x scene MSAA. This is a supported hypothesis for this run, not a driver-level
diagnosis of UARC's VM.

Both engines now avoid MSAA from the outset: shared canvas attributes disable
antialiasing, and Cesium scene samples are explicitly one. No user-agent or CPU
heuristic is used. The rocket helper no longer requests an MSAA context before
retrying. Live contexts, shader capabilities, real 3D frames and normal process
exit remain mandatory. Reports include the actual canvas attributes and scene
sample count; Intel CI also logs bounded, read-only model/graphics diagnostics.

The change affects edge smoothing, not simulation inputs/results or geometry.
It must still be confirmed on a new Intel Mac job. A 2D fallback or an absent
WebGL context cannot pass the acceptance check.

There is also a related Intel-hosted WebKit limitation in
[WebKit bug 278277](https://bugs.webkit.org/show_bug.cgi?id=278277); the current
[Playwright Modernizr tests](https://github.com/microsoft/playwright/blob/main/tests/library/modernizr.spec.ts)
exclude Intel macOS WebKit WebGL cases with that reference. Those reports do not
prove UARC's exact driver failure or imply all physical Intel Macs lack WebGL.
The harness therefore now runs an independent, library-free native WebGL 2
triangle/pixel-readback probe before loading the application UI, in separate
test data. If that also fails, the failure predates UARC's frontend and needs a
GPU-capable Intel environment, rather than further guessed renderer changes.
The probe and the original full frontend checks are all required.

Locally, a new Linux bundle/archive containing the single-sample settings passed
the complete Xvfb scenario. The independent probe read back `[255, 0, 0, 255]`;
both app launches reported `antialias=false` for both engines and Cesium samples
equal to one, with identical saved results for run
`647b23bf6f3c41e0a472c5cb170cb297`. All three native processes exited normally.
Diagnostics are under `/tmp/uarc-run40997785694-preflight`. All 48 frontend/driver
tests and 12 focused Python acceptance tests passed, as did Ruff lint/format,
Biome (both external JavaScript probes included), TypeScript, the frontend build,
Prettier checks and YAML/diff validation. Intel native acceptance remains
unverified until the updated workflow runs.

## Desktop acceptance: remaining close and WebGL failures (2026-10-30)

[Run 40994359625](https://github.com/amuileum07/UARC/actions/runs/40994359625)
at `73b9a55` completed prepare and all four native builds/archives. Windows and
Mac arm64 passed the entire archive/UI/normal-relaunch scenario. Their reports
identified SwiftShader and Apple GPU respectively, with identical stored flight
results after relaunch.

Linux produced successful first and reopened UI reports, including both WebGL 2
canvases, but the reopened process failed to exit within 180 seconds. The job
correctly failed despite its successful report. Logs contained repeated
DMA-BUF acquisition/null-texture failures and Qt's warning about Mesa software
rasterization. The CI compositor now uses software bitmaps while preserving
WebGL through llvmpipe. The Promise callback also requests native close from a
separate thread, allowing Qt's WebChannel callback to return before page
destruction. Debug logs now identify the native-loop and job-cleanup boundaries;
the old report alone did not locate the operation that blocked.

Mac Intel passed input edit/save/load and failed during Three.js initialization:
WebKit returned null for `getShaderPrecisionFormat`, before the first rendered
rocket canvas. Initialization now checks the actual context/shader capabilities,
releases an unusable context, and retries once without MSAA. If both attempts
fail, the app keeps its 2D fallback and the strict 3D acceptance check still
fails. This is a bounded recovery attempt, not confirmation that the hosted
Intel GPU supports the scenario. The next native run must establish that.

Focused regressions cover closing outside the Promise callback thread, report
publication before close, lost contexts, null precision results, failed retries
and ordinary multisampled initialization. The full backend suite passed 222
tests with five Windows-only tests skipped on Linux; frontend/driver tests
passed all 48 cases. Ruff, Biome, TypeScript and the production frontend build
passed.

A fresh Linux bundle containing these application changes was built and
archived as `UARC-v0.1.1-linux-x86_64.tar.gz`. The complete archive scenario
passed on both the desktop display and Xvfb at 1280x1024x24, using the updated
CI compositor flags. Xvfb was unpacked under `/tmp/uarc-xvfb-runtime`; no system
package was installed. Both Xvfb launches reported real llvmpipe WebGL 2
rendering, matching flight results for run `2aa50118d0f940678b07eca04f779a50`,
and normal exit. Their logs reached both `Native webview event loop stopped`
and `Simulation jobs closed`, without the earlier DMA-BUF/null-texture failures.
Diagnostics are under `/tmp/uarc-run40994359625-xvfb`. Hosted native verification
of the new code, especially the Intel Mac recovery path, remains pending.

## First desktop acceptance matrix failures (2026-10-30)

[Run 40991469565](https://github.com/amuileum07/UARC/actions/runs/40991469565)
at `32211e9` passed prepare, all four native builds, final archive creation and
the relocated CLI worker/file checks. All four jobs then failed the new UI
acceptance step:

- Windows stopped before launching the GUI: printing the Korean extraction path
  raised `UnicodeEncodeError` on the parent runner's cp1252 stdout. The child
  UTF-8 setting does not change its parent's stream. Launcher logs now use ASCII
  path escapes; a regression runs `run_ui` with a strict cp1252 output stream.
- Ubuntu reached design edit/save/load but failed to create WebGL 2 contexts.
  Chromium reported `WebGL2 blocklisted` for Mesa llvmpipe. The Xvfb CI step now
  explicitly selects Mesa software rendering and ignores that GPU blocklist;
  both rendered 3D canvases and a live context remain required.
- Mac arm64 timed out waiting for the JSON editor; Intel timed out waiting for
  the edited mass. The app header can mount before Dockview initializes, and
  synthetic DOM input can precede React's state commit. The script now waits for
  an existing/selected dock tab and React's committed textarea value, and yields
  browser action tasks. These races are covered by focused JavaScript tests.

The native reports confirm that both Mac frontends loaded with a working bridge.
They no longer reproduce the earlier missing-document/startup timeout. Native
acceptance of these changes still needs a new workflow run; a repaired test
harness is not evidence that later steps passed on Windows or either Mac.

Locally, the final script passed the complete existing Linux archive check with
the same software-rendering settings: both canvases reported
`ANGLE (Mesa, llvmpipe (LLVM 15.0.7 256 bits), OpenGL 4.5)`. Both normal GUI
launches succeeded and loaded the identical result for run
`b78bb1d4ab7e495ba5984154e8069744`. This included the explicit React input-commit
wait. The archive's application code/assets were unchanged; this follow-up only
changes the external acceptance harness, tests and CI environment.

All 11 focused Python acceptance tests and all 44 frontend/driver tests passed.
Ruff lint/format, Biome (including the full UI-check JavaScript), TypeScript,
the new test's Prettier check and YAML/diff checks passed. A new manual dispatch
on the updated commit is required; rerunning the old run retains its old SHA.

## Final desktop archive and shipping UI acceptance (2026-10-30)

The separate `Desktop acceptance` workflow builds all four native targets and
checks the final extracted archive, production frontend, normal close and
relaunch. It has read-only permissions and no release/version/publishing steps.
The release workflow and its existing gates are unchanged.

Locally, a fresh Linux PyInstaller bundle was archived with the release script,
extracted under `UARC 설치 한글 .../압축 해제 폴더/UARC`, and executed outside the
checkout. The relocated CLI passed preview, worker flights, compressed NetCDF4
weather, history, CSV, saved designs, OpenRocket import, cancellation and reaping.
The actual shipped frontend then passed both launches:

- Change payload mass from 1.00 to 1.05 kg through the JSON editor and validator.
- Rename/save two designs and load the first through the project explorer.
- Render the rocket with a live WebGL 2 context, click simulate, and display
  metrics, the result chart and a rendered local-terrain 3D trajectory.
- Close through the native window API and exit successfully, then repeat startup
  with the same data and load the original design and completed run through UI.

Both reports were successful and had identical summaries for run
`912ec15e2077423ebc2c703c2f1e14a5`. A read-only database inspection confirmed two
designs and one run. No forced process cleanup was needed. The local machine
lacked `xvfb`, so this run used its desktop display; the workflow installs `xvfb`
on the Linux runner.

Frontend lint/types, all 42 frontend tests and production build passed. The
backend full suite passed 218 tests with five Windows-only cases skipped on
Linux; the final acceptance harness tests are checked separately. Ruff and diff
checks passed. Reports/logs are retained locally under
`/tmp/uarc-acceptance-checks-20261030` and the workflow uploads per-target
diagnostics even on failure.

The new workflow has not yet run on GitHub Actions. This does not confirm the
new GUI scenario on Windows, either Mac architecture, or the hosted Linux
display. GPU image quality, online providers, native dialogs and missing-runtime
behavior on clean VMs remain outside this automated scenario.

## Mac test-fixture path follow-up (2026-10-30)

[Run 40913631718](https://github.com/amuileum07/UARC/actions/runs/40913631718)
at `2e1853c` completed the full Windows and Linux jobs successfully. Both Mac
jobs failed in the focused unit checks before building or running the GUI.
The deadline test mocked `Popen` but supplied a nonexistent `fake-uarc` command;
Darwin's preceding `shutil.which()` check therefore raised `FileNotFoundError`.
The early-exit/logging fixture had the same latent omission. Both were reproduced
locally by selecting the Darwin code path.

Both fixtures now supply the real `sys.executable` path while keeping process
creation mocked. Each exercises the Linux, Windows and Darwin branches, requiring
the intended timeout/early-exit result and an actual call to the mocked launcher.
Application/runtime code and command validation are unchanged.

The GUI portability, GUI-report and focused URL tests passed 14 cases locally;
the native Windows file-lock case was skipped on Linux. Ruff lint/format and
diff checks passed. These branch checks repair the Mac unit-test gate; native
Mac GUI acceptance remains unverified until the next workflow run reaches it.

## Windows process tree and Cocoa URL follow-up (2026-10-30)

[Run 40900576819](https://github.com/amuileum07/UARC/actions/runs/40900576819)
at `18e9748` built all four executables and passed every frozen worker/file check,
including both Mac architectures. Linux completed its whole job. Windows passed
the installed GUI/browser/bridge/save checks, then failed temporary-directory
cleanup with WinError 32 on `.owner.lock`. Both Mac jobs still received no
committed GUI report, despite Cocoa's `loaded` message. Publication was skipped.

The Windows harness terminated the installed console launcher instead of its
complete process tree. A Python child can retain the application's owner lock.
Cleanup now uses `taskkill /PID <this test's pid> /T /F` before waiting and deleting
temporary data. It does not select unrelated processes by image name, and an
unsuccessful tree termination remains a test failure. A native Windows regression
starts a real Python launcher/child pair, proves the child has locked a file,
then requires tree cleanup to release it. It is skipped on Linux and runs in
the Windows matrix job.

Tracing pywebview's actual window initialization reproduced a resolved Cocoa URL
containing raw `검증 page.html`. The pinned Cocoa backend quotes only spaces before
passing it to NSURL. A synchronous public `initialized` handler now percent-encodes
Unicode/spaces before navigation, preserving IPv6/query/fragment delimiters and
existing escapes. Tests exercise real Window initialization and real encoded
Korean-file HTTP retrieval, including the Mac WSGI substitute. Mac matrix tests
also log whether Foundation accepts the raw Unicode URL and assert that it
accepts the encoded URL. The earlier logs did not identify the actual loaded
document, so this remains a native acceptance issue pending another Mac run.
Debug output now records the URL/title/document/bridge state and the probe's
current JavaScript stage, allowing a navigation error page to be identified.

The focused launcher/URL checks run on every native matrix OS before packaging.
The full Linux suite completed 216 tests in 90.249 s: 211 passed and five
Windows-only tests skipped (four Tk GUI tests plus the new native file-lock
regression). Ruff lint/format, workflow parsing and diff checks passed. A new
wheel passed fresh dependency installation, native I/O, spawned simulation/history,
actual Qt GUI/bridge/save and an identical offline sdist rebuild. A newly rebuilt
Linux executable passed all frozen worker/file/cancellation operations and the
actual GUI/bridge/save check; its debug log identified the intended UTF-8 page.
These checks do not confirm native Windows cleanup or Mac GUI success for this
patch; the next matrix run must do that.

## Frozen startup and bridge-report follow-up (2026-10-30)

The new user-supplied Intel Mac log reaches the built executable's first real
`--simulate` run and exceeds the bundle smoke check's 60-second limit. The
preview already passed. The arm64 attachment reaches Cocoa page load, bridge
injection and `loaded`, but receives no HTTP callback. The earlier DNS change
alone did not complete Mac GUI acceptance. The two failures occur in different
checks; the supplied Intel traceback omits captured child stdout/stderr.

Tracing frozen startup found that PyInstaller's Matplotlib runtime hook creates
a fresh font-cache directory for every process. RocketPy eagerly imports plotting
modules, and a cold Matplotlib font manager invokes `system_profiler` on Mac.
The frozen entry point now defaults to Matplotlib 3.11's documented
[`MPL_IGNORE_SYSTEM_FONTS`](https://matplotlib.org/stable/install/environment_variables_faq.html)
before spawn dispatch and numerical imports. Hosts and workers use bundled fonts;
UARC's frontend plots retain their browser fonts. An explicit existing setting is
preserved. A cold-import regression forces system-font commands to fail: the old
entry point fails and the updated entry point loads real bundled fonts. The
precise blocked frame on the Intel runner remains unconfirmed.

GUI verification now records its stage/result through the existing `save_design`
bridge, with a per-launch token in a bounded design name. The harness reads
committed names from its temporary database in read-only mode. Browser feature
checks and the real design preview still precede success. The extra cross-origin
HTTP callback server, sockets and report threads were removed. This eliminates
that auxiliary reporting dependency; the attachment did not include a captured
WebKit network error. Malformed, uncommitted or wrong-token records cannot pass,
and database waits remain bounded. Obsolete HTTP-server tests were replaced by
real bridge-save and SQLite isolation/timeout checks. Bundle command timeouts now
retain partial output and existing progress/runtime/error metadata before cleanup.
The 60-second checks and 90-second GUI caller limit remain unchanged.

Validation on Linux:

- Backend suite: 210 tests in 114.306 s; 206 passed and four Windows Tk GUI tests
  skipped. Ruff lint/format and diff checks passed.
- A newly built wheel passed fresh installation, native GeoTIFF/NetCDF4 I/O,
  spawned flight/history, actual Qt browser/bridge/save verification, and an
  identical offline sdist rebuild.
- A newly built full Linux executable passed frozen preview/flights, compressed
  NetCDF4 weather, history, saved designs, OpenRocket import, CSV export and
  cancellation/reaping, followed by actual native GUI/browser/bridge/save checks.
- The probe JavaScript passed Node VM assertions for success, a missing secure
  context, and long errors containing JSON escape characters; all report names
  remained within the 128-character schema limit.

Actual macOS Cocoa/frozen-worker and Windows native reruns are still required.
These local results do not certify their execution or establish the exact Intel
Mac timeout cause.

## Mac loopback DNS startup follow-up (2026-10-29)

The latest user-supplied arm64/x64 logs at `973a44e` show the report thread in
`select()` and the main thread in `Queue.get()`. These are normal waiting frames,
not evidence of the previously suspected callback deadlock. No JavaScript report
arrived before the outer 90-second limit, which also hid the child's temporary
log.

Tracing both servers found a separate startup dependency on reverse DNS:
`HTTPServer.server_bind()` calls `socket.getfqdn()` after binding but before
listening. The harness did this before starting its inner 60-second deadline.
pywebview 6.2.1's asynchronous WSGI server also takes this path, returning a URL
before it is listening. A slow lookup can therefore both consume the caller's
time budget and cause WKWebView's first navigation to fail. This matches a
[reported macOS 15+ runner resolver problem](https://github.com/actions/setup-python/issues/1223),
where loopback lookups take over 30 seconds. The supplied logs do not contain
the actual Mac child stack, so this matching cause still requires a native Mac
rerun for confirmation.

The callback server now uses `ThreadingTCPServer` with the existing HTTP request
handler, avoiding reverse DNS entirely. On Mac, `prepare_desktop_runtime()`
substitutes a WSGI server that binds numeric loopback addresses without DNS and
sets the same WSGI environment; non-loopback binds retain stdlib behavior.
Bottle asset routing and bridge endpoints remain in place. This setup runs for
both wheel and frozen launches. The harness's deadline now includes setup, and
native child/debug output streams during the wait. The 60/90-second limits were
not increased. CI builds and checks the native worker before GUI verification;
both GUI checks remain mandatory for publication.

Before the fix, forcing `getfqdn()` to raise reproduced failures in both server
startup paths. The new regression tests keep that failure enabled and verify a
real callback POST and real UTF-8 asset GET through pywebview's Bottle server,
including both frozen/unfrozen Mac runtime branches. The Linux backend suite
completed 208 tests in 91.817 s: 204 passed, four Windows Tk GUI tests skipped.
Ruff lint/format and diff checks passed. A newly built wheel passed fresh Linux
installation, native GeoTIFF/NetCDF4 I/O, spawned flight/history, real Qt GUI and
Python bridge preview, and identical offline sdist rebuilding. A separate real
Linux Qt launch also passed browser/bridge checks with the Mac server substitute
installed and every Python `getfqdn()` call forced to fail. These checks do not
constitute macOS Cocoa or Windows native execution.

## Socket-handle and supervision regression follow-up (2026-10-29)

Subsequent user-supplied logs for the changes in `492c147` exposed a Windows
regression: the harness passed a Windows SOCKET handle to CRT-fd-only
`os.get_inheritable()`. The socket now uses `socket.get_inheritable()`; the log
file retains the CRT descriptor check. A Windows-handle emulation regression
ensures the socket is never passed to the CRT API and startup reaches `Popen`.

Mac now printed a started PID, showing that process creation returned, but it
still hit the outer 90-second timeout without the inner shutdown message.
Investigation proved that `server.timeout` only bounds selector waits, leaving
the listener's `accept()` unbounded after stale readiness. A deterministic test
reproduces that gap; an actual listener timeout bounds it. HTTP dispatch now
runs in a daemon thread started only after the desktop launch, so blocked
callback handling cannot hold the main queue/deadline supervisor. Stop-event
cleanup and a one-second join avoid unbounded server shutdown waits. The
20-second stack watchdog stays armed throughout the run instead of being
cancelled immediately after process creation. Actual Mac blocked frames have
not yet been captured, so this is not a claim that its GUI failure is resolved.

The six existing harness regressions and three new portability/fault-injection
checks passed locally. New cases cover Windows socket-handle separation, stale
selector readiness, and stuck callback handling that must still fail promptly
and stop the desktop child. Fresh Linux wheel installation, native I/O, spawned
flight/history, real GUI/bridge and offline sdist rebuild passed. The Darwin
launch branch also passed with a real Linux Qt executable; it did not run on a
Mac kernel. Windows/Mac native CI must be rerun before claiming success.

## Mac process-creation follow-up (2026-10-29)

[Run 40880198457](https://github.com/amuileum07/UARC/actions/runs/40880198457)
at `5b8fd19575f983c455ca9f5d23137c494d3c2fd7` passed the complete Windows and
Linux native jobs. Both Mac jobs still stopped after `GUI launching`, without
the inner 60-second loop's shutdown message, and hit the outer 90-second limit.
Thus the previous callback-server fix did not resolve the Mac CI failure.

The log localizes the new investigation to process creation before the GUI
deadline begins. [CPython 3.13.5's spawn gate](https://github.com/python/cpython/blob/v3.13.5/Lib/subprocess.py#L1681)
shows that the previous `cwd=root` option forced a fork/exec path on macOS after
the report server thread started. A specific native deadlock is still an
inference, since the old job did not capture a parent stack.

The harness now uses the same absolute launcher through `posix_spawn` on Darwin,
temporarily changes its own cwd before launch, and preserves non-inheritable
listener/log descriptors. It services the threaded report server from the main
poll loop after launch, removing the pre-launch server thread and shutdown wait.
It prints a started PID and dumps the parent stack after 20 seconds if process
creation stalls. The actual browser checks and 60/90-second deadlines remain.

Validation: all six GUI-harness regression tests passed, including a real
executable/shebang invocation that verifies the public `os.posix_spawn` call,
cwd restoration on success/failure, and absence of a pre-launch server thread.
Ruff lint/format and diff checks passed. Fresh Linux wheel GUI/native-I/O/flight
and offline sdist-rebuild checks passed. The Darwin launch branch also opened a
real Linux Qt executable and completed browser/bridge checks. That branch check
ran on Linux, not macOS: a successful native Mac rerun is still required.

## Native GUI CI failure follow-up (2026-10-29)

The [failed 0.1.1 attempt](https://github.com/amuileum07/UARC/actions/runs/40876699094)
at `d41b06eb3d155ac135a8943022af055692d777dc` installed the wheel successfully
on all four runners, then failed verification. No release was published.

- Linux had already installed `libxcb-cursor0`; the generic Qt warning did not
  prove the cursor library was absent. The apt closure omitted the independent
  Qt dependency `libxcb-shape.so.0`. CI now installs `libxcb-shape0` and checks
  the platform plugin and WebEngine process with `ldd` before opening a window.
  The failed runner did not record loader details, so shape being its precise
  missing SONAME remains an inference pending a native rerun.
- Windows compared an unresolved `RUNNER~1` asset path with a resolved target.
  An actual installed-wheel probe through a symlink alias reproduced the same
  assertion on Linux. The original probe failed; resolving both asset paths
  passed while retaining file-existence and installation-origin checks.
- The Mac harness could block its single-threaded report server on a browser's
  preopened idle connection, including during shutdown. Four offline regression
  tests now cover idle connections, incomplete request bodies, preflight/invalid
  reports, and native failure-log preservation. Concurrent request handling and
  finite socket timeouts remove that reproduced hang. The old Mac log did not
  establish whether a separate renderer/JavaScript issue was also present; the
  new stage diagnostics will show it on rerun.

After the fixes, the full Linux backend suite passed 201 tests (four Windows UI
tests skipped) in 92.651 s; Ruff lint/format and diff checks passed. A fresh wheel
environment passed native I/O, spawned simulation/history, actual Qt GUI/bridge
preview, and identical offline sdist rebuild. The exact Linux workflow preflight
passed locally and correctly rejected simulated missing-library and `ldd` errors.
Windows and Mac native CI reruns are still required; these local checks do not
certify their GUI success.

## Cross-platform packaging follow-up (2026-10-29)

The following checks cover the later packaging/runtime changes; the historical
results below describe their own versions and scope.

| Check | Result |
| --- | --- |
| Backend regression suite | 197 tests: 193 passed, four Windows-only Tk UI tests skipped on Linux; 111.918 s |
| Ruff lint/format and `git diff --check` | Passed; 69 Python files formatted |
| Fresh Linux wheel environment | Installed 47 packages, verified GDAL/CRS and compressed NetCDF4 I/O, actual spawned flight/history, and identical offline sdist rebuild |
| Source and installed-wheel GUI | Actual QtWebEngine 6.11.2 / Chromium 140 window, required browser APIs and Python design preview passed from a path containing spaces/Korean characters |
| Rebuilt Linux desktop executable | Full frontend bundle built with PyInstaller 6.14.2; real native GUI/bridge check passed |
| Frozen backend operations | Preview, spawned flights, compressed NetCDF4 weather, history, saved designs, OpenRocket import, CSV export and cancellation/worker reaping passed |
| Windows x64 dependency resolution | The built wheel resolved 46 packages with rasterio/netCDF4 source builds disabled; no Windows executable was run locally |
| Mac arm64/x64 dependency resolution | The built wheel resolved 48 packages for macOS 14 arm64 and macOS 15 x64 with rasterio/netCDF4/PyObjC-core source builds disabled; no Mac executable was run locally |
| HTTPS trust | Empty-system-root fallback, retained system roots, missing-bundle rejection and hostname/chain verification passed offline; `certifi/cacert.pem` is present in the frozen bundle |
| Frozen Linux external browser | Mocked launch checks restore/remove `LD_LIBRARY_PATH` only in the external child; the host environment is preserved |

The existing successful [0.1.0 release run](https://github.com/amuileum07/UARC/actions/runs/40712559165)
completed Windows, Linux and both Mac builds and frozen backend checks at commit
`990aa0003c38672b55a25453968fed25bd5a72bf`. It predates these follow-up changes.
The workflow now additionally tests the real native GUI and bridge in fresh
wheel installations and frozen executables on all four targets. Configuring
those jobs is not evidence that the new Windows/Mac GUI checks have run.

This follow-up uses an offline verification page, not a full editor/GPU
acceptance run. Hardware 3D rendering, real Microsoft prerequisite installation,
Apple quarantine/notarization policy and live weather/terrain service responses
are not established by these checks. Bundles remain unsigned by a Developer ID
and unnotarized; native filesystem links and the documented OS/Python/architecture
requirements still apply. See [PACKAGING.md](PACKAGING.md).

Verified on Linux with Python 3.13.5, RocketPy 1.13.0, NumPy 2.5.3,
Pydantic 2.13.5, Ruff 0.17.2, and PyInstaller 6.14.2. The workload machine
reports an AMD Ryzen 3 7330U and eight logical CPUs.

## Regression and distribution checks

| Check | Result |
| --- | --- |
| `uv run python -m unittest discover -s tests` | 69 tests passed; final full run 57.122 s |
| `uv run ruff check .` | Passed |
| `uv run ruff format --check .` | 28 Python files already formatted |
| `git diff --check` | Passed |
| `uv build` | Source distribution and wheel built |
| Extracted wheel outside the checkout | Imported the wheel's app package and completed a real spawned flight |
| Linux backend-only PyInstaller bundle | Built and executed without source imports |
| Bundle smoke verification | Preview, spawned flights, history, independent designs, OpenRocket import, CSV export, Ctrl+C cancellation, and worker reaping passed |

The tests exercise input/result contracts, analytic mass and inertia, material
and position changes, file snapshots, replay, four motor types, multiple workers,
queue limits, cancellation, deadlines, sampled RSS failure, worker/host death,
supervisor failure, restart recovery, publication failures, preserved output
files, telemetry extrema/events, and hostile/unsupported import inputs.

The independent ballistic reference uses constant gravity, zero drag, no motor,
and vertical motion at the pole so Coriolis acceleration vanishes. Starting at
170 m ASL with 20 m/s upward velocity and g=9.81 m/s², the state history matches
`z(t) = 170 + 20t - 9.81t²/2` and `vz(t) = 20 - 9.81t` to absolute tolerances
of 1e-5 m and 1e-6 m/s. Apogee time, ASL/AGL altitude, unchanged mass, and
time-limit termination are checked separately. UTM coordinates are unnecessary
for this polar dynamics reference.

## Small reproducible workload

From `backend/`:

```bash
uv run python scripts/benchmark_backend.py ../examples/design.json --design --runs 4 --workers 2
```

The recorded run used the synthetic parametric example, two disposable workers,
and temporary data. Startup, design compilation, scheduling, simulation, and
result I/O are included.

| Measurement | Observed |
| --- | ---: |
| Successful simulations | 4 / 4 |
| Elapsed time | 5.739 s |
| Throughput | 0.697 runs/s |
| Status-query P95 | 0.422 ms |
| Status-query maximum | 33.575 ms |
| Status-query samples | 398 |
| Sampled host peak RSS | 163.8 MiB |
| Largest sampled individual worker peak RSS | 162.5 MiB |

These values measure this small example on this machine. They do not establish
large-model capacity, GUI frame rate, an OS-enforced memory limit, or a bound on
unsampled memory spikes. Solver integration histories still occupy worker RAM.
For larger vehicles or longer/finer integrations, repeat the same measurement
with representative inputs and choose worker limits for the available memory.

## Reproduce executable acceptance

```bash
uv run python scripts/smoke_bundle.py ../dist/backend-linux/UARC/UARC
```

The checked bundle is under `dist/backend-linux/UARC/`; distribute that entire
folder. Python distributions are under `dist/python/`. See
[PACKAGING.md](./PACKAGING.md) to rebuild into another output directory.

Frontend rendering, full desktop bundles with actual editor assets, Windows and
macOS executable behavior, real-flight agreement, and complete OpenRocket
numerical equivalence were not established by these checks. Supported import
features and explicit conversion errors are listed in [OPENROCKET.md](./OPENROCKET.md).
Current physical-model assumptions remain in [DESIGN.md](./DESIGN.md).

## Linux Conda graphics regression (2026-10-25)

The local Conda-based Python 3.13.5 environment reproduced a Mesa driver load
failure: Conda's `libstdc++.so.6` lacked `GLIBCXX_3.4.30` required by system
`libLLVM-15.so.1`. With the desktop runtime initialization, both `radeonsi_dri.so`
and `swrast_dri.so` loaded successfully using the system C++ runtime.

An X11 probe created an OpenGL 4.6 context on AMD RENOIR. A separate hidden
pywebview/Qt window loaded the built UARC workspace, completed the Python design
preview, created a WebGL2 context on ANGLE/AMD RENOIR, and opened both the Three.js
rocket canvas and Cesium map canvas before closing normally. This was a source
desktop launch, not a rebuilt executable or a live online-terrain check.
The 10 desktop launcher/runtime tests and Ruff checks passed. No software-only
graphics flags or sandbox-disabling flags were used.

## pnpm migration (2026-10-26)

Imported the npm lockfile with pnpm 10.33.4, preserving all 125 unique package
versions. A clean install selected 75 packages for Linux; the project then
installed successfully from the same lockfile and store in offline mode.
TypeScript checking, all 11 frontend tests, formatter checking, the production
build, and Cesium static-asset copying passed with pnpm's dependency layout.
`uv lock --check --offline` also passed; Python configuration and `uv.lock`
were unchanged. The Vite bundle-size warning remains as before the migration.

From `frontend/`, reproduce with `corepack pnpm install --frozen-lockfile`,
`corepack pnpm check`, `corepack pnpm test`, `corepack pnpm format:check`, and
`corepack pnpm build`.

## Biome lint integration (2026-10-26)

Added Biome 2.6.2 as a pinned frontend development dependency without changing
existing dependency versions. Biome lint and TypeScript checks passed for the
configured scope (25 linted files, no errors or warnings). Safe-fix execution,
Prettier checking, all 11 frontend tests, and the production build passed.
Deliberately invalid JS, TS, TSX, CSS, and HTML fixtures each produced the expected
lint diagnostic. Generated DTOs remain excluded from lint and included in `tsc`.

Lint-driven fixes specify action-button types, stabilize effect callbacks and
dependencies, and make SVG part selection keyboard-accessible. A source desktop
check changed body length from 0.6 m to 0.7 m and observed preview mass change
from 1.208 kg to 1.226 kg, selected the nose using Enter on its SVG control,
and opened both the 3D rocket and map canvases successfully. Prettier remains
the sole formatter; Biome formatting and assist actions are disabled.

From the repository root, run `corepack pnpm lint`, `corepack pnpm lint:fix`,
and `corepack pnpm check` (lint plus types).

## GUI launch-site and forecast selection (2026-10-26)

The environment editor now has location/terrain and time/weather tabs, place
search, explicit map picking, and separate edited-site versus run-result views.
GFS and IFS forecasts are fetched/previewed before application and stored as
numeric profiles in the design/run environment. Network calls do not run in
the solver and replay uses the frozen data.

All 94 backend tests passed, including 11 new offline weather tests. They cover
UTC/IANA/DST handling, wind direction/vector interpolation, temperature/pressure
units, geopotential-height conversion, ellipsoid/geoid offsets, pad-height ground
coverage, stale-input rejection, missing/invalid provider data, bounded HTTP and
redirect refusal, saved-design replay, engine use, and out-of-range flights.
All 15 frontend tests passed, including site selection, unchanged-coordinate
preservation, weather application, time conversion, and late-response matching.
Ruff, Biome, TypeScript, Prettier, production build, and Cesium asset copying passed.
The existing large-chunk build warning remains.

Live read-only requests to Open-Meteo returned GFS and ECMWF IFS 0.25° profiles
for a Berlin test coordinate, each with 14 levels from 50 m to approximately
20.65 km. A place search returned Ulsan-area results. These checks establish
provider connectivity and response compatibility at the time of the check,
not guaranteed availability for every location or forecast time.

A hidden source desktop window loaded the production frontend and exercised
place selection, Cesium coordinate picking, time/timezone input, profile preview
and application, stale-date execution blocking, saving, and a real spawned
flight that reached ground contact. The map returned to editable-site mode after
viewing the result. This deterministic GUI check used provider fixtures; live
provider calls were checked separately above. Synthetic pointer capture was
stubbed only in the probe so Cesium's actual camera picking could run without
a physical pointer device. No test hook was added to the application.

Forecast coverage starts at the launch elevation minus pad height and ends at
the available upper-air level. A flight above that range fails instead of
publishing extrapolated results. Until v0.7.0 the same applied to any landing
below the ground anchor; see
[landing below the weather data](#landing-below-the-weather-data-2026-12-29) for
the current rule. Near-ground 2 m temperature and
10 m wind are approximations, as labelled in the UI. This work does not validate
landing accuracy or replace a boundary-layer/weather-field model.

Provider references: [forecast API](https://open-meteo.com/en/docs),
[GFS variables](https://open-meteo.com/en/docs/gfs-api),
[IFS variables](https://open-meteo.com/en/docs/ecmwf-api), and
[place search](https://open-meteo.com/en/docs/geocoding-api).

## Landing below the weather data (2026-12-29)

Online profiles start at the pad's ground, so v0.7.0 rejected every run that
landed on terrain even slightly lower. With terrain contact, the engine now
continues the lowest level **100 m** down:

- pressure follows hydrostatic balance; temperature and wind keep the lowest
  level's values. RocketPy alone would hold pressure constant, 1.2% low at 100 m;
- values inside the data are unchanged, because interpolation is linear;
- ignoring a 6.5–9.8 K/km lapse rate changes density by at most about 0.4% at
  100 m. The wind is less certain: a 5 m/s error during a 6 m/s descent through
  100 m moves the landing by about 80 m;
- the depth is saved as `weather_extended_below_m` in the summary and each Monte
  Carlo trial, and the result view shows it from 1 m;
- a flight more than 100 m below the data, or above its top, still fails.

Check: the starter design at UNIST with nine NOAA GFS launch times on 28–30
December 2026. v0.7.0 rejected 28 December 14:00 because the landing was 2.6 cm
below the pad's ground. That run now completes, and the other eight landing
positions are the same to 0.1 m.

## Wyoming observations and local weather profiles (2026-10-26)

The complete backend suite passed **106 tests**; frontend tests passed **17**.
Ruff, Biome/TypeScript, Prettier, and the production build passed. The existing
large-chunk warning remains. New checks cover Wyoming identity/unit validation,
CSV encoding/delimiters, actual multi-sheet XLSX files, column/unit conversion,
meteorological wind direction, AGL/geopotential/geoid heights, missing/nonfinite
values, duplicate heights, pressure inversions, formula/error cells, file/range
limits, changed-preview hashes, authorized asset paths, and saved-file replay.

A live read-only call to the [current Wyoming archive](https://weather.uwyo.edu/upperair/sounding.shtml)
returned station **83779**, **2019-02-05 12:00 UTC**, with **59 levels** spanning
approximately **722.08–21935.22 m** after geopotential-to-geometric conversion.
This verifies compatibility with that actual response; other station/time
combinations can be unavailable. The GUI keeps the launch site/elevation and
shows station distance and observation/launch time difference.

A hidden desktop window using production assets exercised native-dialog-selected
CSV input, column defaults, profile preview/application, original-file snapshot
storage, and a real spawned flight reaching ground contact. It then imported a
real XLSX, changed worksheets, previewed/applied its six levels, and verified
that cancelling the picker retained the profile. A Wyoming response fixture
exercised station/time entry, the 59-level preview, distance notes, and the
launch-outside-coverage warning. Only the native picker selection and provider
responses were substituted in this deterministic GUI probe; parsing, bridge,
workspace, persistence, and solver used the production implementations.

CSV/XLSX metadata associates the imported profile with the explicitly selected
launch location/time; it does not establish the file's actual provenance or
meteorological suitability. XLSX values are read without evaluating formulas.
Observation/file profiles keep their actual vertical bounds; launch application
and flight range checks prevent extrapolation, except for the
[100 m below the data over terrain](#landing-below-the-weather-data-2026-12-29). This is still a single vertical
profile, not a spatially/time-varying weather field or landing-accuracy validation.

## Backend settings exposed in GUI (2026-10-26)

The property editor now reads the existing backend configuration schema rather
than discovering only numeric values in the current JSON. Coverage includes
nullable inputs, enums, booleans, strings, vectors, inertia tensors, curves,
material management, component variants, four motor variants/tanks, parachute
deployment, airframe overrides/rail buttons, flight solver/initial state,
manual/direct-provider atmosphere settings, and terrain request radius.
OpenRocket conversion and result query/rerun controls use existing bridge APIs.
No dependency or solver behavior was added for these editors.

Backend tests passed **106** and frontend tests passed **21**. Frontend checks
cover schema references/union/default selection, ordered finite pasted tables,
all motor/component templates, atomic sweep alternatives, prototype-safe editing,
and prior weather/preview/bridge behavior. All **11** new motor/component template
combinations also passed Python validation, compilation, and native RocketPy
assembly. Ruff, Biome, TypeScript, Prettier, production build, and diff whitespace
checks passed; the existing Cesium/Three.js chunk-size warning remains.

Hidden desktop checks with production assets and the real bridge/store exercised:

- Four motor variants, tank creation/deletion/editing, material creation, and new
  elliptical-fin/tail components, including persisted settings.
- Mach/Cd table edits, measured airframe mass, rail-button angle, numeric AGL
  parachute deployment, Cd·A and sampling frequency.
- Six-component inertia, 14-component initial state with unit quaternion and
  launch elevation, scalar/vector tolerances, and explicitly nullable motor input.
- Manual pressure/temperature curves, gravity/height range, direct ensemble
  settings, and clearing incompatible inputs on return to standard atmosphere.
- Real 3DOF/RK45 flight ending at impact, bounded telemetry query, empty query
  interval, and a second real run using the saved input.
- Native-dialog-selected .ork conversion, warnings/preview and explicit apply;
  cancelling a curve-file picker kept the prior curve.

The earlier CSV/XLSX/Wyoming GUI probe also passed after the shared editor change.
Provider-backed direct modes were validated as configuration without issuing
forecast/reanalysis/ensemble network calls. Minimum time step is LSODA-specific;
the GUI labels that limitation. Raw solver assembly-only coordinate frames,
off-axis surface tuples, native Python callbacks, and unfrozen legacy Wyoming
URL forwarding remain outside new component-design creation controls.

## Visible 3D map correction (2026-10-27)

The previous map used an ellipsoid terrain provider with independent opaque
height polygons and a vertical camera. A visible-window check reproduced the
flat-looking patch even with a 600 m synthetic hill. Earlier hidden-window
checks established DOM/bridge behavior, not actual map pixel rendering; a hidden
Qt window could report a canvas element while its drawing buffer was 0×0.

Saved height grids now drive a Cesium `CustomHeightmapTerrainProvider`; OpenStreetMap
imagery follows the mesh. North/south row order, bilinear sampling, geoid offset,
negative elevations, and shared tile edges are covered by runnable tests against
the real Cesium heightmap API. Missing elevation cells reject the display surface
with a visible message instead of creating fabricated terrain. Outside dataset
bounds the display uses an explicitly labelled reference ellipsoid. Flight contact
and its height reference remain implemented in the existing Python adapter.

The 3D camera is oblique, fits after the panel has a usable viewport, and has
site/trajectory reset controls. Map errors remain visible. Static terrain/path
entities are separated from the time-dependent marker. Design edits clone only
their changed path so unrelated edits retain the same terrain reference.

Frontend tests passed **26**, with Biome/TypeScript, Prettier and production build
checks. Visible Qt screenshots were inspected before/after the fix, with a
synthetic hill and with a live 9×9 SRTM90m response at 35.55° N, 129.3° E (4–96 m,
no missing values). Real OpenStreetMap tiles rendered over the surface. Checks
included 2D/3D transitions, resizing from 1500×1000 to 1200×850, and reopening
the map tab. Rendered screenshots were allowed to complete; canvas dimensions
alone do not establish that a restored WebGL frame has been painted.

A real spawned flight using the live-grid site finished at impact, and its
trajectory, predicted landing point, and selected-time marker were inspected in
the visible result map. A separate incomplete-grid case displayed its error and
ellipsoid fallback. No numerical flight/contact equations were changed.

This changes display integration, not DEM resolution or landing accuracy.

### Relief visibility and logo check (2026-10-27)

A second visible-window check confirmed SCENE3D, a north-up 65° downward camera,
and loaded globe heights of 4.21, 93.45, and 65.85 m at three positions in the saved
Ulsan grid. Thus the terrain was genuinely elevated, but its unlit uniform gray
surface made the 4–96 m relief across 2 km difficult to distinguish. The display
now derives grayscale hillshade from mesh fragment derivatives, since the custom
heightmap provider does not supply vertex normals. Heights stay at 1× and the
caption reports the elevation range and sample spacing. No-data mode explicitly
explains that online imagery alone does not supply terrain heights.

Visible production-asset checks passed with relief and OSM imagery, 2D/3D switching,
zero Cesium logo images, retained OSM attribution, and unchanged loaded heights.
The no-elevation case retained its notice after imagery was enabled. The logo
change uses `CreditDisplay.cesiumCredit`; the credit container is retained. This
viewer uses local heightmaps and OSM, with no ion terrain, imagery, or geocoder.
Frontend tests (26), Biome/TypeScript, Prettier, and the production build passed.

### Public and offline DEM sources (2026-10-27)

The default is now AWS Open Data Terrain Tiles, with bounded GeoTIFF acquisition,
mosaicking, and reprojection into the same frozen grid used for display and
terrain contact. Target spacing defaults to 30 m; actual spacing is reported when
the 257×257 cap applies. Local self-contained GeoTIFF/ERDAS IMG/ASCII Grid/HGT
imports use Rasterio 1.4.4 and a bounded warped window, with explicit vertical
datum, unit, and optional EPSG override. NoData/outside coverage rejects an import.
EGM96, EGM2008, national orthometric heights, and ellipsoid heights remain distinct.

Deterministic tests cover projected EPSG:5186 rasters, IMG reading, row orientation,
feet conversion, missing CRS/coverage/NoData, an AWS four-tile boundary mosaic,
OpenTopography dataset/reference handling, credential redaction, and fixed portal
URLs. A visible Qt probe acquired real AWS GeoTIFF data at 35.55° N, 129.3° E,
radius 300 m, producing a 21×21 grid at 30 m spacing. After explicit launch-height
adoption, a real spawned flight succeeded with `ground_model=terrain`.

The same GUI probe exercised OpenTopography selection/key entry, COP30/EGM2008
adoption, EPSG:5186 IMG import, native file-dialog cancellation preserving the
previous grid, VWorld portal opening, and error-free visible terrain rendering.
Only the OpenTopography response and native file choice were fixture-controlled;
AWS acquisition, projection, storage, and flight integration were real. Browser
launches were captured rather than opening account pages during the test.
No personal API key was available: authenticated OpenTopography and VWorld tile
responses were not live-verified. VWorld is explicitly a satellite-imagery option;
its undocumented legacy DEM binary endpoint is not used for collision heights.

Keys stay in memory and are excluded from design/run snapshots. HTTP failures
suppress URL-bearing exception contexts. Frontend tests (26), static checks,
formatting, and the production build passed; the backend suite passed 115 tests.

### Automatic AWS acquisition and continuous terrain (2026-10-27)

Valid WGS84 sites without an attached grid now acquire AWS calculation heights
automatically after a 600 ms debounce. The existing request queue coalesces edits
and discards late responses. Saved/alternate grids remain attached; changing site
with another source selected does not issue an AWS calculation request. Choosing
AWS explicitly after an alternate import replaces it only after successful fetch.
Radius/spacing preferences are shared with the manual refresh controls. Failures
remain visible and do not cause retries on unrelated height/weather/body edits.
The bundled numeric example now explicitly declares WGS84 and EGM96.

AWS display terrain now continues outside the saved rectangle using public
Terrarium tiles, avoiding the previous artificial zero-height plateau boundary.
Inside the boundary the frozen calculation grid takes precedence. Outside tiles
are visual context; they do not expand flight-contact coverage. Display requests
have a 15 s timeout, a size bound, a 64-tile decoded-memory cache, and source zoom
cap 14. Fully saved tiles render without a network request; errors retain saved
heights and label the outside ellipsoid fallback. Dense wire grids are hidden by
default and can be toggled. The camera remains north-up, 65° downward, at 1× heights.

A visible production Qt probe at 38.119° N, 128.465° E automatically fetched exactly
one grid, with heights 1082.41–1699.59 m. Loaded globe heights were 1694.75 m at the
site and 1462.07 m just outside the calculation rectangle; screenshots showed the
continuous mountain surface. Checks covered changed-site acquisition with a shared
500 m radius, 2D/3D transitions, alternate-source suppression, a controlled network
failure without retry loops, and successful manual retry. A second probe preserved
an attached local grid without any calculation request, then fetched AWS when
explicitly selected. No account keys or simulated AWS heights were used.

Frontend tests passed 30, including request eligibility, Terrarium decoding,
negative/submeter heights, zoom-cap sampling, frozen-height precedence and offline
covered tiles. Biome/TypeScript, Prettier, production build and the 23 weather tests
which consume the changed numeric example passed. Flight equations were unchanged.

### Shared result plots and 3D trajectory (2026-10-27)

Submitting or selecting a run now reveals plots and the map in separate dock
groups. Existing separated placements are retained; closed panels reopen and a
maximized group exits maximization. Selection, including reselecting the same
run, restores 3D. Flight framing uses a 30 m minimum radius rather than the site's
750 m minimum, keeping short flights visible. Saved absolute flight heights are
not clamped onto the terrain. Both views share the run snapshot and selected time;
pending selections hide an earlier trajectory and late responses are discarded.

A visible production Qt probe ran two real spawned RocketPy flights with different
headings over a previously acquired, frozen SRTM grid at 35.55° N, 129.3° E.
The terrain-mode impact matched the grid at the simulated contact coordinates
within 0.00001 m (numerical consistency, not DEM accuracy). The first flight's
338 saved samples ranged from 4.01 to 62.44 m and occupied about 259 vertical screen
pixels after automatic framing. A screenshot confirmed an elevated monochrome
trajectory beside the plot. Checks covered slider movement, history switching,
same-run reselect, closed-panel restoration, maximized-panel recovery, preserving
the old site/DEM after moving the editor, and a deliberately delayed stale result.
No render errors occurred. The delay was fixture-controlled; the flights, result
storage and map rendering were real.

All 32 frontend tests and nine terrain integration tests passed, together with
Biome/TypeScript checks, Prettier and the production build. Added deterministic
checks cover named/reordered trajectory columns, absolute heights and geoid
offsets, malformed/reversed/out-of-range positions and short-flight camera range.
No flight equations or terrain-contact behavior changed in this update.

### Korean place and address search (2026-10-27)

Explicit place searches now use Photon's OpenStreetMap POI/road index, with
Open-Meteo/GeoNames as a city fallback. The default scope is South Korea; worldwide
search remains selectable. Korean Unicode/whitespace is normalized, UNIST and
유니스트 use the official-name query 울산과학기술원, and UNIST-gil/UNIST-gill use
유니스트길. No campus coordinates are hardcoded. OSM node/way/relation IDs are
namespaced, duplicate objects collapse, and categories/addresses/source are shown.
The existing bounded HTTPS transport is reused. A lock, 1.1 s request interval
and 128-entry in-memory cache limit repeated public-service requests. Missing
foreign timezones are not inferred from coordinates.

Live backend and visible production Qt checks found 울산과학기술원 for UNIST,
유니스트 and the full Korean name, and 유니스트길 for both road-name spellings.
울산 and worldwide Paris searches also returned results. Choosing the university
applied 35.573527° N, 129.1898563° E while preserving the entered launch altitude.
Korean IME Enter was prevented from prematurely submitting. Editing a pending
query and returning to the original text still discarded the stale response.
Only that response delay and the initial offline terrain fixture were controlled;
the place queries, provider results and GUI coordinate application were real.

The full backend suite passed 124 tests, including eight new location tests for
normalization, caching, scope, deduplication, fallback, malformed coordinates,
bridge validation and throttling. All 32 frontend tests, Ruff, Biome/TypeScript,
format checks and production build passed. Public Photon service usage and
attribution are documented in the frontend README.

### AWS calculation-terrain acquisition latency (2026-10-30)

Calculation-terrain acquisition now downloads at most four AWS GeoTIFFs at a time,
while Rasterio validation, ordered mosaicking and reprojection stay on the caller
thread. Existing limits remain 16 tiles and 4 MiB per tile. Up to eight complete,
successful grids are cached in memory in ten-minute monotonic time buckets;
responses are deep copies with the original retrieval timestamp. Failed requests
are retried normally, and pending downloads are cancelled when acquisition fails.

A live backend comparison at 35.55 N, 129.3 E, radius 2000 m and target spacing
30 m fetched four tiles into a 135x135 grid. Sequential acquisition took 5.908 s;
the parallel path took 1.579481 s (about 3.74x faster). Two cached repeats took
0.007642 s and 0.007550 s with zero downloads. The grid SHA256 matched before and
after. At radius 1000 m, only one tile was needed: first acquisition remained
network-bound (1.546 s before, 1.483012 s after); a cached repeat took 0.001773 s.
These measurements cover `fetch_terrain`, excluding Python imports, the desktop
bridge and Cesium rendering; live network timings are not latency guarantees.

All 21 terrain tests passed. A four-party barrier proves download overlap without
timing-based assertions; checks also cover cache expiry, mutation isolation,
retry after failure and the existing seam-free synthetic mosaic. Ruff lint and
format checks passed. The full backend suite completed 230 tests with five
skipped and no failures.

### Invalid AWS display tiles at the initial site (2026-11-01)

At the initial 0 N, 0 E site, Terrarium tiles `13/4096/4096` and `14/8192/8192`
returned HTTP 200 with valid CORS headers, but contained heights below the
existing -12,000 m display validation limit. The level-14 minimum was
-14,459.79296875 m, with 512 invalid pixels. Python/Pillow and QtWebEngine 6.11.2
(Chromium 140) decoded the same values. The former catch-all notification called
this a connection failure, although DNS, HTTPS, image decoding and a separate
calculation-terrain request succeeded.

Invalid display data now falls back through parent tiles until a valid source is
found, stopping at level zero. Each cached result includes its actual source
level so child sampling uses the correct quadrant and scale. Valid frozen grid
cells continue to override display pixels. The UI labels lower-resolution display
fallback and preserves the reason of errors that cannot be recovered. Network
errors do not trigger a sequence of parent downloads.

A live offscreen Qt probe ran the actual bundled provider against AWS. The initial
level-14 tile fell back through levels 13 and 12 with no errors or out-of-range
output. Subsequent level-13 and level-15 requests reused cached data. A control
Ulsan tile used its original level without fallback. A frozen-grid fixture kept
its original values and applied the 5 m display offset exactly once. This verifies
network/image/provider processing, not full 3D frame rendering.

All 51 frontend tests, Biome/TypeScript, Prettier and the production build passed.
Regression checks cover invalid source values, parent quadrant sampling, caching,
bitmap cleanup, frozen-grid priority, unrecoverable root data and network retries.
The rebuilt frontend is the default source-checkout entry point used by `uv run`.

### 3D map allocation, refinement and information area (2026-11-01)

Terrain wire generation now converts only nodes on the selected lines and shares
their intersections. The 135x135 regression fixture needs 4,064 Cartesian objects,
down from 18,225, with identical line positions. Hidden wire lines allocate none.
Camera framing uses eight corner/extreme-height bounds instead of flattened wire
positions, and toggling the wire no longer reframes the camera. Height extrema are
scanned without flattening the full grid or spreading it into `Math.min/max`.

Terrarium decoding shares one 256x256 Canvas/context. Drawing, reading and decoding
remain synchronous after image loading, with a clear before every draw so invalid
transparent cells cannot retain previous tile data. Concurrent-image tests verify
one Canvas, distinct decoded values, parent fallback and bitmap cleanup. Nearest
trajectory time now uses binary search, preserving the first duplicate and earlier
tie; a 65,536-element test requires fewer than 40 array reads. Switching 2D/3D no
longer replaces an otherwise unchanged terrain provider.

Heightmap latitude conversion was already once per row (65 calls), rather than
once per cell. Longitude and interpolation coordinates/weights are now computed
once per column/row. All 48 comparison fixtures matched the prior Float32 output
exactly across levels 0, 2, 8, 14, 16 and 18, saved-grid presence and offsets.
A warmed Node CPU-only comparison measured median generation times of about
0.096 to 0.081 ms without a saved grid, and 0.137 to 0.126 ms with one. These
synthetic timings exclude fetch, decoding, Qt and GPU work and are not FPS claims.

The reported `undefined.southwest` access matches the installed Cesium engine's
fixed traversal array for levels 0 through 30. Our custom heightmap providers had
no terminal level. Both providers now report no child data and zero geometric
error at level 18 (~2.4 m sample spacing at the equator, finer than minimum 5 m
acquisitions). A child mask alone still permits upsampling; zero error alone can
produce `0 / 0` when camera distance is zero. The pinned five-line engine patch
returns zero screen-space error for such terminal tiles. Its regression test
executes the actual installed engine calculation at zero and positive distances.
The patch is registered in the pnpm workspace/lockfile without version changes;
pnpm 10.33.4 frozen-lockfile validation with `--lockfile-only --offline` passed.
Negative-height initial framing also starts above the ellipsoid, avoiding camera
collision adjustments before bathymetry is ready.

Native Qt/WebEngine probes used software WebGL 2 under Xvfb. Near-surface traversal
reached level 29 before the changes and stayed at 18 after them. A negative-height
boundary case also stayed at 18 after the zero-distance patch. The original
`southwest` popup was not reproduced in these probes; the source trace and terminal
tile checks verify the identified failure path without claiming reproduction of
the user's exact camera state.

The production UI starts with **지도 정보 · 도움말** collapsed. Its measured height
was 24 px closed and 134 px open in the test viewport; CSS limits open height to
180 px or 30% of the panel, with scrolling. Keyboard-focusable native disclosure,
restored map height, mode changes, wire toggles and recovery from one injected
render fault passed in the real app. Error/loading notices stay outside the
disclosure, and Cesium's duplicate error modal is disabled. GUI fixtures used
synthetic negative elevations and controlled PNG responses; they do not replace
the separate live-AWS verification above. Screenshots and probe reports are in
`/tmp/uarc-map-fixes-20261101/`.

All 58 frontend tests, Biome/TypeScript, Prettier and the production build passed.
Desktop acceptance now opens the disclosure when checking terrain/result captions.

## Local application and solver diagnostics (2026-11-01)

The full backend suite ran 235 tests successfully, with five Windows-native GUI
tests skipped on Linux. All 62 frontend tests, Biome/TypeScript, the production
build, formatting of the added frontend files, Ruff lint/format, and workflow
YAML/shell syntax checks passed. The diagnostics tests cover rotation/reopen,
hook cleanup, bounded/redacted frontend reports, IPC signature preservation,
thread/host failures, and Python warnings plus Python/native/C-buffered output
from successful and failing workers. A timeout regression also requires app and
solver files to survive the smoke harness's cleanup when `--output` is supplied.

A fresh Linux PyInstaller bundle passed actual worker/file checks, including a
deliberate solver failure with both `error.json` and `solver.log`. The wheel and
sdist passed offline installation, native GDAL/NetCDF4 operations, spawned
flight/history with persisted logs, and identical offline sdist rebuild. The
native Qt GUI/bridge/save smoke also passed with preserved `uarc.log`.

The final Linux release archive passed extraction into a Korean/space path,
CLI/file operations, WebGL pixel readback, shipping-UI error collection, edited
design save/load, 3D simulation/results, normal exit and unchanged results after
relaunch. The diagnostics phase recorded `error`, `unhandledrejection` and
`renderer` reports and an IPC validation failure. Normal first/reopen data kept
its solver log and appended both desktop lifecycles to the app log.
Graphics used Mesa llvmpipe under Xvfb. In this Qt runtime, Promise rejections
created by native `runJavaScript()` appeared only in the console; a page-owned
script produced the real `unhandledrejection` event and durable report. The
acceptance fixture uses that page context.

Local evidence is in `/tmp/uarc-logging-desktop-passed-20261101/`,
`/tmp/uarc-logging-bundle-checks-20261101/`,
`/tmp/uarc-logging-python-checks-20261101/`, and
`/tmp/uarc-logging-gui-checks-20261101/`. The suite logs are
`/tmp/uarc-logging-tests-passed-20261101.log` and
`/tmp/uarc-logging-frontend-tests-20261101.log`.
GitHub-hosted workflow execution, Windows/macOS runtime behavior and fresh online
dependency resolution were not exercised in this local run. The release and
standalone acceptance workflows now run the diagnostics regressions on each of
their three native targets and retain the diagnostic artifacts on failure.

## Release run 41232359755 review (2026-11-01)

The [Windows job](https://github.com/amuileum07/UARC/actions/runs/41232359755/job/124629828349)
failed in the native test harness. Its worker log confirms that `ucrtbase.printf`
is not exported. The C-output fixture now calls non-variadic `puts` with an
explicit argument type; unexpected worker exits also include the solver-log tail
instead of only the redirected, usually empty stderr.

The same job had two earlier `WinError 32` failures in GUI portability tests.
Their SQLite connection context managers committed/rolled back transactions but
did not close the connections before temporary-directory cleanup. The two test
writers and both matching readers in the cancellation smoke now use
`contextlib.closing`. The tests explicitly require the writer to be closed after
its scope, so Linux also detects a regression in that lifetime contract.

The native harness used Windows' default PowerShell shell, which continued from
those failed external test commands into subsequent passing commands. Both
release and standalone acceptance now explicitly use GitHub's `bash` shell for
the multi-command native-test step, stopping at the first failure. A local check
using the runner's `bash --noprofile --norc -eo pipefail` invocation confirmed that
a failed first command prevents a later successful command from masking it.

The [macOS job](https://github.com/amuileum07/UARC/actions/runs/41232359755/job/124629828292)
and its retained `first.json` show `Timed out: JSON input committed`, before any
map-information disclosure interaction. They do not support the proposed
`summary.click()` diagnosis; its native interaction remains in the test.
The JSON driver now focuses the editor, dispatches input, waits for a render,
clicks the actual validation button and requires the formatted applied JSON to
contain the changed mass. It no longer treats React's `defaultValue` mirroring
as an edit acknowledgement. Existing saved-design checks still require the mass
change to reach persistent backend state. Two driver regressions cover a stale
`defaultValue` and an ignored input event that must not pass from DOM assignment.

Local verification passed: 235 backend tests with five platform skips, all 64
frontend tests, Ruff lint/format, Biome/TypeScript, frontend build, and workflow
YAML plus fail-fast shell checks. The unchanged Linux application archive passed
the updated CLI, graphics, diagnostics, first-run and relaunch harness under Xvfb.
Evidence is in `/tmp/uarc-41232359755-review/`, including the downloaded macOS
diagnostics and the new `desktop-checks/` reports. Hosted Windows/macOS checks
must run again on a commit containing these fixes; rerunning the old SHA uses the
old code. No new hosted workflow was started by this local review.

## Automatic CI and startup/network diagnostics (2026-11-01)

The new read-only source CI runs on `main` pushes and pull requests targeting
`main`. Backend and frontend jobs run in parallel; they retain locked installs,
lint, type checks, both test suites and the frontend build. Prettier and generated
DTO regeneration/format/tracked-file/diff checks also run in release and standalone
desktop acceptance. Cold installation and runner time are not a two-minute SLA.

Local verification passed 242 backend tests with five Windows GUI tests skipped,
all 64 frontend tests, Ruff lint/format, Prettier, Biome/TypeScript and the production
build. Generated TypeScript was byte-identical after regeneration and formatting.
The three changed workflows parsed as YAML, their multiline shell blocks passed
`bash -n`, and their external actions retained commit SHA pins.

The native-output tests cover consoleless fd reservation, startup-log rotation,
cached console handlers after restoration, and POSIX fatal signals both during
GUI initialization and after console restoration. Fatal traces use a stable log
descriptor. A local source launch under Conda also failed during Mesa/Qt startup;
its `native.log.1` preserved the loader messages and fatal Python traceback.
That source-environment failure was not repaired by this logging change.
The frozen Linux bundle passed the scenarios below under Xvfb/Mesa llvmpipe.

The final Linux archive passed relocated CLI/worker/file checks and all five UI
phases: graphics, diagnostics, network, first run and reopen. The run checks actual
3D rendering, edited design save/load, a successful flight, normal close and an
identical result after relaunch. App logs parsed as JSON Lines in all four data
directories; startup-log rotation and app/solver persistence also passed.
The terrain/weather scenarios each cover HTTP 500, timeout and offline rejection,
tab changes during pending requests, local warnings, reenabled controls, unchanged
designs and successful retries. An additional run of the final driver required
all local warnings to disappear after recovery, preventing a different error
from being mistaken for a successful retry. Backend HTTP adapter tests separately
cover HTTP 500/timeout conversion and credential-safe errors. No live service
availability is inferred from these injected responses.

The locally tested `UARC-v0.1.1-linux-x86_64.tar.gz` has SHA-256
`22467cb79d74bfe08f738a3e2f0248a1a520c2dff2db2ce40c7b263105fd07bb`.
The filename uses the existing manifest version for validation; no release version
was changed or published. Evidence is in `/tmp/uarc-ci-desktop-checks-20261101/`,
`/tmp/uarc-ci-network-final-20261101/` and
`/tmp/uarc-ci-network-probe-20261101/data/native.log.1`. Test/build logs use the
`/tmp/uarc-ci-` prefix. Hosted push/PR CI and Windows/macOS reruns are pending;
clean OS, individual GPU drivers and real external API behavior remain outside
this local validation.

## Workspace isolation and native history notifications (2026-11-01)

The architecture review found two concrete update costs: playback time was in the
global context, and idle history fetched two lists every 1.2 seconds. Design,
environment, simulation, shared actions and playback now have separate built-in
React context subscriptions with memoized values/stable callbacks. Playback owns
its state separately. No state-management dependency was added. A rocket edit
also incorrectly cleared elevation verification without restarting its
environment-dependent request; the reset now follows environment changes only.

The native browser probe uses the real provider and a 64-component design. Both
the Vite development page and the separately built production page passed. The
final production-page deltas were:

| Action | Design probe | Environment probe | Simulation probe | Playback probe |
| --- | ---: | ---: | ---: | ---: |
| 60 playback updates | 0 | 0 | 0 | 60 |
| 20 payload-mass edits and latest preview | 22 | 0 | 0 | 0 |
| One history transition | 0 | 0 | 1 | 0 |

The check requires the latest edited design/preview and final playback time,
without assuming every renderer must produce exactly 60 separate React commits.
These counts demonstrate subscription isolation, not a guaranteed FPS or a
full-vehicle numerical benchmark. The probe page is built outside the shipping
entry point and passed to the same extracted executable as an additional check.

Storage emits a coalesced event after successful run/create/update and design/save
commits; failed writes do not notify. A window-owned publisher uses `run_js`
without waiting for JS results or holding database locks. UI requests coalesce
notifications arriving during a read, ignore replies after unmount, and retain
unchanged list identities. A 30-second timer and focus refresh recover from lost
events. Tests require no repeated IPC read during the first 29.999 idle seconds,
cover failures/retry and late notifications, and verify native start/close cleanup.
The supervisor still checks processes/resources/progress at 100 ms; frontend code
does not read worker progress files.

All 244 backend tests passed apart from five Windows GUI tests skipped on Linux;
all 67 frontend tests, Ruff lint/format, Prettier, Biome/TypeScript, production UI
and probe builds, and workflow YAML/shell/SHA-pin checks passed. The three source
workflows build the probe; release and standalone acceptance deliver it separately
to all three native jobs, which also run `test_history_events.py`. Publication
artifact selection and exact-archive gates are preserved.

A fresh Linux native archive passed CLI/worker/file checks and six phases:
graphics, diagnostics, network, workspace, first and reopen. The first shipping-UI
run received seven real native history notifications; its check requires a native
notification within ten seconds, so the 30-second fallback cannot mask a broken
publisher. Edited designs, 3D results, normal exit, log persistence and identical
results after reopening passed under Xvfb/Mesa llvmpipe. The local archive is
`UARC-v0.2.0-linux-x86_64.tar.gz`, SHA-256
`e4713c1e6d8822dd9dbf3fd5b49ed87b2f1ce4e2436ca57f22d51809b8399427`;
this validation filename does not replace the published v0.2.0 asset or tag.
Evidence is in `/tmp/uarc-architecture-final-checks-20261101/` and
`/tmp/uarc-architecture-probe-20261101/`, with test/build logs under the
`/tmp/uarc-architecture-` prefix. Hosted CI and Windows/macOS execution of this
patch remain unverified locally.

Single-stage/axis-centered geometry, the 64-component limit and Python 3.13.x
native packaging support remain explicit boundaries. Unsupported stages/pods and
off-axis design surfaces already fail validation. No staging physics, new Python
support range or runtime-library migration is implied by this performance work.

## macOS exit with a pending bridge reply (2026-12-29)

[Release run 52350487382](https://github.com/amuileum07/UARC/actions/runs/52350487382)
at `3440e97` passed every job except macOS arm64, whose `diagnostics` phase did not
exit within 180 seconds. Its report was `ok`, and the application log ended normally:
`preview_design` completed at 17:53:01.954, the native event loop stopped at 01.958
and `Application stopped` followed. Nothing was published.

pywebview 6.2.1 returns each bridge result with `evaluate_js()` on a non-daemon
thread. Its Cocoa backend waits for the answer without a limit, so a window that
closes first leaves a thread that Python joins forever. A stand-in window that never
answers reproduced this locally with pywebview's own `js_bridge_call`; the hang itself
was not reproduced on a Mac. v0.6.0 has the same path and passed by timing.

`end_calls_on_close` now stops waiting once the window's `closed` event is set. The
diagnostics phase issues bridge calls until the window disappears, on all three
platforms. The Windows app exited normally in this situation with and without the change.
