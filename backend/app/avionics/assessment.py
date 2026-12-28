"""Independent acceptance checks for the output-isolated flight traces."""

from collections import deque
from itertools import pairwise

from pydantic import model_validator

from app.schemas.common import EngineConfig, NonNegative, Number

from .flight import RATE, WARMUP
from .probes import Input


class Criteria(EngineConfig):
    """Explicit test hypotheses. Do not supply implicit mission tolerances."""

    earliest_offset_s: Number
    latest_offset_s: Number
    min_command_height_m: NonNegative
    max_abs_command_speed_m_s: NonNegative
    max_ekf_height_rmse_m: NonNegative
    max_ekf_velocity_rmse_m_s: NonNegative
    require_firmware_landing: bool

    @model_validator(mode="after")
    def consistent(self):
        if self.earliest_offset_s > self.latest_offset_s:
            raise ValueError("Reversed apogee window.")
        return self


# Inject at the virtual driver boundary. The physics continues to depend on
# the actual accepted command, including if it occurs earlier under a fault.
FAULTS = (
    "imu_gap",
    "baro_gap",
    "combined_gap",
    "imu_frozen",
    "baro_frozen",
    "sensor_lag",
    "saturation",
    "baro_filter",
    "imu_intermittent",
)

# Only firmware with flight guards defines a time limit for these cases.
GUARD_FAULTS = ("combined_loss", "baro_false_climb")
GUARD_TIMER_S = 4.0
GUARD_HOLD_S = 2.0


def fault_transform(name):
    if name not in FAULTS + GUARD_FAULTS:
        raise ValueError("Unknown virtual sensor scenario.")
    history = deque(maxlen=21)
    frozen = filtered = None

    def transform(seq, flags, sample):
        nonlocal frozen, filtered
        history.append(tuple(sample))
        tick = seq - WARMUP
        if name == "baro_filter":
            # Sensitivity study only: a first-order filter at a 50 Hz sample
            # clock. It does not emulate a complete BMP581 conversion chain.
            if filtered is None:
                filtered = sample[0]
            elif tick % 4 == 0:
                filtered += (sample[0] - filtered) / 4
            sample = (filtered, *sample[1:])
        elif name == "sensor_lag" and tick >= 0:
            sample = history[0]
        elif name == "saturation" and 40 <= tick < 46:
            sample = (sample[0], *sample[1:3], 30.0, 2500.0, *sample[5:])
        elif name == "imu_intermittent" and tick >= 0 and tick % 10 == 0:
            flags |= Input.NO_IMU
        elif name == "combined_loss" and tick >= 300:
            flags |= Input.NO_IMU | Input.NO_BARO
        elif name == "baro_false_climb" and tick >= 300:
            # About 20 m/s of apparent climb that never ends.
            if frozen is None:
                frozen = tuple(sample)
            sample = (frozen[0] - 1.2 * (tick - 300), *sample[1:])
        elif 300 <= tick < 400:
            if frozen is None:
                frozen = tuple(sample)
            if name in ("imu_gap", "combined_gap"):
                flags |= Input.NO_IMU
            if name in ("baro_gap", "combined_gap"):
                flags |= Input.NO_BARO
            if name == "imu_frozen":
                sample = (sample[0], *frozen[1:])
            if name == "baro_frozen":
                sample = (frozen[0], *sample[1:])
        return int(flags), sample

    return transform


