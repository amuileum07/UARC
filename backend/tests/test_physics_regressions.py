"""Cases that once gave a wrong flight without an error."""

import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from rocketpy.mathutils.vector_matrix import Matrix, Vector
from test_design import compile_payload, design_payload
from test_importers import FIXTURE, import_options
from test_staging import two_stage_design_payload

from app.design import compile_design
from app.importers.openrocket import import_openrocket
from app.schemas import (
    EnvironmentConfig,
    FlightConfig,
    NoseConeConfig,
    RocketDesign,
    TailConfig,
)
from app.simulation.calibration import Climb
from app.simulation.engine import SENSOR_TYPES, _flow_directed_drag, build_surface
from app.simulation.multistage import run_multistage_simulation
from app.stability import stability_report
from app.terrain import GroundSurface


def charged(payload, friction):
    """A small charge behind a joint that holds ``friction`` newtons."""
    payload["stages"][0]["separation"].update(
        delay_s=0.05,
        charge={
            "charge_mass_g": 0.001,
            "bay_diameter_m": 0.046,
            "bay_length_m": 0.1,
            "stroke_m": 0.05,
            "shear_pins": 0,
            "friction_n": friction,
        },
    )
    return payload


def with_environment(config, **changes):
    environment = config.environment.model_dump(mode="json") | changes
    return config.model_copy(
        update={
            "environment": EnvironmentConfig.model_validate_json(
                json.dumps(environment)
            )
        }
    )


class StagingTests(unittest.TestCase):
    def test_drag_on_a_closed_joint_does_not_count_the_open_interstage(self):
        payload = charged(two_stage_design_payload(), 20)
        payload["motor"].update(
            thrust_source=[[0, 0], [0.05, 300], [0.95, 300], [1.0, 0]], burn_time=1.0
        )
        result = run_multistage_simulation(compile_payload(payload)[0])
        separation = result.summary["separations"][0]
        # The blunt faces inside the joint once added about 8 N here.
        self.assertLess(abs(separation["pull_n"]), 5)

    def test_a_parachute_at_the_height_of_a_failed_separation_opens_on_the_stack(self):
        payload = charged(two_stage_design_payload(), 5000)
        payload["stages"][0]["separation"].update(
            trigger="altitude_descent", trigger_value=30.0, delay_s=0.0
        )
        for part in payload["components"]:
            if part["component_type"] == "parachute":
                part["deployment"]["trigger"] = 30.0
        result = run_multistage_simulation(compile_payload(payload)[0])
        stages = result.summary["stages"]
        self.assertFalse(stages[0]["separated"])
        self.assertEqual(sum(len(s["parachute_events"]) for s in stages), 1)
        for _, _, track in result.stage_tracks:
            self.assertGreater(track[-1, 6], -12)  # Free fall would reach -24 m/s.

    def test_weather_that_starts_at_the_pad_covers_the_lower_stage(self):
        config = compile_payload(two_stage_design_payload())[0]
        site = config.environment
        ground = site.elevation
        levels = [
            {
                "altitude_m": ground + height,
                "pressure_pa": 99900 * math.exp(-height / 8400),
                "temperature_k": 288 - 0.0065 * height,
                "wind_u_m_s": 1.0,
                "wind_v_m_s": 0.0,
            }
            for height in (0, 500, 2000, 5000)
        ]
        profile = {
            "request": {
                "latitude": site.latitude,
                "longitude": site.longitude,
                "elevation": ground,
                "elevation_reference": "EGM96",
                "date": "2026-01-01T00:00:00Z",
                "timezone": "UTC",
                "model": "gfs_seamless",
            },
            "retrieved_at": "2026-01-01T00:00:00Z",
            "grid_latitude": site.latitude,
            "grid_longitude": site.longitude,
            "response_sha256": "0" * 64,
            "levels": levels,
        }
        config = with_environment(
            config,
            atmosphere_type="custom_atmosphere",
            weather_profile=profile,
            date=[2026, 1, 1, 0],
            timezone="UTC",
            elevation_reference="EGM96",
        )
        self.assertGreater(
            run_multistage_simulation(config).summary["apogee_agl_m"], 100
        )

    def test_a_climbing_stage_stops_at_a_hillside(self):
        payload = two_stage_design_payload()
        payload["motor"].update(
            thrust_source=[[0, 0], [0.05, 300], [0.95, 300], [1.0, 0]], burn_time=1.0
        )
        config = compile_payload(payload)[0]
        base, half = config.environment.elevation, 0.01
        heights = [
            [base - 0.001 if i <= 6 else base + 1.5 * (i - 6) * half / 6 * 111195] * 2
            for i in range(13)
        ]
        config = with_environment(
            config,
            latitude=0.0,
            longitude=0.0,
            datum="WGS84",
            elevation_reference="EGM96",
            terrain_mode="terrain",
            gravity=9.81,
            terrain={
                "south": 0.0016 - half,
                "north": 0.0016 + half,
                "west": -half,
                "east": half,
                "heights": heights,
                "reference": "EGM96",
                "source": "synthetic slope",
                "source_resolution_m": 90,
                "sampling_distance_m": 100,
            },
        )
        config = config.model_copy(
            update={
                "flight": config.flight.model_copy(
                    update={"inclination": 40.0, "heading": 0.0, "max_time": 12.0}
                )
            }
        )
        result = run_multistage_simulation(config)
        ground = GroundSurface(config.environment)
        for stage, (_, _, track) in zip(
            result.summary["stages"], result.stage_tracks, strict=True
        ):
            self.assertTrue(stage["landed"])
            gap = track[-1, 3] - ground.at(track[-1, 1], track[-1, 2])
            self.assertAlmostEqual(gap, 0, delta=0.5)

    def test_solid_propulsion_equations_become_the_standard_ones(self):
        flight = FlightConfig.model_validate(
            {
                "rail_length": 2.0,
                "inclination": 85.0,
                "heading": 0.0,
                "equations_of_motion": "solid_propulsion",
            }
        )
        self.assertEqual(flight.equations_of_motion, "standard")


