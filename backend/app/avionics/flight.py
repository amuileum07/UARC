"""Causal, single-recovery flight loop for the ESP32S3_FLIGHT_SINGLE bench."""

import gc
import sys
import time
from collections.abc import Callable
from contextlib import contextmanager
from itertools import groupby
from math import degrees, isclose, isfinite

import numpy as np
from rocketpy.mathutils.vector_matrix import Matrix, Vector

from app.schemas import SimulationConfig
from app.simulation.engine import (
    _rocketpy_noise,
    build_simulation,
    configured_sensors,
    run_simulation,
    sample_flight,
    sample_parachutes,
    summarize_flight,
)

from .link import PERIOD_US, RATE, Bench, decode, request

WARMUP = 2 * RATE
GROUND_TICKS = 3 * RATE
# The ranges that the flight tree's sensors.cpp selects, and those of the wider parts
# in bench/drivers/FlightSensors.h.
ACCEL_LIMIT_G = 16.0
ACCEL_LIMITS_G = {"lsm6dso32": 32.0, "bmi088": 24.0}
GYRO_LIMIT_DPS = 2000.0
STATES = (
    "SAFE",
    "CALIBRATING",
    "PREARM",
    "ARMED",
    "LAUNCHED",
    "BOOST",
    "COAST",
    "DECELERATED",
    "DEPLOYED",
    "DESCENT",
    "LANDED",
    "RECOVERY",
)
REASONS = (
    "none",
    "launch_timer",
    "velocity_apogee",
    "altitude_fall",
    "sensor_failure",
    "recovery",
    "pwm",
    "manual",
)


def check_input(config: SimulationConfig, parachutes: int = 1) -> None:
    if len(config.rocket.parachutes) != parachutes:
        raise ValueError(
            "The bench requires exactly one recovery parachute."
            if parachutes == 1
            else f"The bench requires exactly {parachutes} recovery parachutes."
        )
    flight = config.flight
    if flight.initial_solution is not None or flight.terminate_on_apogee:
        raise ValueError("Start at rest on the rail and simulate descent.")
    if flight.simulation_mode != "6 DOF" or flight.monte_carlo:
        raise ValueError("Select a single 6 DOF flight without Monte Carlo.")
    if config.environment.atmosphere_type not in {
        "standard_atmosphere",
        "custom_atmosphere",
    }:
        raise ValueError("Use a local or frozen atmosphere for the closed loop.")
    suite = flight.sensors
    if not suite or not (suite.barometer and suite.accelerometer and suite.gyroscope):
        raise ValueError("Enable the barometer, accelerometer and gyroscope.")
    if (flight.max_time * RATE + WARMUP + GROUND_TICKS + 1) * PERIOD_US >= 2**32:
        raise ValueError("The scenario exceeds the 32-bit virtual microsecond clock.")


def specific_force(accel, quaternion, gravity: float) -> tuple[float, ...]:
    """Convert RocketPy body kinematics to accelerometer specific force in g."""
    up = Matrix.transformation(quaternion).transpose @ Vector([0, 0, gravity])
    return tuple(
        (value + component) / 9.80665
        for value, component in zip(accel, up, strict=True)
    )


@contextmanager
def paced_host(enabled: bool):
    """Keep cyclic collection outside the timed loop. Restore caller settings."""
    if not enabled:
        yield
        return
    collect = gc.isenabled()
    restore = None
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentThread.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.GetCurrentThread())
        previous = kernel.GetThreadPriority(handle)
        if previous < 1 and kernel.SetThreadPriority(handle, 1):
            restore = (kernel, handle, previous)
    try:
        if collect:
            gc.collect()
            gc.disable()
        yield
    finally:
        if collect:
            gc.enable()
        if restore:
            kernel.SetThreadPriority(handle, previous)


def ground_samples(suite, environment, ticks=GROUND_TICKS):
    """Stationary post-impact fixture at the launch elevation, body Z up."""
    rng = np.random.default_rng([suite.seed, 0x4C414E44])
    data = np.zeros((ticks, 7))
    data[:, 0] = environment.pressure(environment.elevation)
    data[:, 3] = environment.gravity(environment.elevation) / 9.80665
    for settings, columns, factor in (
        (suite.barometer, slice(0, 1), 1),
        (suite.accelerometer, slice(1, 4), 1 / 9.80665),
        (suite.gyroscope, slice(4, 7), degrees(1)),
    ):
        hz = settings.sampling_rate_hz
        indices = (np.arange(ticks) * hz / RATE).astype(int)
        _, draws = np.unique(indices, return_inverse=True)
        sigma = np.asarray(_rocketpy_noise(settings)) * np.sqrt(hz)
        noise = rng.standard_normal((int(draws[-1]) + 1, columns.stop - columns.start))
        data[:, columns] += (settings.constant_bias + noise[draws] * sigma) * factor
    return data.tolist()


