"""Run sensor and downlink protocol checks in native C++ without a board."""

import argparse
import csv
import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from app.avionics.libraries import RADIO_DRIVER, LibraryStore
from app.avionics.library_archive import unpack
from app.radio.codec import (
    NAMES,
    Decoder,
    Received,
    Status,
    Telemetry,
    destination,
    transmit,
)
from app.radio.session import samples
from app.schemas.radio import RADIO_SETTINGS, TRANSPARENT, LoRaSPI, RadioSettings, XBee
from app.sensor_presets import PRESETS

ROOT = Path(__file__).resolve().parents[2]
VIRTUAL = ROOT / "backend" / "bench" / "virtual"
PROFILES = ROOT / "examples" / "radio"
# Only these translation units from the locked archive participate in the build.
RADIO_SOURCES = (
    "Hal.cpp",
    "Module.cpp",
    "utils/CRC.cpp",
    "utils/FEC.cpp",
    "utils/Utils.cpp",
    "protocols/PhysicalLayer/PhysicalLayer.cpp",
    "modules/SX127x/SX127x.cpp",
    "modules/SX127x/SX1278.cpp",
    "modules/SX127x/SX1276.cpp",
    "modules/SX126x/SX1262.cpp",
    "modules/SX126x/SX126x.cpp",
    "modules/SX126x/SX126x_commands.cpp",
    "modules/SX126x/SX126x_config.cpp",
    "modules/SX126x/SX126x_LR_FHSS.cpp",
)


def build(tmp: Path, cxx: str, name: str) -> Path:
    exe = tmp / (name + (".exe" if sys.platform == "win32" else ""))
    args = [
        cxx,
        "-std=c++17",
        "-DUARC_OFFLINE=1",
        f"-I{VIRTUAL}",
        VIRTUAL / f"{name}_check.cpp",
    ]
    if name == "bridge":
        args.extend(["-Iradio/src", *("radio/src/" + f for f in RADIO_SOURCES)])
    if sys.platform == "win32":
        args.append("-static")
    subprocess.run([*args, "-o", exe], cwd=tmp, check=True, timeout=180)
    return exe


def packets(config: RadioSettings, control: Path | None) -> list[Telemetry]:
    if control:
        with control.open(encoding="utf-8-sig", newline="") as f:
            return samples(config, csv.DictReader(f))
    # Include AP=2 reserved bytes and exercise the frame ID wrap.
    return [
        Telemetry(i, ms, 0, 0, 0, 3, 101325.0, 0.0, -0.25)
        for ms, i in enumerate((0, 254, 255, 0x137E117D))
    ]


def sensor_trace(control: Path | None) -> bytes:
    if not control:
        return b"101325 1 0 0 0 -50 0\n99000.25 0 0 -1 2500 0 0\n"
    data = bytearray()
    previous = None
    fields = ("pressure_pa", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps")
    with control.open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f)):
            t = float(row["time_s"])
            if (
                i >= 900_000
                or not math.isfinite(t)
                or (previous is not None and abs(t - previous - 0.005) > 1e-8)
            ):
                raise ValueError("Expected a continuous 200 Hz sensor trace")
            previous = t
            pa, ax, ay, az, gx, gy, gz = (float(row[k]) for k in fields)
            # The flight adapter mounts the sensor with its Y axis along body Z.
            values = (pa, ax, az, -ay, gx, gz, -gy)
            if not all(math.isfinite(v) for v in values):
                raise ValueError(f"Non-finite sensor sample at row {i + 2}")
            data.extend((" ".join(map(str, values)) + "\n").encode())
    if not data:
        raise ValueError("No sensor samples in control.csv")
    return bytes(data)


def sensor_checks(exe: Path, data: bytes) -> dict:
    result = subprocess.check_output([exe], input=data, timeout=90)
    reports = {}
    count = data.count(b"\n")
    for line in result.decode().splitlines():
        name, n, clips, pressure = line.split()
        if int(n) != count or name in reports:
            raise ValueError(f"Inconsistent sensor sample count for {name}")
        info = {"samples": count}
        if clips != "-":
            info["clipped_axes"] = int(clips)
        else:
            info["peak_pressure_error_pa"] = float(pressure)
        reports[name] = info
    if set(reports) != {p.model for p in PRESETS}:
        raise ValueError("Missing or unknown sensor profile")
    return reports


def serial_events(config: RadioSettings, frame: bytes):
    decoder = Decoder(config)
    events = []
    for i in range(0, len(frame), 3):
        events.extend(decoder.feed(frame[i : i + 3]))
    if (
        decoder.errors
        or decoder.active
        or (decoder.data and not isinstance(config, XBee))
    ):
        raise ValueError(f"{config.kind} returned an incomplete or corrupt frame")
    return events


