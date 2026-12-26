"""Off-axis mass, per-solid material, joint and interference checks."""

import json
import subprocess
import sys
import unittest
from math import cos, pi, radians, sin
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from app.bridge import DesktopBridge
from app.design import compile_design, resolve_joints
from app.importers.stl import add_stl
from app.interference import check_assembly
from app.schemas import AssemblyCheck, JointConfig, RocketDesign
from app.schemas.design import (
    BodyTubeDesign,
    MassComponentDesign,
    SurfaceDesign,
)
from app.schemas.rocket import TailConfig
from app.simulation.engine import build_simulation, run_simulation

ROOT = Path(__file__).resolve().parents[2] / "examples"


def load():
    return RocketDesign.model_validate_json(
        (ROOT / "design.json").read_text(encoding="utf-8")
    )


def revalidate(design):
    return RocketDesign.model_validate_json(design.model_dump_json())


def part(design, name):
    return next(c for c in design.components if c.id == name)


def tensor(values):
    a, b, c, ab, ac, bc = values
    return np.array([[a, ab, ac], [ab, b, bc], [ac, bc, c]])


def shifted(mass, r):
    return mass * (r @ r * np.eye(3) - np.outer(r, r))


class OffAxisTests(unittest.TestCase):
    def test_airframe_tensor_matches_independent_parallel_axis_sum(self):
        design = load()
        _, before = compile_design(design)
        part(design, "payload").offset_m = (0.006, -0.004)
        cfg, report = compile_design(design)
        total = report["effective"]
        mass = total["mass_kg"]
        self.assertAlmostEqual(mass, before["effective"]["mass_kg"])
        positions, masses, local = [], [], []
        for c in report["components"]:
            offset = (0.006, -0.004) if c["id"] == "payload" else (0, 0)
            positions.append(np.array([*offset, c["center_of_mass_m"]]))
            masses.append(c["mass_kg"])
            local.append(tensor(c["inertia_kg_m2"]))
        center = np.average(positions, axis=0, weights=masses)
        expected = sum(
            i + shifted(m, p - center)
            for i, m, p in zip(local, masses, positions, strict=True)
        )
        np.testing.assert_allclose(total["center_of_mass_lateral_m"], center[:2])
        self.assertAlmostEqual(total["center_of_mass_m"], center[2])
        np.testing.assert_allclose(tensor(total["inertia_kg_m2"]), expected, atol=1e-12)
        np.testing.assert_allclose(cfg.rocket.center_of_mass_lateral_m, center[:2])

    def test_rocketpy_dry_tensor_includes_the_axial_motor(self):
        design = load()
        part(design, "payload").offset_m = (0.006, -0.004)
        cfg, report = compile_design(design)
        report = report["effective"]
        rocket, _ = build_simulation(cfg)
        motor = rocket.motor
        body = np.array(
            [*report["center_of_mass_lateral_m"], report["center_of_mass_m"]]
        )
        engine = np.array([0, 0, rocket.motor_center_of_dry_mass_position])
        total = report["mass_kg"] + motor.dry_mass
        center = (report["mass_kg"] * body + motor.dry_mass * engine) / total
        expected = (
            tensor(report["inertia_kg_m2"])
            + shifted(report["mass_kg"], body - center)
            + np.diag([motor.dry_I_11, motor.dry_I_22, motor.dry_I_33])
            + shifted(motor.dry_mass, engine - center)
        )
        actual = tensor(
            [
                getattr(rocket, f"dry_I_{k}")
                for k in ("11", "22", "33", "12", "13", "23")
            ]
        )
        np.testing.assert_allclose(actual, expected, atol=1e-10)
        self.assertAlmostEqual(rocket.cm_eccentricity_x, center[0])
        self.assertAlmostEqual(rocket.cm_eccentricity_y, center[1])

    def test_axial_design_is_unchanged_and_opposite_masses_cancel(self):
        design = load()
        cfg, report = compile_design(design)
        self.assertNotIn("center_of_mass_lateral_m", cfg.model_dump_json())
        self.assertNotIn("offset_m", design.model_dump_json())
        payload = part(design, "payload")
        payload.mass /= 2
        payload.offset_m = (0.01, 0)
        twin = payload.model_copy(update={"id": "twin", "offset_m": (-0.01, 0)})
        design.components.append(twin)
        cfg, paired = compile_design(revalidate(design))
        self.assertFalse(any(cfg.rocket.center_of_mass_lateral_m))
        # The pair adds m·d² about the roll axis without moving the CG.
        self.assertAlmostEqual(
            paired["effective"]["inertia_kg_m2"][2]
            - report["effective"]["inertia_kg_m2"][2],
            2 * payload.mass * 0.01**2,
        )

    def test_thrust_turns_the_nose_toward_the_heavy_side(self):
        rates = {}
        for x in (0.004, -0.004):
            design = load()
            design.environment.wind_u = design.environment.wind_v = 0
            design.flight.inclination = 90
            design.flight.max_time = 1.0
            part(design, "payload").offset_m = (x, 0)
            cfg, _ = compile_design(design)
            rocket, environment = build_simulation(cfg)
            flight = run_simulation(rocket, environment, cfg.flight)
            rates[x] = flight.w2(flight.out_of_rail_time + 0.05)
        # r = (-x, 0, -l), F = (0, 0, T): the moment about +y has the sign of x.
        self.assertGreater(rates[0.004], 0)
        self.assertLess(rates[-0.004], 0)
        self.assertAlmostEqual(rates[0.004] / -rates[-0.004], 1, places=2)


