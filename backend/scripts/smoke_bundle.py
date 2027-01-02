"""Verify a built executable with real spawn workers and temporary application data."""

import argparse
import csv
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from time import monotonic, sleep


def forecast_design(design: Path, source: Path) -> dict:
    """Synthetic local NetCDF4/HDF5 weather; no network or live forecast changes."""
    import numpy as np
    from netCDF4 import Dataset

    payload = json.loads(design.read_bytes())
    environment = payload["environment"]
    with Dataset(source, "w", format="NETCDF4") as dataset:
        for name, values in (
            ("time", [0, 6]),
            ("lev", [1000, 800, 300, 50]),
            ("lat", [environment["latitude"] - 0.25, environment["latitude"] + 0.25]),
            ("lon", [environment["longitude"] - 0.25, environment["longitude"] + 0.25]),
        ):
            dataset.createDimension(name, len(values))
            coordinate = dataset.createVariable(name, "f8", (name,))
            coordinate[:] = values
        dataset.variables["time"].units = "hours since 2025-01-01 00:00:00"
        dataset.variables["lev"].units = "hPa"
        for name, values in (
            ("hgtprs", [0, 2000, 9000, 20000]),
            ("tmpprs", [288, 275, 230, 220]),
            ("ugrdprs", [5, 5, 5, 5]),
            ("vgrdprs", [2, 2, 2, 2]),
        ):
            variable = dataset.createVariable(
                name, "f8", ("time", "lev", "lat", "lon"), zlib=True
            )
            variable[:] = np.asarray(values)[None, :, None, None]
    environment.update(
        atmosphere_type="forecast",
        atmosphere_file=str(source),
        atmosphere_dictionary={
            "time": "time",
            "latitude": "lat",
            "longitude": "lon",
            "level": "lev",
            "temperature": "tmpprs",
            "geopotential_height": "hgtprs",
            "geopotential": None,
            "surface_geopotential_height": None,
            "u_wind": "ugrdprs",
            "v_wind": "vgrdprs",
        },
        pressure_conversion_factor="hPa",
        date=[2025, 1, 1, 0],
    )
    return payload


def terrain_source(directory: Path) -> tuple[Path, Path]:
    """A small projected DEM, so the bundle needs GDAL and PROJ data to read it."""
    import numpy as np
    import rasterio
    import rasterio.warp
    from rasterio.transform import from_origin

    source, options = directory / "dem.tif", directory / "terrain.json"
    with rasterio.open(
        source,
        "w",
        driver="GTiff",
        width=200,
        height=200,
        count=1,
        dtype="float32",
        crs="EPSG:32652",
        transform=from_origin(500_000 - 3000, 3_930_000 + 3000, 30, 30),
    ) as raster:
        raster.write(np.full((1, 200, 200), 123, dtype="float32"))
    longitude, latitude = rasterio.warp.transform(
        "EPSG:32652", "EPSG:4326", [500_000], [3_930_000]
    )
    area = {
        "provider": "local",
        "latitude": latitude[0],
        "longitude": longitude[0],
        "radius_m": 1000,
        "spacing_m": 100,
    }
    options.write_text(json.dumps({"area": area, "reference": "EGM96"}))
    return source, options


