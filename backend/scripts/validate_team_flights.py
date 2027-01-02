"""Fly published student rockets through UARC's engine and compare with altimeters.

The inputs come from the MIT-licensed examples of RocketPy-Team/RocketPy; nothing is
bundled. Clone that repository and run from backend/:
    uv run python scripts/validate_team_flights.py --rocketpy ../../RocketPy \
        --output ../docs/validation/team_flights_audit.json
No UARC constant is fitted to these flights. Conclusions: docs/VALIDATION.md.
"""

import argparse
import csv
import json
import statistics
import warnings
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from app.aerodynamics import GUIDE_CD
from app.importers.flight_record import climb_record, recovery_record, relative_fixes
from app.schemas import SimulationConfig
from app.simulation.calibration import Climb
from app.simulation.engine import (
    build_environment,
    build_simulation,
    run_simulation,
    summarize_flight,
)
from app.simulation.monte_carlo import run_monte_carlo
from app.simulation.recovery import assess_recovery, simulated_descent
from scripts.validate_subsonic_drag import geometry

# Fin thickness, edges, finish and buttons are rarely published. The nominal case was
# chosen before looking at any result; the other two bracket ordinary construction.
ASSUMED = {
    "nominal": {"thickness": 0.003, "section": "rounded", "ks": 20e-6},
    "low": {"thickness": 0.003, "section": "airfoil", "ks": 5e-6},
    "high": {"thickness": 0.004, "section": "square", "ks": 60e-6},
}
# One standard deviation each: Cd from the model-rocket and NACA comparisons in
# docs/AERODYNAMICS.md; the others are ordinary preparation and motor scatter.
SPREAD = {
    "drag_std_pct": 15,
    "thrust_std_pct": 5,
    "mass_std_pct": 1,
    "rail_angle_std_deg": 1,
    "wind_east_std_m_s": 2,
    "wind_north_std_m_s": 2,
    "parachute_drag_std_pct": 20,
    "parachute_delay_std_s": 0.5,
}
BUTTONS = 2 * GUIDE_CD["rail_button"] * 0.018 * 0.012
EUROC = {"latitude": 39.3897, "longitude": -8.2890, "timezone": "Portugal"}
SPACEPORT = {
    "latitude": 32.9394,
    "longitude": -106.912,
    "timezone": "America/Denver",
}
W22, W23 = "euroc_2022_all_windows.nc", "euroc_2023_all_windows.nc"


def solid(
    thrust, burn, grains, position, nozzle, dry=(0.0, 0.0), start=0.0, flip=False
):
    """grains: number, density, inner and outer radius, height, separation."""
    number, density, inner, outer, height, gap = grains
    return {
        "motor_type": "solid",
        "thrust_source": thrust,
        "burn_time": burn,
        "grain_number": number,
        "grain_density": density,
        "grain_initial_inner_radius": inner,
        "grain_outer_radius": outer,
        "grain_initial_height": height,
        "grain_separation": gap,
        "grains_center_of_mass_position": position,
        "nozzle_radius": nozzle,
        "nozzle_position": start,
        "dry_mass": dry[0],
        "dry_inertia": (0, 0, 0),
        "center_of_dry_mass_position": dry[1],
        "coordinate_system_orientation": "combustion_chamber_to_nozzle"
        if flip
        else "nozzle_to_combustion_chamber",
    }


