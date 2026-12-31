Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## New since `v0.10.2`

- **Multi-stage rockets.** Split a design into 2 to 4 stages, or start from an automatic
  two-stage split. Each upper stage can have its own motor, which can be held back when
  the rocket tilts too far. The design view shows the stability margin after separation.
- **Separation.** Separate at motor burnout, at a set time, at apogee or at an altitude
  on the way down, with a delay and a push from a spring or charge.
- **Shock cord between stages.** Keep separated stages connected and see the peak
  tension, stretch and safety factor. The cord can break at a set load.
- **Results per stage.** Compare separation, ignition, apogee, speed and landing for each
  stage, see every path on the map, plot the cord tension during replay and export both
  as CSV.

Limits of this first version:

- Multi-stage results have not been compared with a real flight.
- The Monte Carlo landing area covers the uppermost stage only, and replay ends when that
  stage lands.
- Stages that tumble on a cord can land tens of metres away after a very small change.
  Do not base a safety zone on one run.
- Cord mass and tangling, parachute opening shock and the airflow between stages that
  have just separated are not modelled.

Single-stage designs calculate as before. Earlier versions cannot open a design that has
stages. See the [v0.10.2](https://github.com/amuileum07/UARC/releases/tag/v0.10.2) release
for the previous changes.

The firmware test runs on your PC, and a pass does not replace a test with the real
boards. See its scope and limits in the
[guide in Korean](https://github.com/amuileum07/UARC/blob/v0.11.0/docs/MCU_FIRMWARE_KO.md).

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.11.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.11.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.11.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.11.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

Keep the complete `UARC/` folder together, including `_internal/`. Python, uv,
pnpm and Node.js are not needed on the recipient's computer. Windows first-run
setup offers missing WebView2/.NET prerequisites for installation after consent.
The Linux build targets Ubuntu 22.04 or newer compatible desktop environments.
The Mac build uses a macOS 15 Apple Silicon runner and ships as a portable
executable folder without an `.app` installer. Other OS versions still need
native acceptance testing.
Intel Macs are not currently supported.

These builds have no developer code-signing certificate or Apple notarization.
Release checks cover frozen workers, file operations, and a native-webview/
JavaScript/bridge-preview check for the installed wheel and frozen executable.
The `desktop_acceptance` release option is enabled by default and adds checks
of the final archives' shipping UI, WebGL, 3D, normal close and saved-result
relaunch. The actual passed/skipped selection is appended to these release notes.
3D rendering on end-user GPUs and real Windows prerequisite installation still
need desktop validation. Windows requires WebView2 107+ for the UI's browser APIs.
HTTPS requests use bundled CA roots alongside system/custom roots, avoiding
build-machine certificate paths on macOS. Certificate verification remains on.
`SHA256SUMS.txt` lists archive checksums.

The `uarc_simulator-*.whl` and `.tar.gz` Python distributions include the interface
and starting designs. They need Python 3.13.x and the platform webview dependencies.
The Python package requires macOS 14+ on Apple Silicon for its
native rasterio wheel. Release checks also install the wheel in a fresh virtual
environment on all three targets and exercise GDAL and compressed NetCDF4 I/O.
Install the wheel from this GitHub pre-release with pip to get v0.11.0.

## Model limits

The angle-of-attack correction has limited validation at large angles and
high speeds. The axisymmetric body calculation omits fin effects on the wake.
The pressure taps do not establish accuracy for the entire base force.
SU2 uses a closed base without an exhaust plume in both thrust phases.
Subsonic SU2 drag can still be overestimated. For supported shapes flying at
or below Mach 1.2, prefer `transonic_v1`.
Predicted landing points missed by 0.2 and 1.0 km on the two real flights that could be
checked, and only one fell inside the 95% landing circle. Do not set a safety zone from
them alone, or use a predicted apogee time as the only parachute trigger. The stability margin has no flight measurement behind it.
The maximum supported Mach number is the last solved point, up to Mach 3.
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.11.0/docs/AERODYNAMICS.md)
before using the estimates.
