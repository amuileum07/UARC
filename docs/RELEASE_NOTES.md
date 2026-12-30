Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## New since `v0.9.0`

- **Flight replay.** Play a result at 0.25× to 30×. The map, graph, gauges and value
  table follow the same time, and positions between saved samples are interpolated.
  Playback now starts at 1× instead of 3×.
- **Rocket on the map.** A 6 DOF result shows the designed rocket with its calculated
  attitude and its open parachutes. View it from the side, from above, following the
  rocket or along its nose. The path is colored by flight phase.
- **Live gauges and events.** Twelve readings include Mach number, dynamic pressure,
  angle of attack, mass and height above the terrain. Jump to rail exit, burnout,
  Max Q, apogee, parachute opening or landing from the event list.
- **Graph measurements.** Drag on the graph to move the time, zoom in, and set a
  reference point to read the change over an interval.

The rocket and parachutes are drawn larger than life. After a parachute opens, the
rocket keeps its last calculated attitude. 3 DOF results show a dot.

Saved designs calculate as before. Runs saved by earlier versions can be replayed, but
some gauges show — until you rerun them with the same inputs. See the
[v0.9.0](https://github.com/amuileum07/UARC/releases/tag/v0.9.0) release for the
previous changes.

The firmware test runs on your PC, and a pass does not replace a test with the real
boards. See its scope and limits in the
[guide in Korean](https://github.com/amuileum07/UARC/blob/v0.10.0/docs/MCU_FIRMWARE_KO.md).

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.10.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.10.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.10.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.10.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.10.0.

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
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.10.0/docs/AERODYNAMICS.md)
before using the estimates.
