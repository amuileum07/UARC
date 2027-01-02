"""File and history operations available before the graphical editor exists."""

import argparse
import json
import sys
from pathlib import Path
from typing import get_args

from app.config import default_data_directory
from app.logging import application_logging
from app.schemas import CsvSource, OpenRocketOptions, RocketDesign, TelemetryQuery
from app.simulation.jobs import JobManager
from app.storage import MAX_PAYLOAD_BYTES, atomic_json


def read_payload(path: Path) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(MAX_PAYLOAD_BYTES + 1)
    if len(data) > MAX_PAYLOAD_BYTES:
        raise ValueError("JSON file exceeds the 2 MiB limit.")
    return data


def print_json(value) -> None:
    """Print JSON, escaping it when a pipe's legacy code page lacks a character."""
    text = json.dumps(value, ensure_ascii=False, allow_nan=False)
    try:
        text.encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:
        text = json.dumps(value, allow_nan=False)
    print(text)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Manage UARC designs, input files, and results."
    )
    parser.add_argument("--data-dir", type=Path, default=default_data_directory())
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("list-runs", "list-designs"):
        command = commands.add_parser(name)
        command.add_argument("--limit", type=int, default=50)
        command.add_argument("--offset", type=int, default=0)
    for name in ("show-run", "summary", "load-design"):
        command = commands.add_parser(name)
        command.add_argument("id")
        command.add_argument("--output", type=Path)
    command = commands.add_parser("telemetry")
    command.add_argument("id")
    command.add_argument("--query", default="{}", help="TelemetryQuery JSON")
    command.add_argument("--output", type=Path)
    command = commands.add_parser("save-design")
    command.add_argument("source", type=Path)
    command = commands.add_parser("import-file")
    command.add_argument("source", type=Path)
    command = commands.add_parser("import-step-rocket")
    command.add_argument("source", type=Path)
    command.add_argument("--template", required=True, type=Path)
    command.add_argument("--output", required=True, type=Path, help="New .uarc design")
    command = commands.add_parser(
        "su2-rocket", help="Solve whole-airframe drag for a STEP or converted .uarc"
    )
    command.add_argument("source", type=Path)
    command.add_argument(
        "--template",
        type=Path,
        help="Design with motor, materials and launch site for STEP input",
    )
    command.add_argument("--output", type=Path, required=True)
    command.add_argument(
        "--work-dir",
        type=Path,
        help="New directory for mesh, SU2 configurations, histories and surface solutions",
    )
    command.add_argument("--mach", type=float, nargs="+")
    command.add_argument(
        "--level", choices=["preview", "standard", "fine"], default="standard"
    )
    command.add_argument(
        "--iterations", type=int, help="Per solve (1500, or 4500 with body layers)"
    )
    command.add_argument(
        "--body-layers",
        choices=["off", "SA", "SST"],
        default="off",
        help="Use an axisymmetric wall-layer body solve with 3D SA fin pressure",
    )
    command.add_argument(
        "--fin-section",
        choices=["square", "double_wedge", "hexagonal"],
        help="Override 3D fin airfoil cross-section for high-speed CFD",
    )
    commands.add_parser(
        "install-su2",
        help="Download and verify the official SU2 solver used by su2-rocket",
    )
    command = commands.add_parser(
        "check-assembly", help="Report overlapping solids in a design file"
    )
    command.add_argument("source", type=Path)
    command.add_argument("--tolerance-mm", type=float, default=0.1)
    command = commands.add_parser(
        "import-terrain", help="Read a local DEM into a terrain grid"
    )
    command.add_argument("source", type=Path)
    command.add_argument(
        "--options", required=True, type=Path, help="TerrainImportOptions JSON"
    )
    command.add_argument("--output", type=Path)
    command = commands.add_parser("import-ork")
    command.add_argument("source", type=Path)
    command.add_argument("--options", required=True, type=Path)
    command.add_argument(
        "--output",
        type=Path,
        help="Save only the editable design; warnings go to stderr",
    )
    command = commands.add_parser("export-csv")
    command.add_argument("id")
    command.add_argument("destination", type=Path)
    command.add_argument("--source", choices=get_args(CsvSource), default="telemetry")
    args = parser.parse_args()
    try:
        if args.command == "install-su2":
            from app.su2_install import VERSION, install

            path = install(args.data_dir / "tools")
            print(json.dumps({"path": str(path), "version": VERSION}))
            return
        if args.command == "import-terrain":
            from app.schemas import TerrainImportOptions
            from app.terrain_sources import import_dem

            options = TerrainImportOptions.model_validate_json(
                read_payload(args.options)
            )
            grid = import_dem(args.source, options).model_dump(mode="json")
            if args.output is None:
                print_json(grid)
            else:
                atomic_json(args.output, grid, overwrite=False)
            return
        if args.command == "check-assembly":
            from app.design_files import validate_design_file
            from app.interference import check_assembly

            design = validate_design_file(read_payload(args.source))
            checked = check_assembly(design, tolerance_m=args.tolerance_mm / 1000)
            print_json(checked.model_dump(mode="json"))
            return
        if args.command in {"import-step-rocket", "su2-rocket"}:
            from app.design_files import validate_design_file, write_design_file
            from app.importers.step_rocket import import_step_rocket

            if args.command == "import-step-rocket" or args.source.suffix.lower() in {
                ".stp",
                ".step",
            }:
                if not args.template:
                    parser.error("--template is required for STEP input")
                template = validate_design_file(read_payload(args.template))
                converted = import_step_rocket(
                    template, args.source, tools=args.data_dir / "tools"
                )
                design = converted.design
            else:
                if args.template:
                    parser.error("--template applies only to STEP input")
                design = validate_design_file(read_payload(args.source))
            extra = {}
            if args.command == "su2-rocket":
                from app.su2 import Su2Job, Su2Options

                target = (
                    args.output
                    if args.output.suffix.lower() == ".uarc"
                    else args.output.with_suffix(".uarc")
                )
                if target.exists():
                    raise FileExistsError("Choose a new .uarc output file.")
                options = Su2Options(
                    mach=args.mach or Su2Options().mach,
                    level=args.level,
                    iterations=args.iterations
                    if args.iterations is not None
                    else (1500 if args.body_layers == "off" else 4500),
                    body_layers=args.body_layers,
                    fin_section=args.fin_section,
                )
                folder = args.work_dir or target.with_suffix(".su2-run")
                converted = Su2Job(folder, args.data_dir / "tools").solve(
                    design, options
                )
                extra["work_dir"] = str(folder)
            path = write_design_file(args.output, converted.design.model_dump_json())
            print_json(
                {
                    "path": str(path),
                    **extra,
                    "airframe": converted.design.step_airframe.model_dump(mode="json"),
                    "mass_properties": converted.mass_properties.model_dump(
                        mode="json"
                    ),
                }
            )
            return
        # These commands use the same single-owner data store as the desktop host.
        with (
            application_logging(args.data_dir, "data"),
            JobManager(args.data_dir) as manager,
        ):
            match args.command:
                case "list-runs":
                    result = manager.list_runs(args.limit, args.offset)
                case "list-designs":
                    result = manager.list_designs(args.limit, args.offset)
                case "show-run":
                    result = manager.get_run(args.id)
                case "summary":
                    result = manager.get_summary(args.id)
                case "load-design":
                    result = manager.get_saved_design(args.id)
                case "telemetry":
                    if len(args.query.encode("utf-8")) > MAX_PAYLOAD_BYTES:
                        raise ValueError("Telemetry query exceeds 2 MiB.")
                    result = manager.get_telemetry(
                        args.id, TelemetryQuery.model_validate_json(args.query)
                    )
                case "save-design":
                    result = manager.save_design(
                        RocketDesign.model_validate_json(read_payload(args.source))
                    )
                case "import-file":
                    result = manager.import_file(args.source)
                case "import-ork":
                    options = OpenRocketOptions.model_validate_json(
                        read_payload(args.options)
                    )
                    imported = manager.import_file(args.source)
                    result = manager.import_openrocket(imported["path"], options)
                    if args.output is not None:
                        for warning in result["warnings"]:
                            print(warning, file=sys.stderr)
                        result = result["design"]
                case "export-csv":
                    result = {
                        "path": str(
                            manager.export_csv(
                                args.id, args.destination, source=args.source
                            )
                        )
                    }
            output = getattr(args, "output", None)
            if output is None:
                print_json(result)
            else:
                atomic_json(output, result, overwrite=False)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