def replay(
    exe: Path, config: RadioSettings, trace: list[Telemetry], address: str | None
) -> dict:
    """Compare the real host encoder/decoder against independent C++ devices."""
    dest = destination(config, address)
    spi = isinstance(config, LoRaSPI)
    if spi:
        # Dummy frequency only for the two in-memory bridge instances.
        args = [
            f"434 {config.bandwidth_khz} {config.spreading_factor} "
            f"{config.coding_rate} {config.power_dbm} {config.tcxo_v:.1f}"
        ]
    else:
        args = [str(config.api if isinstance(config, XBee) else 0), str(config.baud)]
    frames = [transmit(config, sample, dest) for sample in trace]
    data = (
        b"".join(frames) if spi else b"".join(f.hex().encode() + b"\n" for f in frames)
    )
    run = subprocess.run(
        [exe, config.kind, *args],
        input=data,
        stdout=subprocess.PIPE,
        timeout=90,
        check=True,
    )
    lines = run.stdout.splitlines()
    if len(lines) != len(trace) * (2 if spi else 1):
        raise ValueError(f"Unexpected {config.kind} frame count")
    first = {}
    statuses = 0
    for i, expected in enumerate(trace):
        if spi:
            ack, wire = (part + b"\n" for part in lines[2 * i : 2 * i + 2])
        else:
            raw_status, raw_wire = lines[i].decode("ascii").split()
            ack = b"" if raw_status == "-" else bytes.fromhex(raw_status)
            wire = bytes.fromhex(raw_wire)
        fid = expected.seq % 255 + 1 if isinstance(config, XBee) else 0
        wanted = [] if config.kind in TRANSPARENT else [Status(fid, 0)]
        if serial_events(config, ack) != wanted:
            raise ValueError(f"{config.kind} incorrect TX status at packet {i}")
        statuses += len(wanted)
        events = serial_events(config, wire)
        if len(events) != 1 or not isinstance(events[0], Received):
            raise ValueError(f"{config.kind} missing RX at packet {i}")
        event = events[0]
        source = ""
        if isinstance(config, XBee):
            source = "0001" if len(dest) == 2 else "0013A20000000001"
        elif config.kind == "lora-rylr998":
            source = "1"
        if event.source != source or event.sample.encode() != expected.encode():
            raise ValueError(f"{config.kind} RX mismatch at packet {i}")
        if not i:
            first = {"tx": frames[0].hex(), "status": ack.hex(), "rx": wire.hex()}
    return {
        "kind": config.kind,
        "api": getattr(config, "api", None),
        "destination": address,
        "packets": len(trace),
        "tx_statuses": statuses,
        "first_frame_hex": first,
    }


def check(
    directory: Path | None = None,
    cxx: str = "g++",
    *,
    radiolib: bool = False,
    control: Path | None = None,
) -> dict:
    with TemporaryDirectory(prefix="uarc-protocols-") as work:
        tmp = Path(work)
        if radiolib:
            unpack(LibraryStore(directory).archive(RADIO_DRIVER), tmp / "radio")
        data = sensor_trace(control)
        sensors = sensor_checks(build(tmp, cxx, "profile"), data)
        del data
        uart = build(tmp, cxx, "uart")
        subprocess.run([uart], check=True, timeout=10)
        bridge = build(tmp, cxx, "bridge") if radiolib else None
        links = []
        for path in sorted(PROFILES.glob("*.json")):
            config = RADIO_SETTINGS.validate_json(path.read_bytes())
            device = bridge if isinstance(config, LoRaSPI) else uart
            if not device:
                continue
            trace = packets(config, control)
            if isinstance(config, XBee):
                addresses = ["0013A20000000002"]
                if config.kind == "xbee3-802154":
                    addresses.append("0002")
                for api in (1, 2):
                    for addr in addresses:
                        links.append(
                            replay(
                                device,
                                config.model_copy(update={"api": api}),
                                trace,
                                addr,
                            )
                        )
            else:
                links.append(
                    replay(
                        device,
                        config,
                        trace,
                        "2" if config.kind == "lora-rylr998" else None,
                    )
                )
        expected = set(NAMES)
        if not radiolib:
            expected -= {"lora-sx1262", "lora-sx1276"}
        if {link["kind"] for link in links} != expected:
            raise ValueError("Missing or unknown radio profile")
        return {
            "passed": True,
            "physical_outputs": False,
            "control": str(control) if control else None,
            "radiolib": RADIO_DRIVER.model_dump() if radiolib else None,
            "sensors": sensors,
            "links": links,
            "packets": sum(r["packets"] for r in links),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", default="g++")
    parser.add_argument("--library-dir", type=Path)
    parser.add_argument(
        "--radiolib",
        action="store_true",
        help="Include both SPI bridges with RadioLib 7.4.0",
    )
    parser.add_argument(
        "--control",
        type=Path,
        help="Replay a 200 Hz control.csv instead of built-in test vectors",
    )
    parser.add_argument("--output", type=Path, help="Write a new JSON report")
    args = parser.parse_args()
    try:
        result = check(
            args.library_dir, args.cxx, radiolib=args.radiolib, control=args.control
        )
        report = json.dumps(result, indent=2)
        if args.output:
            with args.output.open("x", encoding="utf-8") as f:
                f.write(report + "\n")
            print(
                f"PASS: {len(result['sensors'])} sensors, {len(result['links'])} link cases, "
                f"{result['packets']} packets. Report: {args.output}"
            )
        else:
            print(report)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
