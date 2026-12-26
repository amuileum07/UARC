"""Add one STL part or a STEP rigid group to a portable UARC design."""

import argparse
from pathlib import Path

from app.design_files import validate_design_file, write_design_file
from app.importers.step import add_step
from app.importers.stl import UNITS, add_stl
from app.schemas import CadPartDesign


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("cad", type=Path)
    parser.add_argument(
        "--material", required=True, help="Bulk material ID in the design"
    )
    parser.add_argument(
        "--position-m", required=True, type=float, help="Axial volume-centroid position"
    )
    parser.add_argument(
        "--offset-m",
        type=float,
        nargs=2,
        metavar=("X", "Y"),
        help="Volume-centroid offset from the body axis",
    )
    parser.add_argument("--rotate-deg", type=float, nargs=3, metavar=("X", "Y", "Z"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--unit", choices=UNITS, help="Required for unitless STL")
    parser.add_argument(
        "--solid", type=int, default=0, help="STEP body number, 0 for all"
    )
    args = parser.parse_args()
    try:
        design = validate_design_file(args.design.read_bytes())
        suffix = args.cad.suffix.lower()
        if suffix == ".stl":
            if not args.unit or args.solid:
                parser.error("STL requires --unit and one closed body.")
            item = add_stl(design, args.cad, args.unit, args.material)
        elif suffix in (".step", ".stp"):
            if args.unit:
                parser.error("STEP uses its own units. Omit --unit.")
            item = add_step(design, args.cad, args.material, args.solid)
        else:
            parser.error("Select an .stl, .step or .stp file.")
        updates = {"position": args.position_m}
        if args.offset_m:
            updates["offset_m"] = tuple(args.offset_m)
        if args.rotate_deg:
            updates["rotation_deg"] = tuple(args.rotate_deg)
        item = CadPartDesign.model_validate({**item.model_dump(), **updates})
        design.components.append(item)
        path = write_design_file(args.output, design.model_dump_json())
        bodies = [item.solid, *item.other_solids]
        print(
            f"{path} · {len(bodies)} solids · {sum(len(s.faces) for s in bodies)} triangles"
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
