"""Offline contact, held-out replay, canopy, weather and joint landing checks."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
from test_calibration import altimeter, rocket_config, with_record
from test_jobs import wait_for

from app.importers.flight_record import (
    climb_record,
    read_flight_record,
    recovery_record,
    relative_fixes,
)
from app.schemas import (
    FlightSummary,
    MonteCarloReport,
    SimulationConfig,
)
from app.schemas.recovery import MAX_SAMPLES, RecoveryReport
from app.schemas.simulation import INSTRUMENT_COLUMNS
from app.simulation.engine import (
    build_simulation,
    flight_instruments,
    run_simulation,
    sample_parachutes,
    summarize_flight,
)
from app.simulation.jobs import JobManager
from app.simulation.monte_carlo import landing_region, run_monte_carlo, sample_inputs
from app.simulation.recovery import (
    MEMORY_M,
    MEMORY_S,
    Descent,
    Stage,
    _steady,
    assess_recovery,
    score_updates,
    simulated_descent,
    update_descent,
)


def nominal():
    # Uniform 10 m/s sink, 2 m/s east, second chute at 500 m.
    t = np.arange(121.0)
    return Descent(
        np.column_stack([1200 - 10 * t, t, 2 * t, 0 * t])[::-1],
        (Stage("drogue", 0.0, 0.0, 1.0), Stage("main", 69.0, 70.0, 4.0)),
        10.0,
        True,
    )


def observations(end=123.0, *, rate=10.0, shift=0.0):
    time = np.arange(0, end + 0.01, 0.25)
    height = np.maximum(0.0, 1200 - rate * time)
    east = 2 * np.minimum(time, 1200 / rate) + 30 + shift * (time > 90)
    north = np.sin(time) * 0.1
    return recovery_record(
        np.column_stack([time, height]), np.column_stack([time, east, north])
    )


class RecoveryTests(unittest.TestCase):
    def test_worker_saves_recovery_separately_from_climb_fit(self):
        config = rocket_config()
        t, h = altimeter(config, 1.0, 1.0)
        record = climb_record(t, h, "tracked.csv", "1" * 64)
        record.recovery = recovery_record(
            np.column_stack([t, h]), np.column_stack([t, 2 * t, t])
        )
        with tempfile.TemporaryDirectory() as root, JobManager(Path(root)) as jobs:
            run = jobs.submit(with_record(config, record))["run_id"]
            self.assertEqual(wait_for(jobs, run, timeout=120)["state"], "succeeded")
            result = FlightSummary.model_validate(jobs.get_summary(run))
        self.assertIsNotNone(result.flight_fit)
        self.assertEqual(result.recovery.status, "partial")
        self.assertIsNone(result.recovery.landing_error_m)

    def test_contact_needs_near_ground_stationary_window(self):
        result = assess_recovery(observations(), nominal())
        self.assertEqual(result.status, "touchdown_inferred")
        self.assertAlmostEqual(result.landing_error_m, 30.0, places=2)
        self.assertIsNone(result.same_height_error_m)
        self.assertEqual(
            result, RecoveryReport.model_validate(result.model_dump(mode="json"))
        )
        for end in (60.0, 119.0, 120.25):
            partial = assess_recovery(observations(end), nominal())
            self.assertEqual(partial.status, "partial")
            self.assertIsNone(partial.landing_error_m)
            self.assertIsNotNone(partial.same_height_error_m)
        self.assertAlmostEqual(
            assess_recovery(observations(60.0), nominal()).latest_landing_xy_m[0], 270.0
        )
        self.assertIsNone(
            assess_recovery(observations(), nominal(), ground_m=None).landing_error_m
        )
        self.assertIsNone(
            assess_recovery(
                observations(), replace(nominal(), landed=False)
            ).landing_error_m
        )

    def test_gaps_outliers_and_missing_observations(self):
        record = observations()
        record.fixes = [
            (t, x + (500 if t == 22 else 0), y)
            for t, x, y in record.fixes
            if t < 45 or t > 60
        ]
        report = assess_recovery(record, nominal())
        self.assertEqual(report.gaps, 1)
        self.assertEqual(report.rejected_fixes, 1)
        self.assertIsNone(
            next(b for b in report.bands if b.lower_m == 700).position_error_m
        )
        record.fixes = []
        result = assess_recovery(record, nominal())
        self.assertEqual(result.status, "no_fix")
        self.assertIsNone(result.landing_error_m)
        self.assertTrue(result.stages)

    def test_pressure_spikes_do_not_change_the_result(self):
        clean = assess_recovery(observations(), nominal())
        # One low reading, one above the real apogee, and 0.75 s of bad readings.
        for times, error in (((15,), -900), ((40,), 700), ((30, 30.25, 30.5), -150)):
            record = observations()
            record.heights = [(t, h + error * (t in times)) for t, h in record.heights]
            report = assess_recovery(record, nominal())
            self.assertEqual(report.bands, clean.bands)
            self.assertEqual(report.stages, clean.stages)
            self.assertEqual(report.updates, clean.updates)

        # Smaller ones pass the forecast's check but not the sink speed's.
        record = observations()
        record.heights = [
            (t, h - 45 * (t in (12, 26, 41, 55, 80, 101))) for t, h in record.heights
        ]
        for stage, area in zip(
            assess_recovery(record, nominal()).stages, (1, 4), strict=True
        ):
            self.assertAlmostEqual(stage.estimated_cd_s_m2, area, delta=0.02 * area)

    def test_updates_end_at_the_terrain_contact(self):
        flat = assess_recovery(observations(), nominal())
        level = replace(nominal(), ground=lambda east, north: 0.0)
        for a, b in zip(
            assess_recovery(observations(), level).updates, flat.updates, strict=True
        ):
            np.testing.assert_allclose(a.predicted_xy_m, b.predicted_xy_m, atol=0.01)
            self.assertAlmostEqual(
                a.position_only_error_m, b.position_only_error_m, places=2
            )

        # 10 m/s sink and 2 m/s east. The fix at t = 60 s is 50 m east of the
        # simulation: (170, 0) at 600 m. Hand-computed contacts for each ground.
        fixes = np.column_stack(
            [np.arange(61.0), 1200 - 10 * np.arange(61.0), 50 + 2 * np.arange(61.0)]
        )
        fixes = np.column_stack([fixes, 0 * fixes[:, 0]])
        for ground, height in (
            (lambda x, y: 100.0, 100.0),
            (lambda x, y: -200.0, -200.0),
            (lambda x, y: 0.5 * x, 0.5 * 290 / 1.1),
            (lambda x, y: -0.5 * x, -0.5 * 290 / 0.9),
        ):
            path = update_descent(replace(nominal(), ground=ground), fixes).path
            self.assertAlmostEqual(path[0, 0], height, places=6)
            self.assertAlmostEqual(path[0, 1], 170 + (600 - height) / 5, places=6)

    def test_forecast_outside_the_terrain_data_is_reported(self):
        def ground(east, north):
            if east > 200:
                raise ValueError("outside")
            return 0.0

        report = assess_recovery(
            observations(60.0), replace(nominal(), ground=ground), ground_m=0.0
        )
        self.assertTrue(report.outside_terrain)
        self.assertIsNone(report.latest_landing_xy_m)
        self.assertFalse(report.updates)
        self.assertFalse(assess_recovery(observations(), nominal()).outside_terrain)

    def test_noise_outages_and_fast_falls_are_not_spikes(self):
        t = np.arange(0, 60, 0.2)
        # Free fall towards 180 m/s with the swing seen in real drogue descents.
        fall = 6000 - 180 * (t - 18 * (1 - np.exp(-t / 18)))
        for heights in (fall, fall + 20 * np.sin(5 * t)):
            rows = np.column_stack([t, heights])
            self.assertEqual(len(_steady(rows)), len(rows))
            outage = rows[(t < 2) | (t > 25)]
            self.assertEqual(len(_steady(outage)), len(outage))

    def test_frozen_and_elevated_endpoints_do_not_count(self):
        record = observations()
        record.fixes = [
            (t, x, y) if t < 70 else (t, 170.0, 0.0) for t, x, y in record.fixes
        ]
        result = assess_recovery(record, nominal())
        self.assertGreater(result.rejected_fixes, 0)
        self.assertIsNone(result.landing_error_m)
        record = observations()
        record.heights = [(t, h + 120.0) for t, h in record.heights]
        self.assertIsNone(assess_recovery(record, nominal()).landing_error_m)
        self.assertIsNotNone(
            assess_recovery(record, nominal(), ground_m=120.0).landing_error_m
        )

    def test_updated_prediction_does_not_see_subsequent_drift(self):
        first = assess_recovery(observations(), nominal())
        shifted = assess_recovery(observations(shift=10.0), nominal())
        self.assertEqual(len(first.updates), 2)
        for a, b in zip(first.updates, shifted.updates, strict=True):
            self.assertEqual(a.predicted_xy_m, b.predicted_xy_m)
            self.assertGreater(b.updated_error_m, a.updated_error_m + 9)

    def test_canopy_time_and_mass_are_separate_from_drift(self):
        record = observations(end=244.0, rate=5.0)
        record.descent_mass_kg = 5.0
        record.triggers = {"main": 138.0}
        record.openings = {"main": 140.0}
        result = assess_recovery(record, nominal())
        self.assertEqual([s.estimated_cd_s_m2 for s in result.stages], [2.0, 8.0])
        self.assertEqual(result.stages[1].measured_open_s, 140.0)
        self.assertEqual(result.stages[1].open_s, 70.0)
        self.assertEqual(result.stages[0].observed_sink_m_s, 5.0)
        self.assertEqual(result.stages[0].nominal_mae_s, 10.0)
        self.assertEqual(result.stages[0].scaled_mae_s, 0.0)
        self.assertAlmostEqual(result.updates[0].sink_time_factor, 2.0)
        # The other canopy does not inherit the drogue time factor.
        self.assertEqual(result.updates[1].sink_time_factor, 1.0)

    def test_short_or_disconnected_window_uses_position_only(self):
        prefix = np.array([[0.0, 1050.0, 0.0, 0.0], [10.0, 950.0, 1.0, 3.0]])
        prediction = update_descent(nominal(), prefix)
        self.assertEqual(prediction.residual, (0.0, 0.0))
        self.assertEqual(prediction.time_factor, 1.0)
        self.assertEqual(tuple(prediction.path[0, 1:]), (191.0, 3.0))
        self.assertIsNone(
            update_descent(nominal(), np.array([[2.0, 1300.0, 1.0, 3.0]]))
        )

    def test_post_open_drift_fades_from_fix_and_resets_sink_time(self):
        # Descend at half the simulated speed, west against an easterly track.
        t = np.arange(121.0)
        prefix = np.column_stack([t, 1200 - 5 * t, -2 * t, t])
        forecast = update_descent(nominal(), prefix)
        self.assertEqual(forecast.time_factor, 2.0)
        self.assertIsNotNone(forecast.reset_path)
        before = forecast.path[:, 0] >= 500
        np.testing.assert_array_equal(
            forecast.path[before], forecast.reset_path[before]
        )
        after = forecast.path[~before]
        opening = forecast.path[before][0, 1:]
        # 100 m to the next opening takes 20 s. The next 20 m takes 2 s,
        # with drift evaluated halfway into that step, 110 m below the fix.
        expected = np.array([-2.0, 1.0]) * 2 * np.exp(-21 / MEMORY_S - 110 / MEMORY_M)
        np.testing.assert_allclose(after[-1, 1:] - opening, expected)
        self.assertLess(abs(after[0, 1] - after[1, 1]), abs(expected[0]))
        self.assertAlmostEqual(forecast.reset_path[0, 1], opening[0] + 100)

    def test_post_open_drift_needs_consistent_evidence_and_conflicting_layer(self):
        model = nominal()
        t = np.arange(61.0)
        west = np.column_stack([t, 1200 - 10 * t, -2 * t, 0 * t])
        self.assertIsNotNone(update_descent(model, west).reset_path)
        gap = west[(t < 35) | (t > 40)]
        reversal = west.copy()
        reversal[:, 2:] = np.column_stack([0 * t, np.abs(t - 45)])
        matching = west.copy()
        matching[:, 2] *= -1
        for rows in (west[-30:], west[:34], gap, reversal, matching):
            self.assertIsNone(update_descent(model, rows).reset_path)
        # Keep a forecast wind reversal that matches the observed westward drift.
        shear = model.path.copy()
        shear[:, 2] -= 4 * np.maximum(0, shear[:, 1] - 70)
        self.assertIsNone(update_descent(replace(model, path=shear), west).reset_path)
        self.assertIsNone(
            update_descent(replace(model, stages=model.stages[:1]), west).reset_path
        )

    def test_post_open_estimate_ages_through_transition_and_expires(self):
        t = np.arange(86.0)
        fixes = np.column_stack([t, 1200 - 10 * t, -2 * t, 0 * t])
        recent = fixes[:74].copy()
        pred = update_descent(nominal(), recent)
        self.assertIsNotNone(pred.reset_path)
        # Last stable estimate at t=69. At t=73 it is already 4 s / 40 m old.
        first_step = pred.path[-2, 1] - pred.path[-1, 1]
        self.assertAlmostEqual(first_step, -4 * np.exp(-5 / MEMORY_S - 50 / MEMORY_M))
        self.assertIsNone(update_descent(nominal(), fixes).reset_path)
        gap = np.vstack([recent[:70], recent[-1]])
        self.assertIsNone(update_descent(nominal(), gap).reset_path)
        recent[70:, 2] += 20 * np.arange(1, 5)
        self.assertIsNone(update_descent(nominal(), recent).reset_path)

    def test_post_open_correction_is_causal_and_only_scored_below_opening(self):
        t = np.arange(121.0)
        fixes = np.column_stack([t, 1200 - 10 * t, -2 * t, 0 * t])

        def replay(data):
            return score_updates(
                nominal(), data, 0, data[-1, 2:], data[-1, 1], gates=(600.0,)
            )[0]

        self.assertIsNone(replay(fixes[:71]).stage_reset_error_m)
        first = replay(fixes)
        self.assertLess(first.updated_error_m, first.stage_reset_error_m)
        fixes[61:, 2] += 4 * (t[61:] - 60)
        second = replay(fixes)
        self.assertEqual(first.predicted_xy_m, second.predicted_xy_m)
        self.assertGreater(second.updated_error_m, second.stage_reset_error_m)
        record = observations(end=60)
        record.fixes = [(t, -x, y) for t, x, y in record.fixes]
        self.assertTrue(assess_recovery(record, nominal()).latest_uses_post_open_drift)

    def test_long_logs_keep_the_flight(self):
        # An hour at 20 Hz: 25 min on the pad, then the flight, then the ground.
        t = np.arange(-1500, 2100, 0.05)
        up = np.clip(t, 0, 14)
        height = np.where(t < 14, 200 * up - 7 * up**2, 1428 - 10 * (t - 14))
        height = np.maximum(height, 0)
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "long.csv"
            file.write_text(
                "time_s,altitude_m,east_m,north_m\n"
                + "".join(
                    f"{a:.2f},{h:.0f},{min(max(a, 0), 157):.0f},0\n"
                    for a, h in zip(t, height, strict=True)
                ),
                encoding="utf-8",
            )
            record = read_flight_record(file)
        self.assertEqual(record.observations, len(t))
        recovery = record.recovery
        self.assertLessEqual(len(recovery.heights), MAX_SAMPLES)
        self.assertLess(recovery.heights[0][0], -200)
        self.assertGreater(recovery.heights[-1][0], 157)
        self.assertEqual(max(h for _, h in recovery.heights), 1428)
        self.assertEqual(recovery.heights[-1][0], recovery.fixes[-1][0])
        self.assertEqual(recovery.fixes[-1][1:], (157, 0))

    def test_import_units_events_and_unknown_columns(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "flight.csv"

            def read(header, extra):
                rows = [f"{i},{(20 - abs(i - 20)) * 10},{extra(i)}" for i in range(41)]
                file.write_text(
                    "time_s,altitude_ft," + header + "\n" + "\n".join(rows),
                    encoding="utf-8",
                )
                return read_flight_record(file)

            data = read(
                "east_m,north_m,chute_signal,chute_open,descent_mass_kg",
                lambda i: (
                    f"{i},0,{'main' if i == 22 else ''},{'main' if i == 24 else ''},9"
                ),
            )
            self.assertEqual(data.recovery.openings["main"], 24.0)
            self.assertEqual(data.recovery.descent_mass_kg, 9.0)
            self.assertAlmostEqual(data.recovery.heights[20][1], 60.96)
            self.assertEqual(
                len(
                    read(
                        "latitude_deg,longitude_deg",
                        lambda i: "35,129" if i == 0 else ",",
                    ).recovery.fixes
                ),
                1,
            )
            with self.assertRaises(ValueError):
                read("east_m,north_m", lambda i: "1,")
            with self.assertRaises(ValueError):
                read("chute_open", lambda i: "main")
            with self.assertRaises(ValueError):
                read("latitude_deg,longitude_deg", lambda i: "91,3")
        crossing = relative_fixes(np.array([[0, 0, 179.999], [1, 0, -179.999]]))
        self.assertAlmostEqual(crossing[1, 1], 222.64, places=3)


class WeatherAndRegionTests(unittest.TestCase):
    @staticmethod
    def setup_flight(**pad):
        payload = rocket_config().model_dump(mode="json")
        payload["rocket"]["parachutes"] = [
            {"name": "A", "trigger": "apogee", "cd_s": 0.4},
            {"name": "B", "trigger": 300.0, "cd_s": 1.4},
        ]
        payload["environment"]["pad_wind"] = dict(
            east_m_s=2.0, north_m_s=-1.0, blend_height_m=200.0, **pad
        )
        payload["flight"]["monte_carlo"] = dict(
            samples=3,
            wind_transition_m=400.0,
            upper_wind_std_m_s=2.0,
            independent_parachutes=True,
            parachute_drag_std_pct=15.0,
            parachute_delay_std_s=1.0,
        )
        return SimulationConfig.model_validate_json(json.dumps(payload))

    def test_local_blend_and_sampled_upper_wind(self):
        cfg = self.setup_flight()
        draws = list(sample_inputs(cfg.flight.monte_carlo, parachutes=2))
        self.assertEqual(
            draws, list(sample_inputs(cfg.flight.monte_carlo, parachutes=2))
        )
        draw = draws[0]
        _, air = build_simulation(cfg, draw=draw)
        z = air.elevation
        self.assertAlmostEqual(air.wind_velocity_x(z), 2.0)
        self.assertAlmostEqual(air.wind_velocity_y(z), -1.0)
        self.assertAlmostEqual(
            air.wind_velocity_x(z + 100), 1.0 + draw.upper_wind_offset_m_s[0] * 0.25
        )
        self.assertAlmostEqual(
            air.wind_velocity_y(z + 500), draw.upper_wind_offset_m_s[1]
        )
        chutes = sample_parachutes(cfg.rocket, draw).parachutes
        self.assertNotEqual(draw.parachute_drag_factor, draw.extra_parachutes[0][0])
        self.assertAlmostEqual(chutes[1].cd_s, 1.4 * draw.extra_parachutes[0][0])
        # Skipping a failed canopy must not renumber subsequent random draws.
        failed = draw.model_copy(update={"unopened_parachutes": [1]})
        self.assertEqual(sample_parachutes(cfg.rocket, failed).parachutes, chutes[1:])
        self.assertEqual(len(cfg.rocket.parachutes), 2)

    def test_timed_wind_changes_only_descent_and_round_trips(self):
        config = self.setup_flight(change_east_m_s=4.0, change_duration_s=15.0)

        def sim(c):
            rocket, air = build_simulation(c)
            f = run_simulation(rocket, air, c.flight)
            self.assertAlmostEqual(air.wind_velocity_x(air.elevation), 2.0)
            return f

        a = sim(config)
        b = sim(self.setup_flight())
        self.assertAlmostEqual(a.apogee, b.apogee, places=5)
        self.assertGreater(a.x_impact, b.x_impact + 10)
        instruments = flight_instruments(a)
        airspeed = instruments[:, INSTRUMENT_COLUMNS.index("airspeed_m_s")]
        # After 15 s under canopy the pad wind is (2 + 4, -1) m/s.
        velocity = a.solution_array[-1, 4:7]
        self.assertAlmostEqual(
            airspeed[-1], np.linalg.norm(velocity - [6, -1, 0]), places=4
        )
        self.assertAlmostEqual(airspeed[0], a.free_stream_speed(a.t_initial))
        descent = simulated_descent(a, "barometric")
        self.assertEqual(len(descent.stages), 2)
        summary = summarize_flight(a, loads=False)
        summary["recovery"] = assess_recovery(observations(), descent).model_dump(
            mode="json"
        )
        self.assertIsNotNone(FlightSummary.model_validate(summary).recovery)
        report = run_monte_carlo(config, progress=lambda *_: None)
        self.assertEqual(
            report, MonteCarloReport.model_validate(report.model_dump(mode="json"))
        )

    def test_joint_regions_use_paired_samples_and_nearest_rank(self):
        self.assertIsNone(landing_region([(1.0, 1.0)]))
        region = landing_region(
            [(0.0, 0.0)] * 10 + [(3.0, 4.0)] * 8 + [(-3.0, -4.0), (20.0, 10.0)]
        )
        self.assertEqual(region.center_m, (0.0, 0.0))
        self.assertEqual(
            (region.radius50_m, region.radius90_m, region.radius95_m), (0.0, 5.0, 5.0)
        )
