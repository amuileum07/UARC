"""Deterministic, output-isolated scripts for real C++ state handlers and drivers."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import IntFlag
from pathlib import Path
from tempfile import TemporaryDirectory

from .flight import REASONS, STATES
from .link import PERIOD_US, connect_offline, decode, request

CHANNELS = ("pressure_pa", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps")
REST = (101325.0, 0, 0, 1, 0, 0, 0)
CLIMB_M_S = 40.0
CLIMB_APOGEE_S = CLIMB_M_S / 9.80665


def climb(start_s):
    """Pressure of a vertical coast from 40 m/s, starting ``start_s`` into it."""

    def sample(tick):
        time = start_s + tick * PERIOD_US / 1e6
        height = CLIMB_M_S * time - 9.80665 * time * time / 2
        return (101325.0 * (1 - height / 44330.0) ** (1 / 0.1903), *REST[1:])

    return sample


class Input(IntFlag):
    ARM = 1
    WIRE = 2
    NO_IMU = 4
    NO_BARO = 8
    PWM_HIGH = 16
    PWM_LOW = 32
    LOGGER_STOP = 64
    WEB_STOP = 128
    STORE_FAIL = 256
    LATE_TICK = 512
    RECEIVER_FAIL = 1024


@dataclass(frozen=True)
class Segment:
    ticks: int
    flags: int
    sample: tuple | Callable[[int], tuple] = REST
    reboot: str | None = None
    until_launch: bool = False


@dataclass(frozen=True)
class Probe:
    name: str
    steps: tuple[Segment, ...]
    final_state: str
    commands: int = 0
    reason: str = "none"
    must_reject: bool = False
    # Commands from more than one boot, where a repeated release is intended.
    reasons: tuple[str, ...] | None = None


def guarded_scenarios():
    """Expectations for firmware with flight guards.

    It repeats a release when the previous one cannot be confirmed, accepts the
    manual PWM override once armed, and ignores isolated pulses.
    """
    a, w, high = Input.ARM, Input.WIRE, Input.PWM_HIGH
    armed, flying = Segment(400, a), Segment(300, a | w)
    changed = {
        "pwm_safe": dict(steps=(Segment(100, 0), Segment(3, high), Segment(80, 0))),
        "pwm_prelaunch": dict(
            steps=(armed, Segment(3, a | high), Segment(80, a)),
            final_state="DEPLOYED",
            commands=1,
            reason="pwm",
            must_reject=False,
        ),
        "pwm_repeat": dict(
            steps=(
                armed,
                flying,
                Segment(3, a | w | high),
                Segment(1, a | w | Input.PWM_LOW),
                Segment(3, a | w | high),
                Segment(620, a | w),
            )
        ),
        "pwm_and_timer": dict(
            steps=(
                armed,
                Segment(20, a | w, until_launch=True),
                Segment(787, a | w),
                Segment(3, a | w | high),
                Segment(10, a | w),
            )
        ),
        "record_active_corrupt": dict(reasons=("launch_timer", "recovery")),
        "reset_lost_write": dict(reasons=("launch_timer", "recovery")),
    }
    for case in scenarios():
        yield replace(case, **changed.get(case.name, {}))
    yield Probe(
        "pwm_glitch",
        (armed, flying, Segment(1, a | w | high), Segment(100, a | w)),
        "BOOST",
    )
    yield Probe("wire_bounce", (armed, Segment(8, a | w), Segment(240, a)), "ARMED")
    yield Probe(
        "reset_climbing",
        (
            armed,
            Segment(300, a | w, climb(0)),
            Segment(1000, a | w, climb(1.5), reboot="restart"),
        ),
        "DESCENT",
        1,
        "recovery",
    )
    yield Probe(
        "reset_no_sensors",
        (
            armed,
            flying,
            Segment(910, a | w | Input.NO_IMU | Input.NO_BARO, reboot="restart"),
        ),
        "DEPLOYED",
        1,
        "recovery",
    )
    yield Probe(
        "wire_contact_in_flight",
        (armed, Segment(300, a | w, climb(0)), Segment(1000, a, climb(1.5))),
        "DESCENT",
        1,
        "launch_timer",
    )


def scenarios():
    a, w = Input.ARM, Input.WIRE
    armed, flying = Segment(400, a), Segment(300, a | w)
    deployed = Segment(850, a | w)
    for axis, vector in (
        ("x", (1, 0, 0)),
        ("nx", (-1, 0, 0)),
        ("y", (0, 1, 0)),
        ("ny", (0, -1, 0)),
        ("z", (0, 0, 1)),
        ("nz", (0, 0, -1)),
        ("tilted", (0.6, 0, 0.8)),
    ):
        sample = (101325, *vector, 0, 0, 0)
        yield Probe(
            "rest_" + axis,
            (Segment(400, a, sample), Segment(201, a | w, sample)),
            "BOOST",
        )
    yield Probe(
        "arm_bounce",
        (
            Segment(40, 0),
            Segment(100, a),
            Segment(5, 0),
            Segment(100, a),
            Segment(50, 0),
        ),
        "SAFE",
    )
    yield Probe("arm_removed", (armed, Segment(250, 0), Segment(400, w)), "SAFE")
    yield Probe("prearm_open", (Segment(110, a), Segment(450, a | w)), "PREARM")
    yield Probe("boot_safe_wire", (Segment(1000, w),), "SAFE")
    yield Probe("wire_glitch", (armed, Segment(1, a | w), Segment(240, a)), "ARMED")
    yield Probe("wire_reconnect", (armed, flying, Segment(260, a)), "ARMED")
    yield Probe(
        "pwm_safe",
        (Segment(100, 0), Segment(1, Input.PWM_HIGH), Segment(80, 0)),
        "SAFE",
        must_reject=True,
    )
    yield Probe(
        "pwm_prelaunch",
        (armed, Segment(1, a | Input.PWM_HIGH), Segment(80, a)),
        "ARMED",
        must_reject=True,
    )
    yield Probe(
        "pwm_repeat",
        (
            armed,
            flying,
            Segment(1, a | w | Input.PWM_HIGH),
            Segment(1, a | w | Input.PWM_LOW),
            Segment(1, a | w | Input.PWM_HIGH),
            Segment(620, a | w),
        ),
        "DEPLOYED",
        1,
        "pwm",
        True,
    )
    # controlStep serves an already due timer before polling the PWM input.
    yield Probe(
        "pwm_and_timer",
        (
            armed,
            Segment(10, a | w, until_launch=True),
            Segment(799, a | w),
            Segment(1, a | w | Input.PWM_HIGH),
            Segment(10, a | w),
        ),
        "DEPLOYED",
        1,
        "launch_timer",
        True,
    )
    for name, flag in (
        ("imu", Input.NO_IMU),
        ("baro", Input.NO_BARO),
        ("both", Input.NO_IMU | Input.NO_BARO),
    ):
        yield Probe("boot_missing_" + name, (Segment(300, flag),), "SAFE")
    yield Probe(
        "imu_freshness",
        (armed, Segment(60, a | Input.NO_IMU), Segment(120, a)),
        "ARMED",
    )
    yield Probe(
        "baro_freshness",
        (armed, Segment(60, a | Input.NO_BARO), Segment(120, a)),
        "ARMED",
    )
    yield Probe(
        "zero_data",
        (armed, Segment(60, a, (101325, 0, 0, 0, 0, 0, 0)), Segment(120, a)),
        "ARMED",
    )
    yield Probe(
        "low_force",
        (armed, Segment(130, a | w, (101325, 0.001, 0, 0.005, 0, 0, 0))),
        "BOOST",
    )
    yield Probe(
        "imu_limit",
        (armed, Segment(10, a, (101325, 16, 16, 16, 2000, 0, 0)), Segment(60, a)),
        "ARMED",
    )
    yield Probe(
        "pressure_range",
        (armed, Segment(60, a, (1, 0, 0, 1, 0, 0, 0)), Segment(120, a)),
        "ARMED",
    )
    yield Probe(
        "scheduler_pause",
        (armed, Segment(1, a | Input.LATE_TICK), Segment(5, a)),
        "ARMED",
    )
    for name, flag in (("logger", Input.LOGGER_STOP), ("web", Input.WEB_STOP)):
        yield Probe(
            "watchdog_" + name,
            (Segment(50, 0), Segment(840, flag), Segment(10, 0)),
            "SAFE",
        )
    yield Probe("checkpoint_error", (Segment(400, a | Input.STORE_FAIL),), "ARMED")
    yield Probe(
        "reset_safe", (Segment(150, 0), Segment(300, 0, reboot="restart")), "SAFE"
    )
    yield Probe(
        "reset_in_flight",
        (armed, flying, Segment(910, a | w, reboot="restart")),
        "DEPLOYED",
        1,
        "recovery",
    )
    yield Probe(
        "reset_after_command",
        (armed, deployed, Segment(910, a | w, reboot="restart")),
        "DEPLOYED",
        1,
        "launch_timer",
    )
    for how in ("corrupt", "truncate"):
        yield Probe(
            "record_" + how,
            (armed, deployed, Segment(250, 0, reboot=how)),
            "SAFE",
            1,
            "launch_timer",
        )
    # The previous command must remain visible to the test oracle even if the
    # new process has lost its last checkpoint and its own counters are zero.
    yield Probe(
        "record_active_corrupt",
        (armed, deployed, Segment(910, a | w, reboot="corrupt")),
        "DEPLOYED",
        1,
        "launch_timer",
    )
    yield Probe(
        "reset_lost_write",
        (
            armed,
            flying,
            Segment(550, a | w | Input.STORE_FAIL),
            Segment(910, a | w, reboot="restart"),
        ),
        "DEPLOYED",
        1,
        "launch_timer",
    )


def exchange(bench, seq, flags, sample):
    if not bench.offline:
        raise ValueError("Probes require the offline PC harness.")
    reply = decode(seq, bench.exchange(request(seq, flags, sample)), offline=True)
    return {
        "seq": seq,
        "flags": int(flags),
        **dict(zip(CHANNELS, sample, strict=True)),
        **vars(reply),
        "state_name": STATES[reply.state],
        "reason_name": REASONS[reply.reason],
    }


def run_probe(folder: Path, case: Probe, *, pair=None):
    from contextlib import ExitStack

    rows, endings, commands, seq, boot, elapsed = [], [], [], 0, 0, 0
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        checkpoint = Path(tmp) / "checkpoint"
        bench = stack.enter_context(connect_offline(folder, checkpoint, pair=pair))
        for segment in case.steps:
            if segment.reboot:
                stack.close()
                if segment.reboot == "corrupt":
                    data = bytearray(checkpoint.read_bytes())
                    data[-1] ^= 1
                    checkpoint.write_bytes(data)
                elif segment.reboot == "truncate":
                    checkpoint.write_bytes(checkpoint.read_bytes()[:8])
                seq = 0
                boot += 1
                bench = stack.enter_context(
                    connect_offline(folder, checkpoint, pair=pair)
                )
            for tick in range(segment.ticks):
                sample = segment.sample
                if callable(sample):
                    sample = sample(tick)
                row = exchange(bench, seq, segment.flags, sample)
                elapsed += 25000 if segment.flags & Input.LATE_TICK else PERIOD_US
                row.update(time_s=elapsed / 1e6, boot=boot)
                prev = rows[-1]["commands"] if seq else 0
                if row["commands"] > prev:
                    commands.extend([row["reason_name"]] * (row["commands"] - prev))
                seq += 1
                rows.append(row)
                if segment.until_launch and row["state_name"] == "LAUNCHED":
                    break
            endings.append(rows[-1])
    last = rows[-1]
    tests = {
        "command_history": tuple(commands)
        == (case.reasons or (case.reason,) * case.commands),
        "end_state": last["state_name"] == case.final_state,
        "no_unarmed_command": all(
            not r["commands"]
            or r["latch"] & 3 == 3
            or (r["latch"] & 1 and r["reason_name"] == "pwm")
            for r in rows
        ),
    }
    name = case.name
    if name in ("reset_climbing", "wire_contact_in_flight"):
        command = next((r for r in rows if r["commands"]), None)
        # Both profiles start on the first released sample, after 400 armed ticks.
        delay = command and command["time_s"] - 400 * PERIOD_US / 1e6 - CLIMB_APOGEE_S
        tests["after_apogee"] = delay is not None and 0 <= delay <= 0.5
    if case.must_reject:
        tests["pwm_observed"] = last["pwm_count"] > 0
        tests["request_rejected"] = any(
            r["rejected"] and r["rejected_code"] in (1, 2) for r in rows
        )
    if name.startswith("rest_"):
        tests["stationary_ekf"] = (
            max(abs(r["ekf_velocity_m_s"]) for r in rows[400:]) < 1e-3
        )
        tests["initialized"] = bool(last["ekf_status"] & 1)
    if name in ("arm_bounce", "prearm_open"):
        tests["never_armed"] = all(not r["latch"] & 1 for r in rows)
    if name in ("arm_removed", "boot_safe_wire", "wire_glitch", "wire_bounce"):
        tests["no_false_launch"] = all(not r["latch"] & 2 for r in rows)
    if name.startswith("watchdog_"):
        tests["stalled_task_detected"] = bool(
            endings[0]["watchdog_ok"]
            and not endings[1]["watchdog_ok"]
            and last["watchdog_ok"]
        )
    if name == "scheduler_pause":
        tests["gap_reported"] = endings[1]["loop_us"] == 25000 and last["overruns"] == 1
    if name == "low_force":
        tests["valid_low_force"] = all(r["sensor_status"] & 1 for r in rows[400:])
    if name.startswith("boot_missing_"):
        mask = {"imu": 1, "baro": 4, "both": 5}[name.rsplit("_", 1)[1]]
        tests["missing_at_boot"] = last["sensor_status"] & 5 == 5 ^ mask
    if name in (
        "imu_freshness",
        "baro_freshness",
        "zero_data",
        "imu_limit",
        "pressure_range",
    ):
        bit = 4 if name in ("baro_freshness", "pressure_range") else 1
        tests["sensor_rejected"] = not endings[1]["sensor_status"] & bit
        tests["sensor_recovered"] = last["sensor_status"] & 5 == 5
    if name == "checkpoint_error":
        tests["write_error_injected"] = bool(
            last["nvs_errors"] and not last["nvs_writes"]
        )
    if name == "reset_lost_write":
        tests["write_error_injected"] = endings[-2]["nvs_errors"] > 0
    if name in ("reset_lost_write", "record_active_corrupt", "reset_after_command"):
        tests["accepted_before_reset"] = endings[-2]["commands"] == 1
        reissued = any(r["commands"] for r in rows if r["boot"])
        if case.reasons:
            tests["reissued_when_unconfirmed"] = reissued
        else:
            tests["no_reissue_after_reset"] = not reissued
    if name.startswith(("reset_", "record_")):
        tests["checkpoint_validation"] = last["nvs_at_boot"] == (
            0 if name == "reset_safe" else 2 if name.startswith("record_") else 1
        )
    return {
        "name": name,
        "kind": "probe",
        "checks": tests,
        "expected": {
            "commands": len(case.reasons) if case.reasons else case.commands,
            "reason": " ".join(case.reasons) if case.reasons else case.reason,
            "state": case.final_state,
        },
        "commands": len(commands),
        "commands_per_boot": [
            r["commands"]
            for i, r in enumerate(rows)
            if i == len(rows) - 1 or rows[i + 1]["boot"] != r["boot"]
        ],
        "reasons": commands,
        "end_state": last["state_name"],
        "rejected": sum(
            r["rejected"]
            for i, r in enumerate(rows)
            if i == len(rows) - 1 or rows[i + 1]["boot"] != r["boot"]
        ),
        "ekf_velocity_m_s": last["ekf_velocity_m_s"],
        "states": [
            r["state_name"]
            for i, r in enumerate(rows)
            if not i or not r["seq"] or r["state"] != rows[i - 1]["state"]
        ],
    }, rows
