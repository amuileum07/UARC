Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## Highlights since `v0.4.0`

- **CAD assembly.** Place parts off axis, assign materials per solid, set fixed,
  sliding or revolute joints, and check for interference. Flight calculations
  now use the lateral center of gravity and products of inertia.
- **Whole-rocket STEP import.** UARC recognizes conical transitions and
  boattails, symmetric airfoil and compound-bevel fin sections, and spanwise
  thickness taper. Fin mass uses the measured profile. SU2 still requires a
  square, double-wedge or hexagonal approximation for curved or compound fins.
- **On-demand SU2 installation.** The Python application looks for `SU2_RUN`
  and then PATH. If no solver is available, it can download the official SU2
  8.6.0 build and verify the archive and executable checksums. Run
  `uarc-data install-su2` before going offline. The Intel macOS solver requires
  Rosetta 2 on Apple Silicon.
- **Boattails and transitions.** The subsonic model and SU2 mesher now follow
  conical diameter changes. SU2 retries a failed Mach point once with smaller
  time steps and the same convergence criteria. Free-flight comparisons show
  that it overestimates the drag reduction from boattails, particularly near
  and above Mach 1.

**Subsonic drag warning.** The desktop results and CLI report now flag any SU2
table containing a Mach number below 1. At Mach 0.9, fine-mesh total drag
coefficients for two bodies **without boattails** exceeded NACA RM L53I01
measurements by **32–59%**. The warning leaves calculated values unchanged.
For supported shapes flying at or below Mach 0.7, prefer `subsonic_v1`.

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.5.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.5.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.5.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.5.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.5.0.

## Model limits

Automatic drag estimates assume zero angle of attack and omit exhaust-plume
effects. SU2 uses a closed base during both powered and coasting flight.
The maximum supported Mach number is the last solved point, up to Mach 3.
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.5.0/docs/AERODYNAMICS.md#5-boattailed-bodies--naca-rm-l53i01)
before using the estimates.