class SolidMaterialTests(unittest.TestCase):
    def setUp(self):
        self.design = load()
        block = add_stl(self.design, ROOT / "sample-block-mm.stl", "mm", "body_stock")
        block.position = 0.4
        block.solid.step_index = 1
        other = block.solid.model_copy(deep=True)
        other.step_index = 2
        other.vertices_m = [(x + 0.03, y, z) for x, y, z in other.vertices_m]
        block.other_solids = [other]
        self.block = block
        self.design.components.append(block)

    def report(self):
        _, report = compile_design(revalidate(self.design))
        return report["components"][-1]

    def test_dense_solid_moves_only_the_center_of_mass(self):
        plain = self.report()
        heavy = self.design.materials["body_stock"].model_copy(
            update={"density": 3 * self.design.materials["body_stock"].density}
        )
        self.design.materials["heavy"] = heavy
        self.block.other_solids[0].material = "heavy"
        mixed = self.report()
        self.assertAlmostEqual(mixed["mass_kg"], 0.0072 * 4)
        self.assertEqual(mixed["cad_centroid_m"], plain["cad_centroid_m"])
        self.assertEqual(mixed["outline_z_radius_m"], plain["outline_z_radius_m"])
        # Solids sit at x = ±15 mm around the volume centroid with masses 1:3.
        np.testing.assert_allclose(
            mixed["center_of_mass_lateral_m"], [0.0075, 0], atol=1e-12
        )
        self.assertAlmostEqual(
            mixed["inertia_kg_m2"][1],
            4 * 7.8e-7 + 0.0072 * (0.0225**2 + 3 * 0.0075**2),
        )

    def test_unknown_or_surface_material_is_rejected(self):
        for name in ("missing", None):
            if name is None:
                name = "sheet"
                self.design.materials[name] = self.design.materials[
                    "body_stock"
                ].model_copy(update={"density_type": "surface"})
            self.block.solid.material = name
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValidationError, "솔리드 재질"),
            ):
                revalidate(self.design)


