"""Analytical and end-to-end verification of multi-stage flight and tether tension."""

import csv
import io
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from pydantic import ValidationError
from test_design import compile_payload, design_payload
from test_jobs import wait_for

from app.bridge import DesktopBridge
from app.schemas import (
    CompiledStageConfig,
    EnvironmentConfig,
    FlightConfig,
    MonteCarloDraw,
    MonteCarloReport,
    RocketConfig,
    RocketDesign,
    SeparationConfig,
    SimulationConfig,
    StageTetherConfig,
)
from app.simulation import multistage
from app.simulation.engine import (
    build_simulation,
    run_simulation,
    summarize_flight,
)
from app.simulation.jobs import JobManager
from app.simulation.monte_carlo import (
    landing_region,
    run_monte_carlo,
    sample_inputs,
)
from app.simulation.multistage import (
    _ActiveTether,
    _detect_earliest_step_event,
    run_multistage_simulation,
)
from app.stability import stability_report
from app.storage_telemetry import (
    export_csv_file,
    validate_csv_source,
    write_csv_stream,
)


def two_stage_design_payload(*, tethered: bool = False, upper_motor: bool = True):
    """Build a complete, hermetic 2-stage parametric RocketDesign JSON dict."""
    payload = design_payload()
    payload["stages"] = [
        {
            "id": "stage_1",
            "name": "1단 부스터",
            "separation": {
                "trigger": "burnout",
                "trigger_value": 0.0,
                "delay_s": 0.2,
                "impulse_n_s": 4.0,
                **(
                    {
                        "tether": {
                            "length_m": 4.0,
                            "stiffness_n_m": 6000.0,
                            "damping_ratio": 0.18,
                            "lower_attachment_m": 0.45,
                            "upper_attachment_m": 0.45,
                            "breaking_tension_n": 8000.0,
                            "rupture_on_exceed": True,
                        }
                    }
                    if tethered
                    else {}
                ),
            },
        },
        {
            "id": "stage_2",
            "name": "2단 상단",
            "ignition_delay_s": 0.3,
            **(
                {
                    "motor": {
                        "motor_type": "generic",
                        "thrust_source": [[0, 0], [0.05, 85], [0.95, 85], [1.0, 0]],
                        "burn_time": 1.0,
                        "nozzle_radius": 0.01,
                        "chamber_radius": 0.018,
                        "chamber_height": 0.12,
                        "chamber_position": 0.06,
                        "propellant_initial_mass": 0.08,
                        "dry_mass": 0.10,
                        "dry_inertia": [0.0005, 0.0005, 0.00005],
                        "center_of_dry_mass_position": 0.06,
                    },
                    "motor_position": 0.45,
                }
                if upper_motor
                else {}
            ),
        },
    ]
    # Aerodynamically stable 2-stage geometry: booster (0..0.45 m) + sustainer (0.45..1.00 m + nose to 1.20 m).
    lower_tube = json.loads(json.dumps(payload["components"][0]))
    upper_tube = json.loads(json.dumps(payload["components"][0]))
    lower_tube.update(
        id="booster_tube",
        name="1단 동체",
        position=0.0,
        length=0.45,
        stage_id="stage_1",
    )
    upper_tube.update(
        id="sustainer_tube",
        name="2단 동체",
        position=0.45,
        length=0.55,
        stage_id="stage_2",
    )

    nose = json.loads(json.dumps(payload["components"][1]))
    nose["stage_id"] = "stage_2"
    nose["surface"]["position"] = 1.20

    lower_fins = json.loads(json.dumps(payload["components"][2]))
    lower_fins["stage_id"] = "stage_1"
    lower_fins["surface"].update(position=0.14, span=0.075)

    upper_fins = json.loads(json.dumps(payload["components"][2]))
    upper_fins.update(id="upper_fins", name="2단 핀", stage_id="stage_2")
    upper_fins["surface"].update(
        position=0.57,
        root_chord=0.10,
        tip_chord=0.04,
        span=0.055,
        sweep_length=0.03,
    )

    others = []
    for comp in payload["components"][3:]:
        item = json.loads(json.dumps(comp))
        item["stage_id"] = "stage_2"
        if "position" in item:
            item["position"] = max(0.88, item["position"] + 0.40)
        if "attachment_position" in item:
            item["attachment_position"] = 0.85
        others.append(item)

    payload["components"] = [
        lower_tube,
        lower_fins,
        upper_tube,
        upper_fins,
        nose,
        *others,
    ]
    return payload


