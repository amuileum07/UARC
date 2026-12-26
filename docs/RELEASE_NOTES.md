Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

Highlights since `v0.3.0`:

- **Whole-rocket STEP import & SU2 3D CFD (`su2_rans_sa_v1`, Mach 0.05–3.0):**
  recognizes cylindrical body tubes, fitted nose cones and radial fin sets
  (including automatic `square`, `double_wedge` and `hexagonal` fin section
  classification) from closed STEP assemblies, generates 3D symmetry-sector
  Gmsh meshes with optional local SU2 8.x RANS-SA solving, combines converged
  3D pressure drag with dynamic flight-altitude compressible turbulent skin
  friction, and stores portable `.uarc` drag tables that replay without CAD/CFD
  dependencies.
- **High-speed aerodynamic validation audit:** verified across 85 converged 3D
  RANS-SA benchmark runs against NACA RM A53D02 free-flight data, NACA RM L53K17
  / A52H28 fineness-3 nose wave-drag data, RASAero II (`Caliber ISP` and
  `ARCAS-Long`) and NASA TN D-4013/4014; full comparison tables and out-of-scope
  regimes are documented in `docs/AERODYNAMICS.md` and `README.md`.
- **CAD assembly, flight analysis & avionics benches:** adds STL/rigid-STEP CAD
  parts, paired CFD `component_drag` CSV increments, Monte Carlo dispersion and
  manufacturer sensor presets, KiCad/pin-map schematic recognition, offline
  avionics/virtual-hardware/protocol benches and LoRa/XBee radio telemetry
  simulation.

Existing `.uarc` input/result formats remain backward-compatible. Local
diagnostics retain rotating JSON Lines `uarc.log`, `native.log` and per-run
`solver.log`; no remote telemetry is sent.

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the downloaded wheel with pip, or after PyPI publication use
`pipx install --python 3.13 uarc-simulator`,
`uv tool install --python 3.13 uarc-simulator`, or
`uvx --python 3.13 --from uarc-simulator uarc`. PyPI publication is an optional
manual workflow step, so GitHub assets may be available before the PyPI project
is published.

Aerodynamic drag predictions are preliminary engineering estimates valid only
inside their verified envelopes (for example, coasting `α = 0°` clean
cylindrical airframes with actual `double_wedge`/`hexagonal` fin sections in
`su2_rans_sa_v1`; powered plumes, boattails, protuberances, nonzero angle of
attack and `Mach > 3` are unmodeled). See `docs/AERODYNAMICS.md`,
`docs/PACKAGING.md` and license notices for scope.