class JointTests(unittest.TestCase):
    def setUp(self):
        self.design = load()

    def join(self, *joints):
        self.design.joints = [JointConfig(**j) for j in joints]
        self.design = revalidate(self.design)
        return compile_design(self.design)

    def test_chain_follows_an_edited_parent_and_matches_direct_positions(self):
        # Child listed before its parent; both stored positions are stale.
        joints = (
            dict(
                component_id="recovery",
                target_id="payload",
                gap_m=0.01,
                offset_m=(0.002, 0),
            ),
            dict(
                component_id="payload",
                target_id="body",
                anchor="fore",
                target_anchor="fore",
                gap_m=-0.12,
            ),
        )
        cfg, report = self.join(*joints)
        poses = {p["component_id"]: p for p in report["joints"]}
        self.assertAlmostEqual(poses["payload"]["position_m"], 0.6 - 0.12 - 0.075)
        self.assertAlmostEqual(poses["recovery"]["position_m"], 0.48 + 0.01 + 0.04)
        direct = self.design.model_copy(deep=True)
        direct.joints = []
        for name, pose in poses.items():
            part(direct, name).position = pose["position_m"]
            part(direct, name).offset_m = pose["offset_m"]
        expected, _ = compile_design(revalidate(direct))
        self.assertEqual(cfg, expected)
        part(self.design, "body").length = 0.65
        _, moved = compile_design(self.design)
        self.assertAlmostEqual(
            moved["joints"][0]["position_m"] - report["joints"][0]["position_m"], 0.05
        )
        resolved, _ = resolve_joints(self.design)
        self.assertEqual(resolve_joints(resolved), (resolved, []))

    def test_revolute_turns_offset_and_cad_orientation(self):
        block = add_stl(self.design, ROOT / "sample-block-mm.stl", "mm", "body_stock")
        self.design.components.append(block)
        _, report = self.join(
            dict(
                component_id=block.id,
                target_id="payload",
                joint_type="revolute",
                offset_m=(0.02, 0),
                angle_deg=30,
                angle_limits_deg=(-45, 45),
            )
        )
        pose = report["joints"][0]
        np.testing.assert_allclose(
            pose["offset_m"], [0.02 * cos(radians(30)), 0.02 * sin(radians(30))]
        )
        np.testing.assert_allclose(pose["rotation_deg"], [0, 0, 30])
        cad = report["components"][-1]
        self.assertAlmostEqual(min(z for z, _ in cad["outline_z_radius_m"]), 0.475)

    def test_invalid_joints_are_rejected(self):
        base = dict(component_id="payload", target_id="body")
        for joints, reason in [
            ([dict(base, target_id="nothing")], "없는 부품"),
            ([base, dict(base, target_id="nose")], "하나만"),
            ([base, dict(component_id="body", target_id="payload")], "순환"),
            ([dict(component_id="nose", target_id="body", angle_deg=5)], "축 방향"),
            ([dict(base, joint_type="slider")], "이동 범위"),
            (
                [dict(base, joint_type="slider", gap_m=0.2, gap_limits_m=(0, 0.1))],
                "허용 범위",
            ),
        ]:
            with (
                self.subTest(reason=reason),
                self.assertRaisesRegex(ValidationError, reason),
            ):
                self.join(*joints)


