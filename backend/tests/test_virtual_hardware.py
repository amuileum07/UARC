"""Local, deterministic tests. HTTP is mocked and the C++ tests use cached archives."""

import gzip
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import ValidationError

from app.avionics import libraries
from app.avionics.libraries import DRIVERS, LibraryStore
from app.avionics.library_archive import unpack
from app.avionics.probes import run_probe, scenarios
from app.bridge import DesktopBridge
from app.schemas.libraries import ArduinoInstall, DriverInstall, GithubInstall

BACKEND = Path(__file__).resolve().parents[1]


def archive(name="Demo", version="1.0.0", *, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Demo/library.properties", f"name={name}\nversion={version}\n")
        z.writestr("Demo/src/Demo.h", "#pragma once\n")
        if extra:
            z.writestr(extra, b"extra")
    return buf.getvalue()


def entry(name, version):
    data = archive(name, version)
    return {
        "name": name,
        "version": version,
        "url": f"https://downloads.arduino.cc/libraries/{name}-{version}.zip",
        "checksum": "SHA-256:" + hashlib.sha256(data).hexdigest(),
    }


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = LibraryStore(self.root)
        self.bridge = DesktopBridge(library_dir=self.root)
        idx = {
            "libraries": [
                entry("Demo", "1.10.0"),
                entry("Demo", "1.8.0"),
                entry("DemoIO", "2.0.0"),
            ]
        }
        (self.root / "library_index.json.gz").write_bytes(
            gzip.compress(json.dumps(idx).encode())
        )

    def test_search_pin_and_install_again_offline(self):
        rows = self.bridge.search_libraries("Demo")
        self.assertEqual([e["name"] for e in rows], ["Demo", "DemoIO"])
        self.assertEqual(rows[0]["version"], "1.10.0")
        self.assertEqual(self.store.search("demo@1.8.0")[0].version, "1.8.0")
        release = rows[0]
        payload = json.dumps({k: v for k, v in release.items() if k != "origin"})
        with patch.object(
            libraries, "_download", return_value=archive("Demo", "1.10.0")
        ) as get:
            self.assertEqual(self.bridge.install_library(payload), [release])
            self.assertEqual(self.bridge.install_library(payload), [release])
            get.assert_called_once_with(release["origin"])
        self.assertEqual(self.bridge.library_inventory()["installed"], [release])
        self.assertFalse(self.bridge.library_inventory()["ready"])

    def test_registry_checks_hash_and_identity_before_publication(self):
        release = self.store.search("Demo")[0]
        req = ArduinoInstall(
            source="arduino",
            name=release.name,
            version=release.version,
            sha256=release.sha256,
        )
        with (
            patch.object(libraries, "_download", return_value=b"bad"),
            self.assertRaisesRegex(ValueError, "SHA-256"),
        ):
            self.store.install(req)
        with self.assertRaises(ValueError):
            self.store.install(req.model_copy(update={"sha256": "b" * 64}))
        self.assertEqual(self.store.inventory().installed, [])
        data = archive("Wrong", "1.10.0")
        with (
            patch.object(libraries, "_download", return_value=data),
            self.assertRaisesRegex(ValueError, "metadata"),
        ):
            self.store._registry(
                release.model_copy(update={"sha256": hashlib.sha256(data).hexdigest()})
            )
        self.assertFalse(list(self.store.packages.iterdir()))

    def test_github_ref_and_optional_hash(self):
        data = archive()
        request = GithubInstall(
            source="github",
            repository="https://github.com/example/Demo.git",
            ref="release/1.0",
        )
        with patch.object(libraries, "_download", return_value=data) as get:
            release = self.store.install(request)[0]
            get.assert_called_once_with(
                "https://codeload.github.com/example/Demo/zip/release/1.0"
            )
            self.assertEqual(release.source, "github")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.store.install(request.model_copy(update={"sha256": "a" * 64}))

    def test_untrusted_or_ambiguous_sources_are_not_fetched(self):
        with patch.object(libraries, "_download") as get:
            for repo, ref in (
                ("other.example/a/b", "main"),
                ("https://github.com@host/a/b", "main"),
                ("org/repo", "../x"),
                ("org/repo", "tag?x=1"),
                ("org/r;echo", "main"),
            ):
                with self.subTest(repo=repo, ref=ref), self.assertRaises(ValueError):
                    self.store.install(
                        GithubInstall(source="github", repository=repo, ref=ref)
                    )
            get.assert_not_called()
        for url in (
            "http://downloads.arduino.cc/a.zip",
            "https://example.com/",
            "https://downloads.arduino.cc@localhost/",
        ):
            with self.assertRaises(ValueError):
                libraries._download(url)
        with self.assertRaises(ValueError):
            libraries._NoRedirect().redirect_request(
                None, None, 302, "", {}, "http://localhost"
            )
        with self.assertRaises(ValidationError):
            self.bridge.install_library('{"source":"zip","path":"user.zip"}')
        with self.assertRaises(ValidationError):
            self.bridge.install_library('{"source":"drivers","cxx":"invalid"}')

    def test_zip_native_selection_cancellation_and_platformio(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("library.json", '{"name":"ArduinoExample","version":"2.5.3"}')
            z.writestr("src/Foo.h", "// Foo")
        path = self.root / "custom.zip"
        path.write_bytes(buf.getvalue())
        selected = []
        with patch.dict(
            sys.modules,
            {
                "webview": SimpleNamespace(
                    windows=[
                        SimpleNamespace(create_file_dialog=lambda *a, **kw: selected)
                    ],
                    FileDialog=SimpleNamespace(OPEN=0),
                )
            },
        ):
            self.assertEqual(self.bridge.select_library_zip(), [])
            selected.append(str(path))
            result = self.bridge.select_library_zip()[0]
        self.assertEqual(
            (result["name"], result["version"]), ("ArduinoExample", "2.5.3")
        )
        folder = self.store.packages / result["sha256"] / "source"
        self.assertEqual((folder / "src/Foo.h").read_text(), "// Foo")

    def test_reject_unsafe_paths_and_links(self):
        link = zipfile.ZipInfo("Demo/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in (
            "../escape",
            "Demo/../../bad",
            "/outside",
            "Demo/dir\\bad",
            "C:/data",
            "Demo/hidden:fork",
            "Demo/AUX.h",
            "Demo/file. ",
            "Demo/SRC/demo.h",
            link,
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                path = self.root / "unsafe.zip"
                # zipfile normalizes separators when writing a ZIP on Windows.
                # Preserve a literal backslash in both stored filename fields.
                payload = archive(extra=name)
                if name == "Demo/dir\\bad":
                    payload = payload.replace(b"Demo/dir/bad", b"Demo/dir\\bad")
                path.write_bytes(payload)
                self.store.local(path)
            self.assertFalse(list(self.store.packages.iterdir()))

    def test_archive_size_limits_and_partial_packages(self):
        for key in ("MAX_CONTENT", "MAX_FILES", "MAX_ARCHIVE"):
            with (
                patch("app.avionics.library_archive." + key, 1),
                self.assertRaises(ValueError),
            ):
                unpack(archive(), self.root / key)
        with self.assertRaises(ValueError):
            unpack(b"not a ZIP", self.root / "bad")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("lib/headers.h", "")
        with self.assertRaises(ValueError):
            unpack(buf.getvalue(), self.root / "partial")
        # Directory-then-file collision and whitespace-only library.json fail cleanly.
        for files in (
            [
                ("Demo/library.properties", "name=Demo\nversion=1.0.0\n"),
                ("Demo/foo/bar.h", "//"),
                ("Demo/foo", "conflict"),
            ],
            [("library.json", '{"name":"   ","version":"1.0.0"}')],
        ):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                for member, content in files:
                    z.writestr(member, content)
            with self.assertRaises(ValueError):
                unpack(buf.getvalue(), self.root / f"bad-{len(files)}")
        # Corrupt DEFLATE stream raises ValueError instead of raw zlib.error.
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("Demo/library.properties", "name=Demo\nversion=1.0.0\n")
            z.writestr("Demo/src/Demo.h", "int x = 1;\n" * 64)
        damaged = bytearray(buf.getvalue())
        marker = damaged.index(b"Demo/src/Demo.h") + len(b"Demo/src/Demo.h")
        damaged[marker] ^= 0xFF
        damaged[marker + 1] ^= 0xFF
        with self.assertRaises(ValueError):
            unpack(bytes(damaged), self.root / "corrupt-deflate")
        folder_zip = self.root / "not-a-file.zip"
        folder_zip.mkdir()
        with self.assertRaises(ValueError):
            self.store.local(folder_zip)
        with self.assertRaises(ValidationError):
            GithubInstall(source="github", repository="", ref="main")
        # Malformed index payloads fail with ValueError; mid-stream HTTP drops fall back.
        for bad_index in (b"not-gzip", gzip.compress(b"{}"), gzip.compress(b"[]")):
            with self.assertRaises(ValueError):
                libraries._parse_index(bad_index)
        index_path = self.root / "library_index.json.gz"
        stale = index_path.stat().st_mtime - 90_000
        os.utime(index_path, (stale, stale))
        with patch.object(libraries, "build_opener") as opener:
            opener.return_value.open.side_effect = libraries.HTTPException(
                "disconnected"
            )
            self.assertTrue(self.store.search("Demo"))

    def test_tampered_driver_zip_cannot_enter_build(self):
        driver = DRIVERS[0]
        folder = self.store.packages / driver.sha256
        folder.mkdir(parents=True)
        (folder / "archive.zip").write_bytes(archive())
        self.assertFalse(self.store.inventory().ready)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.store.archive(driver)

    @unittest.skipUnless(
        os.getenv("UARC_LIBRARY_DIR") and shutil.which("g++"),
        "requires locked Arduino archives and g++",
    )
    def test_real_drivers_over_virtual_buses(self):
        with patch.object(
            libraries, "_download", side_effect=AssertionError("Unexpected network")
        ):
            installed = LibraryStore(Path(os.environ["UARC_LIBRARY_DIR"])).install(
                DriverInstall(source="drivers")
            )
            self.assertEqual([r.sha256 for r in installed], [r.sha256 for r in DRIVERS])
        check = subprocess.run(
            [
                sys.executable,
                "scripts/check_virtual_hardware.py",
                "--library-dir",
                os.environ["UARC_LIBRARY_DIR"],
            ],
            cwd=BACKEND,
            timeout=160,
            check=True,
            stdout=subprocess.PIPE,
        )
        result = json.loads(check.stdout)
        self.assertTrue(result["passed"])
        self.assertFalse(result["physical_outputs"])
        self.assertEqual(result["i2c_pressure_pa"], 99321.25)
        self.assertEqual(result["spi_pressure_pa"], 98765.5)
        self.assertEqual(result["uart_bytes"], 7)
        self.assertGreater(result["i2c_nacks"], 0)

    @unittest.skipUnless(
        os.getenv("UARC_VIRTUAL_CANDIDATE"), "requires offline virtual driver build"
    )
    def test_first_sample_uses_the_configured_range(self):
        folder = Path(os.environ["UARC_VIRTUAL_CANDIDATE"])
        drivers = json.loads((folder / "bench.json").read_bytes())["virtual_drivers"]
        self.assertEqual(drivers["libraries"], [r.model_dump() for r in DRIVERS])
        probe = next(s for s in scenarios() if s.name == "rest_tilted")
        result, rows = run_probe(folder, probe)
        self.assertTrue(all(result["checks"].values()), result)
        # The sensor rounds to 1/2048 g. Encoding sample 0 at reset's 2 g
        # range instead of the driver's 16 g range used to cause >8 m/s error.
        peak = max(abs(r["ekf_velocity_m_s"]) for r in rows[400:])
        self.assertGreater(peak, 0)
        self.assertLess(peak, 1e-3)
