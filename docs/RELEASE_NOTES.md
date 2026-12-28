Portable desktop builds for Windows x64, Linux x64 and macOS Apple Silicon.

## Highlights since `v0.5.0`

- **Angle-of-attack drag in flight.** Crosswinds and changes in attitude now
  affect axial drag on the launch rail and after rail exit. The empirical
  correction preserves the coefficient at 0° and peaks at a 30% increase
  at 17°. Geometry models and whole-rocket SU2 tables use it by default.
  Manual drag curves keep their previous behavior unless you opt in.
- **Optional SU2 wall layers.** Select SST or SA in the Python app or use
  `uarc-data su2-rocket --body-layers SST`. UARC combines an axisymmetric
  body and base calculation with 3D SA fin pressure. The original 3D solver
  remains the default. Compare signed base drag, maximum y+ and convergence
  in the results panel. Saved designs retain these diagnostics.
- **Measured comparisons.** Across six NACA airframes at Mach 0.9, 1.05 and
  1.2 on the preview mesh, SST reduced mean absolute percentage error in
  total drag from 42.8% to 21.4% for square bases and from 43.5% to 19.8%
  for boattails. Two short, steep boattail cases got worse. The
  [validation report](https://github.com/amuileum07/UARC/blob/v0.6.0/docs/SU2_BODY_VALIDATION_KO.md)
  separates total drag from local base pressure measurements.

**Replaying earlier designs.** Flight results can change at nonzero incidence
even when the saved drag table is unchanged. Turn off the angle-of-attack
correction to reproduce the previous axial drag behavior.

Whole-rocket STEP conversion needs Open CASCADE and new SU2 solves need Gmsh
in the Python environment. The portable apps can open and replay previously
solved `.uarc` files without these tools. See the
[STEP and SU2 guide](https://github.com/amuileum07/UARC/blob/v0.6.0/docs/STEP_ROCKET_KO.md).

## Downloads

| Download | Architecture | Launch after extracting the entire archive |
| --- | --- | --- |
| `UARC-v0.6.0-windows-x86_64.zip` | Windows x64 | `UARC/UARC.exe` |
| `UARC-v0.6.0-linux-x86_64.tar.gz` | Linux x64 | `./UARC/UARC` |
| `UARC-v0.6.0-macos-arm64.tar.gz` | Mac Apple Silicon | `./UARC/UARC` |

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
Install the wheel from this GitHub pre-release with pip to get v0.6.0.

## Model limits

The angle-of-attack correction has limited validation at large angles and
high speeds. The axisymmetric body calculation omits fin effects on the wake.
The pressure taps do not establish accuracy for the entire base force.
SU2 uses a closed base without an exhaust plume in both thrust phases.
Subsonic drag can still be overestimated. For supported shapes flying at
or below Mach 0.7, prefer `subsonic_v1`.
The maximum supported Mach number is the last solved point, up to Mach 3.
See the [aerodynamic comparisons and limits](https://github.com/amuileum07/UARC/blob/v0.6.0/docs/AERODYNAMICS.md)
before using the estimates.
