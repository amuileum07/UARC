Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## New since `v0.8.0`

- **Radios, web and Bluetooth in the firmware test.** Sketches can use WiFi, UDP,
  ESP-NOW, HTTP and web servers, Bluetooth LE and serial, SPI LoRa and nRF24 chips,
  and XBee in 802.15.4 or Zigbee mode. A simulated phone can visit the board.
- **Ground station.** Give it a place, a circuit and code, and run it with the rocket's
  code over a modelled radio link. Set MAC addresses, channels and network IDs; the
  report names the setting that keeps the two sides apart.
- **More parts.** Common GPS receivers, barometers, IMUs, radios, regulators, FRAM and
  flash can be chosen from the schematic or by hand. Sketches can fly two parachutes.
- **Igniter current margin.** Battery, wire, joint and igniter resistance give the
  current at the igniter. Monte Carlo trials keep a parachute closed when it is too low.
- **Descent and landing checks.** A flight record with GPS shows the landing error, sink
  speed and effective canopy area, and replays landing updates during descent, also
  over terrain. Monte Carlo adds landing circles, a separate upper wind and separate
  samples for each parachute. Measured pad wind can be entered.

The firmware test runs on your PC. Radio range and joining times are assumptions, and
HTTPS, over-the-air updates and Bluetooth pairing are not covered. A pass does not
replace a test with the real boards. See the
[guide in Korean](https://github.com/amuileum07/UARC/blob/v0.9.0/docs/MCU_FIRMWARE_KO.md).

## Fixed

- **Landing at sea.** Online terrain used the sea floor as the ground near coasts. New
  downloads use the water surface. Saved designs keep their terrain: load it again
  under Launch site to correct them.
- **3D flight view.** Selecting a result shows the whole flight from the side, and it
  stays in view when the panel changes size.
- `Wire.write(0)` compiles in the firmware test.

Other saved designs calculate as before. See the
[v0.8.0](https://github.com/amuileum07/UARC/releases/tag/v0.8.0) release for the
previous changes.

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.9.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.9.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.9.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.9.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.9.0.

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
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.9.0/docs/AERODYNAMICS.md)
before using the estimates.
