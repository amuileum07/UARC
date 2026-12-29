Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## Fixed since `v0.7.0`

- **Landings below the pad with applied weather.** Online weather starts at the pad's
  ground, so a run failed when the rocket landed on terrain even a few centimetres
  lower. Runs that use terrain now continue the weather up to 100 m below its lowest
  level: pressure rises with depth, while temperature and wind keep the lowest level's
  values. The result shows the depth when it is 1 m or more.
- **Monte Carlo.** One such landing no longer stops the whole analysis. The depth is
  saved for each trial.

A flight more than 100 m below the weather data, or above its top, still fails. Use a
weather file that starts lower in that case. See the
[check and its limits](https://github.com/amuileum07/UARC/blob/v0.7.1/docs/VALIDATION.md#landing-below-the-weather-data-2026-12-29).

Saved designs and the drag, fitting and stability features are unchanged; see the
[v0.7.0 release](https://github.com/amuileum07/UARC/releases/tag/v0.7.0) for those.

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.7.1/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.7.1-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.7.1-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.7.1-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.7.1.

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
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.7.1/docs/AERODYNAMICS.md)
before using the estimates.
