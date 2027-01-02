"""Frozen and module entry point; divert spawned children before heavy imports."""

from multiprocessing import freeze_support


def main() -> None:
    import os
    import sys

    if getattr(sys, "frozen", False):
        # PyInstaller creates a fresh font cache per process. UARC plots in the
        # frontend; skip system_profiler/fc-list scans in hosts and spawn workers.
        os.environ.setdefault("MPL_IGNORE_SYSTEM_FONTS", "1")
    freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] in {"--step-worker", "--su2-mesh"}:
        # A packaged app has no Python interpreter to start these files with.
        if sys.argv[1] == "--step-worker":
            from app.importers.step_worker import main as work
        else:
            from app.su2_mesh import main as work
        work(*sys.argv[2:])
        return
    if len(sys.argv) > 1 and sys.argv[1] in {
        "--simulate",
        "--data",
        "--libraries",
        "--schematic",
        "--verify-avionics",
        "--verify-avionics-offline",
        "--radio",
    }:
        os.environ["MPLBACKEND"] = "Agg"
    if len(sys.argv) > 1 and sys.argv[1] == "--simulate":
        del sys.argv[1]
        from app.simulation.__main__ import main as launch
    elif len(sys.argv) > 1 and sys.argv[1] == "--data":
        del sys.argv[1]
        from app.cli import main as launch
    elif len(sys.argv) > 1 and sys.argv[1] == "--radio":
        del sys.argv[1]
        from app.radio.__main__ import main as launch
    elif len(sys.argv) > 1 and sys.argv[1] == "--schematic":
        del sys.argv[1]
        from app.avionics.schematic import main as launch
    elif len(sys.argv) > 1 and sys.argv[1] == "--libraries":
        del sys.argv[1]
        from app.avionics.library_cli import main as launch
    elif len(sys.argv) > 1 and sys.argv[1] == "--verify-avionics-offline":
        del sys.argv[1]
        from app.avionics.offline import main as launch
    elif len(sys.argv) > 1 and sys.argv[1] == "--verify-avionics":
        del sys.argv[1]
        from app.avionics.__main__ import main as launch
    else:
        from app.main import main as launch
    launch()


if __name__ == "__main__":
    main()
