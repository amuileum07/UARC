# Independent preliminary drag models

Select the model in **로켓 전체 → 기체 항력 → 항력 계산 방식**:

| Model | Range | Geometry |
| --- | --- | --- |
| Manual (`automatic_drag: null`) | Defined by the input curve | Existing design capabilities |
| `transonic_v1` (recommended) | Mach 0–1.2 | `subsonic_v2` plus wave drag and the base drag rise; conical, ogive, parabolic or Haack nose |
| `subsonic_v2` | Mach 0–0.7 | `subsonic_v1` plus fin edges, fin–body interference and launch guides |
| `subsonic_v1` | Mach 0–0.7 | Existing pointed-nose / streamlined-fin estimate |
| `compressible_v1` | Mach 0–3 | Conical nose; optional thin sharp double-wedge trapezoidal fins |
| `su2_rans_sa_v1` (`su2_drag`) | Mach 0.05–3 (up to solved table `max_mach`) | Converted [whole-rocket STEP](./STEP_ROCKET_KO.md) exterior (all supported pointed nose shapes; 3–16 radial fins with `square`, `double_wedge`, or `hexagonal` section), closed base, zero incidence |

Old designs and imports retain their
manual `power_off_drag` / `power_on_drag` inputs. Switching modes preserves those
values. Automatic geometry and its model version are serialized in the worker
input; callbacks are rebuilt inside the worker, including saved-run replay.
Design exports store the model choice and original component values.

This is an engineering **estimate for preliminary design**, not a validated
replacement for measured drag curves. Similarity to another simulator does not
establish accuracy. The baseline uses no CFD or external simulator tables.
An optional [component drag import](DESIGN_INPUTS_KO.md) adds the difference
between paired CFD cases on a common reference area, independently of the baseline.
Material density changes mass and inertia. The boundary layer is assumed fully
turbulent from the leading edge.

## Angle of attack in flight

**로켓 전체 → 기체 항력 → 받음각 항력 보정** controls the flight model.
The reference tables still show axial `Cd0` at 0°. On the rail and in free
flight, the correction uses the instantaneous velocity relative to the air
in both powered and coasting flight. It requires no additional SU2 solves.

RocketPy 1.13 passes two body-plane angles in radians. For air-relative
velocity `(vx, vy, vz)` in body coordinates, they are `α = atan2(vy, vz)`
and `β = atan2(vx, vz)`. Both use the same axial speed. For forward flow,
the total angle to the nose is
`θ = atan(hypot(tan α, tan β)) = atan2(hypot(vx, vy), vz)`.
This accounts for crosswind from any direction without treating sideslip
as a second independent drag increment.