class InterferenceTests(unittest.TestCase):
    def pairs(self, design):
        found = check_assembly(revalidate(design)).interferences
        return {(i.first.component_id, i.second.component_id): i for i in found}

    def test_example_overlap_has_the_analytic_volume(self):
        # payload 0.325–0.475 m (r 15 mm) and recovery 0.46–0.54 m (r 20 mm).
        found = self.pairs(load())
        self.assertEqual(set(found), {("payload", "recovery")})
        hit = found["payload", "recovery"]
        self.assertAlmostEqual(
            hit.volume_m3 / (pi * 0.01495**2 * 0.0149), 1, delta=0.005
        )
        np.testing.assert_allclose(hit.axial_range_m, (0.46005, 0.47495))

    def test_touching_parts_and_the_tolerance_boundary(self):
        design = load()
        recovery = part(design, "recovery")
        for start, expected in ((0.475, 0), (0.47495, 0), (0.4748, 1)):
            recovery.position = start + recovery.packed_length / 2
            with self.subTest(start=start):
                self.assertEqual(len(self.pairs(design)), expected)
        # 25 mm tube with a 1 mm wall: a 24 mm payload is a slip fit.
        recovery.position = 0.55
        part(design, "payload").radius = 0.024
        self.assertFalse(self.pairs(design))
        part(design, "payload").radius = 0.0245
        self.assertEqual(set(self.pairs(design)), {("body", "payload")})

    def test_off_axis_part_fin_and_containment(self):
        design = load()
        part(design, "recovery").position = 0.55
        payload = part(design, "payload")
        payload.offset_m = (0.012, 0)
        self.assertEqual(set(self.pairs(design)), {("body", "payload")})
        payload.offset_m = (0, 0)
        inside = MassComponentDesign(
            id="ballast", name="b", mass=0.01, position=0.4, radius=0.004, length=0.02
        )
        outside = inside.model_copy(
            update={"id": "camera", "position": 0.1, "offset_m": (0.045, 0)}
        )
        point = inside.model_copy(update={"id": "point", "radius": 0, "length": 0})
        design.components += [inside, outside, point]
        found = self.pairs(design)
        self.assertEqual(set(found), {("payload", "ballast"), ("fins", "camera")})
        self.assertAlmostEqual(
            found["payload", "ballast"].volume_m3 / (pi * 0.004**2 * 0.02),
            1,
            delta=0.04,
        )
        self.assertEqual(check_assembly(design).skipped_components, ["point"])

    def test_cad_solids_inside_one_rigid_group_are_checked(self):
        design = load()
        part(design, "recovery").position = 0.55
        design.components.remove(part(design, "payload"))
        block = add_stl(design, ROOT / "sample-block-mm.stl", "mm", "body_stock")
        block.position = 0.4
        block.solid.step_index = 1
        other = block.solid.model_copy(deep=True)
        other.step_index = 2
        block.other_solids = [other]
        design.components.append(block)
        source = block.solid.vertices_m
        for shift, expected in ((0.02, 0), (0.015, 1)):
            other.vertices_m = [(x + shift, y, z) for x, y, z in source]
            hits = check_assembly(revalidate(design)).interferences
            with self.subTest(shift=shift):
                self.assertEqual(len(hits), expected)
        self.assertEqual((hits[0].first.step_index, hits[0].second.step_index), (1, 2))
        self.assertAlmostEqual(hits[0].volume_m3 / (0.0049 * 0.0099 * 0.0299), 1)

    def test_joints_and_transitions_are_placed_before_checking(self):
        design = load()
        design.components = [
            BodyTubeDesign(
                id="body",
                name="b",
                position=0.1,
                length=0.4,
                outer_radius=0.025,
                thickness=0.001,
                material="body_stock",
            ),
            SurfaceDesign(
                id="tail",
                name="t",
                thickness=0.001,
                material="body_stock",
                surface=TailConfig(
                    surface_type="tail",
                    position=0.3,
                    length=0.1,
                    top_radius=0.025,
                    bottom_radius=0.018,
                    rocket_radius=0.025,
                ),
            ),
        ]
        design.motor = None
        self.assertEqual(set(self.pairs(design)), {("body", "tail")})
        design.joints = [
            JointConfig(
                component_id="tail",
                target_id="body",
                anchor="fore",
                target_anchor="aft",
            )
        ]
        self.assertFalse(self.pairs(design))

    def test_bridge_and_cli_return_the_same_report(self):
        text = (ROOT / "design.json").read_text(encoding="utf-8")
        data = DesktopBridge().check_assembly(text)
        self.assertEqual(
            AssemblyCheck.model_validate_json(json.dumps(data)), check_assembly(load())
        )
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.cli",
                "check-assembly",
                str(ROOT / "design.json"),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), data)
        with self.assertRaisesRegex(ValueError, "허용값"):
            check_assembly(load(), tolerance_m=0)


if __name__ == "__main__":
    unittest.main()
