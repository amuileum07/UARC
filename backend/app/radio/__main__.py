"""Simulate, transmit or receive isolated UARC bench telemetry."""

import argparse
import csv
import json
from pathlib import Path

from app.cli import read_payload
from app.schemas.radio import RADIO_SETTINGS

from .codec import destination
from .report import save
from .session import Sender, receive, samples, simulate
from .transport import open_radio


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("simulate", "send", "receive"))
    parser.add_argument(
        "--config", required=True, type=Path, help="Radio settings JSON"
    )
    parser.add_argument(
        "--input", type=Path, help="Bench control.csv for simulate or send"
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="New output directory"
    )
    parser.add_argument("--port", help="Dedicated telemetry serial port")
    parser.add_argument(
        "--destination", help="XBee unicast hex address or RYLR998 decimal address"
    )
    parser.add_argument(
        "--frequency-mhz", type=float, help="SPI bridge frequency in MHz"
    )
    parser.add_argument(
        "--seconds", type=float, help="Receive window in seconds (default 30)"
    )
    args = parser.parse_args()
    if (args.mode != "receive") != (args.input is not None):
        parser.error("Only simulate and send require --input.")
    if (args.mode != "simulate") != (args.port is not None):
        parser.error("Only send and receive require --port.")
    if args.mode != "send" and args.destination is not None:
        parser.error("--destination only applies to send.")
    if args.mode == "simulate" and args.frequency_mhz is not None:
        parser.error("Simulation does not use a radio frequency.")
    if args.seconds is not None and (
        args.mode != "receive" or not 0 < args.seconds <= 86400
    ):
        parser.error("Use --seconds in (0, 86400] for receive.")
    try:
        config = RADIO_SETTINGS.validate_json(read_payload(args.config))
        if args.input:
            with args.input.open(encoding="utf-8-sig", newline="") as stream:
                trace = samples(config, csv.DictReader(stream))
        if args.mode == "send":
            dest = destination(config, args.destination)
        if args.output.exists() or args.output.is_symlink():
            raise FileExistsError("Output directory already exists.")
        if args.mode == "simulate":
            args.output.mkdir(parents=True, exist_ok=False)
            run = simulate(config, trace)
        else:
            with open_radio(
                config, args.port, args.frequency_mhz, receive=args.mode == "receive"
            ) as device:
                args.output.mkdir(parents=True, exist_ok=False)
                if args.mode == "send":
                    with Sender(config, device, dest) as run:
                        run.replay(trace)
                else:
                    # Preserve packets as they arrive even when an operator stops capture.
                    with (args.output / "received.jsonl").open(
                        "x", encoding="utf-8", buffering=1
                    ) as log:
                        run = receive(
                            config,
                            device,
                            args.seconds or 30,
                            on_packet=lambda row: log.write(
                                json.dumps(row, allow_nan=False) + "\n"
                            ),
                        )
        result = save(run, args.output)
        print(json.dumps(result, allow_nan=False))
    except (
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
        RuntimeError,
        OSError,
        csv.Error,
    ) as exc:
        parser.exit(1, f"Telemetry stopped: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Telemetry cancelled.\n")
    if (
        run.error
        or not run.rows
        or any(s.startswith("error_") for s in result["counts"])
    ):
        parser.exit(2, "No data or radio error. See radio.json.\n")


if __name__ == "__main__":
    main()