class ControlLoop:
    sampling_rate = RATE
    is_continuous = False
    warmup = WARMUP
    accel_limit_g = ACCEL_LIMIT_G
    gyro_limit_dps = GYRO_LIMIT_DPS

    def __init__(self, bench: Bench, realtime: bool, armed: bool):
        self.bench = bench
        self.realtime = realtime
        self.armed = armed
        self.epoch = None
        self.rows = []
        self.command_time = None
        self.last_tick = -1
        self.accel_g = None
        self.fixed_attitude_samples = 0
        self.burnout_sample = None
        self.touchdown_s = None
        self.ground_ticks = 0
        self.downlink: Callable[[dict], None] | None = None
        self.transform: Callable | None = None
        self.parachutes = 1

    def released(self, index: int) -> bool:
        """Whether the firmware has opened this parachute of recovery_order()."""
        return self.command_time is not None

    def pad_samples(self, still, env):
        """Sensor values of the wait on the pad before the launch."""
        return [still] * self.warmup

    def _input(self, sample):
        """Pins and clamped sensor values for the next tick, with any fault."""
        seq = len(self.rows)
        flags = int(self.armed) | (2 if seq >= self.warmup else 0)
        if self.transform is not None:
            if not self.bench.offline:
                raise ValueError("Fault injection requires an offline build.")
            # Faults count their time from the launch, whatever the warm-up.
            flags, sample = self.transform(seq - self.warmup + WARMUP, flags, sample)
        if not all(map(isfinite, sample)):
            raise ValueError("Non-finite virtual sensor input.")
        accel_peak = float(max(map(abs, sample[1:4])))
        gyro_peak = float(max(map(abs, sample[4:7])))
        force, rate = self.accel_limit_g, self.gyro_limit_dps
        if accel_peak > force or gyro_peak > rate:
            sample = (
                sample[0],
                *(min(force, max(-force, x)) for x in sample[1:4]),
                *(min(rate, max(-rate, x)) for x in sample[4:7]),
            )
        return flags, sample, accel_peak, gyro_peak

    def _exchange(self, sample, height, velocity):
        seq = len(self.rows)
        t = (seq - self.warmup) / RATE
        flags, sample, accel_peak, gyro_peak = self._input(sample)
        packet = request(seq, flags, sample)
        if self.epoch is None:
            self.epoch = time.perf_counter_ns()
        due = self.epoch + seq * (PERIOD_US * 1000)
        if self.realtime:
            remaining = due - time.perf_counter_ns()
            # Keep the absolute grid, including after a late wakeup.
            # Windows timer wakeups can exceed an entire period. Use one
            # busy-waiting host thread only for explicitly paced native runs.
            if remaining > 1_500_000 and not (
                self.bench.offline and sys.platform == "win32"
            ):
                time.sleep((remaining - 1_500_000) / 1e9)
            while time.perf_counter_ns() < due:
                pass
        sent = time.perf_counter_ns()
        response = decode(seq, self.bench.exchange(packet), offline=self.bench.offline)
        done = time.perf_counter_ns()
        if response.commands and self.command_time is None:
            self.command_time = t
        self.rows.append(
            {
                "seq": seq,
                "flags": flags,
                "time_s": t,
                "height_agl_m": height,
                "vz_m_s": velocity,
                "pressure_pa": sample[0],
                "ax_g": sample[1],
                "ay_g": sample[2],
                "az_g": sample[3],
                "gx_dps": sample[4],
                "gy_dps": sample[5],
                "gz_dps": sample[6],
                "raw_accel_peak_g": accel_peak,
                "raw_gyro_peak_dps": gyro_peak,
                **vars(response),
                "state_name": STATES[response.state],
                "reason_name": REASONS[response.reason],
                "round_trip_us": (done - sent) / 1000,
                "start_late_us": (sent - due) / 1000 if self.realtime else None,
                "response_us": (done - due) / 1000 if self.realtime else None,
            }
        )

        if self.downlink is not None and seq >= self.warmup:
            self.downlink(self.rows[-1])

    def on_acceleration(self, measurement, state, env):
        self.accel_g = specific_force(measurement, state[6:10], env.gravity(state[2]))

    def on_tick(self, t, state, sensors, env):
        tick = round(t * RATE)
        if not isclose(t, tick / RATE, abs_tol=1e-7, rel_tol=0):
            raise RuntimeError(f"Off-grid control time {t}.")
        # A RocketPy phase boundary can revisit a time node. Never execute a
        # second firmware cycle on it, and never silently interpolate a gap.
        if tick == self.last_tick:
            return
        if tick != self.last_tick + 1:
            raise RuntimeError(
                f"Missing control tick after {self.last_tick}, got {tick}."
            )
        self.last_tick = tick
        devices = {s.name: s for s in sensors}
        for device in devices.values():
            if not device.measured_data:
                raise RuntimeError(f"Missing {device.name} sample.")
            age = t - device.measured_data[-1][0]
            if age < -1e-7 or age > 1 / device.sampling_rate + 1e-7:
                raise RuntimeError(f"Invalid {device.name} sample age at {t}.")
        baro, gyro = devices["barometer"], devices["gyroscope"]
        if tick == 0:
            # Two seconds of stationary input allow the firmware's own ground
            # reference and prearm checks to settle before virtual wire release.
            rest = specific_force((0, 0, 0), state[6:10], env.gravity(state[2]))
            pressure = env.pressure(state[2]) + baro.constant_bias
            for sample in self.pad_samples((pressure, *rest, 0, 0, 0), env):
                self._exchange(sample, 0, 0)
        if self.accel_g is None:
            raise RuntimeError("Missing initial specific force.")
        rates = tuple(map(degrees, gyro.measurement))
        self._exchange(
            (baro.measurement, *self.accel_g, *rates),
            state[2] - env.elevation,
            state[5],
        )

    def observe_ground(self, flight, samples):
        if len(flight.impact_state) <= 1 or not self.armed or not self.bench.offline:
            return
        self.touchdown_s = float(flight.t_final)
        for sample in samples:
            self._exchange(tuple(sample), 0.0, 0.0)
            self.ground_ticks += 1

    def report(self, flight):
        summary = summarize_flight(flight)
        if (
            self.last_tick < 0
            or flight.t_final - self.last_tick / RATE > 1 / RATE + 1e-7
        ):
            raise RuntimeError("Control coverage ended before the flight.")
        states = []
        for row in self.rows:
            if not states or states[-1]["state"] != row["state_name"]:
                states.append({"state": row["state_name"], "time_s": row["time_s"]})
        commands = self.rows[-1]["commands"]
        active = self.rows[WARMUP : len(self.rows) - self.ground_ticks]
        # Bits and scale come from flight_types.h and app_config.h. Preserve
        # the firmware's own health classification, even during free fall.
        unhealthy = [r["time_s"] for r in active if not (r["sensor_status"] & 1)]
        baro_missing = sum(not (r["sensor_status"] & 4) for r in active)
        events = summary["parachute_events"]
        trigger = events[0]["trigger_time_s"] if events else None
        peak = summary["apogee_time_s"]
        delta = (
            self.command_time - peak
            if self.command_time is not None and peak is not None
            else None
        )
        peak_row = (
            min(active, key=lambda r: abs(r["time_s"] - peak))
            if peak is not None
            else None
        )
        diagnostics = {
            "touchdown_s": self.touchdown_s,
            "post_impact_ticks": self.ground_ticks,
            "fixed_attitude_samples": self.fixed_attitude_samples,
            "burnout_sample": self.burnout_sample,
            "accel_limit_g": self.accel_limit_g,
            "accel_clipped_ticks": sum(
                r["raw_accel_peak_g"] > self.accel_limit_g for r in active
            ),
            "gyro_clipped_ticks": sum(
                r["raw_gyro_peak_dps"] > self.gyro_limit_dps for r in active
            ),
            "imu_unhealthy_ticks": len(unhealthy),
            "imu_first_unhealthy_s": unhealthy[0] if unhealthy else None,
            "imu_last_unhealthy_s": unhealthy[-1] if unhealthy else None,
            "barometer_unhealthy_ticks": baro_missing,
            "low_specific_force_ticks": sum(
                bool(r["ax_g"] ** 2 + r["ay_g"] ** 2 + r["az_g"] ** 2 < 0.03**2)
                for r in active
            ),
            "baro_height_at_peak_m": peak_row["height_m"] if peak_row else None,
            "ekf_height_at_peak_m": peak_row["ekf_height_m"] if peak_row else None,
            "ekf_height_rmse_m": float(
                np.sqrt(
                    np.mean(
                        [(r["ekf_height_m"] - r["height_agl_m"]) ** 2 for r in active]
                    )
                )
            ),
            "ekf_velocity_rmse_m_s": float(
                np.sqrt(
                    np.mean(
                        [(r["ekf_velocity_m_s"] - r["vz_m_s"]) ** 2 for r in active]
                    )
                )
            ),
        }
        checks = {
            "one_release_or_inhibited": commands == int(self.armed),
            "virtual_interlock": self.rows[WARMUP - 1]["state_name"]
            == ("ARMED" if self.armed else "SAFE"),
            "no_early_command": self.command_time is None
            or (self.armed and self.command_time >= 0),
            "feedback_applied": (
                self.command_time is not None
                and len(events) == 1
                and isclose(trigger, self.command_time, abs_tol=1e-7)
            )
            if self.armed
            else not events and all(row["state"] == 0 for row in self.rows),
            "complete_flight": summary["apogee_reached"] and summary["landed"],
            "imu_healthy_throughout": not unhealthy,
            "barometer_healthy_throughout": baro_missing == 0,
        }

        def distribution(key):
            data = [r[key] for r in self.rows]
            return {
                "p50": float(np.median(data)),
                "p99": float(np.percentile(data, 99)),
                "max": max(data),
            }

        timing = {
            "period_us": PERIOD_US,
            "cycles": len(self.rows),
            "controller_us": distribution("step_us"),
            "round_trip_us": distribution("round_trip_us"),
            "deadline_misses": None,
        }
        if self.realtime:
            timing["response_us"] = distribution("response_us")
            timing["deadline_misses"] = sum(
                r["response_us"] > PERIOD_US for r in self.rows
            )
            timing["late_starts_over_period"] = sum(
                r["start_late_us"] > PERIOD_US for r in self.rows
            )
            timing["round_trip_overruns"] = sum(
                r["round_trip_us"] > PERIOD_US for r in self.rows
            )
            timing["controller_overruns"] = sum(
                r["step_us"] > PERIOD_US for r in self.rows
            )
            timing["max_consecutive_misses"] = max(
                (
                    sum(1 for _ in group)
                    for late, group in groupby(
                        self.rows, key=lambda r: r["response_us"] > PERIOD_US
                    )
                    if late
                ),
                default=0,
            )
            checks["all_responses_within_period"] = timing["deadline_misses"] == 0
        return {
            "target": self.bench.target,
            "source_id": self.bench.source_id,
            "mode": "realtime" if self.realtime else "lockstep",
            "scenario": "nominal" if self.armed else "unarmed",
            "physical_outputs": False,
            "passed": all(checks.values()),
            "checks": checks,
            "timing": timing,
            "diagnostics": diagnostics,
            "states": states,
            "commands": commands,
            "rejected_requests": self.rows[-1]["rejected"],
            "command_time_s": self.command_time,
            "command_reason": self.rows[-1]["reason_name"],
            "command_minus_apogee_s": delta,
            "flight": summary,
        }


