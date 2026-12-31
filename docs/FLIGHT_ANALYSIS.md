# Flight analysis

Open **프로젝트 → 비행 설정**. Enable **몬테카를로 분석** for repeated
flights or select devices under **센서 기록 · 기준 비행**. Either option
works on its own. Both are off in existing designs. Save the design to retain
the settings and seeds, then run with F5.

**비행 결과** shows the nominal flight in the existing timeline, map and
telemetry. The distribution table, landing plot and instrument counts have
separate CSV exports. **동일 입력 재실행** reuses the stored inputs.
The original examples use synthetic values. The [manufacturer presets](#manufacturer-presets)
use published typical ratings. Neither set has been calibrated against club hardware.

Use [repeated observations](DESIGN_INPUTS_KO.md) to compare and apply measured
wind standard deviations and relative mass and drag spreads. The design retains
the imported estimates, sample count and source hash alongside the editable values.

## Try it offline

From `backend/` with the [source setup](DEVELOPMENT.md), run the example
design with 20 additional trials and three sensors.

```bash
uv run --locked uarc --simulate ../examples/design.json --design --monte-carlo ../examples/monte-carlo.json --sensors ../examples/sensors.json --data-dir build/demo
```

This prints progress to stderr and JSON with `run_id` and `summary` to stdout.
Replace `RUN_ID` below with the printed ID. Choose unused filenames for exports.

```bash
uv run --locked uarc-data --data-dir build/demo export-csv RUN_ID build/trials.csv --source monte_carlo
uv run --locked uarc-data --data-dir build/demo export-csv RUN_ID build/sensors.csv --source sensors
uv run --locked uarc-data --data-dir build/demo export-csv RUN_ID build/flight.csv
```

The same options work with a `.uarc` design and `--design`, or with a raw
`SimulationConfig` without `--design`. Each settings file replaces the matching
object under `flight` for this run. The source file stays unchanged.

## Rail exit speed and maximum acceleration

**비행 결과** and `summary` report both values for the nominal flight.

| Field | Meaning |
| --- | --- |
| `rail_exit_speed_m_s`, `rail_exit_time_s` | Ground speed and time when the upper rail button leaves the rail. Without rail buttons, the nozzle travels the full rail length. Wind is not subtracted. |
| `max_acceleration_m_s2`, `max_acceleration_time_s` | Largest acceleration of the airframe relative to the ground, from launch to apogee or the first parachute trigger. An accelerometer reads this vector minus gravity, so its value differs. |

Parachute opening shock is not modelled and is left out. Use a separate estimate
for recovery loads. UARC does not judge whether a rail exit speed is sufficient;
compare it with the wind and your launch rules.

Rail exit is `null` when the flight starts from a given state or ends on the
rail. Runs saved before these fields existed show `—`; rerun them with the same
input to fill the values. Monte Carlo trials do not record either value.

## Altimeter apogee reading

`apogee_barometric_agl_m` is the height a barometric altimeter zeroed on the pad would
show at apogee. It assumes the standard atmosphere, so it is several percent below the
true height on a hot day. Compare this value, not `apogee_agl_m`, with an altimeter log.
Runs saved before the field existed show `—`.

## Comparing with a flight record

After a real flight, UARC can compare the altimeter log with the prediction and correct
the next one.

1. Set the mass, motor, rail direction and weather to those of that flight.
2. Under **Flight settings → Compare with a flight record**, import a CSV.
3. Run the simulation. The results show the recorded climb, the climb of this setup and
   the climb after the fit.
4. Choose **Apply these factors to the design**. Later flights multiply drag and thrust.

The CSV needs `time_s` and either `altitude_m` or `altitude_ft`. Optional recovery
columns are described below. Heights come from a barometric altimeter zeroed on the pad, from
before launch until after apogee, at most 2 MiB. A running median over half a second
removes single pressure spikes. The descent comparison drops readings more than 50 m off
the recent trend. From a longer log it keeps up to 40 minutes, starting 5 minutes before
the apogee.

The fit uses the climb after burnout. Thrust sets how fast the coast starts and drag sets
how quickly the rocket slows down. Both begin at 1 with standard deviations of 15% drag
and 5% thrust, so a coarse or short record moves them less. It adds about ten flights to
the run. The thrust factor also absorbs mass and launch angle errors.

- The drag factor stops applying when the drag method changes, and the thrust factor when
  the thrust curve, burn time or motor type changes. Swapping one thrust file for another
  with the same settings is not noticed: remove the fit yourself.
- Fit again after correcting the mass, fins or surfaces.
- Keep the Monte Carlo deviations. One flight does not show how motors vary.
- A flight that is short or slow does not show the drag. UARC then warns and the drag
  factor stays close to 1.
- Large factors or a poor match raise a warning. Check the inputs before applying them.

The [checks on published flights](VALIDATION.md#drag-and-thrust-fitted-to-a-flight-record-2026-12-29)
describe the accuracy and what is still unverified.

## Parachute ignition circuit

**비행 설정 → 낙하산 점화 회로** estimates the current through a recovery igniter
from the resistance around it. Set `flight.ignition` for the same calculation in a
design file. The values the app starts with are examples; measure your own circuit.

| Field | Meaning |
| --- | --- |
| `battery_voltage_v`, `battery_voltage_std_v` | Voltage without load at the time of firing, and its standard deviation. |
| `battery_resistance_ohm` | Internal resistance. It rises in an old or cold battery. |
| `wire_length_m`, `wire_awg` | Distance to the igniter and gauge. The current passes the distance twice. |
| `connection_resistance_ohm`, `connection_std_pct` | Solder joints, connectors, switches and board traces added up, and their relative deviation. |
| `igniter_resistance_ohm`, `igniter_std_pct` | Igniter resistance and its relative deviation. |
| `required_current_a` | Current below which the circuit counts as failed. Use the recommended firing current. |

The current is `voltage / total resistance`. Wire is solid copper at 20 °C, 17.241
Ω·mm²/km from [NBS Handbook 100](https://nvlpubs.nist.gov/nistpubs/Legacy/hb/nbshandbook100.pdf),
within 0.6% of a [published wire table](https://hyperphysics.gsu.edu/hbase/Tables/wirega.html).
Stranded and warm wire has more. As an example of igniter data, the
[MJG Firewire](https://www.cobrafiringsystems.com/initiator_3ft) lists 1 ± 0.2 Ω, 0.6 A
minimum all-fire current and 1 A recommended firing current.

- **Spare resistance** is how much the circuit can gain, for example at a poor solder
  joint, before the nominal current drops to the required one.
- **Samples with too little current** counts 100,000 draws. The voltage is normal, the
  joint and igniter resistances lognormal. The result is only as good as the deviations
  you enter, and zero failures does not mean the circuit cannot fail.
- **Battery voltage while firing** is at the battery terminals. Compare it with the
  input range of the regulator if the flight computer shares the battery.

With Monte Carlo on, every trial draws one battery voltage and separate resistances for
each parachute. A parachute whose current is too low stays closed. The CSV column
`unopened_parachutes` lists them by design order from 1. The nominal flight always opens
its parachutes, and the other draws of a seed do not change.

Each parachute has one circuit with one igniter. Backup circuits, igniters in parallel,
motor ejection, open circuits, battery protection, current limits of the switch, resets
of the flight computer and a charge that fails to burn are not modelled. Test the real
circuit on the ground.

## Recovery records and local wind

For descent results keep the record running through touchdown and turn off
termination at apogee. Add east_m and north_m in metres from the launch pad or
latitude_deg and longitude_deg with a valid fix on the pad. Leave both cells
blank during GNSS outages. Altimeter and position samples use the same clock.
The design stores a thinned track, including location information. Review it
before sharing a design. The import retains up to 12,000 samples per channel.

Enter a canopy name once in `chute_signal` and once in `chute_open` on the rows
of the trigger and full opening. Both are optional. The optional
`descent_mass_kg` gives one suspended mass. The comparison defaults to RocketPy
dry mass. The estimated drag area assumes settled descent over at least two
100 m bands. Review it before explicitly applying it to the matching canopy.
Test the estimate on another flight. A comparison on the same log is in-sample.

The report scores inferred touchdown only near stationary ground contact.
For incomplete tracks the nominal and updated positions are scored at the
last observed height. The separate last-fix projection has no touchdown score.
The replay uses position and local drift up to each update. At or below 1,000 m
it checks two consecutive 15 s GPS windows before carrying horizontal drift
across a canopy opening. Both windows must show larger velocity errors from
the model than from assuming zero drift. The prior window must predict the
second better than the model, and the simulated lower layer must also disagree
with the recent track. A qualifying estimate stays available for less than
15 s through the transition, subject to direction and data gap checks. Its
weight decays with time and height loss, and the new canopy keeps its own
sink rate. When this changes a score, the table also shows the error from
resetting drift at deployment. Check both values for regressions.

Over terrain each updated path ends where it first meets the ground. It can
continue up to 500 m below the simulated landing point at the last steady sink
and drift. An update is left out, with a note, when its path leaves the terrain
data. See the
[benchmark and quality limits](RECOVERY_VALIDATION_KO.md).

Optional `environment.pad_wind` corrects the two profile components to
`east_m_s` and `north_m_s` at the pad. The additive correction tapers to
zero at `blend_height_m` above launch. After the first canopy opens, optional
`change_east_m_s` and `change_north_m_s` ramp linearly over `change_duration_s`
and then hold with the same height taper. This is a prescribed scenario for
the parachute dynamics. The stored reference profile stays at launch time.

## Monte Carlo trials

The desktop app starts with the deviations used in the
[comparison with 11 flights](VALIDATION.md#published-student-rocket-flights-2026-12-29).
**권장 표준편차 적용** restores them. They suit geometry-based drag and a commercial
motor; the parachute values are assumptions.

Set `flight.monte_carlo` to the contents of
[monte-carlo.json](../examples/monte-carlo.json). The following fields define
each independent trial.

| Field | Meaning |
| --- | --- |
| `samples` | 2–500 additional flights. The nominal flight is excluded from all distributions. |
| `seed` | Integer from 0 through 4294967295. The default is 0. |
| `wind_east_std_m_s`, `wind_north_std_m_s` | Standard deviations of independent zero-mean normal wind offsets in m/s at launch height. |
| `wind_transition_m`, `upper_wind_std_m_s` | At zero transition height use the original constant offsets. Otherwise blend linearly to independent east and north offsets of the upper spread above this height relative to launch. |
| `mass_std_pct` | Relative standard deviation of airframe mass, 0–100%. Inertia scales by the same factor. Airframe CG and propellant mass stay fixed. |
| `drag_std_pct` | Relative standard deviation of airframe Cd, 0–100%. One factor multiplies both powered and coasting drag, including automatic models. Parachutes have their own field. |
| `thrust_std_pct` | Relative standard deviation of motor thrust, 0–100%. One factor scales the whole curve and the total impulse. Burn time and propellant mass stay fixed. |
| `rail_angle_std_deg` | Standard deviation of the rail pointing error, 0–15°. It is applied independently about two perpendicular axes, so a vertical rail can lean in any direction. |
| `parachute_drag_std_pct` | Relative standard deviation of parachute drag area, 0–100%. |
| `parachute_delay_std_s` | Standard deviation of deployment delay in seconds, 0–60. The resulting lag is never below zero. |
| `separation_std_pct` | Multi-stage designs only. Relative standard deviation of each separation impulse, or of the gas energy of an ejection charge, 0–100%. Joints are independent. |
| `independent_parachutes` | Draw separate area and delay perturbations for each canopy in design order. Defaults to shared draws. |

Omitted spreads are zero. Each mass, drag, thrust and parachute drag multiplier
is lognormal with mean 1. For a fractional standard deviation `s`, the logarithm has variance
`log(1 + s²)` and mean equal to minus half that variance. This keeps every
factor positive. Separate RNG streams keep the original seed sequence stable.

The thrust, rail and parachute draws use a separate random stream. Adding them
does not change the wind, mass and drag draws of an existing seed. The rail
error has no effect on a flight that starts from a given state. A parachute
fails to open only through the [ignition circuit](#parachute-ignition-circuit).
The trials do not model a motor that fails to ignite or burn time variation. Use spreads measured for your own motor, rail and
parachute. The example values in the interface are starting points only.

UARC draws inputs with a local NumPy generator and builds a fresh RocketPy
rocket and environment for each trial. The normal solver path retains terrain
contact, weather bounds and drag limits. Use standard or custom atmosphere,
including applied weather snapshots. Live providers must be frozen before
running a batch. Each trial has a separate recovery noise seed. With either
analysis enabled, nominal recovery noise uses seed 0. Sensor noise uses an
independent stream per device. Compare replays with the same runtime versions.

`summary.monte_carlo` contains settings, individual trial rows and the
observed distributions. Each metric gives the count, mean, population standard
deviation and linearly interpolated 5th, 50th and 95th percentiles. The
percentiles describe the sampled inputs and model. They do not establish a
flight safety boundary.

A multi-stage report also contains `stages`, with the same landing statistics for every
stage, and each trial lists `stage_impacts_m` and `failed_separations`. The top-level
landing values remain those of the uppermost stage. Check every stage when choosing a
safety zone.

With at least two paired impacts the report also gives 50%, 90% and 95%
joint landing radii. The centre is the component-wise median. Each radius
is the nearest-rank quantile of Euclidean distances from that same centre.
Together the axes of two independent percentile intervals would have a
different coverage. A track without inferred touchdown gets no coverage label.

- Apogee is in metres above launch elevation. Landing X is east and Y is north
  of the launch point in metres. Distance is the horizontal distance from launch.
- A time-limited flight can reach apogee without landing. Only observed events
  enter each metric. An empty distribution is `null`. Disable
  **최고점에서 계산 종료** to simulate descent.
- The trial CSV includes the sampled offsets, factors, recovery seed, termination
  reason and observed events. Missing events have empty cells. The run keeps
  full telemetry only for the nominal flight.
- A single job covers the nominal flight and the whole batch. Cancellation,
  a solver error or the worker deadline stops the job before publication.
  The default deadline is 300 wall-clock seconds for the nominal flight and 300 more
  for every 20 trials. Raise `--job-timeout` if a slow computer needs more.
- Long batches run up to four trials at the same time, depending on the processors and
  the available memory. The results do not depend on that number.

## Sensor replay

Use [sensors.json](../examples/sensors.json) for manual input or
[sensor-presets.json](../examples/sensor-presets.json) for model selection.
Enable at least one device. Each takes an integer `sampling_rate_hz` from
1 to 1000, axial `position_m` in the rocket frame and signed `constant_bias`
in sensor units. Noise density and bias each accept either a shared scalar
or an [X, Y, Z] triple on the two inertial channels. Pressure inputs are
scalar. Position, density and bias default to zero for manual input.
The suite seed has the same bounds as the Monte Carlo seed.

| Device | CSV columns | Units |
| --- | --- | --- |
| `barometer` | `pressure_pa` | Pa |
| `accelerometer` | `ax_m_s2`, `ay_m_s2`, `az_m_s2` | m/s² |
| `gyroscope` | `wx_rad_s`, `wy_rad_s`, `wz_rad_s` | rad/s |

### Manufacturer presets

Select a device under **프로젝트 → 비행 설정 → 센서 기록 · 기준 비행**.
Choose the accelerometer and gyroscope separately, even for one IMU.
The source panel shows the published noise and measurement conditions.
**사용자 수정** marks a change to the preset values. **프리셋 복원** resets
rate, noise, bandwidth and bias while preserving position. **직접 입력**
retains the values and clears the model association. The channel settings
and seed are saved in the design. A source link needs network access.

The same [offline catalogue](../backend/app/sensor_presets.py) supplies
the GUI and JSON inputs. From `backend/`, try the following command.

```bash
uv run --locked uarc --simulate ../examples/design.json --design --sensors ../examples/sensor-presets.json --data-dir build/demo
```

Set `preset_id` to the lowercase model name in the table. For example,
`{"preset_id":"bmp390","noise_rms":0.75}` sets a custom pressure RMS in Pa.
Explicit fields override the catalogue, including zero bias and zero noise.
Omit `preset_id` for a manual device and supply `sampling_rate_hz`.
The sample file includes a synthetic gyroscope bias to demonstrate an override.
Design saves and run snapshots retain all resolved numbers.

Pressure presets record at 25 Hz except for the BMP581 at 50 Hz. These are
UARC recording rates. The BMP581 rate matches the flight computer's polling rate.

| Manufacturer and official source | Pressure conditions | RMS used |
| --- | --- | --- |
| Bosch Sensortec [BMP280](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp280-ds001.pdf#page=15) v1.26, tables 8 and 13 | Standard, pressure ×4, temperature ×1, IIR off | 2.1 Pa |
| Bosch Sensortec [BME280](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf#page=22) v1.24, table 12 | Pressure ×4, temperature ×1, IIR off, 25 °C | 2.1 Pa |
| Bosch Sensortec [BMP388](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp388-ds001.pdf#page=16) v1.7, tables 6 and 8 | Standard, pressure ×4, temperature ×1, IIR off | 3.2 Pa |
| Bosch Sensortec [BMP390](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp390-ds002.pdf#page=16) v1.7, tables 6 and 8 | Standard, pressure ×4, temperature ×1, IIR off | 2.0 Pa |
| Bosch Sensortec [BMP581](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp581-ds004.pdf#page=19) DS004-13, table 9 | Pressure ×16, temperature ×1, 100 kPa, excluding IIR filtering | 0.21 Pa |
| STMicroelectronics [LPS22HH](https://www.st.com/resource/en/datasheet/lps22hh.pdf#page=46) Rev 2, table 20 | Low noise, ODR/20 filter, 25 °C | 0.65 Pa |
| TE Connectivity [MS5611-01BA03](https://www.te.com/commerce/DocumentDelivery/DDEController?Action=srchrtrv&DocFormat=pdf&DocLang=English&DocNm=MS5611-01BA03&DocType=Data+Sheet&PartCntxt=MS561101BA03-50#page=4) June 2017, p. 4 | OSR 4096, 3 V, 25 °C. RMS resolution of 0.012 mbar used as a noise estimate | 1.2 Pa |

For the IMUs, each rate pair is **recording rate / assumed noise bandwidth**
in Hz. Acceleration density is in µg/√Hz and angular rate density in °/s/√Hz.
UARC multiplies by 9.80665 × 10⁻⁶ and π/180 respectively for SI units.

| Manufacturer and official source | Accelerometer | Gyroscope |
| --- | --- | --- |
| Bosch Sensortec [BMI088](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmi088-ds001.pdf#page=9) v1.9, tables 4, 5, 8 and p. 39 | X/Y 160, Z 190 at ±3 g in normal mode, 100 / 40 | 0.014, 400 / 47 |
| TDK InvenSense [MPU-6050](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Datasheet.pdf#page=12) v3.4, pp. 12–13 and [register map](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Register-Map.pdf#page=13) v4.2 §4.3, DLPF_CFG 2 | 400 at 10 Hz and ±2 g, 1000 / 94 | 0.005 at 10 Hz and ±250 °/s, 1000 / 98 |
| TDK InvenSense [MPU-6500](https://invensense.tdk.com/products/motion-tracking/6-axis/mpu-6500/), product page. The filter bandwidths are those assumed for the MPU-9250 | 300, 200 / 99 | 0.01, 200 / 92 |
| TDK InvenSense [MPU-9250](https://invensense.tdk.com/wp-content/uploads/2015/02/PS-MPU-9250A-01-v1.1.pdf#page=9) v1.1, §§3.1–3.2 | 300 in low-noise mode, 200 / 99 | 0.01, 200 / 92 |
| TDK InvenSense [ICM-42688-P](https://invensense.tdk.com/wp-content/uploads/2020/04/ds-000347_icm-42688-p-datasheet.pdf#page=11) v1.8, tables 1–2 | X/Y 65, Z 70 at 10 Hz, 200 / 100 | 0.0028 at 10 Hz, 200 / 100 |
| STMicroelectronics [LSM6DSOX](https://www.st.com/resource/en/datasheet/lsm6dsox.pdf#page=10) Rev 4, table 2, high performance | 70 at ±2 g, 104 / 52 | 0.0038, 104 / 52 |
| STMicroelectronics [LSM6DSO32](https://www.st.com/resource/en/datasheet/lsm6dso32.pdf#page=26) Rev 1, table 3, high performance | 220 at ±32 g, 104 / 52 | 0.0038, 104 / 52 |

### Noise calculation and limits

- **Per-reading pressure noise** uses nonnegative `noise_rms` in Pa. The
  standard deviation stays fixed when the recording rate changes. Leave
  `noise_bandwidth_hz` unset and `noise_density` zero. An explicit density
  override without `noise_rms` switches a pressure preset to density mode.
- **Noise density** uses nonnegative `noise_density` in sensor units per √Hz.
  With positive `noise_bandwidth_hz` set to B, the standard deviation of each
  independent sample is density × √B. Leaving the bandwidth unset preserves
  RocketPy's original density × √(sampling rate) behavior. A later rate
  edit leaves an explicit bandwidth fixed. Adjust it when changing filters.
- The presets approximate white noise across a rectangular band. BMI088
  and MPU-6050 use nominal filter cutoffs as bandwidth estimates. ICM-42688-P
  uses the datasheet's RMS test bandwidth. LSM6DSOX and LSM6DSO32 assume half the
  selected rate. The listed ranges and filter settings identify the source
  conditions. UARC does not apply clipping, simulate filter delay or model
  time correlation. Device-specific offsets should come from calibration.
  All presets start with zero bias.

### Recording

The nominal flight is solved first. UARC linearly interpolates the full solver
states, normalizes the interpolated quaternion and uses RocketPy's linear and
angular accelerations for the accelerometer. It then calls the
[RocketPy sensor models](https://docs.rocketpy.org/en/latest/notebooks/sensors.html)
on each device's clock. Recording cannot change event timing. A higher sensor
rate cannot recover transients absent from the solver output. Check sensitivity
to the maximum solver step when using these signals.

The two three-axis devices require 6 DOF and use body-aligned axes. The
accelerometer uses RocketPy's default `consider_gravity=False` and reports
kinematic acceleration. Account for the target device's gravity and frame
conventions before comparing with IMU data. The sensor models are experimental.

The sensor CSV merges device clocks onto `time_s` in seconds. Empty cells mean
that device did not sample at that time. Only enabled devices have columns.
The input budget is 250,000 samples summed over devices, including one initial
sample per device and the configured flight duration times each sampling rate.

Run the offline tests from `backend/` with
`uv run --locked python -m unittest discover -s tests -p test_flight_analysis.py -v`.
The [pressure replay test](../backend/tests/test_flight_analysis.py) uses
noisy CSV readings to estimate peak time, compares it with the solver event
and checks a saved rerun for identical recordings. This is an example of
testing software with simulated input. For the separate 200 Hz closed-loop
test with the club's firmware, see the [avionics bench](AVIONICS_BENCH.md).
