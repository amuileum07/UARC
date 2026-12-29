# Avionics bench

The app can run the PC-only checks and plain Arduino sketches without these
commands; see [MCU firmware tests in Korean](MCU_FIRMWARE_KO.md).

This source workflow runs the control loop from a local
`ESP32S3_FLIGHT_SINGLE` checkout in a single RocketPy flight. UARC supplies
simulated sensor samples and logs each reply. The first accepted recovery
command changes the simulated trajectory. The [Windows results](VALIDATION.md#avionics-bench-2026-12-20)
include both successful decisions and failed timing and sensor checks.
The [verification checklist in Korean](AVIONICS_VERIFICATION_GAPS_KO.md)
compares these results with the flight firmware and lists the remaining tests.
The [PC-only suite](AVIONICS_OFFLINE_KO.md) adds input failures, power-cycle
tests, reference log replay, configurable acceptance checks and repeated
closed-loop simulations. Its diagnostic protocol cannot be used over USB.
The [P0 follow-up](AVIONICS_P0_KO.md) documents the current PC candidate,
two sets of seeded trials and remaining failures. The
[virtual hardware guide](VIRTUAL_HARDWARE_KO.md) covers the new library
manager and `--offline --virtual-drivers`. That build uses the real MPU9250
and Adafruit BMP5xx libraries with a simulated I²C register interface. The
default builds still inject driver values directly.

The normal desktop simulation and `--simulate` still use the design's trigger
and passive [sensor replay](FLIGHT_ANALYSIS.md#sensor-replay). A project file
cannot select an executable, port or firmware source.

## Run on a PC

The optional [radio link](RADIO_TELEMETRY.md) can replay a saved
`control.csv` or subscribe to a running bench. Its own serial port and
worker keep radio response waits out of the controller exchange.

Use Python 3.13, uv and a C++17 compiler. From `backend/`, set `$flight` to
the trusted firmware source directory. The examples use PowerShell.

```powershell
$flight = '../../발사대회/ESP32S3_FLIGHT_SINGLE'
$bench = 'build/usb-bench'
uv run --locked python scripts/build_avionics_bench.py $flight --output $bench
uv run --locked uarc --verify-avionics ../examples/design.json --sensors ../examples/avionics-sensors.json --bench-dir $bench --output build/bench-logic
uv run --locked uarc --verify-avionics ../examples/design.json --sensors ../examples/avionics-sensors.json --bench-dir $bench --realtime --output build/bench-paced
uv run --locked uarc --verify-avionics ../examples/design.json --sensors ../examples/avionics-sensors.json --bench-dir $bench --realtime --unarmed --output build/bench-inhibit
```

The [builder](../backend/app/avionics/bench_build.py) copies selected
headers and source files byte for byte into a dedicated build folder. It
records a SHA-256 digest over sorted relative paths and contents in
`bench.json`. Rebuild after changes to the firmware or adapter. Use a
trusted local build directory because the PC mode starts its executable.
The digest identifies the flight source subset only.

Each run needs a **new** output directory. Open `report.html` for the plots
and timing summary. `control.csv` has one row per tick including warmup.
`report.json` contains the verdict, state transitions and event offsets.
`design.uarc` captures the effective design and sensor overrides for replay.
Supply that file in place of the example JSON and omit `--sensors` to reuse it.
The CLI exits with 0 when all enabled checks pass, 2 when a run completes
with failed checks, 1 for a setup or transport failure and 130 on interruption.
Inspect the report even when the command exits with 2.

## What is measured

- Start on the rail with a local or frozen atmosphere, a single 6 DOF flight,
  one parachute and all three sensor channels. Keep descent enabled. This
  adapter depends on the order of events in RocketPy 1.13.0 and checks the
  installed version. The [sampling code](../backend/app/avionics/nodes.py)
  interpolates solver steps and checks every 5 ms control tick in sequence.
- A two-second stationary interval precedes the virtual launch signal at
  zero. Warmup uses static pressure plus the configured barometer bias,
  gravity and zero angular rates. In flight, each device samples on its own
  clock. Between samples the controller receives the most recent reading.
  Pressure is in Pa. Body specific force accounts for gravity and is sent in g.
  Angular rates are converted from rad/s to degrees/s. The IMU shim reverses
  the board axis mapping before the firmware applies it.
- The virtual IMU limits each axis to the flight driver's configured ±16 g and
  ±2,000 °/s. The CSV records the transmitted channels alongside the largest
  absolute input on any axis before clipping in `raw_accel_peak_g` and
  `raw_gyro_peak_dps`. The report counts affected flight ticks. Noise settings
  do not change these limits.
- At an exact burnout sample the bench uses the velocity difference since
  the previous accelerometer reading divided by the elapsed time. It logs
  both the point derivative and interval average in `diagnostics.burnout_sample`.
  The 3-DOF parachute phase has a fixed attitude. Its sensor inputs use zero
  body rates before noise and bias. The solver state is unchanged. This
  supersedes the original sensor model used for the 2026-12-20 recordings.
- The [example](../examples/avionics-sensors.json) uses the
  [BMP581 and MPU-9250 presets](FLIGHT_ANALYSIS.md#manufacturer-presets).
  The pressure noise estimate uses the datasheet's temperature ×1 setting.
  The firmware selects ×2 and an IIR coefficient of 3. The IMU uses nominal
  filter cutoffs as approximate noise bandwidths. Device latency, recovery
  from saturation, calibration, filter dynamics and mounting errors remain
  unmeasured.
- The [adapter](../backend/bench/esp32s3/src/flight_core.cpp) invokes the
  original `controlStep()`, sensor processing, EKF, state handlers and
  deployment logic. An accepted command replaces the simulated trigger and
  trigger noise. The original parachute drag and opening lag remain active.
  The timestamp is the command time. The report gives its signed offset
  from simulated apogee without imposing an assumed acceptable offset.
- The normal case checks the virtual interlock, one command after the
  launch signal, matching recovery event, sensor health and a complete
  trajectory. `--unarmed` requires SAFE throughout and zero commands and
  events. Sensor health checks cover flight time. The EKF error is diagnostic.
- Default runs advance the virtual clock as replies arrive. In `--realtime`
  mode each tick has an absolute target time. `start_late_us` measures the
  delay before sending. `round_trip_us` covers the exchange through decoding.
  `response_us` is their sum and includes any delay from the physics solver
  or host scheduling. A single response above 5,000 µs fails the deadline
  check, including during warmup. `step_us` measures the controller-side
  processing within the exchange. Late ticks remain in the trace.

## Isolated USB boards

Choose the same `--board` key for building and verifying. Each target runs
the single-controller `ESP32S3_FLIGHT_SINGLE` source through the same virtual
drivers at 200 Hz. The directory name `bench/esp32s3` refers to that source
adapter. The Teensy 4.1 and ESP32-S3 dual-board design, its inter-board link
and its second IMU are outside this build.

| PlatformIO board | Key | Platform | Output in `images/` |
| --- | --- | --- | --- |
| [ESP32-S3 DevKitC-1](https://docs.platformio.org/en/latest/boards/espressif32/esp32-s3-devkitc-1.html) | `esp32s3` | espressif32 6.12.0 | `uarc-bench-esp32s3.bin` |
| [Teensy 4.1](https://docs.platformio.org/en/latest/boards/teensy/teensy41.html) | `teensy41` | teensy 6.1.0 | `uarc-bench-teensy41.hex` |
| [Teensy 4.0](https://docs.platformio.org/en/latest/boards/teensy/teensy40.html) | `teensy40` | teensy 6.1.0 | `uarc-bench-teensy40.hex` |
| [Raspberry Pi Pico](https://docs.platformio.org/en/latest/boards/raspberrypi/pico.html) (RP2040) | `pico` | raspberrypi 1.20.0 | `uarc-bench-pico.uf2` |

Use the [builder](../backend/scripts/build_avionics_bench.py) from `backend/`
with the trusted source path from the PC example. It compiles the native
executable first. Repeat `--board` to build a subset or use `--board all`.
Passing only `--pio` retains the previous ESP32-S3 default. On Windows,
keep the build, PlatformIO core and cache paths short and ASCII to avoid
Xtensa path handling and the long directory names in the Mbed package.

```powershell
$bench = Join-Path $env:TEMP 'uarc-usb'
$env:PLATFORMIO_CORE_DIR = Join-Path $env:TEMP 'uarc-pio'
$env:PLATFORMIO_CACHE_DIR = Join-Path $env:TEMP 'uarc-cache'
$pio = (Get-Command pio -ErrorAction SilentlyContinue).Source
if (-not $pio) { $pio = Join-Path $env:USERPROFILE '.platformio/penv/Scripts/pio.exe' }
uv run --locked python scripts/build_avionics_bench.py $flight --output $bench --pio $pio --board teensy41
```

The [PlatformIO environments](../backend/bench/esp32s3/platformio.ini) compile
separately. The builder checks each ELF's identity and records the image
path, length and SHA-256 in `bench.json`. Only the current build's images
appear in the manifest. No command in this workflow uploads firmware.
See [board build checks](VALIDATION.md#usb-board-builds-2026-12-22).

Use only a dedicated test board already running its matching bench image,
with no actuators attached. Set `$port` to its USB serial port. Run once
per fresh bench boot, with a new output directory each time.

```powershell
uv run --locked uarc --verify-avionics ../examples/design.json --sensors ../examples/avionics-sensors.json --bench-dir $bench --board teensy41 --port $port --realtime --output build/teensy41-run
```

UARC does not scan ports. It expects an unsolicited
`UARC-BENCH/2 <PlatformIO board ID> 5000 <source digest>` line before sending
samples. A board or source mismatch stops the run. The [USB profiles](../backend/app/avionics/boards.py)
assert DTR on Teensy and Pico, and leave it off on ESP32-S3. The Teensy image
uses [native USB serial](https://www.pjrc.com/teensy/td_serial.html).
An old manifest without `usb_protocol` can still be used with its original
ESP32-S3 v1 image. A missing `--board` with `--port` selects ESP32-S3.
The HTML report names the board, and the JSON `target` is `<key>-usb` or
`native` for a PC run. Selecting a USB board without a port stops the CLI.

The [binary protocol](../backend/bench/esp32s3/src/protocol.h)
uses a 44-byte request and 60-byte reply with sequence numbers and CRC-32.
Missing replies, corruption or loss of sequence stop the run.

All builds replace GPIO, servo, sensor drivers and the firmware clock.
Physical deployment is disabled at compile time. The USB build also uses
the 5 ms virtual clock inside the controller. A successful run measures the
bench configuration only. It cannot establish production FreeRTOS deadlines,
real sensor timing, actuator response, watchdog recovery, storage, radio
performance or flight readiness. The tested firmware's `serviceTvc()` is empty.

## Firmware with flight guards

A firmware tree that contains `include/flight_guards.h` and
`src/flight_guards.cpp` is built and tested as the original variant. The
builder records `flight_guards: true`, and some expectations change because the
guarded firmware prefers a repeated release to a missing one:

| Test | Unguarded expectation | Guarded expectation |
| --- | --- | --- |
| `record_active_corrupt`, `reset_lost_write` | No release after the reboot | Release again when the earlier one cannot be confirmed |
| `pwm_prelaunch` | Rejected | Accepted once armed, as a manual override |
| `pwm_safe`, `pwm_repeat`, `pwm_and_timer` | One long pulse is a request | Three long pulses in a row are a request |
| `combined_gap` | Immediate emergency release | Release inside the normal apogee window |

Seven tests run only for guarded firmware: a lone PWM pulse, a bouncing launch
wire, a reboot while climbing, a reboot without sensors, launch-wire contact in
flight, permanent loss of both sensors, and a barometer that reports an endless
climb. The last one checks the 2 s limit on waiting past the 4 s timer. If you
change either firmware constant, update `GUARD_TIMER_S` and `GUARD_HOLD_S` in
`backend/app/avionics/assessment.py`. Results with these expectations cannot be
compared one to one with an earlier `original` or `candidate` report.

## Regression tests

```powershell
$env:UARC_BENCH_DIR = (Resolve-Path $bench).Path
uv run --locked python -m unittest discover -s tests -p test_avionics.py -v
```

Without the environment variable the tests use a deterministic controller and
mock USB transport. With it they also exercise the external native build and
check both the accepted command and the inhibited case. No test opens a real port.
