"""Offline checks for sensor references, units, overrides and recorded samples."""

import json
import tempfile
import unittest
from math import radians, sqrt
from pathlib import Path
from unittest.mock import patch

import numpy as np
from pydantic import ValidationError
from test_design import EXAMPLE, compile_payload, design_payload

from app.bridge import DesktopBridge
from app.design_files import read_design_file, write_design_file
from app.schemas import SensorSuite
from app.sensor_presets import PRESETS, sensor_preset
from app.simulation.engine import build_simulation, run_simulation, sensor_readings


class PresetTests(unittest.TestCase):
    def test_catalog_and_registered_sources_only(self):
        api = DesktopBridge()
        presets = api.get_sensor_presets()
        self.assertEqual(len(presets), 21)
        self.assertEqual(len({p["model"] for p in presets}), 14)
        self.assertEqual(len({p["manufacturer"] for p in presets}), 4)
        with patch("app.bridge.open_external_url", return_value=True) as opened:
            for row in presets:
                kind = row["kind"]
                key = row["settings"]["preset_id"]
                self.assertTrue(row["reference"] and row["conditions"])
                self.assertTrue(row["url"].startswith("https://"))
                self.assertTrue(api.open_sensor_reference(kind, key))
                opened.assert_called_with(row["url"])
                suite = SensorSuite.model_validate_json(
                    json.dumps({kind: {"preset_id": key}})
                )
                self.assertEqual(suite.model_dump(mode="json")[kind], row["settings"])
                self.assertEqual(
                    SensorSuite.model_validate_json(suite.model_dump_json()), suite
                )
            with self.assertRaises(ValueError):
                api.open_sensor_reference("barometer", "https://example.org/")
            self.assertEqual(opened.call_count, 21)
        presets[0]["settings"]["noise_rms"] = 999
        self.assertNotEqual(api.get_sensor_presets()[0]["settings"]["noise_rms"], 999)

    def test_datasheet_units_and_operating_points(self):
        bmp = sensor_preset("barometer", "bmp581").settings
        self.assertEqual((bmp.sampling_rate_hz, bmp.noise_rms), (50, 0.21))
        for key, rms in {
            "bmp280": 2.1,
            "bme280": 2.1,
            "bmp388": 3.2,
            "bmp390": 2,
            "lps22hh": 0.65,
            "ms5611-01ba03": 1.2,
        }.items():
            barometer = sensor_preset("barometer", key).settings
            self.assertEqual(barometer.noise_rms, rms)
            self.assertEqual(barometer.sampling_rate_hz, 25)
        for key, axes, gyro_dps, rates, bands in [
            ("bmi088", [160, 160, 190], 0.014, (100, 400), (40, 47)),
            ("mpu-6050", [400] * 3, 0.005, (1000, 1000), (94, 98)),
            ("mpu-6500", [300] * 3, 0.01, (200, 200), (99, 92)),
            ("lsm6dso32", [220] * 3, 0.0038, (104, 104), (52, 52)),
            ("mpu-9250", [300] * 3, 0.01, (200, 200), (99, 92)),
            ("icm-42688-p", [65, 65, 70], 0.0028, (200, 200), (100, 100)),
            ("lsm6dsox", [70] * 3, 0.0038, (104, 104), (52, 52)),
        ]:
            acc = sensor_preset("accelerometer", key).settings
            gyro = sensor_preset("gyroscope", key).settings
            self.assertEqual((acc.sampling_rate_hz, gyro.sampling_rate_hz), rates)
            self.assertEqual((acc.noise_bandwidth_hz, gyro.noise_bandwidth_hz), bands)
            np.testing.assert_allclose(acc.noise_density, np.array(axes) * 9.80665e-6)
            self.assertAlmostEqual(gyro.noise_density, radians(gyro_dps), places=11)
        self.assertTrue(all(p.settings.constant_bias == 0 for p in PRESETS))

    def test_portable_design_freezes_overrides_including_zeros(self):
        payload = design_payload()
        suite = json.loads(EXAMPLE.with_name("sensor-presets.json").read_bytes())
        suite["accelerometer"].update(sampling_rate_hz=80, noise_density=[0, 0.1, 0.2])
        suite["gyroscope"].update(noise_density=0, noise_bandwidth_hz=None)
        suite["barometer"].update(noise_density=0, constant_bias=-0.7)
        payload["flight"]["sensors"] = suite
        with tempfile.TemporaryDirectory() as tmp:
            path = write_design_file(Path(tmp) / "test.uarc", json.dumps(payload))
            stored = json.loads(path.read_bytes())["flight"]["sensors"]
            self.assertEqual(stored["accelerometer"]["noise_bandwidth_hz"], 100)
            self.assertEqual(stored["accelerometer"]["noise_density"], [0, 0.1, 0.2])
            self.assertEqual(stored["accelerometer"]["sampling_rate_hz"], 80)
            self.assertEqual(stored["accelerometer"]["position_m"], 0.4)
            self.assertEqual(stored["gyroscope"]["constant_bias"], [0.0001, -0.0002, 0])
            self.assertIsNone(stored["gyroscope"]["noise_bandwidth_hz"])
            self.assertEqual(stored["gyroscope"]["noise_density"], 0)
            self.assertIsNone(stored["barometer"]["noise_rms"])
            self.assertEqual(stored["barometer"]["constant_bias"], -0.7)
            self.assertEqual(read_design_file(path)["flight"]["sensors"], stored)

    def test_invalid_combinations_are_rejected(self):
        for kind, params in [
            ("barometer", {"preset_id": "bmi088"}),
            ("gyroscope", {"preset_id": "bmp390"}),
            ("gyroscope", {"preset_id": "unknown"}),
            ("accelerometer", {"noise_rms": 0.1}),
            ("gyroscope", {"noise_density": [1, -1, 0]}),
            ("accelerometer", {"constant_bias": [1, 2]}),
            ("accelerometer", {"constant_bias": [1, "0", 2]}),
            ("barometer", {"noise_density": [0, 0, 0]}),
            ("barometer", {"constant_bias": [0, 0, 0]}),
            ("barometer", {"noise_rms": 1, "noise_density": 0.1}),
            ("barometer", {"noise_rms": 1, "noise_bandwidth_hz": 25}),
            ("barometer", {"noise_rms": -1}),
            ("gyroscope", {"noise_bandwidth_hz": 0}),
        ]:
            with (
                self.subTest(kind=kind, params=params),
                self.assertRaises(ValidationError),
            ):
                SensorSuite.model_validate_json(
                    json.dumps({kind: {"sampling_rate_hz": 50, **params}})
                )

    def test_rocketpy_samples_match_rms_density_bandwidth_and_bias(self):
        config, _ = compile_payload(design_payload())
        config.flight.max_time = 1
        rocket, environment = build_simulation(config)
        flight = run_simulation(rocket, environment, config.flight)

        def measure(kind, rate, **settings):
            suite = SensorSuite(
                seed=33, **{kind: {"sampling_rate_hz": rate, **settings}}
            )
            return sensor_readings(flight, suite)[kind][:, 1:]

        # Compare the same random draws at unit standard deviation for each
        # device, avoiding statistical tolerances on short synthetic flights.
        for kind, key, sigma, bias in [
            ("barometer", "bmp388", 3.2, -0.35),
            (
                "accelerometer",
                "icm-42688-p",
                np.array([0.65, 0.65, 0.70]) * 0.00980665,
                (0, -0.1, 0.2),
            ),
            ("gyroscope", "icm-42688-p", radians(0.028), (0.01, -0.02, 0)),
        ]:
            for rate in (100, 200):
                with self.subTest(kind=kind, rate=rate):
                    ideal = measure(kind, rate)
                    white = measure(kind, rate, noise_density=1 / sqrt(rate)) - ideal
                    self.assertGreater(np.std(white), 0.5)
                    actual = measure(kind, rate, preset_id=key, constant_bias=bias)
                    np.testing.assert_allclose(
                        actual - ideal, white * sigma + bias, atol=1e-9
                    )


if __name__ == "__main__":
    unittest.main()