def recovery_order(parachutes) -> list:
    """The parachute for the apogee first, then the one for a lower height."""
    return sorted(
        parachutes, key=lambda p: -float("inf") if p.trigger == "apogee" else -p.trigger
    )


def verify_flight(config: SimulationConfig, loop: ControlLoop, *, draw=None) -> dict:
    check_input(config, loop.parachutes)
    rocket, environment = build_simulation(config, draw=draw)
    for _, settings, device in configured_sensors(config.flight.sensors):
        # RocketPy subtracts only the axial dry CG; include its lateral offset.
        rocket.add_sensor(
            device,
            (
                -rocket.cm_eccentricity_x,
                -rocket.cm_eccentricity_y,
                rocket._csys * settings.position_m,
            ),
        )

    def commanded(index):
        # RocketPy reads the meaning of a trigger from its number of arguments.
        return lambda pressure, height, state: loop.released(index)

    # Flight evaluates the discrete controller before the parachute trigger at
    # each node. Only the bench decision can open the simulated parachute.
    rocket.parachutes.clear()
    body = config.rocket if draw is None else sample_parachutes(config.rocket, draw)
    for index, parachute in enumerate(recovery_order(body.parachutes)):
        options = parachute.model_dump(exclude={"trigger", "sampling_rate", "noise"})
        rocket.add_parachute(trigger=commanded(index), sampling_rate=RATE, **options)
    launch = config.flight if draw is None else sample_flight(config.flight, draw)
    settings = launch.model_copy(update={"time_overshoot": True})
    ground = (
        ground_samples(config.flight.sensors, environment)
        if loop.bench.offline and loop.armed
        else ()
    )
    with paced_host(loop.realtime):
        flight = run_simulation(rocket, environment, settings, bench=loop)
        loop.observe_ground(flight, ground)
    return loop.report(flight)
