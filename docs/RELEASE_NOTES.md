Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## Highlights since `v0.6.0`

- **Drag up to Mach 1.2.** `transonic_v1` is the new recommended model. It covers fin
  edges, fin–body interference, launch guides, wave drag and the base drag rise near
  Mach 1. Eleven published student rockets give an apogee error of −4.5% on average,
  from −18.5 to +14.4%.
- **Fit to your own flight.** Import an altimeter CSV to compare a real climb with the
  prediction, then apply the fitted drag and thrust factors to later flights. No rocket
  with two real flights was available to confirm the next-flight prediction.
- **Altimeter apogee.** Results also show the height a barometric altimeter would read,
  which is lower than the true height on a warm day.
- **Stability margin.** Every design shows its CP and margin with the motor installed,
  and warns when the margin is negative, below 1 caliber or undefined.
- **Wider Monte Carlo.** Thrust, launch angle, parachute drag and parachute delay now
  vary too. With the recommended deviations, 10 of 11 real apogees fell inside the
  5–95% range.
- **Rail exit speed and maximum ascent acceleration** in the flight results.
- **Undo and redo**, and an **English interface** next to Korean.
- **Closing on macOS.** The app no longer stays running in the background when its
  window closes while a calculation is returning its result.

See the [comparison with real flights](https://github.com/amuileum07/UARC/blob/v0.7.0/docs/VALIDATION.md).

**Earlier designs.** Saved designs keep their drag model. Choose the Mach 0–1.2 model in
the drag settings to use it. New Monte Carlo analyses start with wider deviations.

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.7.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.7.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.7.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.7.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.7.0.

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
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.7.0/docs/AERODYNAMICS.md)
before using the estimates.
