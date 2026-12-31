Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## New since `v0.11.0`

- **Ejection charge.** Enter the powder mass, bay size, shear pins, friction and leaks to
  get the bay pressure and separation speed. If the pins hold, the stages stay together
  and the upper motor is not lit.
- **Separation results.** See the parting speed, the margin over the pins and a warning
  when the stages may touch again. A push can act off the body axis and turn the stages.
- **Landing spread for every stage.** Monte Carlo reports the center and the 50%, 90% and
  95% radii of each stage, in the results and in the CSV. It can also vary the separation
  strength and counts failed separations.

Fixed:

- A body falling tail first was sped up by its own drag and could be pushed hard sideways.
- Stages of a rocket with a measured mass weighed less after separation than before.
- The impulse of a damped shock cord was shown too high, and a cord turned a stage with
  propellant aboard incorrectly.
- RocketPy 1.13.0 turns a rocket with propellant aboard about a mirrored center of mass.
  UARC now corrects this.

**Results of single-stage designs change slightly** because of the last fix. For the 11
published student rockets, the mean absolute apogee error went from 8.3% to 8.1% and the
largest error from −18.5% to −16.6%. Drag or thrust factors fitted to a flight record in
an earlier version may shift a little; fit them again.

Limits:

- Multi-stage results and the ejection charge have not been compared with a real flight.
  Always settle the charge with a ground test.
- Heat lost to the bay walls and scatter in pin strength are not modelled. Neither are cord
  mass and tangling, parachute opening shock and the airflow between stages that have just
  separated.
- Stages that tumble on a cord can land tens of metres away after a very small change.
  Do not base a safety zone on one run.
- Replay ends when the uppermost stage lands.

Designs that do not use these new inputs still open in v0.11.0. A design with an ejection
charge, an off-axis push or a separation spread does not. See the
[v0.11.0](https://github.com/amuileum07/UARC/releases/tag/v0.11.0) release for the previous
changes.

The firmware test runs on your PC, and a pass does not replace a test with the real
boards. See its scope and limits in the
[guide in Korean](https://github.com/amuileum07/UARC/blob/v0.12.0/docs/MCU_FIRMWARE_KO.md).

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.12.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.12.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.12.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.12.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.12.0.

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
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.12.0/docs/AERODYNAMICS.md)
before using the estimates.