def assess(result, rows, criteria: Criteria, *, fault=None, guards=False):
    """Check every tick. A deliberate fault has its own detection expectation."""
    armed = result["scenario"] != "unarmed"
    emergency = fault == "combined_gap" and not guards
    active = rows[WARMUP:]
    command = next((r for r in rows if r["commands"]), None)
    keys = (
        "one_release_or_inhibited",
        "virtual_interlock",
        "no_early_command",
        "feedback_applied",
        "complete_flight",
    )
    checks = {k: result["checks"][k] for k in keys}
    if result["timing"]["deadline_misses"] is not None:
        checks["pc_response_budget"] = result["checks"]["all_responses_within_period"]
    checks["continuous_input"] = all(
        r["seq"] == i and r["time_s"] == (i - WARMUP) / RATE for i, r in enumerate(rows)
    )
    checks["single_acceptance"] = all(r["commands"] in (0, 1) for r in rows) and all(
        a["commands"] <= b["commands"] for a, b in pairwise(rows)
    )
    checks["prelaunch_inhibit"] = all(
        not r["commands"] and not r["latch"] & 2 for r in rows[:WARMUP]
    )
    checks["rejection_recorded"] = all(
        not r["rejected"] or r["rejected_code"] in (1, 2) for r in rows
    )
    checks["watchdog_healthy"] = all(r["watchdog_ok"] for r in rows)
    checks["storage_healthy"] = all(not r["nvs_errors"] for r in rows)
    checks["virtual_period"] = all(r["loop_us"] == 5000 for r in rows)
    states = [item["state"] for item in result["states"]]
    if armed:
        path = ["PREARM", "ARMED", "LAUNCHED", "BOOST", "DEPLOYED"]
        checks["phase_order"] = states in (
            path,
            path + ["DESCENT"],
            path + ["DESCENT", "LANDED"],
        )
        checks["interlock_at_acceptance"] = bool(
            command
            and command["flags"] & 3 == 3
            and command["latch"] & 15 == 15
            and command["state_name"] == "DEPLOYED"
        )
        checks["command_source"] = bool(
            command
            and command["reason_name"]
            in (
                ("sensor_failure",)
                if emergency
                else ("sensor_failure", "launch_timer")
                if fault == "combined_loss"
                else ("launch_timer",)
                if fault == "baro_false_climb"
                else ("launch_timer", "velocity_apogee")
            )
        )
        if criteria.require_firmware_landing and fault not in GUARD_FAULTS:
            checks["firmware_landed"] = states[-1] == "LANDED"
            touchdown = result["diagnostics"].get("touchdown_s")
            if touchdown is not None:
                checks["no_early_landing"] = all(
                    r["state_name"] != "LANDED" or r["time_s"] >= touchdown
                    for r in rows
                )
        offset = result["command_minus_apogee_s"]
        # Record emergency timing separately. The nominal apogee window does
        # not define when emergency recovery should occur.
        if fault == "baro_false_climb":
            checks["bounded_hold"] = bool(
                command
                and abs(command["time_s"] - GUARD_TIMER_S - GUARD_HOLD_S) <= 0.02
            )
        elif not emergency:
            checks["apogee_window"] = (
                offset is not None
                and criteria.earliest_offset_s <= offset <= criteria.latest_offset_s
            )
            checks["command_speed"] = bool(
                command and abs(command["vz_m_s"]) <= criteria.max_abs_command_speed_m_s
            )
            checks["command_height"] = bool(
                command and command["height_agl_m"] >= criteria.min_command_height_m
            )
        if not fault:
            diag = result["diagnostics"]
            checks["ekf_height"] = (
                diag["ekf_height_rmse_m"] <= criteria.max_ekf_height_rmse_m
            )
            checks["ekf_velocity"] = (
                diag["ekf_velocity_rmse_m_s"] <= criteria.max_ekf_velocity_rmse_m_s
            )
    else:
        checks["safe_throughout"] = all(
            not r["latch"] and r["state_name"] == "SAFE" and not r["commands"]
            for r in rows
        )
    fault_observations = {}
    for label, bit in (("imu", 1), ("baro", 4)):
        injected = fault in (label + "_gap", label + "_frozen", "combined_gap")
        if injected:
            window = active[300:400]
            first = next((r for r in window if not r["sensor_status"] & bit), None)
            recovered = next(
                (r for r in active[400:] if r["sensor_status"] & bit), None
            )
            fault_observations[label] = {
                "healthy_at_onset": len(active) >= 300
                and bool(active[299]["sensor_status"] & bit),
                "detected_s": first["time_s"] if first else None,
                "healthy_again_s": recovered["time_s"] if recovered else None,
            }
            checks[label + "_detected"] = (
                len(window) == 100
                and bool(active[299]["sensor_status"] & bit)
                and any(not r["sensor_status"] & bit for r in window)
            )
            checks[label + "_recovered"] = len(active) > 400 and bool(
                active[-1]["sensor_status"] & bit
            )
            checks[label + "_healthy_before"] = all(
                r["sensor_status"] & bit for r in active[:300]
            )
            if fault == label + "_frozen":
                checks[label + "_held_invalid"] = len(window) == 100 and all(
                    not r["sensor_status"] & bit for r in window[-10:]
                )
        elif fault == "combined_loss":
            checks[label + "_detected"] = not any(
                r["sensor_status"] & bit for r in active[400:]
            )
        else:
            checks[label + "_healthy"] = all(r["sensor_status"] & bit for r in active)
    if fault == "saturation":
        checks["clamped"] = len(active) > 45 and all(
            r["az_g"] == 16 and r["gx_dps"] == 2000 for r in active[40:46]
        )
    if emergency:
        checks["dual_fault_at_acceptance"] = bool(
            command
            and not command["sensor_status"] & 5
            and 1.5 <= command["time_s"] < 2
        )
    return {
        "checks": checks,
        "end_state": states[-1],
        "states": states,
        "firmware_landed": states[-1] == "LANDED",
        "simulator_landed": result["flight"]["landed"],
        "commands": result["commands"],
        "rejected": result["rejected_requests"],
        "reasons": [command["reason_name"]] if command else [],
        "acceptance": {
            k: command[k] for k in ("time_s", "height_agl_m", "vz_m_s", "sensor_status")
        }
        if command
        else None,
        "offset_s": result["command_minus_apogee_s"],
        "diagnostics": result["diagnostics"],
        "fault_observations": fault_observations,
        "timing": result["timing"],
        "basic_checks": result["checks"],
    }
