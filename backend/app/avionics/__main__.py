"""Exercise the local, output-isolated flight computer on a UARC design."""

import argparse
import csv
import json
import sys
from contextlib import ExitStack
from pathlib import Path

from app.cli import read_payload
from app.design import compile_design
from app.design_files import validate_design_file
from app.radio.codec import destination
from app.radio.report import save as save_radio
from app.radio.session import Sender, samples, simulate
from app.radio.transport import open_radio
from app.schemas import SensorSuite
from app.schemas.radio import RADIO_SETTINGS

from .boards import BOARDS, DEFAULT_BOARD
from .flight import ControlLoop, check_input, verify_flight
from .link import connect
from .report import render_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "design", type=Path, help="Portable .uarc design or design JSON"
    )
    parser.add_argument(
        "--bench-dir",
        required=True,
        type=Path,
        help="Trusted bench build and manifest directory",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="New directory for verification artifacts",
    )
    parser.add_argument("--sensors", type=Path, help="Override sensor suite from JSON")
    parser.add_argument(
        "--realtime", action="store_true", help="Pace against a 5 ms absolute deadline"
    )
    parser.add_argument(
        "--unarmed",
        action="store_true",
        help="Run a negative test with virtual ARM inactive",
    )
    parser.add_argument(
        "--port", help="Explicit USB port of the isolated bench image only"
    )
    parser.add_argument(
        "--board",
        choices=list(BOARDS),
        help=f"Expected USB test board (default with --port: {DEFAULT_BOARD})",
    )
    parser.add_argument(
        "--radio-config",
        type=Path,
        help="Simulate a downlink, or use --radio-port for live TX",
    )
    parser.add_argument("--radio-port", help="Separate serial port for live telemetry")
    parser.add_argument("--destination", help="XBee or RYLR998 unicast address")
    parser.add_argument("--frequency-mhz", type=float, help="SPI bridge frequency")
    args = parser.parse_args()
    if args.radio_port is not None:
        if not args.radio_config or not args.realtime or not args.radio_port.strip():
            parser.error("--radio-port requires --radio-config and --realtime.")
        if (
            args.port
            and args.port.strip().casefold() == args.radio_port.strip().casefold()
        ):
            parser.error("Use separate controller and radio ports.")
    elif args.destination is not None or args.frequency_mhz is not None:
        parser.error("Radio destination and frequency require --radio-port.")
    if args.board and not args.port:
        parser.error("--board requires the isolated bench's --port and --realtime.")
    if args.port and not args.realtime:
        parser.error("USB bench runs require --realtime.")
    try:
        design = validate_design_file(read_payload(args.design))
        if args.sensors:
            design.flight.sensors = SensorSuite.model_validate_json(
                read_payload(args.sensors)
            )
            design = validate_design_file(design.model_dump_json())
        config, _ = compile_design(design)
        check_input(config)
        radio = (
            RADIO_SETTINGS.validate_json(read_payload(args.radio_config))
            if args.radio_config
            else None
        )
        if args.radio_port:
            dest = destination(radio, args.destination)
        output = args.output
        output.mkdir(parents=True, exist_ok=False)
        (output / "design.uarc").write_text(
            design.model_dump_json(indent=2), encoding="utf-8"
        )
        sender = None
        with (
            connect(args.bench_dir, args.port, board=args.board) as bench,
            ExitStack() as stack,
        ):
            loop = ControlLoop(bench, realtime=args.realtime, armed=not args.unarmed)
            if args.radio_port:
                device = stack.enter_context(
                    open_radio(
                        radio, args.radio_port, args.frequency_mhz, receive=False
                    )
                )
                sender = stack.enter_context(Sender(radio, device, dest))
                loop.downlink = sender.offer
            print(
                f"UARC {bench.target} · 200 Hz · {bench.source_id[:12]}",
                file=sys.stderr,
            )
            result = verify_flight(config, loop)
        with (output / "control.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=loop.rows[0].keys())
            writer.writeheader()
            writer.writerows(loop.rows)
        if radio:
            session = (
                sender
                if sender is not None
                else simulate(radio, samples(radio, loop.rows))
            )
            result["radio"] = save_radio(session, output)
        (output / "report.html").write_text(
            render_report(result, loop.rows), encoding="utf-8"
        )
        (output / "report.json").write_text(
            json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        print(json.dumps(result, allow_nan=False))
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"Avionics verification stopped: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Avionics verification cancelled.\n")
    if not result["passed"]:
        parser.exit(2, "One or more verification checks failed. See report.json.\n")
    if radio and (
        session.error or any(k.startswith("error_") for k in result["radio"]["counts"])
    ):
        parser.exit(2, "Telemetry reported an error. See radio.json.\n")


if __name__ == "__main__":
    main()