The [flight correction](../backend/app/incidence_drag.py) uses two cubic
segments with the values and zero slopes specified by Sampo Niskanen in
[*OpenRocket technical documentation*, §3.4.7, p. 53](https://dept.aem.umn.edu/~./faculty/flaten/Rocketry_Remote_Lessons_Fall_2017/OpenRocketTechnicalDocumentationVersion13_05.pdf#page=62).
With `s(u) = u²(3 − 2u)`, the signed axial coefficient for forward flow is

| Total incidence | `CA / Cd0` |
| --- | --- |
| 0° to 17° | `1 + 0.30 s(θ / 17°)` |
| 17° to 90° | `1.30 s((90° − θ) / 73°)` |

At 0° the multiplier is exactly 1. The peak increase of 30% applies to
the **axial component** at the same Mach, Reynolds number and thrust phase.
RocketPy applies `Fz = −q A_ref CA` and computes normal forces separately.
Adding their projection along the relative wind to `CA` would count that
force twice. At 90° the axial term vanishes. For tail-first motion UARC
mirrors the curve about 90° and reverses its sign to oppose axial motion.
This is a numerical extension. Large angles, flow separation, reverse flow
and the correction at transonic or supersonic speeds lack independent
validation. The [regressions](VALIDATION.md#angle-of-attack-drag-2026-12-28)
check implementation and continuity with earlier results.

- A design's `angle_of_attack_drag` defaults to `auto`. It selects
  `niskanen_v1` for both automatic models and whole-rocket SU2. Manual
  curves keep their original behavior, including any measured angle dependence.
  The desktop starter explicitly enables the correction for its synthetic
  constants. Switch to `auto` when replacing those with measured curves.
- Explicit `niskanen_v1` treats a manual input as `Cd0` and evaluates
  angle-dependent tables at `α = β = 0`. Select `off` for the original law.
  The setting persists when switching between drag sources.
- With `off`, the supplied drag keeps its size but always opposes axial motion: it
  reverses for tail-first flow and passes zero smoothly within 10° of broadside. RocketPy
  alone pushes toward the tail at every angle, which accelerates a rocket that falls
  tail first.
- Surface lift uses the angle to the nearer end of the body axis, so straight tail-first
  flow gives no side force. RocketPy extends the small-angle slope to 180°.
- Fixed component increments are added after the correction and follow the flow
  direction in the same way. A Monte Carlo
  drag factor scales the resulting coefficient. Mach limits stay in force.
- Compiling a design resolves the mode before sending it to a worker.
  Saved run inputs without this field replay with `off`. Recompiling an
  older design without the field uses `auto`.

## Whole-rocket SU2 3D RANS-SA model (`su2_rans_sa_v1`)

`su2_rans_sa_v1` solves zero-incidence axial drag on `A_ref = πR²` across user-selected
ascending Mach numbers in `[0.05, 3.0]` for any airframe converted from a
[whole-rocket STEP](./STEP_ROCKET_KO.md) (contiguous tubes joined by conical
transitions and boattails, any
supported sharp nose cone—`conical`, `ogive`, `parabolic`, `elliptical`,
`lvhaack`, `vonkarman`—and one equal-spaced radial fin set of 3–16 uncanted
fins):

`Cd0(M, Re_D) = Cd_pressure_SU2(M) + Cd_friction_turbulent(M, Re_D, ks)`.

### 3D fin sections, meshing, and pressure–friction stress decomposition

1. **Fin cross-section geometry (`square`, `double_wedge`, `hexagonal`):**
   during STEP import, `app/importers/airframe.py` slices each projecting fin at
   15 spanwise stations and classifies its chordwise thickness distribution into
   a square-edged plate (`square`), symmetric 50%-chord diamond (`double_wedge`),
   or symmetric leading/trailing-edge bevel (`hexagonal`; the SU2 mesh uses the
   bevel length measured in the CAD file, or 25% of the chord without one), supporting
   both uniform physical thickness `t` and uniform thickness-to-chord `t/c`
   taper. Curved symmetric sections are kept as `airfoil` and other symmetric
   faceted sections as `beveled`; the SU2 mesher does not reproduce either and
   requires an explicit choice of one of the three shapes. Users can also select or override `fin_section` in the SU2 panel or via
   `uarc-data su2-rocket --fin-section` when a CAD assembly omitted machined fin
   bevels. `app/su2_mesh.py` lofts the corresponding 3D solid (`occ.addThruSections`)
   into the `1/(2n)` symmetry-sector domain and refines tetrahedral sizing around
   the nose apex (`0.26 h + 0.14 r_apex`), forebody shock layer, fin surfaces,
   and closed-base recirculation wake (`2.5 R` downstream).
2. **Transonic and supersonic SU2 numerics:** `app/su2.py` runs SU2 8.x
   (`SOLVER= RANS`, `KIND_TURB_MODEL= SA`, `CONV_NUM_METHOD_FLOW= ROE`,
   `ENTROPY_FIX_COEFF= 0.05`, `MUSCL_FLOW= YES`, `VENKATAKRISHNAN` slope limiter,
   adaptive CFL ramping for `M ≥ 0.5`, `FGMRES + LU_SGS`, and
   `WRT_FORCES_BREAKDOWN= YES`). Every Mach point must run at least 300
   iterations (`CONV_STARTITER = 700` for `M < 0.2`, `450` for `0.2 ≤ M < 0.5`,
   `550` for `M ≥ 0.5`) and satisfy SU2's internal convergence criteria plus
   UARC's 60-iteration tail checks (`max log10 RMS(ρ) ≤ -4.5`, residual drop
   `≥ 1.5`, and peak-to-peak `Cd` range `≤ 0.5%` of total `Cd`).
3. **Why pressure and turbulent wall shear are decomposed:** on unstructured
   tetrahedral grids without `y+ ≈ 1` anisotropic prism layers, raw Navier–Stokes
   wall velocity gradients underpredict turbulent skin friction by two orders of
   magnitude (`Cd_viscous ≈ 0.00026`), while SU2 8.6.0's adiabatic
   `STANDARD_WALL_FUNCTION` diverges on compressible heat-flux walls and fails
   Newton `y+` convergence on sharp tetrahedral corners; post-hoc prism or
   simplicial boundary-layer inflation across `< 2°` wedge fin edges on symmetry
   planes introduces high control-volume skewness in vertex-centered median-dual
   FVM. Conversely, clean 3D RANS-SA tetrahedral solves capture 3D wave, form,
   fin-body interference, and closed-base wake pressure drag accurately. UARC
   therefore extracts only the converged 3D pressure drag
   `Cd_pressure = max(0, mean(CD_tail) - CD_viscous_raw)` from SU2's
   `forces_breakdown.dat` (preventing double-counting) and evaluates compressible
   turbulent skin friction on the exact body and fin wetted areas via NACA
   Report 793 + Barrowman Eqs. 4-12/13 (`friction_drag` in `app/su2_drag.py`).
   Zero empirical tuning constants are introduced, and `Su2Function` updates
   turbulent skin friction dynamically for local flight-altitude `Re_D(t)` and
   equivalent sand-grain roughness `ks` during 6-DOF trajectory integration
   (falling back to legacy `Cd(M)` linear interpolation for older saved tables
   with `surfaces = []`).

### Transonic and supersonic validation audit (2026-12-25)

Reproduce all 85 live 3D RANS-SA benchmark runs (with Open CASCADE and Gmsh;
SU2 8.6.0 is downloaded when absent) from `backend/`:

```powershell
python scripts/validate_su2_highspeed.py --output ../docs/validation/su2_highspeed_audit.json
```

The retained output is [validation/su2_highspeed_audit.json](validation/su2_highspeed_audit.json).
All **85/85** SU2 runs across `Mach 0.05–3.00` converged without failure (versus
failed convergence at `Mach 0.60, 0.95, 2.50` and `-16.8%` subsonic / `+18.8%`
supersonic bias in the pre-upgrade square-fin pure-tet baseline).

#### 1. Canonical conical + finned rocket (`examples/rocket.uarc`), fin sections, and mesh convergence

Geometry: `D = 50 mm`, `L = 800 mm` (`L/D = 16`), `L_N/D = 4` conical nose, four
trapezoidal fins (`c_root = 120 mm`, `c_tip = 60 mm`, `span = 65 mm`, `t = 2 mm`).
Comparing `su2_rans_sa_v1` (`standard` 1/8-sector mesh, `40,471` cells) against
`compressible_v1` (Taylor–Maccoll cone + Busemann 2D double-wedge + Fleeman base):

| Mach | `compressible_v1` coast Cd0 | SU2 `double_wedge` Cd0 (`Cd_p` + `Cd_f`) | Diff vs `compressible_v1` | SU2 `hexagonal` Cd0 | SU2 `square` Cd0 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.05 | 0.54992 | 0.60846 (0.18717 + 0.42129) | +10.65% | — | — |
| 0.30 | 0.43609 | 0.46193 (0.16356 + 0.29836) | +5.92% | 0.47664 | 0.61877 |
| 0.60 | 0.43097 | 0.42104 (0.16219 + 0.25885) | −2.30% | — | — |
| 0.80 | 0.46436 | 0.42734 (0.18614 + 0.24120) | −7.97% | 0.45568 | 0.57680 |
| 0.95 | 0.52704 | 0.47398 (0.24424 + 0.22975) | −10.07% | — | — |
| 1.05 | 0.59573 | 0.55556 (0.33292 + 0.22264) | −6.74% | 0.59772 | 0.72595 |
| 1.20 | 0.54826 | 0.49994 (0.28736 + 0.21258) | −8.81% | 0.53894 | 0.66101 |
| 1.50 | 0.45765 | 0.44482 (0.25070 + 0.19412) | −2.80% | 0.48191 | 0.60308 |
| 2.00 | 0.37000 | 0.38035 (0.21313 + 0.16722) | +2.80% | 0.41639 | 0.54100 |
| 2.50 | 0.31236 | 0.32962 (0.18505 + 0.14457) | +5.53% | 0.36367 | 0.48923 |
| 3.00 | 0.27032 | 0.28759 (0.16188 + 0.12571) | +6.39% | — | — |

3-level mesh sensitivity on `double_wedge` (`preview`: `22,328` cells, `standard`:
`40,471` cells, `fine`: `89,040` cells): `standard` differs from `fine` by
**`+1.00%` at `M = 1.05`**, **`+1.54%` at `M = 1.50`**, **`+2.96%` at `M = 2.50`**,
and `+7.45%` at subsonic `M = 0.30` (where base recirculation pressure is most
grid-sensitive). `preview` is 7–10% above `fine` at these supersonic points and 16.5%
above it at `M = 0.30`, where refinement has not converged. On this rocket the standard-mesh `square` results exceed
`double_wedge` by 42.2% at Mach 2.0 and 48.4% at Mach 2.5, using
`100 × (Cd_square / Cd_double_wedge − 1)`.

#### 2. Free-flight fin-stabilized rocket experiment — [NACA RM A53D02 (James & Carros, 1953)](https://ntrs.nasa.gov/citations/19930087740)

The [benchmark](../backend/scripts/validate_su2_highspeed.py) uses the dimensions of the Ames Supersonic Free-Flight Wind Tunnel model
(`D = 6.35 mm`, `L = 63.5 mm`, `L/D = 10`, `L_N/D = 4` tangent-ogive nose, four
cruciform `t/c = 0.04` trapezoidal fins with unswept trailing edges).
The fin sections are approximations. The [original report, Fig. 1](https://ntrs.nasa.gov/api/citations/19930087740/downloads/19930087740.pdf)
shows a blunt trailing edge and three leading-edge profiles. The generated
STEP models use a symmetric bevel at **both** edges or a flat plate of constant
thickness. `import_step_rocket` classified them as `"hexagonal"` and `"square"`.
The drag differences below therefore include geometry differences. Table I
gives experimental Reynolds numbers and scatter for the basic model. The
authors report an average within-round scatter of about ±3%. The
[audit](validation/su2_highspeed_audit.json) records the separate sea-level
Reynolds numbers used in the calculations.

| Mach (exp) | `Re_L` (`10⁶`) | Measured free-flight Cd0 | UARC SU2 Cd0 (`Cd_p` + `Cd_f`) | Difference | Documented model boundary-layer state (Figs. 7 & 15) |
| --- | ---: | ---: | ---: | ---: | --- |
| 0.598 | 0.86 | 0.360 | 0.3977 (0.1765 + 0.2212) | +10.48% | Predominantly laminar (`Re_L < Re_T ≈ 1.6×10⁶`) |
| 0.901 | 1.28 | 0.365 | 0.4170 (0.2196 + 0.1974) | +14.25% | Predominantly laminar (`ΔCd_f,turb−lam ≈ 0.05`) |
| 1.060 | 1.54 | 0.536 | 0.5273 (0.3403 + 0.1869) | −1.63% | Transitional (`Re_L ≈ Re_T`) |
| 1.320 | 1.90 | 0.514 | 0.4760 (0.3043 + 0.1717) | −7.39% | Transitional |
| 1.580 | 2.30 | 0.453 | 0.4346 (0.2765 + 0.1581) | −4.07% | ~30% turbulent aft body |
| 1.950 | 2.90 | 0.448 | 0.3867 (0.2458 + 0.1408) | −13.68% | ~45% turbulent |
| 2.300 | 3.50 | 0.391 | 0.3474 (0.2208 + 0.1266) | −11.14% | ~55% turbulent |
| 2.560 | 3.80 | 0.380 | 0.3227 (0.2055 + 0.1172) | −15.08% | ~60% turbulent |
| 2.910 | 4.30 | 0.324 | 0.2938 (0.1878 + 0.1060) | −9.33% | ~63% turbulent |

- Subsonic overprediction (`+0.038` to `+0.052` Cd) is physically explained by
  Figs. 7 and 15 of NACA RM A53D02: natural transition on the 2.5-inch model
  occurred at `Re_T ≈ 1.6×10⁶`, keeping the model laminar below `M ≈ 1.1`,
  whereas UARC models flight-scale rockets as fully turbulent.
- In Fig. 17's fin leading-edge study, replacing beveled fins with blunt
  rectangular leading edges increased measured total `Cd0` by **`+0.035` at
  `M = 2.30`** and **`+0.020` at `M = 2.91`**; UARC SU2 predicts **`+0.0272` at
  `M = 2.30`** (`0.3746` vs `0.3474`) and **`+0.0223` at `M = 2.91`** (`0.3161`
  vs `0.2938`).

#### 3. Fineness-3 nose transonic/supersonic wave-drag hierarchy — [NACA RM L53K17](https://ntrs.nasa.gov/citations/19930087953) & [NACA RM A52H28](https://ntrs.nasa.gov/citations/19930087249)

Evaluating `conical`, `parabolic`, `ogive`, `lvhaack`, and `vonkarman` noses of
fineness `L_N/D = 3.0` (`D = 50 mm`, `L_N = 150 mm`, `Re_L ≈ 0.9–2.2×10⁷`) on an
identical cylindrical afterbody with minimal `1 mm` double-wedge fins, isolated
forebody surface-pressure integration (`x ≤ L_N`) yields:

| Mach | Conical `Cd_nose,p` (SU2 / NACA) | Parabolic `Cd_nose,p` (SU2 / NACA) | Tangent Ogive `Cd_nose,p` (SU2) | LV-Haack `Cd_nose,p` (SU2 / NACA) | Von Kármán `Cd_nose,p` (SU2 / NACA) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.80 | 0.0591 / — | 0.0431 / — | 0.0428 | 0.0383 / — | 0.0380 / — |
| 1.05 | 0.1461 / 0.163 | 0.1190 / 0.088 | 0.1173 | 0.1062 / 0.070 | 0.1058 / 0.068 |
| 1.20 | 0.1545 / 0.144 | 0.1597 / 0.111 | 0.1591 | 0.1491 / 0.106 | 0.1351 / 0.084 |
| 1.44 | 0.1429 / 0.118 | 0.1653 / — | 0.1659 | 0.1603 / 0.115 | 0.1393 / 0.090 |
| 1.96 | 0.1293 / 0.103 | 0.1621 / — | 0.1617 | 0.1606 / 0.110 | 0.1357 / 0.083 |

SU2 reproduces the experimental transonic wave-drag ordering
`Von Kármán < LV-Haack < Ogive < Parabolic << Conical` at `M = 0.80–1.05` and
keeps `Von Kármán` lowest through `M = 1.44`. Above that the nose drag is too high
for every shape with a measurement: by `0.045–0.049` Cd at `M = 1.44` and
`0.051–0.053` at `M = 1.96` for the Haack-series noses, and by `0.025–0.026` for the
cone. The exact Taylor–Maccoll solution for this cone is `0.1165` and `0.0965`, so SU2
is 23% and 34% above it. The blunt-tip slope of the Haack series (`r ∝ x^(3/4)`)
therefore explains only part of the error. At `M = 1.96` it also puts `conical`
(`0.1293`) `0.0064` below `vonkarman` (`0.1357`), opposite to the tests. Note also that RocketPy's `parabolic` profile is a full
tangent parabola (`K' = 1`), closer to a tangent ogive than Stoney's `K' = 3/4`
parabolic series.

#### 4. RASAero II & NASA sounding-rocket comparisons (`LOC/Precision Caliber ISP` and `ARCAS-Long`)

- **RASAero II Users Manual Example Rocket 1 (`LOC/Precision Caliber ISP`, pp. 117–121, `hexagonal` fins):**
  subsonic center of pressure from nose tip is **`46.28 in`** in UARC versus
  **`46.25 in`** in RASAero II (`0.06%` difference). Clean-airframe UARC SU2
  `Cd0` at `M = 0.40, 0.60, 0.80, 0.90, 1.05, 1.20` is
  `0.4438, 0.4305, 0.4342, 0.4516, 0.5514, 0.5271`, compared with RASAero II's
  Fig. 145 curve (`0.450, 0.468, 0.483, 0.535, 0.715, 0.675`), which includes two
  `0.375 × 0.3438 in` rail guides (adding `~0.04–0.05` subsonic and higher
  transonic parasitic wave drag).
- **Flush-base cylindrical `ARCAS-Long` surrogate vs [NASA TN D-4013](https://ntrs.nasa.gov/citations/19670020050), [NASA TN D-4014](https://ntrs.nasa.gov/citations/19670020031), and RASAero II (`double_wedge` fins, `M = 0.60–2.96`):**
  in supersonic flow (`M = 1.05, 1.20, 1.80, 2.30, 2.96`), UARC SU2 `Cd0`
  (`0.5524, 0.5147, 0.4218, 0.3628, 0.3037`) lies **4–15% below** RASAero II Power-Off
  `Cd0` (`0.607, 0.607, 0.450, 0.378, 0.326`) and **9–25% below** the half-scale
  wind-tunnel `C_A` (`0.740, 0.606, 0.508, 0.410, 0.335`; −25% at `M = 1.05`). The
  tunnel model carried eight external fin-anchor brackets. It also had a boattail,
  while the surrogate has a full-size base, so the real underprediction is larger than
  these differences. At subsonic `M = 0.60–0.80`, UARC's flush cylindrical
  base predicts higher drag (`0.4661, 0.4638`) than the boattailed ARCAS
  (`0.353, 0.362`) because the real vehicle's `1.81 in` (`1.00 D → 0.65 D`) aft
  boattail reduces base area by `58%`. RocketPy `CP` tracks RASAero II and NASA
  TN D-4014 within `0.2–3.5%` body length from `M = 0.60` (`79.8%` vs `78.0%`)
  to `M = 2.96` (`72.3%` vs `68.8%`).

#### 5. Boattailed bodies — NACA RM L53I01

[NACA RM L53I01](https://ntrs.nasa.gov/citations/19930087913) (Stoney, 1953) flew
finned bodies that share a nose and fins and differ only in the afterbody
(`Re_L ≈ 6–12×10⁶`). Reproduce the 36 solves (12 meshes × 3 Mach numbers) with
`python scripts/validate_su2_boattail.py --output ../docs/validation/su2_boattail_audit.json`.
The fins sit on the boattail, which the UARC editor does not accept, so the script
passes this geometry directly to the UARC mesher and solver settings. Fin tips are
simplified. Curve reading adds about `±0.005`; the report states `±0.008` (`±0.015`
for the 4.8° cone above Mach 1.05).

Total Cd, measured / UARC `fine` mesh:

| Afterbody `L/D` | `R_base/R_max` | Half-angle | Mach 0.90 | Mach 1.05 | Mach 1.20 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1.78 | 1.000 | 0.0° | 0.250 / 0.398 (+59%) | 0.361 / 0.499 (+38%) | 0.339 / 0.412 (+22%) |
| 1.78 | 0.700 | 4.8° | 0.167 / 0.299 (+79%) | 0.260 / 0.342 (+32%) | 0.255 / 0.288 (+13%) |
| 1.78 | 0.438 | 9.0° | 0.137 / 0.256 (+87%) | 0.281 / 0.274 (−2%) | 0.279 / 0.241 (−13%) |
| 5.00 | 1.000 | 0.0° | 0.277 / 0.365 (+32%) | 0.380 / 0.461 (+21%) | 0.361 / 0.403 (+11%) |
| 5.00 | 0.700 | 1.7° | 0.205 / 0.257 (+25%) | 0.271 / 0.318 (+17%) | 0.268 / 0.289 (+8%) |
| 5.00 | 0.438 | 3.2° | 0.155 / 0.208 (+34%) | 0.227 / 0.253 (+11%) | 0.225 / 0.237 (+5%) |

Change in Cd from the square-base body, measured / UARC `fine` mesh:

| Afterbody `L/D` | `R_base/R_max` | Mach 0.90 | Mach 1.05 | Mach 1.20 |
| ---: | ---: | ---: | ---: | ---: |
| 1.78 | 0.700 | −0.083 / −0.099 | −0.101 / −0.157 | −0.084 / −0.125 |
| 1.78 | 0.438 | −0.113 / −0.142 | −0.080 / −0.225 | −0.060 / −0.171 |
| 5.00 | 0.700 | −0.072 / −0.108 | −0.109 / −0.143 | −0.093 / −0.113 |
| 5.00 | 0.438 | −0.122 / −0.158 | −0.153 / −0.208 | −0.136 / −0.165 |

- **Subsonic totals are too high by 25–87%,** including both square-base bodies
  (+32% and +59%). Base pressure alone contributes `0.22` at Mach 0.9 on the short
  square-base body, so most of the excess appears to be base drag. These flights had a
  higher Reynolds number than the RM A53D02 model above, so laminar flow does not
  explain it. UARC flags every SU2 results table with a sample below Mach 1,
  including mixed-speed tables and saved designs of any shape. The warning
  leaves Cd unchanged. For supported flights up to Mach 0.7 prefer
  `subsonic_v1`. Comparing its Mach 0.7 estimates with the Mach 0.9 tests
  gives differences within `±0.017` Cd across the six bodies.
- **The benefit of a boattail is overestimated in every case,** by a factor of
  1.2–1.5 except for the short 4.8° and 9° cones above Mach 1 (1.5–2.9). At Mach 1.2
  the test shows the 9° cone losing part of the 4.8° cone's gain; UARC predicts the
  opposite order.
- **Mesh refinement does not remove the error.** `standard` and `fine` totals differ
  by 2–9%, far less than the difference from the tests. The tetrahedral mesh has no
  wall layers. The [wall-layer comparison](#su2-body-wall-layers) below separates
  the effect of wall spacing from changes to the solver and geometry model.

### SU2 body wall layers

The optional `su2_rans_body_v1` path runs two steady RANS problems at the
same Mach number, diameter Reynolds number and reference atmosphere. The UI
and `uarc-data su2-rocket --body-layers SST` (or `SA`) enable it. The default
remains `off`. Existing saved tables keep their original coefficients.

1. The original 3D SA symmetry sector now reports separate pressure forces
   on body, fins and base. The sum must agree with the total pressure force.
   The sector area is `πR²/(2 × fin count)`.
2. A [second mesh](../backend/app/su2_body.py) follows the meridian with
   quadrilaterals. A wake block shares nodes with the outer block and covers
   the base disk down to the axis. Initial radial spacing is at most
   `min(0.00006 R, 1.2 μm)` in preview and decreases with speed above Mach 1.2.
   Spacing normal to the base starts at five times this distance. Growth
   factors are 1.27 and 1.24, respectively. Standard and fine reduce initial
   spacing by factors of 1.35 and 1.75. The axisymmetric solve uses SA or SST
   without wall functions, Green–Gauss gradients, ILU and Roe fluxes
   (LMROE below Mach 0.2). Its reference area is `πR²`.
3. Both histories must pass the convergence checks. The [wall check](https://su2code.github.io/docs_v7/Theory/#wall-functions)
   also requires finite wall data and `0 < max(y+) < 5`. On the disk,
   `Cd,b = −2 ∫ Cp r dr / R²` with radius increasing from zero to the rim.
   Integrating the rest of the meridian from tip to rim with the opposite
   sign and adding the disk must reproduce the SU2 body pressure Cd within
   0.00005. A positive mean base pressure relative to ambient produces a
   negative contribution, which is retained.
4. At each tabulated Mach, combine the final converged pressure forces
   using the following equation.

   `Cd0 = Cd,p,body+base (axisymmetric) + Cd,p,fins (3D) + Cd,f (local Re)`.

   The 3D body and disk and both solvers' raw viscous coefficients are
   excluded. The flight callback interpolates pressure, adds the same
   local-Re skin friction once, then applies the selected incidence model.
   The saved result includes both mesh hashes and both convergence records.

On the preview mesh, SST reduced mean absolute percentage error in total
Cd from 42.77% to 21.43% for square bases and from 43.47% to 19.80% for
boattails. The standard comparison covers only Mach 0.9. Independent
edge-port pressures improved on four of five matched points. Wall spacing
alone had mixed effects. The [validation report](SU2_BODY_VALIDATION_KO.md)
includes the unresolved controls, two degraded boattail cases, one
unconverged baseline and [per-case data](validation/su2_layers_audit.json).
**Solver settings (2027-01-03).** Below Mach 0.5 the body solve took its slope-limiter
setting from the fin section, although it has no fins. With `square` fins the limiter was
never frozen, and the drag passed the convergence check while still falling: on the
L/D 5.0, ratio 0.7 body at Mach 0.3 the SST body pressure Cd was 0.0607 instead of 0.0475.
It is now frozen at iteration 450 for every section. Solve tables again if they used
`body_layers`, `square` fins and a Mach number below 0.5. Changing one preview setting at
a time on the same body at Mach 0.9 and 1.2 gave these changes in body pressure Cd:

| Change | Mach 0.9 | Mach 1.2 |
| --- | ---: | ---: |
| Far boundary at 4 instead of 2 body lengths | +0.0001 | +0.0014 |
| Limiter frozen at iteration 1000 instead of 250 | +0.0006 | −0.0012 |
| Base cells graded from the wall spacing at the rim | +0.0010 | +0.0007 |

All are small against the test scatter of ±0.008. The rim-graded mesh also missed the
residual criterion, so the mesh is unchanged.

The axisymmetric solve cannot capture fin effects on the body wake. The
measurements constrain local pressure and total drag separately. They do
not establish accuracy for the area-integrated base force or powered flow.

### Remaining limitations of `su2_rans_sa_v1`

- **Closed base (no exhaust plume):** both `power_on` and `power_off` callbacks
  use the closed-base 3D pressure `Cd(M)`. Motor jet plume expansion, base
  pressurization, and nozzle-lip suction are not modeled.
- **Zero-incidence CFD.** The [flight correction](#angle-of-attack-in-flight)
  estimates the effect of incidence separately. The CFD omits roll cant,
  body-vortex separation at incidence and aeroheating.
- **Fully turbulent friction without natural transition:** low-Reynolds subsonic
  flights or miniature wind-tunnel models with extended laminar forebodies
  (`Re_L < 1.6×10⁶`) will experience lower skin friction than UARC's fully
  turbulent envelope.
- **Diameter changes:** conical transitions and boattails are meshed, but the
  comparison above shows large errors. Use them to compare shapes at subsonic
  speed, not to choose a boattail angle near or above Mach 1. Transitions ahead of
  the fins have not been compared with measurements.
- **No protuberances:** rail buttons, launch lugs, camera shrouds and fin brackets
  must be accounted for separately (for example via paired `component_drag`
  increments or measured curves).

## Compressible conical model (`compressible_v1`)

The solver still returns zero-incidence axial Cd0 on `A_ref = πR²`:

`Cd0 = skin friction + body friction form correction + nose pressure + fin pressure + body base drag`.

The model is an independent combination of the following public methods, with
explicit UARC adaptations. It is **not** a reproduction of the complete
Drew–Jenn arbitrary-moldline method, the complete Barrowman thesis, or the 2025
KSCFE SEM model. The latter paper's reported 3.0–3.8% errors do not apply here.

### Supersonic pressure and reference checks

- **Cone:** solve the Taylor–Maccoll ordinary differential equations with
  `γ=1.4`, select the weak attached shock and integrate inward to zero polar
  velocity at the cone surface. Normal-shock relations supply the shock jump;
  isentropic compression supplies the cone pressure. Cone pressure drag on its
  own base area is its surface `Cp`. This is a small inviscid cone-flow solve,
  not a Navier–Stokes CFD calculation.
- **Fins:** eight Gauss–Legendre strips across each exposed span. Each strip is
  a symmetric double wedge with maximum thickness at half chord. A weak oblique
  shock at the front and Prandtl–Meyer expansion at mid-chord give front/rear
  pressures; integrate their axial components. These are **2D strips**: finite
  span, tip Mach-cone and sweep interactions are omitted. The midpoint sweep is
  therefore restricted to ±10°. A finite-wing method is needed to expand that
  envelope. This is an approximation even within it.
- Compute pressure samples every 0.05 Mach from 1.2 to 3 **once during design
  compilation**, then serialize the table with the run. Flight callbacks only
  interpolate it; neither shock roots nor the cone ODE are solved inside the
  trajectory integrator. The original manual Cd inputs remain stored unchanged.

The relations are documented in [NACA Report 1135](https://www.grc.nasa.gov/www/k-12/airplane/Images/naca1135.pdf),
[NASA oblique-shock equations](https://www.grc.nasa.gov/WWW/BGH/oblique.html), and
[NASA Prandtl–Meyer relations](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/prandtl-meyer-angle/).
The independent numerical reference is [NACA TN 3219](https://ntrs.nasa.gov/citations/19930084108),
Table I, printed p. 23: for a 5° cone, `p_surface/p_inf` is approximately 1.048,
1.062, 1.096 and 1.178 at Mach 1.2, 1.5, 2 and 3. The computed pressure ratios
are checked against those values; the table is not used by the solver.

### Transonic nose and fin pressure

[NACA RM L53K17, Stoney (1954)](https://ntrs.nasa.gov/citations/19930087953)
reports actual zero-lift flights of fineness-3 noses, Mach 0.8–1.25, Re based on
body length 8–15 million. Fig. 5 separates nose pressure from friction and tare
drag; that separation has its own estimated/theoretical contributions.

The conical curve is read approximately as `(Mach, Cd_nose_pressure)`:
`(0.8,.020), (.9,.040), (1,.115), (1.05,.163), (1.1,.157), (1.15,.150)`.
Reading uncertainty is about ±0.005. These points **calibrate** the transonic
rise; agreement at those same points is not independent validation.

UARC scales them by the ratio of the sonic cone correlation
`0.88/(L_n/D + 0.7)^1.29` to its fineness-3 value, then uses a shape-preserving
cubic interpolation to the computed cone pressures at Mach 1.2 and above.
Scaling this single shape to other fineness ratios is an **unvalidated engineering
approximation**. The Mach 0.7–0.8 connection fades out the low-speed viscous form
term; no experimental claim is made for that connection.

Below Mach 0.7, forebody pressure uses the regularized expression from
[Barrowman (1967), NASA-hosted original](https://ntrs.nasa.gov/citations/20010047838),
Eqs. 4-41/42/44. Fin pressure joins zero at Mach 0.7, the finite-fin sonic
thickness correlation of Eq. 4-35 at Mach 1, and shock/expansion strips at Mach
1.2. Eq. 4-35 follows the similarity rule for whole wings. The body reflects the flow
of a fin, so the aspect ratio is `2 span²/planform_area`, and the thickness ratio uses
the mean chord. Releases up to v0.14.1 left out the factor 2. These joins are
UARC adaptations, not a complete solution of transonic flow or a wing/body
interference calculation.

For a **separate** supersonic nose-pressure check, Fig. 5's circle symbols from
its reference 1 are read approximately as `(1.24,.135), (1.44,.118), (1.96,.103)`.
They are not fit anchors. Tests compare the direct Taylor–Maccoll results with
these readings, allowing 0.012 absolute Cd for model/reading differences. This
does not validate whole-rocket drag, roughness, powered flight or the fin model.
The RM-10 configuration in NACA TN 2944 has a different body shape; it is not
presented as a matched validation case for this conical-only implementation.

### Compressible friction and base drag

The same independently sourced smooth/rough friction envelope is used, with
recovery-wall corrections from Barrowman Eqs. 4-12/13:
`Cf_smooth(M) = Cf_smooth(0)/(1 + .15 M²)^.58`,
`Cf_rough(M) = Cf_rough(0)/(1 + .18 M²)`.
The first relation is extended continuously to subsonic Mach; its low-Mach
expansion approximates Eq. 4-9. Take the larger corrected coefficient.
Body friction uses Eq. 4-16's factor `1 + 1/(2 L_total/D)`.

Coasting base drag uses the Fleeman correlation independently published in
[Orgeira-Crespo et al. (2022), *Aerospace* 9(6), 286, Eq. 17](https://doi.org/10.3390/aerospace9060286):

`Cd_base = .12 + .13 M²` for `M ≤ 1`; `Cd_base = .25/M` for `M > 1`.

Both branches meet at 0.25 at Mach 1; their derivatives are not continuous.
The paper attributes this correlation to E. L. Fleeman, *Tactical Missile
Design*, AIAA Education Series (2001), reference 29. The checked source is the
2022 paper, not the book itself. This is a blunt body-base estimate on the full
body area, with no boat-tail or base-pressure measurement correction. It does
not predict Reynolds-dependent base pressure or plume interactions.

An initial evaluation using Barrowman's friction-coupled base relation gave
substantially lower subsonic base drag. Component comparisons with OpenRocket
prompted a source review; the independently published Fleeman correlation was
selected for this model. Its constants are taken from Eq. 17, not fitted to
OpenRocket outputs. The legacy `subsonic_v1` relation remains unchanged.

Powered base drag retains the TR-11 exposed-nozzle-area factor documented below.
It is a plume approximation; pressure ratio and plume/body coupling are not
resolved. This mode does not infer a jet model from the motor's thrust curve.

### Domain and remaining limitations

- Conical, sharp, flush nose: length/diameter **3–10**. Other nose families use
  manual curves or the existing subsonic model. No silent equivalent-cone mapping.
- Equal-radius contiguous tubes and overall length/diameter ≥ 5. No tail,
  boat-tail, diameter step, gap or overlap.
- Optional **3/4** uncanted trapezoidal fins, positive tip chord, thickness/chord
  ≤ 0.05 over the entire span, midpoint sweep within ±10°, wholly on the tubes.
  Leading/trailing edges are aerodynamically assumed sharp, not square/rounded.
  Extremely small aspect ratios where Eq. 4-35 gives negative sonic drag are
  rejected explicitly rather than clamped to zero.
- Fins render as flat plates. Their mass is that of a flat plate unless a
  measured `fin_profile` came from STEP; the drag model never changes component
  mass. A curved `airfoil` section is rejected because this model assumes sharp
  faceted fins.
- Mach > 3 is rejected in the worker with an actionable error. Limits on the
  subsonic model remain unchanged, preserving its saved-run behavior.
- The [flight correction](#angle-of-attack-in-flight) estimates axial drag at
  incidence. Fin/body interference, protrusions, large-sweep correction,
  separated flow, heating and aeroelasticity remain outside the model.

Tests cover independent cone values, the thin-airfoil limit of wedge drag,
unsupported geometries, joins/range/finite coefficients, actual 3-DOF and 6-DOF
flights through the sound barrier, immutable tables, `.uarc` export, spawn-worker
execution and saved-run replay. No external simulator implementation or output
table is used by the runtime.

### NASA/NACA verification audit

Run from `backend/` with `uv run python -m unittest discover -s tests -p
'test_compressible_drag.py' -v`. The reference values below are constants in the
tests, independent of the runtime pressure tables. The checks do not fetch the
network. Relative difference means `100 (UARC/reference - 1)`; it is a comparison
of the stated quantity, not an uncertainty bound for whole-rocket Cd0.

**Cone-flow implementation:** [Sims (1964), NASA SP-3004](https://ntrs.nasa.gov/citations/19640009035),
Table 9, printed p. 14 / PDF p. 20, gives theoretical perfect-gas surface `Cp`
for zero-incidence cones. A cone's pressure Cd on its own base area equals `Cp`.
The checked semiangles 5° and 7.5° correspond to nose length/diameter about
5.715 and 3.798, both within UARC's supported geometry. Each case is checked
both directly and through design compilation, frozen pressure tables and the
`drag_coefficients` path used by flight callbacks.

| Semiangle | Mach | NASA Cp | UARC Cp | Difference |
| --- | --- | --- | --- | --- |
| 5° | 1.50 | 0.03966150 | 0.03968308 | +0.0544% |
| 5° | 1.75 | 0.03632870 | 0.03634682 | +0.0499% |
| 5° | 2.00 | 0.03394570 | 0.03395919 | +0.0397% |
| 5° | 2.50 | 0.03058576 | 0.03059443 | +0.0283% |
| 5° | 3.00 | 0.02824024 | 0.02824647 | +0.0221% |
| 7.5° | 1.50 | 0.07738640 | 0.07740652 | +0.0260% |
| 7.5° | 1.75 | 0.07042890 | 0.07044660 | +0.0251% |
| 7.5° | 2.00 | 0.06558120 | 0.06559402 | +0.0196% |
| 7.5° | 2.50 | 0.05899520 | 0.05896761 | −0.0468% |
| 7.5° | 3.00 | 0.05451919 | 0.05452531 | +0.0112% |

Maximum observed difference is **0.0545%**. The regression tolerance is 0.1%.
This verifies the inviscid cone calculation against a separate published
numerical solution. It does not validate boundary layers, base drag or fins.
The existing NACA TN 3219 pressure-ratio check also covers Mach 1.2.

**Double-wedge building block:** [Ivey & Klunker (1947), NACA TN 1371](https://ntrs.nasa.gov/citations/19930081999),
printed p. 6 / PDF p. 7, gives rounded theoretical pressure-drag values for a
zero-lift 6%-thick symmetric double wedge with maximum thickness at half chord.
Its reference area is chord area, not the rocket's frontal area.

| Mach | NACA section pressure Cd | UARC | Difference |
| --- | --- | --- | --- |
| 1.35 | 0.0160 | 0.01610846 | +0.6779% |
| 1.60 | 0.0116 | 0.01156658 | −0.2881% |

The regression tolerance is 1%, allowing for the rounded/approximate reference.
This verifies only the 2D shock/expansion calculation. The 6% reference section
is outside the complete model's 5% finite-fin thickness limit; that limit is
unchanged. These two theoretical checks do not establish measured finite-fin
drag accuracy at any Mach number.

**Separate experimental nose comparison:** the three supersonic circle-symbol
readings in NACA RM L53K17 Fig. 5, described above, are not used for calibration.
For nose length/diameter 3, the actual compiled flight-pressure path gives:

| Mach | Approximate experimental nose pressure Cd | UARC | Difference |
| --- | --- | --- | --- |
| 1.24 | 0.135 | 0.13348 | −1.13% |
| 1.44 | 0.118 | 0.11658 | −1.21% |
| 1.96 | 0.103 | 0.09653 | −6.28% |

Readings have about ±0.005 Cd uncertainty; nose-pressure separation has further
experimental/theoretical contributions. The test allows 0.012 absolute Cd,
including model discrepancy. Three graph readings do not establish a general
6.28% error bound. They check only a fineness-3 nose below Mach 2, not total drag
or experimental accuracy up to Mach 3.

**Transonic and whole-vehicle status:** the Mach 0.8–1.15 cone values are
calibration inputs. Reproducing them is not independent experimental validation.
[NACA Report 1242](https://ntrs.nasa.gov/citations/19930090996) provides a separate
transonic cone-cylinder experiment, but its 20°/25°/30° cone semiangles are
outside this model's length/diameter 3–10 envelope. It is not counted as a matched
validation case. [NASA TR R-100](https://ntrs.nasa.gov/citations/19630004995)
collects many free-flight measurements; the inspected configurations have
different nose/tail or fin geometry, and include data from the existing
calibration experiment. Its published totals are not treated as like-for-like
validation without matching those quantities and configurations.
[NACA RM L56C13](https://ntrs.nasa.gov/citations/19930089113) was also checked
for supersonic finite-wing data. Its hexagonal/NACA 65A sections and swept or
delta planforms are not the supported sharp double-wedge fin section. Moreover,
its wing-plus-interference coefficients use exposed wing area. They are not
compared directly to UARC's body-area fin-pressure coefficients.

Consequently, **transonic total Cd0, finite-fin pressure, powered base drag and
whole-rocket high-speed drag remain independently unvalidated**. The GUI and
design report disclose this. Neither successful trajectory integration nor
agreement with an ideal cone table certifies these components. Improving this
status requires a separate matched-geometry/transonic and finite-fin dataset;
the current model must not be retuned to its own calibration data and then
described as validated.

### Extended audit (2026-10-28)

The accessible primary sources listed below were inspected for geometry,
coefficient definition, reference area, Mach/Reynolds conditions, boundary-layer
state, supports and whether a value was measured, calculated or used to fit this
model. A source being downloadable does not make it a compatible benchmark.
The supported geometry was not broadened to obtain apparent validation.
The NASA SP-3004 5°/Mach 2.5 reference was rechecked against the scan and its
transcription corrected to **0.03058576**; no runtime constant was tuned.

**Additional independent base-flow measurement:** Herrin & Dutton (1994),
[*Supersonic Base Flow Experiments in the Near Wake of a Cylindrical Afterbody*](https://doi.org/10.2514/3.11953),
*AIAA Journal* 32(1), 77–83, printed p. 79 / PDF p. 3, Fig. 3 and Eq. 1.
The original article was obtained and inspected, including the pressure-profile
figure. The measured **area-averaged** base pressure coefficient is −0.102.
For the closed base, on its own frontal area, `Cd_base = −Cp_base = 0.102`.
This uses the paper's integrated value, not a single radial pressure tap.
The upstream-supported cylinder has diameter 63.5 mm, no fins/jet/downstream
sting, nominal unit Reynolds number 52 million/m, and turbulent approach flow.
Measured approach Mach is 2.46 ±1%; the pressure-derived value is 2.44.

| Comparison | UARC base Cd | Difference from 0.102 |
| --- | --- | --- |
| Measured nominal Mach 2.46 | 0.10162602 | −0.3667% |
| Pressure-derived Mach 2.44 | 0.10245902 | +0.4500% |
| Mach 2.46 ±1% endpoints | 0.10061982–0.10265254 | Mach sensitivity only |

The close match supports **one coasting cylindrical-base condition**. It does
not establish a general 0.37% accuracy bound. The compiled nose/body is not a
reconstruction of the experiment's annular supply nozzle: only its local base
component is compared. UARC ignores base boundary-layer thickness, size and
Reynolds effects. The quoted Mach uncertainty is not pressure uncertainty; the
article's LDV velocity error estimates must not be relabelled as pressure error.
The regression checks agreement with the rounded nominal coefficient and its
Mach sensitivity, without asserting a statistical confidence interval.

**Numerical domain and convergence checks:** from `backend/`, run
`uv run python scripts/validate_aerodynamics.py`.
The retained output is [validation/drag_audit.json](validation/drag_audit.json).
This uses the real design compiler and validates the resulting geometry;
it neither bypasses fin limits nor queries the network.

- **67,725 evaluations:** five nose fineness ratios (3/4/6/8/10), no fins or
  three rectangular/four trapezoidal fins at the allowed 5% thickness limit,
  Mach 0–3 every 0.01, diameter Reynolds numbers 0/1e3/1e5/1e7/1e9, and
  equivalent sand-grain roughness 0/1/100 micrometres. Components were finite
  and nonnegative, and assembled drag was positive. Independent Mach/Re
  extremes include nonphysical combinations; this is a numerical stress test.
- At 180 cone-table midpoints, the largest sampled interpolation difference
  from the direct Taylor–Maccoll solve was **0.16085%** of nose pressure Cd
  (absolute 0.00021750), at nose fineness 3 and Mach 1.225. This is a sampled
  numerical difference, not an experimental error or a global bound.
- Eight-strip fin integration was compared with 64 strips at taper ratios
  1/0.4/0.1/0.01 and Mach 1.2/1.5/2/3. The largest difference was **4.14199%**
  of the fin-pressure term, absolute body-area Cd **0.0000057122**, at taper
  0.01 and Mach 1.2. Eight strips therefore have a known numerical limitation
  for extremely tapered fins even within the current schema. The 64-strip
  calculation is a convergence comparison, not measured finite-wing truth.
  Missing finite-span/body interactions are additional, unquantified errors.

All **160 backend tests** passed in this audit, including 13 compressible-drag
tests. Ruff lint/format checks passed for the audit script and relevant Python
files. These counts describe the checked working tree, not a released version.

The new closed-base reference test supplements the independent cone/wedge
checks and the actual 3-/6-DOF flights, weather/Reynolds callbacks, serialized
pressure tables, spawn workers, saved-run replay and out-of-range rejection
tests described above. Passing software tests establishes those behaviors,
not whole-vehicle aerodynamic accuracy. Friction/form-factor formula checks
and the OpenRocket subsonic comparisons also remain distinct from independent
matched-surface experimental validation.

**Accessible sources that cannot presently establish the missing accuracy:**

| Primary source | Inspected evidence | Blocker / useful next application |
| --- | --- | --- |
| [NACA TN 3819 (Love, 1957)](https://ntrs.nasa.gov/citations/19930084517) | Fig. 18 collects measured unfinned-cylinder base pressures; Fig. 19 varies afterbody length, Mach 1.62/1.93/2.41 | Base pressure depends on approach flow and afterbody length. Fig. 19 uses a 15° cone half-angle and a transition strip, outside UARC's nose domain. Compilation curves are not fresh independent measurements; these data are not a matched whole-body benchmark. They prevent generalizing from the single Herrin–Dutton match. |
| [NACA RM L9A12 (Lina, 1949)](https://ntrs.nasa.gov/citations/19930085867) | Zero-lift transonic drag, Fig. 9, Mach 0.66–1.12, reflected AR 4, Re about 0.36–0.8 million | Sharp double-wedge section is **6%** thick; complete UARC fin model allows ≤5%. Endplate and boundary-layer conditions matter. Useful for a future supported 6% finite-fin model; not current finite-fin validation. |
| [NACA RM A8I20 (Walker & Berggren, 1948)](https://ntrs.nasa.gov/citations/19930090356) | 5%-thick double-wedge triangular wing, AR 2, Mach 0.50–0.975 and 1.09–1.49 | Zero tip chord, large sweep and spanwise varying physical thickness are unsupported. No measurement at Mach 1. It cannot validate the current sonic join or trapezoidal strip model. |
| [NACA TN 3794 (Katzen & Kaattari, 1956)](https://ntrs.nasa.gov/citations/19930084518) | Separate body, six wings and combinations; Mach 1.50/2.02, body-length Re 5.5 million; geometry Table I | **8%** thick triangular wings, large sweep, and a different forebody. Wing/combination coefficients use wing area while body coefficients use base area. Useful to develop interference/transition modeling; subtracting raw coefficients would be invalid. |
| [NACA RM A8L16 (Perkins & Canning, 1949)](https://ntrs.nasa.gov/citations/19930085516) | Supported 5% rectangular double-wedge section, Mach 1.53, AR 3.5, Re 1.25 million | Measurements target downstream downwash/wake, not an integrated zero-lift drag reference. Matching section thickness alone is insufficient. |
| [NACA RM L9D12 (Sandahl et al., 1949)](https://ntrs.nasa.gov/citations/19930085881) | Free-flight rectangular/swept-wing drag and aileron effectiveness | Double-wedge wings are **9%** thick, with control deflections/rolling; outside current geometry and zero-incidence assumptions. |
| [NACA TN 2100 (Vincenti, 1950)](https://ntrs.nasa.gov/citations/19930082906) | Theory/experiment wing comparisons; Fig. 9 separates boundary-layer/pressure contributions | Included 5% double-wedge drag cases are triangular, and some measured flows are transitional. Useful finite-wing/transition evidence; not a rectangular-fin pressure validation. |
| [NACA RM E57E06 (Baughman & Kochendorfer, 1957)](https://ntrs.nasa.gov/citations/19930089763) | Fig. 23(a), Mach 1.91, jet Mach 1, identical base/nozzle geometry at different jet pressure ratios | Current powered correction has no jet pressure/temperature/Mach inputs. For boattail 5.63°, base/jet diameter 1.40, measured Cp_base changes approximately from **−0.10 at Pj/p0≈4.7 to +0.10 at ≈16.4** (graph readings about ±0.01). The same area cannot explain both values. These boattail cases are outside UARC geometry, so no direct relative Cd error is asserted. Mach 3.12 cases are also outside its Mach limit. |
| [NASA CR-149989 (Andrews & Cooper, 1974)](https://ntrs.nasa.gov/citations/19760024194) | Extensive afterbody/base-pressure data, Mach 0.9/1.2/1.46/3.48, varying plume properties | Cone-ogive-cylinder and strut/nozzle geometry differ; pressure ratio, temperature, simulant gas and support effects need to be represented. Mach 3.48 is unsupported. Report obtained; all 735 pages have **not** been individually digitized. |
| [NACA RM L55G28a (Rumsey, 1955)](https://ntrs.nasa.gov/citations/19930088905) | Free-flight cone-cylinder with four fins; geometry Fig. 1, total drag to Mach 6.9 | Nose tip bluntness, non-double-wedge/rounded leading edges, spanwise varying fin thickness and exposed instrumentation differ. Much of the measured range exceeds Mach 3. A geometric surrogate is not the tested rocket. |
| [NACA TR-1386](https://ntrs.nasa.gov/citations/19930091022) | Fineness-3 nose flight results, including Fig. 7(a) | Some curves are **foredrag**, including friction, not nose pressure. The experiment overlaps the supersonic circles already checked in RM L53K17; do not count it as another independent experiment or compare foredrag directly to Cp. |
| [NACA TR-1036 (Chapman & Perkins, 1951)](https://ntrs.nasa.gov/citations/19930091091) | Laminar/turbulent and roughness/support effects at Mach 1.5 | Most bodies have ogive/parabolic forebodies; the cone test has 10° half-angle and laminar flow. Neither matches the current fully turbulent slender-cone complete model. |
| [CALLISTO first wind-tunnel data (2019)](https://www.eucass.eu/doi/EUCASS2019-0350.pdf) | Measured launch-vehicle forces/moments, Mach 0.5–2.5 | Diameter changes, landing hardware, fins and support/base geometry differ. The 2019 IAC follow-up focuses on normal-force/fin/roll behavior; it is not an additional Cd reference. |
| [Tsentis et al. (2026)](https://doi.org/10.1007/s13272-026-00994-8) | Full article accessible; powered transonic base-pressure experiment | Tangent-ogive/cavity/nozzle geometry and **16.5% tunnel blockage** differ. Raw data require an author request. Their reported <1.6% CFD/experiment discrepancy belongs to their model, not UARC. |

The previously examined Report 1242, TR R-100 and RM L56C13 retain the blockers
described above. TR R-100's many configurations were **partly inspected**, not
exhaustively digitized; no claim is made to have excluded every possible match.
No CFD was run or substituted for a physical experiment in this audit.

**Useful material not obtained as quantitative source data:**

| Source | Access status on 2026-10-28 | What it could resolve |
| --- | --- | --- |
| Dupuis, *Aeroballistic Range and Wind Tunnel Tests of the Basic Finner Reference Projectile from Subsonic to High Supersonic Velocities*, DRDC Valcartier TM 2002-136 | Bibliographic trail found, original report not retrieved; legacy catalogue request failed. This is not proof that the report is unavailable publicly. Original geometry, cant, area convention and axial/drag data remain to be checked. | Matched finned-vehicle validation, after confirming compatibility; secondary CFD curves are not replacements for its measurements. |
| [Drew & Jenn (1990), AIAA 90-0280](https://doi.org/10.2514/6.1990-280) | Publisher full text not retrieved; [university-hosted PDF](https://mae-nas.eng.usu.edu/MAE_6530_Web/launch_design/Drew_Jenn.1990-280.pdf) timed out / could not be fetched. Indexed fragments are insufficient for implementing the complete method. | Arbitrary-moldline/transonic pressure method and its actual validation conditions. Some cited measurements overlap RM L53K17; independent data must be distinguished from calibration. |
| Tsentis et al. (2026), underlying experimental dataset | **Article obtained; raw dataset not public in the article.** Data-availability statement says to request it from the corresponding author. No request was sent. | Pressure distributions/uncertainty for powered base flow, after matching the tunnel and model rather than treating it as free flight. |

Remaining unvalidated physics includes independent transonic nose-fineness
scaling and joins; measured finite-fin pressure and wing/body interference;
matched roughness/transition/wall-temperature friction; powered plume/base
interaction; incidence/induced drag and hardware; and total-vehicle drag and
trajectory accuracy. The very-tapered-fin quadrature discrepancy is a **known
numerical limitation**, not an unknown measurement error. The supported Mach
0–3 range still describes computation, not experimentally established accuracy
over every geometry and condition.

### External subsonic benchmark

OpenRocket 24.12 is treated as a useful, credible subsonic engineering benchmark.
Differences from it require investigation; they are not evidence that UARC is
more accurate. A one-off comparison runs the installed OpenRocket program via
its public API outside this repository. No OpenRocket calculation implementation
is stored in UARC. These are comparisons between models, not wind-tunnel errors.

Both programs use zero incidence, no motor, the same reference area `πR²`,
288.15 K / 101325 Pa and identical diameter-based Reynolds numbers. UARC uses
smooth surfaces; OpenRocket uses polished finish (roughness does not control
these cases). Dimensions below are metres; the cylinder length excludes the nose.

| Case | Diameter | Nose length | Cylinder length | Fins |
| --- | --- | --- | --- | --- |
| Finless | 0.08 | 0.32 | 0.88 | None |
| Four-fin student example | 0.12 | 0.48 | 2.52 | 4; root 0.30, tip 0.12, span 0.18, leading-edge sweep offset 0.10, thickness 0.004 |

| Case | Mach | UARC coast Cd0 | OpenRocket coast Cd0 | Relative difference |
| --- | --- | --- | --- | --- |
| Finless | 0.1 | 0.32176 | 0.32442 | −0.82% |
| Finless | 0.3 | 0.29728 | 0.30073 | −1.15% |
| Finless | 0.7 | 0.32391 | 0.32895 | −1.53% |
| Four-fin student example | 0.1 | 0.55638 | 0.50564 | +10.03% |
| Four-fin student example | 0.3 | 0.49110 | 0.46093 | +6.55% |
| Four-fin student example | 0.7 | 0.48794 | 0.52227 | −6.57% |

The four-fin case shares the outer dimensions but **not an identical airfoil
definition**: OpenRocket uses its generic `AIRFOIL` section, whereas UARC assumes
a sharp symmetric double wedge. Friction, profile-pressure and interference
assumptions differ. At Mach 0.3, for example, UARC's friction is 0.35441 versus
0.30912 in OpenRocket, while base drag is 0.13170 in both. Further improvement
needs independent finite-fin/profile data, not tuning constants to cancel those
differences. Finless agreement does not validate the fin model.

At Mach 3 the same four-fin case gives 0.29671 versus 0.50071 (−40.74%); this
large difference remains unresolved. OpenRocket also emits its supersonic body
accuracy warning in this comparison. Neither that warning nor the different
sections establishes which total is correct. UARC's finite-fin/sweep and
transonic approximations still need matched-section experimental validation;
the Mach 0–3 envelope is a supported computation range, not a general accuracy
claim. Use measured/imported curves when quantitative high-speed drag is needed.

## Existing subsonic model (`subsonic_v1`): equations and sources

All coefficients use `A_ref = π R²`, the full body cross-section. The returned
coefficient is zero-incidence **axial** Cd0. It supplies the baseline for
the [flight correction](#angle-of-attack-in-flight).

1. **Skin friction:** NACA Report 793, Theodorsen & Regier (1944), Appendix C,
   printed p. 382, collects the plate-average smooth and fully rough relations:

   `Cf_smooth = 0.455 / (log10(Re_L))^2.58`

   `Cf_rough = [1.89 + 1.62 log10(L/ks)]^(-2.5)`

   [Original NASA-hosted report](https://ntrs.nasa.gov/citations/20050241738).
   UARC uses `max(Cf_smooth, Cf_rough)` as an approximate envelope, not a detailed
   hydraulically transitional roughness model. With ks=0 the rough branch is
   disabled. `Re_L` is floored at 10,000 for finite numerical behavior at launch
   and near apogee; this is regularization, **not low-Re validation**. No laminar
   transition or compressibility correction is inferred.

2. **Body form correction:** Gregorek, *Aerodynamic Drag of Model Rockets*,
   Estes TR-11 (1970), printed pp. 14–15, Eq. 1:

   `FF_body = 1 + 60/(L_total/D)^3 + 0.0025 L_tube/D`

   UARC applies this to the true outer wetted area, replacing the report's
   approximate conical area factor. Cylinders use `2πRL`; noses use frustum-strip
   integration of the same outer profile used for mass and rendering. This
   adaptation does not establish shape-specific pressure-drag accuracy for each
   nose family. Every body patch uses the **full nose-to-base length** for Re,
   so splitting a tube does not artificially restart its boundary layer.

3. **Streamlined fins:** TR-11, printed p. 18, Eq. 11:

   `Cd_fin = Cf_fin (1 + 2t/c) 2n S_fin / A_ref`

   `c` is mean aerodynamic chord; exposed trapezoid or ellipse areas are analytic.
   Fin Re uses its own chord, not the rocket length. The thickness correction
   assumes a streamlined section. Square leading/trailing edges are unsupported.
   Eq. 12's fin/body interference contribution is **not** implemented; the
   current design schema does not describe embedded fin planforms or fillets.

4. **Body base drag:** TR-11, printed pp. 15–16, Eqs. 2–3:

   `Cd_base_off = 0.029 / sqrt(Cd_forebody)`

   `Cd_base_on = Cd_base_off [1 - (R_nozzle/R_body)^2]^(3/2)`

   `Cd_forebody` is body skin friction with its form correction, excluding fins
   and base drag. Coasting uses the full base. During motor operation the nozzle
   opening reduces the equivalent exposed base diameter. This is an empirical
   plume/base approximation; it does not resolve jet pressure or nozzle hardware.
   Without a motor, the on/off estimates coincide.

   [Original TR-11 scan](https://www.oldrocketplans.com/pubs/Estes/estTR-11/TR-11.pdf).

5. **Conical diameter changes (UARC extension):** `A_ref` uses the
   largest body radius. An aft reduction with a half-angle up to 10° is assumed to
   stay attached and scales the base term by `(R_base/R_ref)^3`, the same area law
   Eq. 3 applies to the exposed base; the nozzle opening is then subtracted from
   that smaller base. A steeper reduction counts as fully separated base area, so
   it never lowers drag. A forward-facing increase adds the Newtonian estimate
   `2 sin²φ · ΔA/A_ref`, reported within the form term. Cone wetted areas are
   exact. The 10° limit is an engineering assumption, and attached-boattail
   pressure drag itself is omitted.

   Total Cd was compared with the finned free-flight bodies of
   [NACA RM L53I01](https://ntrs.nasa.gov/citations/19930087913) (Stoney, 1953;
   `Re_L ≈ 6–12×10⁶`). The model is evaluated at its Mach 0.7 limit; the lowest
   measured points are Mach 0.8–0.9, where the curves are still flat:

   | Afterbody `L/D` | `R_base/R_max` | Half-angle | Measured Cd (M 0.9) | `subsonic_v1` (M 0.7) | Difference |
   | ---: | ---: | ---: | ---: | ---: | ---: |
   | 1.78 | 1.000 | 0° | 0.250 | 0.241 | −0.009 |
   | 1.78 | 0.700 | 4.8° | 0.167 | 0.176 | +0.009 |
   | 1.78 | 0.438 | 9.0° | 0.137 | 0.148 | +0.011 |
   | 5.00 | 1.000 | 0° | 0.277 | 0.261 | −0.016 |
   | 5.00 | 0.700 | 1.7° | 0.205 | 0.199 | −0.006 |
   | 5.00 | 0.438 | 3.2° | 0.155 | 0.169 | +0.014 |

   Curve reading adds about `±0.005` and the report states `±0.008`. The estimate
   slightly understates the benefit of a boattail. The equations predate this
   comparison and were not adjusted. Forward-facing shoulders, half-angles above
   9° and powered flight remain unvalidated.

The report separates skin friction, form-factor additions and base drag. Total
Cd0 is their sum. There is no fitted match to another simulator's results.

## Detailed subsonic model (`subsonic_v2`): equations and sources

`subsonic_v2` keeps every `subsonic_v1` relation above and adds three terms that
the older model leaves out. Saved designs keep their model, so earlier results
do not change. All coefficients are on `A_ref = π R²`; `q0/q = 1 + M²/4 + M⁴/40`
scales the pressure on blunt faces.

1. **Fin edges.** `Cd_edge = K · n t s / A_ref · q0/q`, with thickness `t` and
   exposed semi-span `s`. TR-11 (Figs. 38–40, `t/c = 0.0625`) gives fin Cd on the planform
   area of 0.0563 (square), 0.0313 (rounded) and 0.0090 (streamlined). The
   difference from the streamlined fin, moved to the frontal area, is `K = 0.757`
   for `square` and `0.357` for `rounded`. Wedge, hexagonal and airfoil sections
   use `K = 0`; `beveled` uses the rounded value and says so in the notes.
2. **Fin–body interference.** TR-11 Eq. 21 applies the fin drag coefficient to the
   fin area hidden inside the body:
   `Cd_int = (Cd_fin + Cd_edge) · C_root R_mount / S_fin`. The Mandell/DATCOM form
   quoted by Box, Bishop & Hunt, *Estimating the dynamic and aerodynamic parameters
   of passively controlled high power rockets for flight simulation* (2009), Eq. 44,
   uses the same area. Root
   fillets can lower this term; no published value was found, so none is applied.
3. **Launch guides.** `Cd = K N A_front / A_ref · q0/q`. Rail buttons use `K = 0.80`
   on diameter × height and launch lugs `K = 0.74` on the full outer disc. Both
   are Hoerner's values for protrusions on a wall, as quoted in the
   [OpenRocket technical documentation](https://openrocket.info/documentation.html).
   Enter them under **발사 안내 부품**; without them the notes say the drag is missing.

A surface without a measured `ks` is assumed to have production paint, `ks = 20 µm`
(Hoerner, p. 5-3), instead of the smooth surface of `subsonic_v1`.

### Comparison with flights

[validate_subsonic_drag.py](../backend/scripts/validate_subsonic_drag.py) reproduces every
number below; [the retained results](validation/subsonic_drag_audit.json) also list
smooth and 60 µm surfaces. No constant was adjusted to these flights.

**Model rockets.** TR-11, pp. 42–46: Cd back-calculated from tracked altitudes of
Estes Alpha variants at 25–34 m/s, averaged over a few flights each. This is the
same report as the fin-edge constants, but a separate measurement.

| Variant | Fin section | Flight Cd | `subsonic_v1` | `subsonic_v2` |
| --- | --- | ---: | ---: | ---: |
| Type A | Square | 0.975 | 0.482 (−51%) | 1.195 (+23%) |
| Type B | Rounded | 0.781 | 0.468 (−40%) | 0.853 (+9%) |
| Type C | Streamlined | 0.650 | 0.465 (−28%) | 0.557 (−14%) |
| Up-Rated | Streamlined, boattail | 0.421 | 0.403 (−4%) | 0.477 (+13%) |

**Student rockets.** Inputs and barometric apogees published with
[RocketPy's flight examples](https://docs.rocketpy.org/), flown here without wind. The same
integrator with RocketPy's constant Cd gives 461 m and 1315 m; RocketPy gives
460.5 m and 1293 m.

| Rocket | Measured | Assumed | `subsonic_v1` | `subsonic_v2` |
| --- | ---: | --- | ---: | ---: |
| Notre Dame 2020 | 1316.7 m | 3.2 mm fins, sanded (rounded) edges | +16.7% | +9.6% |
| Notre Dame 2020 | 1316.7 m | Same fins, square edges | +16.7% | +5.5% |
| Bella Lui | 459.0 m | Fin thickness 3–5 mm, any section | +2.6% | −2.8 to +1.3% |

Both boattails are steeper than 10°, so their flow counts as separated, as in the app.
Earlier versions of this table treated them as attached and gave +9 to +14% for Notre Dame.

The Notre Dame apogee is still too high: matching it needs a constant Cd near 0.44, while
`subsonic_v2` gives about 0.29 and the team's own wind-tunnel test gave 0.30. Wind,
launch angle, finish and motor scatter are not separated from drag here.

**Sharp thin fins.** On the six NACA RM L53I01 bodies above, `subsonic_v2` is 0.010–0.040
higher than the test, where `subsonic_v1` is within about 0.02. The interference
term is therefore too large for thin, sharp metal fins.

In short: expect roughly −15 to +25% on Cd. `subsonic_v2` is clearly better for
flat-plate fins and exposed launch guides, and slightly conservative for polished
airframes. Import a measured curve when one is available.

## Transonic model (`transonic_v1`): equations and sources

`transonic_v1` keeps every `subsonic_v2` term and adds the changes near Mach 1. It
runs from Mach 0 to 1.2 and stops above that. Code: `backend/app/transonic_drag.py`.

| Term | Relation | Source |
| --- | --- | --- |
| Friction | `subsonic_v2` friction with the smooth and rough compressibility factors of `compressible_v1` | Barrowman (1967), Eqs. 4-12 and 4-13 |
| Nose wave drag, smooth noses | `Cd = K (D/L)²`, `K = π²/16 Σ k b_k²`, where `dS/dx = Σ b_k sin kθ` | Von Kármán slender-body integral, evaluated on the design's own profile |
| Nose wave drag, cone | `K = 1.47` | NACA RM L53K17, `L/D = 3` |
| Rise with Mach number | Shape of the measured cone rise from Mach 0.7, 1 at Mach 1.05 | NACA RM L53K17 |
| Fin wave drag | Sonic thickness relation × `cos²` of the midchord sweep, from Mach 0.85 to 1 | Barrowman (1967), Eq. 4-35 |
| Boattail (≤ 10°) | Mean pressure coefficient `−θ` on the reduced area, from Mach 0.85 to 1.05 | UARC engineering estimate |
| Base | `subsonic_v2` base drag up to Mach 0.9, then a smooth join to `0.25/M` at Mach 1.05 | Fleeman, as in `compressible_v1` |

The integral gives `K = 1.000` for the von Kármán nose, 1.125 for LV-Haack and 1.17
for a tangent ogive or parabola. It has no finite value for elliptical and
power-series noses, so these are rejected; use `subsonic_v2` for them.

### Comparison with NACA RM L53I01

The 18 values below have the same source as the SU2 comparison above. No constant
was fitted to them. The boattail and base joins were chosen while looking at them,
so they are a consistency check, not an independent test.

| Afterbody `L/D` | `R_base/R_max` | Mach 0.90 | Mach 1.05 | Mach 1.20 |
| ---: | ---: | ---: | ---: | ---: |
| 1.78 | 1.000 | 0.250 / 0.262 (+5%) | 0.361 / 0.417 (+15%) | 0.339 / 0.378 (+12%) |
| 1.78 | 0.700 | 0.167 / 0.200 (+20%) | 0.260 / 0.300 (+15%) | 0.255 / 0.281 (+10%) |
| 1.78 | 0.438 | 0.137 / 0.184 (+34%) | 0.281 / 0.319 (+14%) | 0.279 / 0.308 (+10%) |
| 5.00 | 1.000 | 0.277 / 0.278 (0%) | 0.380 / 0.446 (+17%) | 0.361 / 0.406 (+12%) |
| 5.00 | 0.700 | 0.205 / 0.217 (+6%) | 0.271 / 0.296 (+9%) | 0.268 / 0.277 (+3%) |
| 5.00 | 0.438 | 0.155 / 0.191 (+23%) | 0.227 / 0.257 (+13%) | 0.225 / 0.246 (+9%) |

The model is high almost everywhere, by up to 0.066. These fins are thin and sharp,
and the interference term is known to be too large for them.

### Comparison with student rocket flights

`backend/scripts/validate_team_flights.py` flies 11 published rockets through UARC's
six-degree-of-freedom engine with the team's masses, motor and reanalysis weather.
The flights played no part in building the model.
See [the results](VALIDATION.md#published-student-rocket-flights-2026-12-29).

## Weather, preview and numerical domain

RocketPy 1.13's seven-input drag callback supplies instantaneous Mach and
`Re_D = ρ V D / μ`. UARC converts this to `Re_L = Re_D L / D` for each surface.
Thus the selected weather profile, local altitude, temperature, pressure and
relative airspeed affect drag during flight. No forecast is fetched merely to
refresh a geometry preview.

The GUI table is a reproducible **reference** calculation at 288.15 K and
101325 Pa, with ideal dry air (`R=287.05287`, `γ=1.4`) and Sutherland viscosity
`μ=1.458e-6 T^1.5/(T+110.4)`. It is not the launch site's forecast or a constant
Re used for simulation. Mach-only calls to RocketPy's native convenience drag
function have no Re information; use the seven-input function for quantitative
diagnostics. UARC's preview supplies its own explicit Re.

The implemented envelope is deliberately restricted:

- Mach 0–0.7 (`transonic_v1`: 0–1.2). A faster flight **fails visibly**; coefficients are not silently
  extrapolated beyond the limit. Supersonic/manual curves remain usable.
- One sharp nose, nose length/diameter ≥ 2 and overall length/diameter ≥ 5.
- Contiguous cylindrical tubes, joined where the radius changes by conical tails,
  with a flush nose. Gaps, overlaps and radius steps require manual curves.
- Thin, uncanted trapezoidal or elliptical fins, attached wholly to the tubes,
  thickness/MAC ≤ 0.1, assumed streamlined. Fin sweep affects the geometric
  placement check but no separate swept-edge pressure model is provided.
- A nozzle flush with the aft body plane and smaller than the base diameter.
- Per-part **equivalent sand-grain ks**, with ks < characteristic length/100.
  Positive Ra or legacy model heights are rejected, not converted. Missing finish
  means a disclosed smooth-surface assumption, not a measured smooth finish.

Separated flow, fin/body interference, launch guides,
exposed hardware, fin leading/trailing-edge pressure drag and compressibility
drag rise are omitted. This can underpredict drag, especially toward the upper
Mach limit. Use independent measurements for serious flight prediction and a
validated higher-speed model before extending the domain.