class AirframeTests(unittest.TestCase):
    def test_the_margin_does_not_depend_on_the_axis_direction(self):
        config = compile_payload(design_payload())[0]
        margin = stability_report(config).minimum_margin_calibers
        rocket = config.rocket
        mirrored = config.model_copy(
            update={
                "rocket": rocket.model_copy(
                    update={
                        "coordinate_system_orientation": "nose_to_tail",
                        "center_of_mass_without_motor": (
                            -rocket.center_of_mass_without_motor
                        ),
                        "motor_position": -rocket.motor_position,
                    }
                ),
                "surfaces": [
                    s.model_copy(update={"position": -s.position})
                    for s in config.surfaces
                ],
            }
        )
        self.assertAlmostEqual(
            stability_report(mirrored).minimum_margin_calibers, margin, places=6
        )

    def test_surfaces_that_rocketpy_cannot_build(self):
        for kind, extra in (("ogive", {}), ("haack", {"haack_c": 0.1})):
            nose = NoseConeConfig(
                position=1.0, length=0.2, kind=kind, rocket_radius=0.03, **extra
            )
            self.assertAlmostEqual(build_surface(nose).base_radius, 0.03)
        tail = TailConfig(
            position=0.1,
            length=0.1,
            top_radius=0.03,
            bottom_radius=0.03,
            rocket_radius=0.03,
        )
        with self.assertRaisesRegex(ValueError, "반지름이 같습니다"):
            build_surface(tail)

    def test_reversed_flow_turns_drag_once(self):
        from rocketpy import Function

        names = ["alpha", "beta", "mach", "reynolds", "p", "q", "r"]
        unsigned = lambda a, b, m, re, p, q, r: 0.5  # noqa: E731
        signed = lambda a, b, m, re, p, q, r: 0.5 * np.sign(np.cos(a))  # noqa: E731
        for source in (unsigned, signed):
            drag = _flow_directed_drag(Function(source, inputs=names, outputs="cd"))
            self.assertAlmostEqual(drag(0, 0, 0.3, 1e6, 0, 0, 0), 0.5)
            self.assertAlmostEqual(drag(math.pi, 0, 0.3, 1e6, 0, 0, 0), -0.5)


