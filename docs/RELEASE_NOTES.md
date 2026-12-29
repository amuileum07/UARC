Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## New since `v0.7.1`

- **Test each flight computer's code.** Flight settings now has an MCU firmware test
  under the schematic import. Add the rocket's Teensy 4.1, Teensy 4.0, ESP32-S3, ESP32
  and RP2040 boards, choose a code folder for each, and UARC runs that code on your PC
  in the current rocket's flight. It shows when the parachute is released relative to
  the peak, which checks failed, the Serial output and a report.
- **Boards from the schematic.** An imported schematic or pin map offers its boards in
  the list. A pin map also fills in the deploy, arming and launch wire pins.
- **Two kinds of code.** Arduino and PlatformIO sketches run through a nominal flight,
  60 s on the pad, an unarmed flight and IMU and barometer dropouts. The club's
  flight code runs its complete PC suite.

The test needs a C++17 compiler; the app shows the install command when none is found.
The code stays on your PC and is never uploaded to a board. Design files do not
contain code or folder paths. Only choose code you trust, because it runs with your
user permissions. Board speed, memory, wiring, power, GPS, radios and links between
boards are not tested, so a pass does not replace a ground test with the real board.
See the [guide in Korean](https://github.com/amuileum07/UARC/blob/v0.8.0/docs/MCU_FIRMWARE_KO.md).

## Fixed

- **Terrain in the desktop downloads.** The portable builds lacked part of the terrain
  library, so they could not load terrain. Release checks now read a map file with the
  finished app. The PyPI package was not affected.
- `uarc-data import-terrain` reads a local map file without opening the app.

Saved designs and flight calculations are unchanged; see the
[v0.7.1](https://github.com/amuileum07/UARC/releases/tag/v0.7.1) and
[v0.7.0](https://github.com/amuileum07/UARC/releases/tag/v0.7.0) releases for the
previous changes.

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.8.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.8.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.8.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.8.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.8.0.

## Model limits

The angle-of-attack correction has limited validation at large angles and
high speeds. The axisymmetric body calculation omits fin effects on the wake.
The pressure taps do not establish accuracy for the entire base force.
SU2 uses a closed base without an exhaust plume in both thrust phases.
Subsonic SU2 drag can still be overestimated. For supported shapes flying at
or below Mach 1.2, prefer `transonic_v1`.
Predicted landing points missed by 0.2–2.1 km on three real flights. Do not set a
safety zone from them alone, or use a predicted apogee time as the only parachute
trigger. The stability margin has no flight measurement behind it.
The maximum supported Mach number is the last solved point, up to Mach 3.
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.8.0/docs/AERODYNAMICS.md)
before using the estimates.
