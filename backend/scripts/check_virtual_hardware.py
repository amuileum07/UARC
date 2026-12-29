"""Compile and run the locked drivers on the PC without a firmware checkout."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from app.avionics.bench_build import virtual_driver_build


def check(directory: Path | None, cxx: str = "g++") -> dict:
    with TemporaryDirectory(prefix="uarc-virtual-") as tmp:
        target = Path(tmp)
        flags, drivers = virtual_driver_build(target, directory)
        exe = target / ("check.exe" if sys.platform == "win32" else "check")
        subprocess.run(
            [
                cxx,
                "-std=c++17",
                "-DUARC_OFFLINE=1",
                *flags,
                "virtual/check.cpp",
                "-o",
                exe,
                *(["-static"] if sys.platform == "win32" else []),
            ],
            cwd=target,
            check=True,
            timeout=120,
        )
        result = subprocess.run(
            [exe], cwd=target, timeout=10, check=True, stdout=subprocess.PIPE
        )
        return {
            "passed": True,
            "physical_outputs": False,
            **json.loads(result.stdout),
            **drivers,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library-dir", type=Path)
    parser.add_argument("--cxx", default="g++")
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.library_dir, args.cxx), indent=2))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
