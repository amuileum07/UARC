"""Combine matched SU2 history CSVs into a UARC incremental drag table."""

import argparse
import csv
from collections import deque
from math import isfinite
from pathlib import Path
from statistics import mean

from app.importers.measurements import DRAG_COLUMNS


def tail_cd(path: Path, count: int) -> tuple[float, float]:
    if not 1 <= count <= 10000:
        raise ValueError("Select 1 to 10,000 trailing samples.")
    tail = deque(maxlen=count)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        # SU2 aligns quoted column names with spaces around the delimiters.
        labels = next(csv.reader([f.readline()], skipinitialspace=True), [])
        header = [s.strip() for s in labels]
        reader = csv.reader(f, skipinitialspace=True, strict=True)
        if header.count("CD") != 1:
            raise ValueError(f"{path}: expected one total CD column.")
        index = header.index("CD")
        for row in reader:
            if not row:
                continue
            if len(row) != len(header) or not isfinite(cd := float(row[index])):
                raise ValueError(f"{path}: invalid history row {reader.line_num + 1}.")
            tail.append(cd)
    if len(tail) != count:
        raise ValueError(f"{path}: not enough history for the averaging window.")
    return mean(tail), max(tail) - min(tail)


def combine(cases, area: float, count: int, output: Path):
    if not isfinite(area) or area <= 0 or not 2 <= len(cases) <= 256:
        raise ValueError(
            "Provide a positive reference area and 2 to 256 matched cases."
        )
    rows = {}
    for mach_text, base, modified in cases:
        mach = float(mach_text)
        if not isfinite(mach) or mach < 0 or mach in rows:
            raise ValueError("Expected distinct nonnegative Mach numbers.")
        if Path(base).samefile(modified):
            raise ValueError("Use separate base and modified histories.")
        original, base_range = tail_cd(Path(base), count)
        changed, modified_range = tail_cd(Path(modified), count)
        if not 0 <= original <= changed:
            raise ValueError(f"Check negative drag or increment at Mach {mach:g}.")
        print(
            f"M={mach:g}   delta CD={changed - original:.6g}   tail ranges={base_range:.4g}, {modified_range:.4g}"
        )
        rows[mach] = (mach, original, changed, area)
    with output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(DRAG_COLUMNS)
        writer.writerows(rows[mach] for mach in sorted(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        action="append",
        nargs=3,
        required=True,
        metavar=("MACH", "BASE_CSV", "MODIFIED_CSV"),
    )
    parser.add_argument("--reference-area-m2", type=float, required=True)
    parser.add_argument("--tail", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        combine(args.case, args.reference_area_m2, args.tail, args.output)
    except (ValueError, csv.Error, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