CTI = "motors/cesaroni/Cesaroni_"
# Lengths in m, masses in kg. nose: length, shape, tip station. body: length from the
# nose tip to the base. fins: count, root, tip, span, leading-edge station, sweep.
# tail: length, aft radius, front station.
FLIGHTS = {
    "Andromeda": {
        "site": EUROC | {"date": (2022, 10, 14, 14), "elevation": 160},
        "weather": W22,
        "rail": (12, 84, 133),
        "body": (0.07535, 2.4996, 20.9767, 1.3998, (11.249, 11.249, 0.12377)),
        "nose": (0.3, "vonkarman", 2.4996),
        "fins": (3, 0.23, 0.11, 0.185, 0.3546, None),
        "buttons": (1.5998, 0.8998),
        "motor": solid(
            "rockets/andromeda/thrust_curve.csv",
            3.76,
            (1, 1468.908, 0.01875, 0.0375, 0.893, 0),
            0.56139,
            0.028125,
        ),
        "drag": "andromeda/drag_coefficient.csv",
        "record": ("andromeda/flight_data.csv", 0, 3, 1),
        "chutes": ((0.84666, "apogee", 0), (8.36292, 500, 0)),
        "official": 3443,
    },
    "Astra": {
        "site": EUROC | {"date": (2022, 10, 13, 16), "elevation": 160},
        "weather": W22,
        "rail": (12, 84, 133),
        "body": (0.047, 1.8068, 10.6462, 1.3957, (6.6986, 6.6986, 0.040824)),
        "nose": (0.27, "vonkarman", 2.5214),
        "fins": (4, 0.2, 0.118, 0.117, 0.9134, None),
        "buttons": (1.5957, 1.1957),
        "motor": solid(
            CTI + "4263L1350-P.eng",
            3.284,
            (1, 1256.775, 0.01875, 0.0375, 0.486, 0),
            0.243,
            0.028125,
        ),
        "motor_position": 0.7146164,
        "drag": "astra/drag_coefficient.csv",
        "record": ("astra/flight_data.csv", 0, 1, 1),
        "official": 3250,
    },
    "Cavour": {
        "site": EUROC | {"date": (2023, 10, 13, 13), "elevation": 150},
        "weather": W23,
        "rail": (12, 84, 133),
        "body": (0.052, 2.7224, 8.219, 1.1994, (4.449, 4.449, 0.014634)),
        "nose": (0.52, "vonkarman", 2.7224),
        "fins": (4, 0.2, 0.07, 0.1, 0.2104, None),
        "buttons": (1.0954, 0.0054),
        "motor": solid(
            CTI + "3618L995-P.eng",
            3.8,
            (3, 1653.53, 0.011375, 0.0325, 0.13244, 0.001),
            0.19966,
            0.0335,
            (0, 1.1994),
        ),
        "drag": "polito/drag_coefficient_power_off.csv",
        "record": ("polito/altimeter_cavour.csv", 0, 1, 1),
        "official": 2789,
    },
    "Erebus": {
        "site": EUROC | {"date": (2022, 10, 15, 16), "elevation": 160},
        "weather": W22,
        "rail": (12, 84, 133),
        "body": (0.04575, 2.1725, 5.82, 1.192, (2.571, 2.571, 0.0056233)),
        "nose": (0.391113, "vonkarman", 2.3841),
        "fins": (4, 0.12, 0.05, 0.08, 0.395787, None),
        "tail": (0.079119, 0.03575, 0.290787),
        "buttons": (1.392, 0.692),
        "motor": solid(
            "rockets/erebus11/thrust_source.csv",
            3.657,
            (1, 1196.635, 0.0135, 0.027, 0.572, 0),
            0.3,
            0.02025,
        ),
        "motor_position": 0.211668,
        "drag": "erebus11/drag_curve.csv",
        "record": ("erebus11/flight_data_filtered.csv", 1, 0, 1),
        "official": 3020,
    },
    "Genesis": {
        "site": EUROC | {"date": (2023, 10, 12, 14), "elevation": 160},
        "weather": W23,
        "rail": (12, 84, 133),
        "body": (0.047, 2.372, 9.214, 0.895, (7.5046, 7.5046, 0.042241)),
        "nose": (0.27, "vonkarman", 2.372),
        "fins": (4, 0.2, 0.11, 0.105, 0.25, None),
        "buttons": (0.98, 0.095),
        "motor": solid(
            CTI + "3618L995-P.eng",
            3.8,
            (3, 1815, 0.015, 0.033, 0.12, 0.005),
            0.243,
            0.042354,
            (0, 0.895),
        ),
        "drag": "genesis/drag_coefficient_power_off.csv",
        "record": ("genesis/flight_data_faraday.csv", 0, 1, 1),
        "gnss": ("genesis/gnss_faraday.csv", 0, 1, 2),
        "chutes": ((0.285005, "apogee", 1), (1.1, 870, 1)),
        "official": 2916,
    },
    "Halcyon": {
        "site": EUROC | {"date": (2023, 10, 13, 14), "elevation": 130},
        "weather": W23,
        "rail": (12, 85, 90),
        "body": (0.0762, 3.556, 14.613, 2.344, (24.56, 24.56, 0.070074)),
        "nose": (0.46, "vonkarman", 3.556),
        "fins": (4, 0.247, 0.045, 0.125, 0.263, None),
        "tail": (0.254, 0.0496, 0.254),
        "buttons": (2.808, 1.549),
        "motor": {
            "motor_type": "hybrid",
            "thrust_source": "rockets/astg/engine_Halcyon_4thHotfire.eng",
            "burn_time": 5,
            "dry_mass": 10.67,
            "dry_inertia": (1.668, 1.668, 0.026),
            "center_of_dry_mass_position": 0.78,
            "grain_number": 1,
            "grain_separation": 0,
            "grain_outer_radius": 0.043,
            "grain_initial_inner_radius": 0.0225,
            "grain_initial_height": 0.31,
            "grain_density": 920,
            "nozzle_radius": 0.0141,
            "throat_radius": 0.00677,
            "grains_center_of_mass_position": 0.385,
        },
        "tank": (4.2, 5, 0.07, 0.32, 0.93475),
        "motor_position": 0.02,
        "drag": "astg/DragCoeffOR_off.csv",
        "record": ("astg/altimeter_halcyon.csv", 0, 1, 1),
        "gnss": ("astg/gnss_halcyon.csv", 0, 1, 2),
        "chutes": ((9.621, "apogee", 5),),
        "official": 3450,
    },
    "Lince": {
        "site": EUROC | {"date": (2023, 10, 12, 11), "elevation": 158},
        "weather": W23,
        "rail": (12, 84, 133),
        "body": (0.052, 2.1314, 10.6851, 1.061, (4.99395, 4.99395, 0.02132)),
        "nose": (0.28, "vonkarman", 2.109417),
        "fins": (4, 0.17, 0.0425, 0.0825, 0.17, None),
        "tail": (0.022, 0.04852, 0.0),
        "buttons": (1.54049, 0.13549),
        "motor": solid(
            CTI + "M1101.eng",
            4.736,
            (4, 1363, 0.01, 0.035, 0.16, 0),
            0.315533,
            0.0335,
            (0, 1.061),
        ),
        "drag": "lince/drag_coefficient_power_off.csv",
        "record": ("lince/main_data.csv", 0, 1, 1),
        "chutes": ((3.9, "apogee", 0),),
        "official": 3587,
    },
    "Juno III": {
        "site": SPACEPORT | {"date": (2023, 6, 23, 17), "elevation": 1480},
        "weather": "spaceport_america_pressure_levels_2023_hourly.nc",
        "rail": (5.2, 85, 105),
        "body": (0.0655, 2.771, 24.05, 0.0, (15.07, 15.07, 0.067)),
        "nose": (0.565, "vonkarman", 1.477),
        "fins": (4, 0.2, 0.12, 0.13, -0.928, None),
        "tail": (0.068, 0.0535, -1.226),
        "buttons": (0.24, -1.17),
        "motor": solid(
            "motors/projeto-jupiter/mandioca_thrust_curve.csv",
            None,
            (5, 1748.9, 0.016, 0.0465, 0.156, 0.006),
            -0.683,
            0.0335,
            (0, -0.683),
            -1.294,
        )
        | {"reshape_thrust_curve": (5.8, 8800)},
        "drag": "juno3/drag_curve.csv",
        "record": ("juno3/cots_altimeter.csv", 0, 1, 1),
        "gnss": ("juno3/cots_GNSS.csv", 0, 4, 5, 1, 0.3048),
        "chutes": ((0.885, "apogee", 0.5),),
        "official": 3213,
    },
    "Prometheus": {
        "site": SPACEPORT | {"date": (2022, 6, 24, 9), "elevation": 1401},
        # No 2022 weather file is published. The pad pressure is logged. Barometric and
        # satellite climbs differ by 5.9%, which gives the mean air temperature.
        "air": (86444.0, 1.059),
        "rail": (5.18, 80, 75),
        "body": (0.06985, 2.229, 13.93, 0.9549, (4.87, 4.87, 0.05)),
        "nose": (0.742, "vonkarman", 2.229),
        "fins": (3, 0.268, 0.136, 0.13, 0.273, 0.066),
        "buttons": (0.69, 0.21),
        "motor": {
            "motor_type": "generic",
            "thrust_source": CTI + "7579M1520-P.eng",
            "burn_time": 4.897,
            "propellant_initial_mass": 3.737,
            "dry_mass": 2.981,
            "chamber_radius": 0.064,
            "chamber_height": 0.548,
            "chamber_position": 0.274,
            "nozzle_radius": 0.027,
        },
        "record": (
            "prometheus/2022-06-24-serial-5115-flight-0001-TeleMetrum.csv",
            4,
            10,
            1,
        ),
        "gnss": (
            "prometheus/2022-06-24-serial-5115-flight-0001-TeleMetrum.csv",
            4,
            19,
            20,
            21,
            1,
        ),
        "chutes": ((0.46698, "apogee", 0), (5.7787, 457.2, 0)),
        "official": 3904,
    },
    "NDRT 2020": {
        "site": {
            "latitude": 41.775447,
            "longitude": -86.572467,
            "timezone": "UTC",
            "date": (2020, 2, 23, 16),
            "elevation": 206,
        },
        "weather": "ndrt_2020_weather_data_ERA5.nc",
        "rail": (3.353, 90, 181),
        "body": (0.1015, 3.4036, 18.998, 2.1036, (73.316, 73.316, 0.15982)),
        "nose": (0.61, "ogive", 3.4036),
        "fins": (4, 0.152, 0.0762, 0.165, 0.3536, 0.0381),
        "tail": (0.127, 0.0775, 2.2036),
        "buttons": (1.9036, 1.4036),
        "motor": solid(
            CTI + "4895L1395-P.eng",
            3.433,
            (5, 1519.708, 0.015, 0.033, 0.12, 0.003),
            0.35,
            0.02475,
            (1.848, 0.35),
        ),
        "motor_position": 0.0126,
        # Published: 1/8 in G10 with sanded edges.
        "fin_thickness": 0.003175,
        "drag": 0.44,
        "record": ("NDRT_2020/ndrt_2020_flight_data.csv", 3, 4, 0.3048),
        "chutes": ((0.43781, "apogee", 1), (16.0523, 167.64, 1)),
        "official": 1316.7,
    },
    "Bella Lui": {
        "site": {
            "latitude": 47.213476,
            "longitude": 9.003336,
            "timezone": "UTC",
            "date": (2020, 2, 22, 13),
            "elevation": 407,
        },
        "weather": "bella_lui_weather_data_ERA5.nc",
        "rail": (4.2, 89, 45),
        "body": (0.078, 2.6776, 18.226, 0.0, (0.78267, 0.78267, 0.064244)),
        "nose": (0.242, "ogive", 1.542),
        "fins": (3, 0.28, 0.125, 0.2, -0.75, None),
        "tail": (0.05, 0.0675, -1.0856),
        "buttons": (0.1, -0.5),
        "motor": solid(
            "motors/aerotech/AeroTech_K828FJ.eng",
            2.43,
            (3, 782.4, 0.033147, 0.042799, 0.1524, 0.003),
            0.3,
            0.04445,
            (0.001, 0.3),
        ),
        "motor_position": -1.1356,
        "drag": 0.43,
        "record": ("EPFL_Bella_Lui/bella_lui_flight_data_filtered.csv", 2, 3, 1),
        "chutes": ((0.7854, "apogee", 1),),
        "official": 458.97,
    },
}
# Not simulated: Camoes (air brakes), Hedy (liquid engine without a published thrust
# time base), Valetudo (no log), Defiance (pre-flight weather only).


