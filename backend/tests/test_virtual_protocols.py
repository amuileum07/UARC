"""PC-only register and modem tests. No network or serial device is required."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.avionics.libraries import RADIO_DRIVER, LibraryStore
from app.radio.codec import NAMES
from app.schemas.libraries import DriverInstall
from app.schemas.radio import TRANSPARENT
from app.sensor_presets import PRESETS
from scripts import check_virtual_protocols as bench


class ProtocolTests(unittest.TestCase):
    def test_optional_radio_install_is_separate_from_flight_drivers(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = LibraryStore(Path(tmp))
            with patch.object(
                store, "_registry", return_value=RADIO_DRIVER
            ) as registry:
                self.assertEqual(
                    store.install(DriverInstall(source="radiolib")), [RADIO_DRIVER]
                )
                registry.assert_called_once_with(RADIO_DRIVER)
            status = store.inventory()
            self.assertEqual(status.radio_driver, RADIO_DRIVER)
            self.assertNotIn(RADIO_DRIVER, status.drivers)
            self.assertFalse(status.radio_ready)
            self.assertFalse(status.ready)

    def test_radiolib_requires_exact_archive_before_build(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(bench, "build") as build,
        ):
            directory = Path(temp)
            with self.assertRaisesRegex(ValueError, "RadioLib@7.4.0"):
                bench.check(directory, radiolib=True)
            folder = LibraryStore(directory).packages / RADIO_DRIVER.sha256
            folder.mkdir(parents=True)
            (folder / "archive.zip").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                bench.check(directory, radiolib=True)
            build.assert_not_called()

    def test_sensor_axis_mapping_and_bad_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            control = Path(tmp) / "control.csv"
            header = "time_s,pressure_pa,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps\n"
            sample = "0,100000,1,2,3,4,5,6\n"
            control.write_text(header + sample)
            self.assertEqual(
                list(map(float, bench.sensor_trace(control).split())),
                [100000, 1, 3, -2, 4, 6, -5],
            )
            for invalid in ("", sample + sample, sample.replace("100000", "nan")):
                control.write_text(header + invalid)
                with self.assertRaises(ValueError):
                    bench.sensor_trace(control)

    @unittest.skipUnless(shutil.which("g++"), "requires a native C++17 compiler")
    def test_all_sensor_profiles_and_serial_links(self):
        # Other suites may install only the four flight driver libraries.
        cache = os.environ.get("UARC_LIBRARY_DIR")
        directory = Path(cache) if cache else None
        radio = bool(
            directory
            and (
                LibraryStore(directory).packages / RADIO_DRIVER.sha256 / "archive.zip"
            ).is_file()
        )
        with patch("app.avionics.libraries._download", side_effect=AssertionError):
            result = bench.check(directory, radiolib=radio)
        self.assertFalse(result["physical_outputs"])
        self.assertEqual(set(result["sensors"]), {p.model for p in PRESETS})
        for model, info in result["sensors"].items():
            with self.subTest(model=model):
                self.assertEqual(info["samples"], 2)
                if "clipped_axes" in info:
                    self.assertEqual(info["clipped_axes"], 1)
                else:
                    # One count of the BMP280 and BME280 is about 0.16 Pa.
                    limit = 0.2 if model in ("BMP280", "BME280") else 0.05
                    self.assertLessEqual(info["peak_pressure_error_pa"], limit)
        links = result["links"]
        expected = set(NAMES) if radio else set(NAMES) - {"lora-sx1262", "lora-sx1276"}
        self.assertEqual({r["kind"] for r in links}, expected)
        self.assertEqual(len(links), 15 if radio else 13)
        self.assertEqual(result["packets"], 4 * len(links))
        for r in links:
            self.assertEqual(r["tx_statuses"], 0 if r["kind"] in TRANSPARENT else 4)
            self.assertTrue(r["first_frame_hex"]["rx"])
        self.assertEqual(
            {
                (r["api"], len(r["destination"]))
                for r in links
                if r["kind"] == "xbee3-802154"
            },
            {(1, 4), (1, 16), (2, 4), (2, 16)},
        )