class SensorTests(unittest.TestCase):
    def test_an_accelerometer_turns_the_rotation_terms_only_once(self):
        # Lying on its side and spinning about its own axis. The sensor sits off the
        # axis, so it feels the centripetal acceleration along its own x axis.
        half = math.sqrt(0.5)
        quaternion, spin, arm = (half, 0.0, half, 0.0), 10.0, 0.05
        state = np.array([0, 0, 100, 0, 0, 0, *quaternion, 0, 0, spin], dtype=float)
        sensor = SENSOR_TYPES["accelerometer"](sampling_rate=100)
        sensor.measure(
            0.0,
            u=state,
            u_dot=np.zeros(13),
            relative_position=Vector([arm, 0, 0]),
            environment=SimpleNamespace(
                gravity=SimpleNamespace(get_value_opt=lambda z: 9.81)
            ),
        )
        np.testing.assert_allclose(
            sensor.measurement, (-(spin**2) * arm, 0, 0), atol=1e-9
        )
        # The attitude really differs from the identity.
        turned = Matrix.transformation(quaternion) @ Vector([1, 0, 0])
        self.assertLess(abs(turned[0]), 1e-9)


class CalibrationTests(unittest.TestCase):
    def test_the_simulated_climb_falls_after_its_apogee(self):
        climb = Climb.__new__(Climb)
        climb.times, climb.heights = np.array([0.0, 10.0]), np.array([0.0, 490.0])
        climb.apogee_time = 10.0
        self.assertAlmostEqual(float(climb.at(5.0)), 245)
        self.assertAlmostEqual(float(climb.at(12.0)), 490 - 2 * 9.80665)


class ImportTests(unittest.TestCase):
    def convert(self, xml):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rocket.ork"
            path.write_text(xml)
            return import_openrocket(path, import_options())

    def test_a_motor_mount_inside_the_body_keeps_automatic_drag(self):
        mount = (
            "<innertube><name>Mount</name><length>0.2</length>"
            '<axialoffset method="bottom">0</axialoffset>'
            "<outerradius>0.015</outerradius><thickness>0.001</thickness>"
            '<material type="bulk" density="1200">Synthetic</material></innertube>'
        )
        from app.aerodynamics import outer_tubes

        xml = FIXTURE.read_text()
        drags = []
        for text in (
            xml,
            xml.replace("<trapezoidfinset>", mount + "<trapezoidfinset>"),
        ):
            data = self.convert(text).design.model_dump(mode="json")
            data |= {"automatic_drag": {"model": "subsonic_v2"}}
            data |= {"power_off_drag": 0.5, "power_on_drag": 0.5}
            design = RocketDesign.model_validate_json(json.dumps(data))
            self.assertEqual(len(outer_tubes(design.components)), 1)
            drag = compile_design(design)[0].rocket.automatic_drag
            drags.append([s.wetted_area_m2 for s in drag.surfaces])
        self.assertEqual(*drags)

    def test_solid_transitions_spill_holes_and_automatic_cd(self):
        xml = FIXTURE.read_text()
        transition = (
            "<transition><length>0.1</length><foreradius>0.025</foreradius>"
            "<aftradius>0.015</aftradius><filled>true</filled>"
            '<material type="bulk" density="1000">Synthetic</material></transition>'
        )
        end = xml.index("</bodytube>") + len("</bodytube>")
        design = self.convert(xml[:end] + transition + xml[end:]).design
        solid = compile_design(design)[1]["components"][-1]["mass_kg"]
        volume = math.pi * 0.1 / 3 * (0.025**2 + 0.025 * 0.015 + 0.015**2)
        self.assertAlmostEqual(solid, 1000 * volume, places=6)
        hole = xml.replace(
            "<diameter>0.6</diameter>",
            "<diameter>0.6</diameter><spillholediameter>0.1</spillholediameter>",
        )
        self.assertTrue(any("spill" in w for w in self.convert(hole).warnings))
        with self.assertRaisesRegex(ValueError, "Cd must be explicit"):
            self.convert(xml.replace("<cd>1.4</cd>", "<cd>auto 1.4</cd>"))


if __name__ == "__main__":
    unittest.main()