def table(path: Path, columns, scale=1.0):
    """Numeric columns, sorted by the first, with repeated abscissae removed."""
    rows = []
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        for line in csv.reader(handle):
            try:
                rows.append([float(line[column]) for column in columns])
            except (ValueError, IndexError):
                continue
    data = np.array([row for row in rows if np.isfinite(row).all()])
    data = data[np.argsort(data[:, 0], kind="stable")]
    data = data[np.r_[True, np.diff(data[:, 0]) > 0]]
    data[:, 1] *= scale
    return data


def thrust_curve(path: Path):
    if path.suffix == ".csv":
        data = table(path, (0, 1))
        data[:, 1] = np.maximum(data[:, 1], 0)  # load-cell offset after burnout
        rows = data[:: max(1, len(data) // 400)].tolist()
    else:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        lines = [s.split() for s in lines if s.strip() and not s.startswith(";")]
        # The first line of an .eng file describes the motor.
        rows = [[float(a), max(0.0, float(b))] for a, b, *_ in lines[1:]]
    if rows[0][0] > 0:
        rows.insert(0, [0.0, 0.0])
    unique = [rows[0]]
    unique.extend(b for a, b in zip(rows, rows[1:], strict=False) if b[0] > a[0])
    if unique[-1][1] > 0:
        unique.append([unique[-1][0] + 1e-3, 0.0])
    return unique


def configuration(flight, data: Path, drag, *, descend=False):
    radius, length, mass, center, inertia = flight["body"]
    nose, kind, tip = flight["nose"]
    count, root, end, span, station, sweep = flight["fins"]
    tail = flight.get("tail")
    surfaces = [
        {
            "surface_type": "nose",
            "length": nose,
            "kind": kind,
            "position": tip,
            "base_radius": radius,
            "rocket_radius": radius,
        },
        {
            "surface_type": "trapezoidal_fins",
            "n": count,
            "root_chord": root,
            "tip_chord": end,
            "span": span,
            "position": station,
            "sweep_length": sweep,
            "rocket_radius": radius,
        },
    ]
    sections = [(nose, kind), (length - nose, radius)]
    if tail:
        size, aft, front = tail
        surfaces.append(
            {
                "surface_type": "tail",
                "length": size,
                "top_radius": radius,
                "bottom_radius": aft,
                "position": front,
                "rocket_radius": radius,
            }
        )
        sections = [(nose, kind), (tip - nose - front, radius), (size, aft)]
        rest = length - (tip - front) - size
        if rest > 1e-3:
            sections.append((rest, aft))
    motor = dict(flight["motor"])
    motor["thrust_source"] = thrust_curve(data / motor["thrust_source"])
    rocket = {
        "radius": radius,
        "mass": mass,
        "inertia": inertia,
        "center_of_mass_without_motor": center,
        "motor_position": flight.get("motor_position", 0.0),
        "power_off_drag": 0.5,
        "power_on_drag": 0.5,
        "angle_of_attack_drag": "niskanen_v1",
        "rail_buttons": dict(
            zip(
                ("upper_button_position", "lower_button_position"),
                flight["buttons"],
                strict=True,
            )
        ),
        "parachutes": [
            {"name": f"P{i}", "cd_s": cd_s, "trigger": trigger, "lag": lag}
            for i, (cd_s, trigger, lag) in enumerate(flight.get("chutes", ()))
        ]
        if descend
        else [],
    }
    if drag == "team":
        curve = flight["drag"]
        if isinstance(curve, str):
            curve = table(data / "rockets" / curve, (0, 1)).tolist()
        rocket["power_off_drag"] = rocket["power_on_drag"] = curve
    else:
        model, assumed = drag
        thickness = flight.get("fin_thickness", assumed["thickness"])
        mount = tail[1] if tail and station < tail[2] - tail[0] else radius
        rocket["automatic_drag"] = geometry(
            model,
            radius,
            sections,
            (count, root, end, span, thickness, mount),
            assumed["ks"],
            assumed["section"],
            BUTTONS,
            sweep,
        ).model_dump() | {"nozzle_radius_m": motor["nozzle_radius"]}
    environment = {**flight["site"], "datum": "WGS84", "max_expected_height": 6000}
    if "air" in flight:
        pressure, warm = flight["air"]
        ground = flight["site"]["elevation"]
        heights = np.arange(ground, ground + 6001, 250.0)
        kelvin = (288.15 - 0.0065 * heights) * warm
        lapse = 0.0065 * warm
        environment |= {
            "atmosphere_type": "custom_atmosphere",
            "pressure": [
                (
                    float(z),
                    float(pressure * (t / kelvin[0]) ** (9.80665 / 287.05 / lapse)),
                )
                for z, t in zip(heights, kelvin, strict=True)
            ],
            "temperature": [
                (float(z), float(t)) for z, t in zip(heights, kelvin, strict=True)
            ],
        }
    else:
        environment |= {
            "atmosphere_type": "reanalysis",
            "atmosphere_file": str(data / "weather" / flight["weather"]),
            "atmosphere_dictionary": "ECMWF",
        }
    rail, inclination, heading = flight["rail"]
    tanks = []
    if "tank" in flight:
        amount, burn, tank_radius, height, position = flight["tank"]
        tanks = [
            {
                "name": "oxidizer",
                "position": position,
                "radius": tank_radius,
                "height": height,
                "flux_time": burn,
                "liquid": {"name": "N2O", "density": 960},
                "gas": {"name": "N2O gas", "density": 1.9277},
                "liquid_mass": [(0, amount), (burn, 1e-3)],
                "gas_mass": 1e-3,
            }
        ]
    payload = {
        "environment": environment,
        "motor": motor,
        "rocket": rocket,
        "surfaces": surfaces,
        "tanks": tanks,
        "flight": {
            "rail_length": rail,
            "inclination": inclination,
            "heading": heading,
            "terminate_on_apogee": not descend,
            "max_time": 900,
        },
    }
    return SimulationConfig.model_validate_json(json.dumps(payload))


def disperse(name, data: Path, trials: int):
    """The 90% apogee range from the recommended Monte Carlo inputs."""
    drag = ("transonic_v1", ASSUMED["nominal"])
    nominal = configuration(FLIGHTS[name], data, drag)
    payload = nominal.model_dump(mode="json")
    # Monte Carlo needs a frozen profile instead of the weather file.
    air = build_environment(nominal.environment)
    heights = [float(z) for z in np.arange(air.elevation, air.elevation + 6001, 100)]
    payload["environment"] |= {
        "atmosphere_type": "custom_atmosphere",
        "atmosphere_file": None,
        "atmosphere_dictionary": None,
    } | {
        key: [(z, float(source(z))) for z in heights]
        for key, source in (
            ("pressure", air.pressure),
            ("temperature", air.temperature),
            ("wind_u", air.wind_velocity_x),
            ("wind_v", air.wind_velocity_y),
        )
    }
    payload["flight"]["monte_carlo"] = {"samples": trials, "seed": 1, **SPREAD}
    config = SimulationConfig.model_validate_json(json.dumps(payload))
    report = run_monte_carlo(config, progress=lambda *_: None)
    return report.apogee_agl_m


def fly(name, data: Path, drag, descend=False):
    config = configuration(FLIGHTS[name], data, drag, descend=descend)
    rocket, environment = build_simulation(config)
    flight = run_simulation(rocket, environment, config.flight)
    summary = summarize_flight(flight, loads=False)
    mach = flight.mach_number
    # Log clocks start at different moments: count from 1% of the apogee instead.
    summary["apogee_time_s"] = Climb(flight).apogee_time
    summary["max_mach"] = float(np.max(np.asarray(mach.source)[:, 1]))
    return summary


def record(name, data: Path):
    """The climb as UARC imports it, without pressure spikes."""
    path, time, height, scale = FLIGHTS[name]["record"]
    rows = table(data / "rockets" / path, (time, height), scale)
    return climb_record(rows[:, 0], rows[:, 1], Path(path).name, "0" * 64)


def recovery_track(name, data: Path):
    case = FLIGHTS[name]
    path, time, lat, lon, *extra = case["gnss"]
    columns = (time, lat, lon, extra[0]) if extra else (time, lat, lon)
    track = table(data / "rockets" / path, columns)
    track = track[np.abs(track[:, 1]) > 1]
    fixes = relative_fixes(track[:, :3])
    if name == "Juno III":
        # Its barometer ends near apogee. GNSS records feet ASL.
        height = (track[:, 3] - track[0, 3]) * extra[1]
        return recovery_record(
            np.column_stack([track[:, 0], height]), fixes, reference="geometric"
        )
    path, time, height, scale = case["record"]
    return recovery_record(table(data / "rockets" / path, (time, height), scale), fixes)


def recovery_model(config, track):
    rocket, environment = build_simulation(config)
    flight = run_simulation(rocket, environment, config.flight)
    model = simulated_descent(flight, track.reference)
    if model is None or not model.landed:
        raise ValueError("Recovery assessment needs a complete simulated descent.")
    return model


def percent(value, reference):
    return round((value / reference - 1) * 100, 1)


def audit(name, data: Path, trials: int):
    warnings.filterwarnings("ignore")
    flight = FLIGHTS[name]
    official = flight["official"]
    row = {
        "rocket": name,
        "measured_apogee_m": official,
        "measured_apogee_time_s": round(record(name, data).apogee_time_s, 1),
    }
    cases = {key: ("transonic_v1", value) for key, value in ASSUMED.items()}
    if "drag" in flight:
        cases["team_drag"] = "team"
    cases["subsonic_v2"] = ("subsonic_v2", ASSUMED["nominal"])
    for key, drag in cases.items():
        try:
            result = fly(name, data, drag)
        except ValueError as error:
            if "supports Mach" not in str(error):
                raise
            row[key] = "stopped: outside the Mach range"
            continue
        reading = result["apogee_barometric_agl_m"]
        row[key] = {
            "apogee_m": round(result["apogee_agl_m"], 1),
            "altimeter_reading_m": round(reading, 1),
            "error_percent": percent(reading, official),
            "apogee_time_s": round(result["apogee_time_s"], 1),
            "max_mach": round(result["max_mach"], 2),
        }
    if trials:
        spread = disperse(name, data, trials)
        # Official heights are altimeter readings: convert them to true height.
        scale = row["nominal"]["apogee_m"] / row["nominal"]["altimeter_reading_m"]
        row["monte_carlo"] = {
            "range_90_percent_m": [round(spread.p05), round(spread.p95)],
            "measured_true_height_m": round(official * scale),
            "inside": bool(spread.p05 <= official * scale <= spread.p95),
        }
    # Prometheus uses a separate sounding in validate_recovery.py.
    if "gnss" in flight and "air" not in flight:
        config = configuration(flight, data, cases["nominal"], descend=True)
        track = recovery_track(name, data)
        report = assess_recovery(track, recovery_model(config, track))
        row["recovery"] = report.model_dump(
            mode="json", exclude={"bands", "updates", "stages"}
        )
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rocketpy", type=Path, required=True)
    parser.add_argument("--only", nargs="*", default=list(FLIGHTS))
    parser.add_argument("--trials", type=int, default=60)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = args.rocketpy.resolve() / "data"
    with ProcessPoolExecutor(5) as pool:
        rows = list(pool.map(partial(audit, data=data, trials=args.trials), args.only))
    summary = {}
    for key in ("nominal", "low", "high", "team_drag"):
        errors = [r[key]["error_percent"] for r in rows if isinstance(r.get(key), dict)]
        delays = [
            r[key]["apogee_time_s"] - r["measured_apogee_time_s"]
            for r in rows
            if isinstance(r.get(key), dict)
        ]
        if len(errors) > 1:
            summary[key] = {
                "flights": len(errors),
                "mean_error_percent": round(statistics.mean(errors), 1),
                "standard_deviation_percent": round(statistics.stdev(errors), 1),
                "largest_error_percent": max(errors, key=abs),
                "apogee_time_error_s": [
                    round(min(delays), 1),
                    round(statistics.mean(delays), 1),
                    round(max(delays), 1),
                ],
            }
    report = {
        "assumed_construction": ASSUMED,
        "monte_carlo_spread": SPREAD,
        "inside_90_percent_range": sum(
            row.get("monte_carlo", {}).get("inside", False) for row in rows
        ),
        "button_area_m2": round(BUTTONS / GUIDE_CD["rail_button"], 6),
        "summary": summary,
        "flights": rows,
    }
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
