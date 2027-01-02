Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## New since `v0.14.0`

Fixed:

- **Imported CAD parts are visible.** In a design without a body tube or nose cone, an
  imported STEP or STL part was listed but never drawn. UARC now shows its shape in 2D
  and 3D, with its mass, center of mass and inertia. A flight still needs a body tube or
  nose cone. In other designs, CAD parts no longer disappear when deselected, and 2D
  shows their real side outline.
- **CAD import no longer cancels itself** when terrain or weather updates while the file
  is being read.
- **Parts with a sharp cone tip** can be imported from STEP.

Improved:

- **3D view fits the parts** and has a button to fit them again.
- **Importing a CAD part is clearer.** Choose the whole file or one solid, and choose
  which file axis points to the nose. A new part starts at the rear end of the rocket.
- **Project panel** now separates rocket parts, flight setup, adding parts and importing
  files. If a whole-rocket STEP cannot be converted, UARC explains how to add it as a CAD
  part.

Flight calculations are the same as in v0.14.0, and designs open in both versions.
See [v0.14.0](https://github.com/amuileum07/UARC/releases/tag/v0.14.0) for automatic
installation of the STEP and CFD tools and
[v0.12.0](https://github.com/amuileum07/UARC/releases/tag/v0.12.0)
for ejection charges and separation results, with their limits.

The firmware test runs on your PC, and a pass does not replace a test with the real
boards. See its scope and limits in the
[guide in Korean](https://github.com/amuileum07/UARC/blob/v0.14.1/docs/MCU_FIRMWARE_KO.md).

The first STEP conversion and the first SU2 analysis need an internet connection. Solved
`.uarc` files open and replay without these tools. Gmsh is AGPLv3+ software; it is not
part of the UARC downloads and runs as a separate program. On Linux it also needs a few
system libraries, and UARC shows the install command if they are missing. A complete SU2
solve after automatic installation was tried on Windows only. See the
[STEP and SU2 guide in Korean](https://github.com/amuileum07/UARC/blob/v0.14.1/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.14.1-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.14.1-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.14.1-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

Keep the complete `UARC/` folder together, including `_internal/`. Python, uv,
pnpm and Node.js are not needed on the recipient's computer. Windows first-run
setup offers missing WebView2/.NET prerequisites for installation after consent.
The Linux build targets Ubuntu 22.04 or newer compatible desktop environments.
The Mac build uses a macOS 15 Apple Silicon runner and ships as a portable
executable folder without an `.app` installer. Other OS versions still need
native acceptance testing.
Intel Macs are not currently supported.

These builds have no developer code-signing certificate or Apple notarization.
Release checks cover frozen workers, file operations, installing the STEP reader and
mesher in the frozen app, and a native-webview/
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
Install the wheel from this GitHub pre-release with pip to get v0.14.1.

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
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.14.1/docs/AERODYNAMICS.md)
before using the estimates.