def run_mesher(executable: Path, directory: Path, tools: Path) -> None:
    """Mesh the example airframe with the frozen worker and the installed Gmsh."""
    from app.design_files import validate_design_file
    from app.python_tools import MESHER, install
    from app.su2 import exterior

    root = Path(__file__).resolve().parents[2]
    shape = exterior(
        validate_design_file((root / "examples" / "rocket.uarc").read_bytes()),
        "square",
    )
    folder = directory / "mesh"
    folder.mkdir()
    (folder / "geometry.json").write_text(
        json.dumps({"shape": shape, "level": "preview"}), encoding="utf-8"
    )
    result = subprocess.run(
        [str(executable), "--su2-mesh", str(install(MESHER, tools))],
        cwd=folder,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if result.returncode:
        raise RuntimeError(f"Frozen mesher failed:\n{result.stdout}{result.stderr}")
    assert json.loads((folder / "mesh.json").read_bytes())["cells"] > 100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument(
        "--output", type=Path, help="Preserve diagnostics in a new directory"
    )
    args = parser.parse_args()
    executable = args.executable.resolve(strict=True)
    root = Path(__file__).resolve().parents[2]
    design = root / "examples" / "design.json"
    environment = dict(
        os.environ, PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1", PYTHONTZPATH=""
    )
    environment.pop("PYTHONHOME", None)
    with tempfile.TemporaryDirectory(prefix="uarc-bundle-smoke-") as temporary:
        directory = Path(temporary)
        if args.output is not None:
            directory = args.output.resolve()
            directory.mkdir(parents=True, exist_ok=False)
        data = directory / "data"

        def run(*arguments, expected_code=0, seconds=60):
            print(f"Bundle running: {' '.join(map(str, arguments))}", flush=True)
            try:
                result = subprocess.run(
                    [str(executable), *map(str, arguments)],
                    cwd=directory,
                    env=environment,
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=seconds,
                )
            except subprocess.TimeoutExpired as error:
                details = []
                for output in (error.stdout, error.stderr):
                    if output:
                        details.append(
                            output.decode("utf-8", errors="replace")
                            if isinstance(output, bytes)
                            else output
                        )
                for name in ("progress", "runtime", "error"):
                    for path in sorted(data.glob(f"runs/*/{name}.json")):
                        details.append(
                            f"{path.relative_to(data)}: "
                            + path.read_text(encoding="utf-8", errors="replace")[-4000:]
                        )
                for path in [data / "uarc.log", *data.glob("runs/*/solver.log")]:
                    if path.is_file():
                        with path.open("rb") as stream:
                            stream.seek(max(0, path.stat().st_size - 8000))
                            details.append(
                                f"{path.name}: "
                                + stream.read().decode("utf-8", errors="replace")
                            )
                raise RuntimeError(
                    f"Bundle command timed out after {seconds} seconds: {arguments}\n"
                    + "\n".join(details)
                ) from error
            if result.returncode != expected_code:
                raise RuntimeError(
                    f"Bundle command failed: {arguments}\n{result.stderr}"
                )
            return (
                json.loads(result.stdout)
                if not result.returncode and result.stdout.strip()
                else None
            )

        preview = run("--simulate", design, "--design", "--preview")
        assert preview["mass_properties"]["effective"]["mass_kg"] > 0
        flight = run("--simulate", design, "--design", "--data-dir", data)
        run_id = flight["run_id"]
        assert flight["summary"]["landed"]
        assert (data / "runs" / run_id / "complete.json").is_file()
        solver_log = (data / "runs" / run_id / "solver.log").read_text(encoding="utf-8")
        assert "Worker started" in solver_log and "Worker succeeded" in solver_log
        assert run_id in (data / "uarc.log").read_text(encoding="utf-8")
        history = run("--data", "--data-dir", data, "list-runs")
        assert history[0]["state"] == "succeeded"
        assert history[0]["worker_pid"] != os.getpid()
        # Import through the public CLI, then read compressed HDF5 in a frozen
        # worker. An import-only check can miss broken native I/O dependencies.
        source = directory / "forecast.nc"
        weather = forecast_design(design, source)
        imported = run("--data", "--data-dir", data, "import-file", source)
        weather["environment"]["atmosphere_file"] = str(
            data / "inputs" / imported["path"]
        )
        forecast = directory / "forecast.json"
        forecast.write_text(json.dumps(weather), encoding="utf-8")
        weather_flight = run("--simulate", forecast, "--design", "--data-dir", data)
        assert weather_flight["summary"]["landed"]
        exported = directory / "flight.csv"
        run("--data", "--data-dir", data, "export-csv", run_id, exported)
        with exported.open(newline="") as stream:
            rows = list(csv.reader(stream))
        assert len(rows[0]) == 14 and len(rows) > 2
        assert abs(float(rows[-1][0]) - flight["summary"]["end_time_s"]) < 1e-9
        dem, options = terrain_source(directory)
        terrain = run("--data", "import-terrain", dem, "--options", options)
        assert all(
            abs(height - 123) < 0.01 for row in terrain["heights"] for height in row
        )
        saved = run("--data", "--data-dir", data, "save-design", design)
        loaded = run("--data", "--data-dir", data, "load-design", saved["design_id"])
        assert loaded["name"] == json.loads(design.read_bytes())["name"]
        converted = directory / "converted.json"
        run(
            "--data",
            "--data-dir",
            data,
            "import-ork",
            root / "backend/tests/fixtures/single-stage.ork",
            "--options",
            root / "examples/openrocket-options.json",
            "--output",
            converted,
        )
        # The app downloads its STEP reader; only the official file's hash is accepted.
        step = directory / "step.uarc"
        airframe = run(
            "--data",
            "--data-dir",
            data,
            "import-step-rocket",
            root / "examples/rocket.step",
            "--template",
            design,
            "--output",
            step,
            seconds=600,
        )["airframe"]
        assert len(airframe["component_solids"]["fins-1"]) == 4
        run_mesher(executable, directory, data / "tools")
        imported_flight = run("--simulate", converted, "--design", "--data-dir", data)
        assert imported_flight["summary"]["landed"]

        broken = directory / "broken.csv"
        broken.write_text("time,thrust\n0,broken\n1,broken\n", encoding="utf-8")
        asset = run("--data", "--data-dir", data, "import-file", broken)
        invalid = json.loads(design.read_bytes())
        invalid["motor"]["thrust_source"] = str(data / "inputs" / asset["path"])
        invalid_path = directory / "broken.json"
        invalid_path.write_text(json.dumps(invalid), encoding="utf-8")
        run("--simulate", invalid_path, "--design", "--data-dir", data, expected_code=1)
        failed = [
            item
            for item in run("--data", "--data-dir", data, "list-runs")
            if item["state"] == "failed"
        ]
        assert len(failed) == 1
        failure_directory = data / "runs" / failed[0]["run_id"]
        assert (failure_directory / "error.json").is_file()
        assert "Traceback" in (failure_directory / "solver.log").read_text(
            encoding="utf-8"
        )

        if sys.platform == "linux":
            dense = json.loads(design.read_bytes())
            dense["flight"]["max_time_step"] = 1e-6
            dense_path = directory / "dense.json"
            dense_path.write_text(json.dumps(dense))
            cancelled_data = directory / "cancelled"
            with (directory / "cancel.log").open("w") as log:
                process = subprocess.Popen(
                    [
                        str(executable),
                        "--simulate",
                        str(dense_path),
                        "--design",
                        "--data-dir",
                        str(cancelled_data),
                    ],
                    cwd=directory,
                    env=environment,
                    stdout=log,
                    stderr=log,
                )
                try:
                    deadline = monotonic() + 30
                    worker_pid = None
                    while monotonic() < deadline and process.poll() is None:
                        for progress in cancelled_data.glob("runs/*/progress.json"):
                            if (
                                json.loads(progress.read_bytes())["stage"]
                                == "simulating"
                            ):
                                with closing(
                                    sqlite3.connect(cancelled_data / "uarc.sqlite3")
                                ) as connection:
                                    worker_pid = connection.execute(
                                        "SELECT worker_pid FROM runs"
                                    ).fetchone()[0]
                                break
                        if worker_pid is not None:
                            break
                        sleep(0.05)
                    assert worker_pid is not None, (
                        "Frozen worker never reached its solver"
                    )
                    process.send_signal(signal.SIGINT)
                    assert process.wait(timeout=10) == 130
                    with closing(
                        sqlite3.connect(cancelled_data / "uarc.sqlite3")
                    ) as connection:
                        assert (
                            connection.execute("SELECT state FROM runs").fetchone()[0]
                            == "cancelled"
                        )
                    try:
                        os.kill(worker_pid, 0)
                    except ProcessLookupError:
                        pass
                    else:
                        raise AssertionError("Frozen worker survived cancellation")
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=10)
        checks = "preview, spawned flights, compressed NetCDF4 weather, projected terrain, history, saved designs, OpenRocket import, CSV export, STEP reader and mesher installation"
        if sys.platform == "linux":
            checks += ", Linux cancellation/reaping"
        print(f"Bundle verified: {checks}.")


if __name__ == "__main__":
    main()