class MultiStagePhysicsTests(unittest.TestCase):
    def test_untethered_separation_conserves_momentum_and_matches_ballistic_analytic(
        self,
    ):
        """Zero-drag separation impulse shifts each body velocity by ±J/m and conserves momentum."""
        g = 9.81
        m1, m2 = 1.8, 1.2
        impulse = 5.4
        t_sep = 0.2
        z0, vz0 = 300.0, 40.0
        env = EnvironmentConfig(latitude=90, longitude=0, elevation=100, gravity=g)
        r1 = RocketConfig(
            radius=0.03,
            mass=m1,
            inertia=(0.08, 0.08, 0.003),
            power_off_drag=0,
            power_on_drag=0,
            center_of_mass_without_motor=0.2,
        )
        r2 = RocketConfig(
            radius=0.03,
            mass=m2,
            inertia=(0.05, 0.05, 0.002),
            power_off_drag=0,
            power_on_drag=0,
            center_of_mass_without_motor=0.7,
        )
        r_full = RocketConfig(
            radius=0.03,
            mass=m1 + m2,
            inertia=(0.28, 0.28, 0.005),
            power_off_drag=0,
            power_on_drag=0,
            center_of_mass_without_motor=(m1 * 0.2 + m2 * 0.7) / (m1 + m2),
        )
        cfg = SimulationConfig(
            environment=env,
            motor=None,
            rocket=r_full,
            flight=FlightConfig(
                rail_length=1.0,
                inclination=90,
                heading=0,
                max_time=3.0,
                max_time_step=0.05,
                rtol=1e-9,
                atol=1e-9,
                initial_solution=(0, 0, 0, z0, 0, 0, vz0, 1, 0, 0, 0, 0, 0, 0),
            ),
            stages=[
                CompiledStageConfig(
                    id="s1",
                    name="1단",
                    rocket=r1,
                    separation=SeparationConfig(
                        trigger="time",
                        trigger_value=t_sep,
                        delay_s=0.0,
                        impulse_n_s=impulse,
                    ),
                ),
                CompiledStageConfig(id="s2", name="2단", rocket=r2),
            ],
        )
        result = run_multistage_simulation(cfg)
        _, _, track1 = result.stage_tracks[0]
        _, _, track2 = result.stage_tracks[1]

        # At t_end = 3.0 s, verify exact analytical vertical velocities and momentum conservation.
        vz_at_sep = vz0 - g * t_sep
        dt_post = 3.0 - t_sep
        expected_vz1 = vz_at_sep - impulse / m1 - g * dt_post
        expected_vz2 = vz_at_sep + impulse / m2 - g * dt_post
        self.assertAlmostEqual(float(track1[-1, 6]), expected_vz1, places=5)
        self.assertAlmostEqual(float(track2[-1, 6]), expected_vz2, places=5)
        total_p = m1 * float(track1[-1, 6]) + m2 * float(track2[-1, 6])
        self.assertAlmostEqual(total_p, (m1 + m2) * (vz0 - g * 3.0), places=5)

        # Verify zero position jump across separation on primary trajectory.
        diffs = np.abs(np.diff(result.solution[:, 3]))
        dts = np.diff(result.solution[:, 0])
        coincident = dts <= 1e-8
        if np.any(coincident):
            self.assertTrue(np.all(diffs[coincident] < 1e-7))

    def test_tether_snatch_tension_matches_closed_form_harmonic_oscillator_and_rupture(
        self,
    ):
        """Undamped and ruptured Kelvin-Voigt snatch loads match closed-form analytical solutions."""
        g = 9.81
        m1, m2 = 2.0, 1.0
        mu = (m1 * m2) / (m1 + m2)
        k = 9600.0
        length_m = 3.6
        impulse = 4.8
        t_sep = 0.1
        v_rel = impulse / mu  # 7.2 m/s
        t_taut_exact = t_sep + length_m / v_rel  # 0.6 s
        t_max_exact = impulse * math.sqrt(k / mu)  # 4.8 * 120 = 576 N

        env = EnvironmentConfig(latitude=90, longitude=0, elevation=100, gravity=g)
        r1 = RocketConfig(
            radius=0.03,
            mass=m1,
            inertia=(0.1, 0.1, 0.004),
            power_off_drag=0,
            power_on_drag=0,
            center_of_mass_without_motor=0.3,
        )
        r2 = RocketConfig(
            radius=0.03,
            mass=m2,
            inertia=(0.05, 0.05, 0.002),
            power_off_drag=0,
            power_on_drag=0,
            center_of_mass_without_motor=0.7,
        )
        r_full = RocketConfig(
            radius=0.03,
            mass=m1 + m2,
            inertia=(0.25, 0.25, 0.006),
            power_off_drag=0,
            power_on_drag=0,
            center_of_mass_without_motor=(m1 * 0.3 + m2 * 0.7) / (m1 + m2),
        )

        # Case A: Intact undamped elastic rebound.
        tether_intact = StageTetherConfig(
            length_m=length_m,
            stiffness_n_m=k,
            damping_ratio=0.0,
            lower_attachment_m=0.5,
            upper_attachment_m=0.5,
            breaking_tension_n=1000.0,
            rupture_on_exceed=True,
        )
        cfg = SimulationConfig(
            environment=env,
            motor=None,
            rocket=r_full,
            flight=FlightConfig(
                rail_length=1.0,
                inclination=90,
                heading=0,
                max_time=1.0,
                rtol=1e-8,
                atol=1e-8,
                initial_solution=(0, 0, 0, 250, 0, 0, 25, 1, 0, 0, 0, 0, 0, 0),
            ),
            stages=[
                CompiledStageConfig(
                    id="s1",
                    name="1단",
                    rocket=r1,
                    separation=SeparationConfig(
                        trigger="time",
                        trigger_value=t_sep,
                        impulse_n_s=impulse,
                        tether=tether_intact,
                    ),
                ),
                CompiledStageConfig(id="s2", name="2단", rocket=r2),
            ],
        )
        res = run_multistage_simulation(cfg)
        ts = res.summary["tethers"][0]
        self.assertFalse(ts["ruptured"])
        self.assertAlmostEqual(ts["first_taut_time_s"], t_taut_exact, places=5)
        self.assertAlmostEqual(
            ts["max_tension_n"], t_max_exact, delta=t_max_exact * 0.003
        )
        self.assertAlmostEqual(
            ts["max_elongation_m"], t_max_exact / k, delta=(t_max_exact / k) * 0.003
        )
        self.assertAlmostEqual(ts["total_impulse_n_s"], 2.0 * impulse, delta=0.03)
        self.assertAlmostEqual(
            ts["safety_factor"], 1000.0 / ts["max_tension_n"], places=3
        )

        # Case B: Breaking strength below peak snatch load severs the tether cleanly.
        break_limit = 350.0
        tether_break = tether_intact.model_copy(
            update={"breaking_tension_n": break_limit}
        )
        cfg_break = cfg.model_copy(
            update={
                "stages": [
                    cfg.stages[0].model_copy(
                        update={
                            "separation": cfg.stages[0].separation.model_copy(
                                update={"tether": tether_break}
                            )
                        }
                    ),
                    cfg.stages[1],
                ]
            }
        )
        res_break = run_multistage_simulation(cfg_break)
        ts_b = res_break.summary["tethers"][0]
        self.assertTrue(ts_b["ruptured"])
        self.assertIsNotNone(ts_b["rupture_time_s"])
        self.assertAlmostEqual(ts_b["max_tension_n"], break_limit, delta=1.0)
        # After rupture, tension remains zero and bodies keep separating past length_m.
        _, _, _, _, arr_b = res_break.tether_tracks[0]
        post_rows = arr_b[arr_b[:, 0] > ts_b["rupture_time_s"] + 1e-4]
        self.assertTrue(len(post_rows) > 0)
        np.testing.assert_allclose(post_rows[:, 1], 0.0, atol=1e-9)
        self.assertGreater(float(post_rows[-1, 2]), length_m + 1.0)

    def test_powered_two_stage_and_tilt_gate_inhibit(self):
        """Upper-stage ignition boosts apogee; max_ignition_tilt_deg blocks unsafe tilted ignition."""
        powered_payload = two_stage_design_payload(tethered=False, upper_motor=True)
        unpowered_payload = two_stage_design_payload(tethered=False, upper_motor=False)

        cfg_pow, report_pow = compile_payload(powered_payload)
        cfg_unpow, _ = compile_payload(unpowered_payload)
        self.assertEqual(len(report_pow["stages"]), 2)

        stab = stability_report(cfg_pow)
        self.assertEqual(len(stab.stages), 2)
        self.assertIsNotNone(stab.stages[1].center_of_pressure_m)

        res_pow = run_multistage_simulation(cfg_pow)
        res_unpow = run_multistage_simulation(cfg_unpow)
        self.assertGreater(
            res_pow.summary["apogee_agl_m"], res_unpow.summary["apogee_agl_m"] + 150.0
        )
        self.assertTrue(res_pow.summary["stages"][0]["landed"])
        self.assertTrue(res_pow.summary["stages"][1]["landed"])
        self.assertFalse(res_pow.summary["stages"][1]["ignition_inhibited"])

        # Launch inclined at 55° (35° from vertical) with a strict 15° max_ignition_tilt_deg gate:
        tilted_payload = two_stage_design_payload(tethered=False, upper_motor=True)
        tilted_payload["flight"]["inclination"] = 55.0
        tilted_payload["stages"][1]["max_ignition_tilt_deg"] = 15.0
        cfg_tilted, _ = compile_payload(tilted_payload)
        res_tilted = run_multistage_simulation(cfg_tilted)
        self.assertTrue(res_tilted.summary["stages"][1]["ignition_inhibited"])
        self.assertIsNone(res_tilted.summary["stages"][1]["ignition_time_s"])

    def test_tethered_apogee_recovery_separation_and_worker_persistence_csv(self):
        """Competition recovery: apogee separation with shock cord + parachute snatch through worker & bridge."""
        payload = two_stage_design_payload(tethered=True, upper_motor=False)
        payload["stages"][0]["separation"].update(
            trigger="apogee",
            delay_s=0.0,
            impulse_n_s=3.5,
        )
        # Validate JSON round-trip contract of RocketDesign and SimulationConfig.
        design = RocketDesign.model_validate_json(json.dumps(payload))
        self.assertEqual(
            design.model_dump_json(),
            RocketDesign.model_validate_json(
                design.model_dump_json()
            ).model_dump_json(),
        )
        compiled, _ = compile_payload(payload)
        self.assertEqual(
            compiled.model_dump_json(),
            SimulationConfig.model_validate_json(
                compiled.model_dump_json()
            ).model_dump_json(),
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with JobManager(root / "data") as manager:
                bridge = DesktopBridge(manager)
                self.assertEqual(
                    bridge.get_result_schema("multistage_telemetry")["type"],
                    "object",
                )
                preview = bridge.preview_design(json.dumps(payload))
                self.assertEqual(len(preview["mass_properties"]["stages"]), 2)
                submitted = bridge.submit_design(json.dumps(payload))
                run_id = submitted["run_id"]
                record = wait_for(manager, run_id, timeout=45)
                self.assertEqual(record["state"], "succeeded", record.get("error"))

                summary = bridge.get_summary(run_id)
                self.assertEqual(len(summary["stages"]), 2)
                self.assertEqual(len(summary["tethers"]), 1)
                self.assertGreater(summary["tethers"][0]["max_tension_n"], 0.0)

                multi_tel = bridge.get_multistage_telemetry(run_id, 500)
                self.assertEqual(len(multi_tel["stages"]), 2)
                self.assertEqual(len(multi_tel["tethers"]), 1)
                # Extrema-preserving decimation must retain the exact peak tension sample.
                decimated_peak = max(row[1] for row in multi_tel["tethers"][0]["data"])
                self.assertAlmostEqual(
                    decimated_peak, summary["tethers"][0]["max_tension_n"], places=6
                )

                run_dir = root / "data" / "runs" / run_id
                tether_csv = root / "tethers.csv"
                stage_csv = root / "stages.csv"
                validate_csv_source(summary, "tethers")
                validate_csv_source(summary, "stages")
                export_csv_file(
                    run_dir, tether_csv, "tethers", summary, link_fn=os.replace
                )
                export_csv_file(
                    run_dir, stage_csv, "stages", summary, link_fn=os.replace
                )
                tether_rows = list(
                    csv.DictReader(io.StringIO(tether_csv.read_text("utf-8")))
                )
                stage_rows = list(
                    csv.DictReader(io.StringIO(stage_csv.read_text("utf-8")))
                )
                self.assertGreater(len(tether_rows), 10)
                self.assertGreater(len(stage_rows), 20)
                self.assertIn("tension_n", tether_rows[0])
                self.assertIn("stage_id", stage_rows[0])
                with self.assertRaises(ValueError):
                    validate_csv_source({"stages": [], "tethers": []}, "tethers")
                with self.assertRaises(ValueError):
                    validate_csv_source({"stages": [], "tethers": []}, "stages")

    def recovery_payload(self, *, trigger, delay_s=0.0, value=0.0, low, top, **options):
        """Two stages with one parachute each; the booster's parachute comes first."""
        payload = two_stage_design_payload(**options)
        payload["stages"][0]["separation"].update(
            trigger=trigger, trigger_value=value, delay_s=delay_s, impulse_n_s=3.5
        )
        chute = next(
            c for c in payload["components"] if c["component_type"] == "parachute"
        )
        booster_chute = json.loads(json.dumps(chute))
        booster_chute.update(
            id="low",
            name="low",
            stage_id="stage_1",
            position=0.2,
            attachment_position=0.2,
        )
        booster_chute["deployment"].update(name="low", trigger=low[0], lag=low[1])
        chute["deployment"].update(name="top", trigger=top[0], lag=top[1])
        payload["components"].insert(0, booster_chute)
        payload["environment"].update(
            wind_u=2.0, wind_v=-1.0, atmosphere_type="custom_atmosphere"
        )
        return payload

    def test_unseparated_stack_flies_like_the_same_single_stage_rocket(self):
        """Ascent, dual canopies, wind and the timed pad wind match the main engine."""
        payload = self.recovery_payload(
            trigger="time",
            value=9000.0,
            low=("apogee", 0.4),
            top=(30.0, 0.2),
            upper_motor=False,
        )
        payload["environment"]["pad_wind"] = {
            "east_m_s": 3.0,
            "north_m_s": 0.5,
            "change_east_m_s": 4.0,
            "change_duration_s": 5.0,
        }
        single = json.loads(json.dumps(payload))
        single.pop("stages")
        for component in single["components"]:
            component.pop("stage_id")
        config, _ = compile_payload(single)
        rocket, environment = build_simulation(config)
        expected = summarize_flight(run_simulation(rocket, environment, config.flight))
        actual = run_multistage_simulation(compile_payload(payload)[0]).summary

        self.assertIsNone(actual["stages"][0]["separation_time_s"])
        self.assertEqual(len(expected["parachute_events"]), 2)
        for key, tolerance in (
            ("rail_exit_speed_m_s", 1e-6),
            ("max_speed_m_s", 0.02),
            ("apogee_time_s", 1e-2),
            ("apogee_agl_m", 0.2),
            ("impact_speed_m_s", 0.02),
        ):
            self.assertAlmostEqual(actual[key], expected[key], delta=tolerance, msg=key)
        # RocketPy polls triggers at 100 Hz, and heights refer to different dry CGs.
        self.assertAlmostEqual(actual["end_time_s"], expected["end_time_s"], delta=0.1)
        self.assertAlmostEqual(actual["impact_x_m"], expected["impact_x_m"], delta=0.5)
        self.assertAlmostEqual(actual["impact_y_m"], expected["impact_y_m"], delta=0.5)

    def test_canopies_follow_their_stage_through_a_delayed_separation(self):
        """Simultaneous, already open and still inflating canopies all survive."""
        for lag in (0.0, 2.0):
            with self.subTest(top_lag=lag):
                payload = self.recovery_payload(
                    trigger="apogee",
                    delay_s=1.0,
                    low=("apogee", 0.0),
                    top=("apogee", lag),
                    upper_motor=False,
                )
                stages = run_multistage_simulation(compile_payload(payload)[0]).summary[
                    "stages"
                ]
                for stage, name, delay in zip(
                    stages, ("low", "top"), (0.0, lag), strict=True
                ):
                    (event,) = stage["parachute_events"]
                    self.assertEqual(event["name"], name)
                    self.assertAlmostEqual(
                        event["trigger_time_s"], stage["separation_time_s"] - 1.0
                    )
                    self.assertAlmostEqual(
                        event["open_time_s"] - event["trigger_time_s"], delay
                    )
                    self.assertLess(stage["impact_speed_m_s"], 10.0)

    def test_altitude_triggers_above_the_apogee_fire_at_the_apogee(self):
        payload = self.recovery_payload(
            trigger="altitude_descent",
            value=5000.0,
            low=(4000.0, 0.5),
            top=(4000.0, 0.5),
            upper_motor=False,
        )
        stages = run_multistage_simulation(compile_payload(payload)[0]).summary[
            "stages"
        ]
        for stage in stages:
            self.assertTrue(stage["separated"])
            self.assertAlmostEqual(
                stage["parachute_events"][0]["trigger_time_s"],
                stage["separation_time_s"],
            )
            self.assertLess(stage["impact_speed_m_s"], 10.0)

    def test_unlit_motor_is_carried_to_the_ground(self):
        payload = self.recovery_payload(
            trigger="burnout",
            delay_s=0.2,
            low=("apogee", 0.0),
            top=("apogee", 0.0),
        )
        payload["stages"][1]["max_ignition_tilt_deg"] = 0.001
        config, _ = compile_payload(payload)
        result = run_multistage_simulation(config)
        upper = result.summary["stages"][1]
        self.assertTrue(upper["ignition_inhibited"])
        mass = config.stages[1].rocket.mass + 0.10 + 0.08
        self.assertAlmostEqual(upper["final_mass_kg"], mass, places=6)
        environment = result.environment
        ground = environment.elevation
        terminal = math.sqrt(
            2
            * mass
            * environment.gravity(ground)
            / (environment.density(ground) * config.rocket.parachutes[1].cd_s)
        )
        self.assertAlmostEqual(-result.solution[-1, 6], terminal, delta=0.05)

    def test_failed_parachute_belongs_to_the_right_stage_and_landing_is_the_last_row(
        self,
    ):
        payload = self.recovery_payload(
            trigger="burnout",
            delay_s=0.2,
            low=("apogee", 0.0),
            top=("apogee", 0.0),
            upper_motor=False,
        )
        payload["flight"]["monte_carlo"] = {"samples": 2, "seed": 3}
        config, _ = compile_payload(payload)
        self.assertEqual([s.parachute_indices for s in config.stages], [[0], [1]])
        draw = next(iter(sample_inputs(config.flight.monte_carlo, parachutes=2)))
        for failed in (1, 2):
            result = run_multistage_simulation(
                config, draw=draw.model_copy(update={"unopened_parachutes": [failed]})
            )
            stages = result.summary["stages"]
            opened = [bool(s["parachute_events"]) for s in stages]
            self.assertEqual(opened, [failed != 1, failed != 2])
            # The first body to land keeps its touchdown as the final sample.
            for stage, (_, _, track) in zip(stages, result.stage_tracks, strict=True):
                self.assertAlmostEqual(
                    np.linalg.norm(track[-1, 4:7]), stage["impact_speed_m_s"]
                )
                self.assertAlmostEqual(
                    track[-1, 3], result.environment.elevation, places=5
                )

    def test_stiff_cord_always_carries_load_beyond_its_length(self):
        """Every catch after a rebound counts, and an instant overload breaks the cord."""
        payload = self.recovery_payload(
            trigger="apogee",
            low=(60.0, 0.0),
            top=("apogee", 1.0),
            upper_motor=False,
            tethered=True,
        )
        motor = payload["motor"]
        motor["thrust_source"] = [[t, 3 * f] for t, f in motor["thrust_source"]]
        payload["flight"]["max_time"] = 16.0
        cord = payload["stages"][0]["separation"]["tether"]
        cord["stiffness_n_m"] = 25000.0
        result = run_multistage_simulation(compile_payload(payload)[0])
        tether = result.summary["tethers"][0]
        self.assertFalse(tether["ruptured"])
        self.assertLess(tether["max_elongation_m"], 0.1)
        samples = result.tether_tracks[0][4]
        parting = (samples[:, 3] > 1e-6) & (samples[:, 4] > 0)
        self.assertGreater(np.count_nonzero(parting), 10)
        self.assertGreater(samples[parting, 1].min(), 0.0)

        cord.update(damping_ratio=2.0, breaking_tension_n=50.0)
        payload["flight"]["max_time"] = 11.0
        result = run_multistage_simulation(compile_payload(payload)[0])
        tether = result.summary["tethers"][0]
        self.assertTrue(tether["ruptured"])
        self.assertAlmostEqual(
            tether["rupture_time_s"], tether["first_taut_time_s"], places=5
        )
        self.assertLess(tether["max_elongation_m"], 0.01)

    def test_cord_catches_when_a_step_starts_just_past_its_length(self):
        """After a slack event the bodies may already be a rounding error too far apart."""
        rocket = SimpleNamespace(
            _csys=1,
            cm_eccentricity_x=0.0,
            cm_eccentricity_y=0.0,
            center_of_dry_mass_position=0.0,
        )

        def body(index):
            return SimpleNamespace(
                stage_indices=(index,),
                rocket=rocket,
                landed=False,
                active_canopy=object(),
                apogee_time_s=0.0,
                separation=None,
                pending_parachutes=[],
                effective_inertia_mass=lambda time, z: 1.0,
            )

        cord = StageTetherConfig(
            length_m=2.0,
            stiffness_n_m=1000.0,
            lower_attachment_m=0.0,
            upper_attachment_m=0.0,
        )
        tether = _ActiveTether(0, 0, 1, "cord", cord, taut_event_count=1)

        def state(time):
            low, up = np.zeros(13), np.zeros(13)
            low[6] = up[6] = 1.0
            low[2], up[2], up[5] = 100.0, 102.0 + 1e-8 + 3.0 * time, 3.0
            return np.concatenate([low, up])

        def check(kind, start, stop, state=state):
            event = _detect_earliest_step_event(
                t_old=start,
                t_step=stop,
                y_old=state(start),
                y_step=state(stop),
                make_interp=lambda: state,
                bodies=[body(0), body(1)],
                tethers=[tether],
                environment=SimpleNamespace(elevation=0.0),
                ground=None,
            )
            self.assertIsNotNone(event)
            self.assertEqual(event[1], kind)
            self.assertAlmostEqual(event[0], start, places=7)

        check("taut", 0.0, 0.01)
        check("taut", 0.5, 0.501)

        # The step may equally start a rounding error short of the free length.
        def short(time):
            value = state(time)
            value[15] -= 1e-8 + 1e-13
            return value

        check("taut", 0.0, 0.01, short)
        tether.is_taut = True
        cord.damping_ratio, cord.breaking_tension_n = 2.0, 50.0
        check("rupture", 0.0, 0.01, short)

    def test_separation_keeps_the_measured_mass_center_and_inertia(self):
        """Stages of a weighed rocket add up to the stack at any time, for 2 or 3 stages."""

        def about_origin(rocket, clock):
            mass = float(rocket.total_mass.get_value_opt(clock))
            center = float(rocket.center_of_mass.get_value_opt(clock))
            dry = float(rocket.center_of_dry_mass_position)
            tensor = rocket.get_inertia_tensor_at_time(clock)
            own = tensor[0][0] - mass * (center - dry) ** 2
            return np.array([mass, mass * center, own + mass * center**2, tensor[2][2]])

        make_helper = multistage._make_helper
        for overrides in (
            {},
            {"mass": 2.0},
            {"mass": 2.0, "center_of_mass": 0.75, "inertia": [0.25, 0.25, 0.003]},
        ):
            for stages in (2, 3):
                payload = two_stage_design_payload()
                payload["overrides"] = overrides
                if stages == 3:
                    payload["stages"][1]["separation"] = {"trigger": "burnout"}
                    payload["stages"].append({"id": "stage_3", "name": "3단"})
                    for part in payload["components"][4:]:
                        part["stage_id"] = "stage_3"
                config = compile_payload(payload)[0]
                bodies = []

                def record(rocket, *args, bodies=bodies):
                    bodies.append(rocket)
                    return make_helper(rocket, *args)

                with patch.object(multistage, "_make_helper", record):
                    summary = run_multistage_simulation(config).summary
                time = summary["stages"][0]["separation_time_s"]
                stack, lower, upper = bodies[:3]
                np.testing.assert_allclose(
                    about_origin(lower, time) + about_origin(upper, -1.0),
                    about_origin(stack, time),
                    rtol=1e-9,
                )
                if stages == 3:
                    middle, top = bodies[3:5]
                    np.testing.assert_allclose(
                        about_origin(middle, 5.0) + about_origin(top, -1.0),
                        about_origin(upper, 5.0),
                        rtol=1e-9,
                    )

    def test_measured_inertia_that_cannot_be_split_is_reported(self):
        payload = two_stage_design_payload()
        payload["overrides"] = {"inertia": [0.01, 0.01, 0.003]}
        config, report = compile_payload(payload)
        self.assertTrue(any("too small for stages" in n for n in report["notes"]))
        self.assertAlmostEqual(
            sum(stage.rocket.mass for stage in config.stages), config.rocket.mass
        )

    def test_monte_carlo_reports_where_every_stage_lands(self):
        """Each stage's statistics equal separate runs of the same draws; CSV keeps them."""
        payload = two_stage_design_payload(upper_motor=False)
        payload["flight"]["max_time"] = 400
        payload["flight"]["monte_carlo"] = {
            "samples": 3,
            "seed": 5,
            "wind_east_std_m_s": 2.0,
            "wind_north_std_m_s": 1.0,
            "mass_std_pct": 2.0,
        }
        config, _ = compile_payload(payload)
        report = run_monte_carlo(config, progress=lambda *_: None)
        self.assertEqual([s.order for s in report.stages], [1, 2])
        for index, stage in enumerate(report.stages):
            points = []
            for trial in report.trials:
                np.random.seed(trial.recovery_seed)
                draw = MonteCarloDraw(
                    **trial.model_dump(include=set(MonteCarloDraw.model_fields))
                )
                own = run_multistage_simulation(config, draw=draw).summary["stages"]
                points.append((own[index]["impact_x_m"], own[index]["impact_y_m"]))
                self.assertEqual(points[-1], trial.stage_impacts_m[index])
            self.assertEqual(stage.impact_x_m.count, 3)
            self.assertAlmostEqual(
                stage.impact_x_m.mean, float(np.mean([x for x, _ in points]))
            )
            self.assertEqual(stage.landing_region, landing_region(points))
        self.assertEqual(report.landing_region, report.stages[-1].landing_region)
        self.assertNotEqual(report.landing_region, report.stages[0].landing_region)
        self.assertEqual(
            MonteCarloReport.model_validate_json(report.model_dump_json()), report
        )
        stream = io.StringIO()
        write_csv_stream(
            Path(),
            "monte_carlo",
            {"monte_carlo": report.model_dump(mode="json")},
            stream,
        )
        rows = list(csv.DictReader(io.StringIO(stream.getvalue())))
        self.assertEqual(
            float(rows[2]["stage_1_impact_x_m"]), report.trials[2].stage_impacts_m[0][0]
        )

    def test_schema_rejects_invalid_multistage_and_tether_configurations(self):
        """Strict validation rejects impossible tether slack, missing stage assignments, and invalid triggers."""
        base = two_stage_design_payload(tethered=True, upper_motor=False)

        # 1. Tether shorter than assembled distance between attachment points.
        short_tether = json.loads(json.dumps(base))
        short_tether["stages"][0]["separation"]["tether"].update(
            lower_attachment_m=0.1, upper_attachment_m=0.9, length_m=0.5
        )
        with self.assertRaises(ValidationError):
            RocketDesign.model_validate_json(json.dumps(short_tether))

        # 2. Unassigned component in a multi-stage design.
        unassigned = json.loads(json.dumps(base))
        unassigned["components"][0].pop("stage_id")
        with self.assertRaises(ValidationError):
            RocketDesign.model_validate_json(json.dumps(unassigned))

        # 3. Stage with burnout trigger when that stage has no motor.
        no_motor_burnout = json.loads(json.dumps(base))
        no_motor_burnout["motor"] = None
        with self.assertRaises(ValidationError):
            RocketDesign.model_validate_json(json.dumps(no_motor_burnout))

        # 4. Single stage list (< 2 stages).
        one_stage = json.loads(json.dumps(base))
        one_stage["stages"] = [one_stage["stages"][1]]
        for comp in one_stage["components"]:
            comp["stage_id"] = "stage_2"
        with self.assertRaises(ValidationError):
            RocketDesign.model_validate_json(json.dumps(one_stage))


if __name__ == "__main__":
    unittest.main()
