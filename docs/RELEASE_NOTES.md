Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## New since `v0.14.1`

This release corrects calculations. **Run important designs again: apogee, drag,
multi-stage and landing results can change.**

Fixed in flight calculations:

- **Multi-stage flights.** A joint that stayed closed added drag that does not exist.
  Flat ground with a weather file stopped the run, and a separated stage could climb
  through terrain. A parachute set to the height of a failed separation was listed as
  open but did not open.
- **Solid-motor equations removed.** RocketPy's `solid_propulsion` option never turned the
  rocket. Designs that used it now fly with the standard equations.
- **Fin wave drag** used half the correct aspect ratio. Automatic drag also works again
  when a motor mount or another tube sits inside the body.
- **Stability margin** had the wrong sign for one axis direction, and a simulated
  accelerometer away from the center of mass mixed two coordinate frames.
- **Fitting a flight record** now lets the simulated height fall after apogee. Landing
  drift no longer includes a point below the ground.

Fixed in SU2 analysis:

- **Solve some tables again.** Below Mach 0.5, tables made with body wall layers and
  square fins could stop before the drag had settled. On one test body the pressure drag
  was 28% too high. Saved tables are not corrected automatically.
- **Surface finish** now changes SU2 friction drag, and the mesh uses the bevel length
  measured in the CAD file.

Fixed in the firmware test:

- **Stricter checks.** A main parachute that opens too early, an ejection pulse shorter
  than 10 ms, and a charge fired before launch now fail. The 10 ms limit is an assumption,
  so check your igniter.
- **Closer to the boards.** PWM outputs, EEPROM commits, suspended tasks, each board's
  default pins and accelerometer range limits are simulated.

Fixed in files and the app:

- **Saving** works on FAT and network drives and keeps names such as `flight.v1.2`. A
  failure in the macOS save dialog is fixed, but not yet tried on a real Mac. Exported designs no longer contain folder paths from your computer.
- **OpenRocket import** reads inner tubes, filled transitions and automatic drag
  correctly, and warns about parachute spill holes.
- **Windows setup** locks a downloaded installer between the signature check and the start.

The eleven published student flights were calculated again. The mean absolute apogee error
is 7.5%, against 8.1% before. Designs open in both versions. See the
[validation record](https://github.com/amuileum07/UARC/blob/v0.14.2/docs/VALIDATION.md) and
[v0.14.0](https://github.com/amuileum07/UARC/releases/tag/v0.14.0) for automatic
installation of the STEP and CFD tools.

The firmware test runs on your PC, and a pass does not replace a test with the real
boards. See its scope and limits in the
[guide in Korean](https://github.com/amuileum07/UARC/blob/v0.14.2/docs/MCU_FIRMWARE_KO.md).

The first STEP conversion and the first SU2 analysis need an internet connection. Solved
`.uarc` files open and replay without these tools. Gmsh is AGPLv3+ software; it is not
part of the UARC downloads and runs as a separate program. On Linux it also needs a few
system libraries, and UARC shows the install command if they are missing. A complete SU2
solve after automatic installation was tried on Windows only. See the
[STEP and SU2 guide in Korean](https://github.com/amuileum07/UARC/blob/v0.14.2/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.14.2-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.14.2-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.14.2-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.14.2.

## Model limits

The angle-of-attack correction has limited validation at large angles and
high speeds. The axisymmetric body calculation omits fin effects on the wake.
The pressure taps do not establish accuracy for the entire base force.
SU2 uses a closed base without an exhaust plume in both thrust phases.
Subsonic SU2 drag can still be overestimated. For supported shapes flying at
or below Mach 1.2, prefer `transonic_v1`.
Predicted landing points missed by 0.2 and 1.3 km on the two real flights that could be
checked, and only one fell inside the 95% landing circle. Do not set a safety zone from
them alone, or use a predicted apogee time as the only parachute trigger. The stability margin has no flight measurement behind it.
The maximum supported Mach number is the last solved point, up to Mach 3.
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.14.2/docs/AERODYNAMICS.md)
before using the estimates.
