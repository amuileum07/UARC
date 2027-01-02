# UNIST-AERO ROCKET SIMULATOR

**English** · [한국어](./README_KR.md)

[![PyPI version](https://img.shields.io/pypi/v/uarc-simulator)](https://pypi.org/project/uarc-simulator/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

UARC is a desktop rocket simulator for AERO, UNIST's undergraduate rocket club.
It combines a dockable design workspace with RocketPy flight calculations,
2D/3D rocket previews, weather profiles and terrain maps.

![UARC in use: rotating the rocket in 3D, splitting it into two stages with an ejection charge and a shock cord, opening the UNIST launch site, running the simulation, replaying the flight with the cord tension and event list, then showing the separation results and the landing spread of each stage](./.github/media/uarc-demo.webp)

_Recorded in UARC 0.12.2 with the built-in example rocket and a windless standard
atmosphere. The charge separates the rocket at apogee and both stages come down on
one parachute. The landing spread comes from 60 varied flights; the wait for them is
cut. The flight is replayed at 2× speed._

The version badge follows the latest published **uarc-simulator** release on
PyPI; it updates after publication without editing this README.

## Features

- Edit rocket components, materials, motors, tanks and recovery hardware;
  calculate mass, center of gravity and inertia with measured overrides.
- Design rockets with 2 to 4 stages: set separation, ejection charges with shear
  pins, upper-stage ignition and a shock cord between stages, then compare each
  stage's flight and landing spread.
- Preview the same design in SVG 2D and Three.js 3D views.
- Select launch locations by Korean/English place search, map picking or
  coordinates. Apply NOAA GFS / ECMWF IFS forecasts through Open-Meteo,
  University of Wyoming soundings, or CSV/Excel `.xlsx` profiles.
- Display terrain from AWS public DEMs, offline GeoTIFF/IMG files or optional
  OpenTopography requests. Use the frozen terrain for trajectory contact and
  show flight paths and predicted landing positions on the Cesium map.
- Save and reopen `.uarc` design files, import supported single-stage OpenRocket
  designs, inspect run history and plots, and export telemetry as CSV.
- Run seeded Monte Carlo trials and record simulated barometer, accelerometer
  and gyroscope measurements. See [flight analysis](./docs/FLIGHT_ANALYSIS.md)
  for desktop controls, CSV formats and a reproducible example.
- Estimate the [parachute igniter current](./docs/FLIGHT_ANALYSIS.md#parachute-ignition-circuit)
  from battery, wire and solder joint resistance.
- [Compare a real flight's altimeter log](./docs/FLIGHT_ANALYSIS.md#comparing-with-a-flight-record)
  with the prediction, fit a drag and a thrust factor to it and use them for the
  next flight.
- [Import a schematic or pin map](./docs/FLIGHT_SENSOR_INTEGRATION_KO.md)
  to select sensor presets and offline radio profiles for the current rocket.
  Try the [example pin map](./examples/avionics-pinmap.csv).
- [Convert a complete rocket STEP](./docs/STEP_ROCKET_KO.md) into editable
  tubes, a nose cone and fin sets (including automatic `square`, `double_wedge`
  and `hexagonal` fin cross-section recognition), mesh and solve whole-airframe
  3D RANS-SA pressure drag with local Gmsh and SU2 combined with flight-altitude
  compressible turbulent skin friction up to Mach 3, and launch a flight
  simulation with the current motor and site. Try the
  [sample STEP](./examples/rocket.step) or open the
  [converted design](./examples/rocket.uarc) without CAD or CFD dependencies.
- [Import STL parts and rigid STEP assemblies](./docs/DESIGN_INPUTS_KO.md),
  position and rotate them in 3D, and include their mass and inertia in flight.
  The first STEP conversion downloads Open CASCADE (50–70 MB) if it is missing.
- Estimate baseline drag for [supported airframes](./docs/AERODYNAMICS.md)
  up to Mach 3. Add fixed-configuration drag increments from paired CFD runs
  and estimate Monte Carlo input spreads from repeated observations with
  [CSV imports](./docs/DESIGN_INPUTS_KO.md).

### Avionics and telemetry

- Select from [14 sensor presets](./docs/FLIGHT_ANALYSIS.md#manufacturer-presets)
  with manufacturer references or enter custom noise settings.
- [Test the code of each flight computer](./docs/MCU_FIRMWARE_KO.md) in the app,
  with dual deployment, power cuts, FreeRTOS tasks, web pages and Bluetooth, and
  its radio link to the code of a ground station
  (guide in Korean). List the rocket's Teensy, ESP32 and RP2040 boards, choose an
  Arduino or PlatformIO folder for each, and see when that code releases the
  parachute in the current rocket's flight. This needs a C++ compiler on the PC.
- Run the club's [ESP32S3 flight code](./docs/AVIONICS_BENCH.md) at 200 Hz
  in a simulated flight. The [PC comparison](./docs/AVIONICS_OFFLINE_KO.md)
  covers faults, reboots and seeded flights with recovery feedback.
  See [P0 checks](./docs/AVIONICS_P0_KO.md) and the
  [landing and response measurements](./docs/FLIGHT_SENSOR_INTEGRATION_KO.md).
- Import Arduino, GitHub and ZIP packages with the
  [library manager](./docs/VIRTUAL_HARDWARE_KO.md). Test 49 IMU and barometer
  combinations over virtual I²C and replay control traces through
  [register and radio models](./docs/VIRTUAL_PROTOCOLS_KO.md).
- Build the [isolated USB bench](./docs/AVIONICS_BENCH.md#isolated-usb-boards)
  for ESP32-S3, Teensy 4.1, Teensy 4.0 or Raspberry Pi Pico (RP2040).
  [Radio telemetry](./docs/RADIO_TELEMETRY.md) supports offline replay,
  serial downlink and ground capture with LoRa and XBee 3 PRO.

## Install and run

### Desktop downloads

Download an archive from [GitHub Releases](https://github.com/amuileum07/UARC/releases).
Choose Windows x64, Linux x64 or macOS Apple Silicon. Extract the
**entire `UARC/` folder**, then open `UARC.exe` on Windows or `UARC` on Linux/macOS.
These downloads include Python and the application dependencies.

### Python package

The package is available on [PyPI](https://pypi.org/project/uarc-simulator/).
Python **3.13.x** is required. Other Python minor versions are not yet supported
by the tested native dependency/build combination.
Published packages include the built interface and example designs, so Node.js
and pnpm are only needed for source development.

For a quick launch with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uvx --python 3.13 --from uarc-simulator uarc
```

Choose one installation method:

| Tool                                     | Install                                        | Run          | Update                                           |
| ---------------------------------------- | ---------------------------------------------- | ------------ | ------------------------------------------------ |
| uv                                       | `uv tool install --python 3.13 uarc-simulator` | `uarc`       | `uv tool upgrade uarc-simulator`                 |
| pipx                                     | `pipx install --python 3.13 uarc-simulator`    | `uarc`       | `pipx upgrade uarc-simulator`                    |
| pip, in an activated virtual environment | `python -m pip install uarc-simulator`         | `uarc`       | `python -m pip install --upgrade uarc-simulator` |
| uvx, an isolated cached environment      | `uvx --python 3.13 --from uarc-simulator uarc` | Same command | Add `--refresh` to that command                  |

`uvx` is included with uv. For pipx setup, see the
[pipx installation guide](https://pipx.pypa.io/latest/how-to/install-pipx.html).
If an installed command is missing from your shell, use `uv tool update-shell`
or `pipx ensurepath`, then reopen the terminal.

For pip, first create a virtual environment with a Python 3.13 interpreter:

```bash
python3.13 -m venv .venv
```

On Windows, use `py -3.13 -m venv .venv` instead.
Activate it with `source .venv/bin/activate` on Linux/macOS, or
`.\.venv\Scripts\Activate.ps1` in Windows PowerShell, then use the pip commands
above. The distribution name is **uarc-simulator** and the launcher is **uarc**;
the PyPI package named `uarc` belongs to another project.

### Platform requirements

- **Windows:** the desktop checks for .NET Framework and WebView2 107+, and offers
  installation of missing prerequisites after consent. Python-package installs
  need an interpreter with Tcl/Tk for this setup window.
- **Linux:** the Python package installs PySide6/Qt; a graphical session and
  compatible system graphics libraries are still required.
- **macOS Apple Silicon:** the desktop uses the native WebKit webview.
  Python-package installs need macOS 14+ for the pinned rasterio wheels.
  Standalone downloads are built and checked on macOS 15. Intel Macs are not
  currently supported.

See [platform setup and packaging](./docs/PACKAGING.md) and
[Linux/Conda graphics troubleshooting](./backend/README.md#linux--conda-graphics-runtime).

## First steps

The interface opens in Korean. Choose **English** at the right end of the
navigation bar; the choice is kept for the next launch.

1. UARC opens an empty **New design**. In the **Project** panel, add a nose cone
   and body tube under **Add part** and choose a motor under **Motor ·
   Propellant**, or select **Open example rocket**. The example's values and the
   new design's 0.5 drag coefficient are synthetic; enter your own.
2. Open **Launch site** (the second button in the top navigation), choose the
   launch position and load terrain. New GUI projects start at UNIST and set
   launch elevation to terrain plus the editable pad height.
3. Set the launch time and timezone, preview a weather source and apply it.
4. Check the stability margin under the rocket preview. The header warns when it
   is negative or below 1 cal; the warning does not block a run.
5. Run with **F5**, then select the result to inspect charts and the mapped
   trajectory. Save the design with **Ctrl+S**.

Saved designs and runs retain their applied terrain/weather snapshots and input
assets. Fetching online data needs a connection; saved profiles can be replayed
offline. Available controls and data limits are described in the
[workspace guide](./frontend/README.md).

Command-line help and headless simulation are also available:

```bash
uarc --help
uarc --simulate my-rocket.uarc --design
uarc-data --help
```

## Model scope

UARC is an engineering preliminary-design tool under active development. Terrain
resolution, vertical datum and weather coverage affect trajectory and landing
predictions, and aerodynamic models must only be trusted inside their verified
physical envelopes. Full equations, comparison tables and raw audit data are in
[docs/AERODYNAMICS.md](./docs/AERODYNAMICS.md),
[docs/STEP_ROCKET_KO.md](./docs/STEP_ROCKET_KO.md),
[docs/VALIDATION.md](./docs/VALIDATION.md) and
[docs/validation/su2_highspeed_audit.json](./docs/validation/su2_highspeed_audit.json).

### Aerodynamic models and comparison results

- **Whole-rocket SU2 CFD (`su2_rans_sa_v1`, coasting, `α = 0°`).** All 85
  [benchmark calculations](./docs/AERODYNAMICS.md#transonic-and-supersonic-validation-audit-2026-12-25)
  converged. Predicted axial drag (`Cd0`) was **1.6–15.1% below** the
  [NACA RM A53D02](https://ntrs.nasa.gov/citations/19930087740) measurements
  at Mach 1.06–2.91 using same-scale models with approximate fin sections.
  On two square-base bodies from [NACA RM L53I01](https://ntrs.nasa.gov/citations/19930087913),
  the fine mesh gave **11–38% higher** drag at Mach 1.05 and 1.2 and
  **32–59% higher** drag at Mach 0.9. Prefer `transonic_v1` up to Mach 1.2
  for supported geometries. The example rocket's standard and fine meshes
  differed by 1.0–3.0% at Mach 1.05, 1.50 and 2.50.
  In separate model comparisons, UARC gave 4–15% lower power-off `Cd0` than
  RASAero II for the `ARCAS-Long` surrogate at Mach 1.05–2.96 and 9–25% lower
  than the wind tunnel, although the surrogate has the larger base. The subsonic
  `Caliber ISP` center of pressure differed by 0.06%.
  [STEP import](./docs/STEP_ROCKET_KO.md) supports six nose profiles and one
  set of 3–16 equally spaced, uncanted fins for SU2. Check that the selected
  section matches the machined fins. Flight callbacks update compressible
  turbulent skin friction using the local Reynolds number and surface roughness.
- **Optional SU2 body wall layers (`su2_rans_body_v1`).** Select SA or SST
  for the axisymmetric body and base, keeping 3D SA fin pressure. In
  [matched comparisons](./docs/AERODYNAMICS.md#su2-body-wall-layers) with
  six NACA airframes at Mach 0.9, 1.05 and 1.2, SST reduced mean absolute
  percentage error in total Cd from 42.8% to 21.4% for square bases and
  from 43.5% to 19.8% for boattails on the preview grid. Two short, steep
  boattail cases got worse. The body solve omits fin effects on the wake.
- **Compressible analytical/semi-empirical model (`compressible_v1`, Mach 0–3.0):**
  restricted to sharp `conical` noses (`L_N/D = 3–10`), contiguous equal-radius
  tubes and 3/4 thin sharp `double_wedge` trapezoidal fins (`t/c ≤ 0.05`,
  midchord sweep within `±10°`). Component building blocks are verified against
  NASA SP-3004 Taylor–Maccoll cone tables (`≤ 0.055%`), NACA TN 1371 2D double
  wedges (`≤ 0.68%`) and Herrin & Dutton `Mach 2.46` cylindrical base drag
  (`−0.37%`); transonic joins and 2D strip fins remain preliminary estimates
  without 3D fin-body interference. Against two blunt NACA bodies, with a cone and
  unswept fins standing in for the tested shapes, total Cd is 44–46% high at Mach 0.9
  and 9–21% high at Mach 1.05–1.2. Use `transonic_v1` near Mach 1.
- **Transonic model (`transonic_v1`, Mach 0–1.2, recommended):** adds nose, fin
  and boattail wave drag and the base drag rise to `subsonic_v2`. Flown through
  UARC's engine, [11 published student rockets](./docs/VALIDATION.md#published-student-rocket-flights-2026-12-29)
  with simulated peak Mach numbers of 0.25–1.01 give a mean signed barometric
  apogee error of −4.5% (range −17.5% to +10.6%) and a mean absolute percentage
  error of 7.5%. The 5th–95th percentile intervals covered 10 of 11
  height estimates after conversion from altimeter readings. The input spreads
  were chosen after seeing these errors. The [recovery audit](./docs/RECOVERY_VALIDATION_KO.md)
  compares two inferred touchdowns and two incomplete tracks separately.
  Do not use these predictions alone to set a safety zone.
- **Detailed subsonic model (`subsonic_v2`, Mach 0–0.7):** adds fin
  edges, fin–body interference and launch guides. Four Estes flight-test
  variants are matched within −14 to +23% on Cd (`subsonic_v1`: −51 to −4%).
  Apogee error is −3 to +1% for one student rocket and +6 to +10% for another.
  See [the comparison](./docs/AERODYNAMICS.md#comparison-with-flights).
- **Subsonic preliminary model (`subsonic_v1`, Mach 0–0.7):** pointed-nose,
  equal-radius cylindrical bodies with thin streamlined trapezoidal or
  elliptical fins (`−0.8%` to `−1.5%` finless and `±6.6–10.0%` finned vs
  OpenRocket 24.12). Total `Cd0` of six finned free-flight bodies with conical
  boattails up to 9° half-angle (NACA RM L53I01) is matched within `±0.017`,
  comparing the model at Mach 0.7 with tests at Mach 0.9.
  Flights exceeding Mach 0.7 halt explicitly.
- **[Angle of attack in flight](./docs/AERODYNAMICS.md#angle-of-attack-in-flight).**
  Geometry and SU2 tables retain their 0° values. On the rail and after
  release, the default flight model uses relative wind to adjust axial drag
  in both thrust phases. The empirical multiplier peaks at 1.30 at 17°.
  The desktop starter enables it for its synthetic constants. Imported
  manual curves keep their existing behavior unless explicitly enabled.

### Out-of-scope / unreliable regimes (use measured curves or external CFD)

- **Square-edged CAD fins in transonic/supersonic flight.** Switching the
  example rocket's SU2 fin section from `double_wedge` to `square` increased
  predicted total drag by **42% at Mach 2.0** and **48% at Mach 2.5**.
- **Powered exhaust-plume / base interaction (`power-on` drag):** `su2_rans_sa_v1`
  applies closed-base pressure drag to both thrust phases, and `compressible_v1`
  / `subsonic_v1` only exclude nozzle exit area geometrically without jet
  pressure ratio, temperature or plume-wake coupling.
- **Large incidence and separated flow.** The axial correction lacks
  independent flight validation, especially at large angles, in reverse
  flow and at high Mach. Fin cant, vortex separation, aeroheating and
  aeroelasticity remain outside the automatic drag models.
- **Boattails above Mach 0.7, transitions and external protuberances:** the default SU2
  model accepts conical transitions and boattails but overestimates the drag a
  boattail saves, by up to 2.9 times above Mach 1, and can rank boattail angles
  wrongly. Forward-facing shoulders, half-angles above 9° and transitions ahead of
  the fins have no experimental comparison. `compressible_v1` rejects changing
  diameters. Rail buttons/guides, launch lugs, camera shrouds, fin brackets and
  deployed airbrakes are excluded from every smooth baseline (add paired CFD
  increments via [`component_drag`](./docs/DESIGN_INPUTS_KO.md) or supply manual
  drag curves).
- **Laminar boundary-layer regimes (`Re_L < 1.6×10⁶`) and supersonic nose
  drag in SU2:** skin friction assumes fully turbulent flow from the nose
  tip (overpredicting subsonic drag on small laminar tunnel models by
  `+10–14%`). On fineness-3 noses at Mach 1.44–1.96 the SU2 nose pressure drag is
  `0.025–0.053` Cd above the NACA tests. This includes the plain cone, which is
  23–34% above the exact Taylor–Maccoll solution.
- **Mach > 3.0 (or exceeding the solved SU2 table limit):** not extrapolated;
  flight integration stops with an explicit error.

## Development roadmap

- **Aerodynamic accuracy.** The following work remains open.
  1. **Angle of attack.** Compare the empirical axial correction against
     measured loads across angles, Mach numbers and airframe shapes.
  2. **SU2 base drag.** Resolve the fins and their wake on a common 3D
     wall-layer mesh. Compare area-integrated base force against measurements
     and extend the [SA/SST tests](./docs/AERODYNAMICS.md#su2-body-wall-layers)
     beyond the current transonic sample.
  3. **Powered flight.** Model how the exhaust plume changes base pressure and
     compare powered and coasting drag on the same airframe.
  4. **Geometry.** Mesh airfoil fin profiles, refine the nose-tip shock region
     at Mach 2 and above, and validate paired SU2 drag increments across
     airbrake deployment angles.
- **Hardware verification.** Measure sensor and 200 Hz loop timing on the
  target boards, review the simultaneous sensor outage response and check
  isolation of test inputs from physical outputs in the original firmware.
- **Flight data validation.** Compare a team's own altimeter log with a run and
  correct the drag from it, validate parachute descent and landing on more
  flights, and quantify correlations between measured inputs.
- **CAD assembly.** Recognize curved transitions, diameter steps and cambered or
  one-sided fin sections in whole-rocket STEP files, and account for off-axis
  propellant while the motor burns.

## Documentation and development

| Topic                                                    | Guide                                     |
| -------------------------------------------------------- | ----------------------------------------- |
| Contributor quickstart, change routing and PR checks     | [Contributing](./CONTRIBUTING.md)         |
| System architecture, data flows, modules and doc index   | [Architecture](./docs/ARCHITECTURE.md)    |
| Source setup, checks and runtime data layout             | [Development](./docs/DEVELOPMENT.md)      |
| Desktop controls, weather, maps and result views         | [Workspace](./frontend/README.md)         |
| Python entry points, bridge API and storage              | [Backend](./backend/README.md)            |
| Component coordinates, mass properties and materials     | [Design](./docs/DESIGN.md)                |
| Drag equations and verification limits                   | [Aerodynamics](./docs/AERODYNAMICS.md)    |
| Supported `.ork` conversion                              | [OpenRocket import](./docs/OPENROCKET.md) |
| Executable/PyPI builds and manual releases               | [Packaging](./docs/PACKAGING.md)          |
| Feature verification, CI extension and release evidence  | [CI and release guide](./docs/CI_RELEASE_GUIDE.md) |
| Contribution conventions                                 | [Coding style](./CODING_STYLE.md)         |

Maintainers publish from **Actions → Release UARC → Run workflow**. The default
automatically increments the patch version; minor/major increments and an explicit
version override are available. See the [release procedure](./docs/PACKAGING.md#manual-github-actions-releases).
The **desktop_acceptance** option is enabled by default and verifies the final
archives' GUI, 3D and normal relaunch before publication.

Report reproducible problems through [GitHub Issues](https://github.com/amuileum07/UARC/issues).
For contributions, start with [CONTRIBUTING.md](./CONTRIBUTING.md),
[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) and
[CODING_STYLE.md](./CODING_STYLE.md).

## Contributors

[![UARC contributors](https://contrib.rocks/image?repo=amuileum07/UARC)](https://github.com/amuileum07/UARC/graphs/contributors)

## License

UARC is released under the [MIT License](./LICENSE).
Bundled third-party notices are in [Licenses](./Licenses/).
