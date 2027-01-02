"""Hermetic tests of the STEP reader and mesher downloads; none contacts PyPI."""

import io
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from app import downloads, python_tools
from app.bridge import DesktopBridge
from app.importers.step import read_step

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
# A stand-in reader whose import proves that the worker found the managed folder.
READER = 'raise ImportError("stand-in reader was loaded")\n'


def _wheel(reader: str = READER) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in {
            "standin/__init__.py": reader,
            "standin.libs/core.dll": "library",
            "standin-1.0.dist-info/METADATA": "License: AGPL",
            "standin-1.0.data/data/lib/core-1.0.dll": "shared library",
            "standin-1.0.data/data/lib/core.dll.lib": "import library",
            "standin-1.0.data/data/include/core.h": "header",
            "standin-1.0.data/data/share/doc/LICENSE.txt": "licence",
            "standin-1.0.data/data/share/doc/tutorial.py": "tutorial",
            "standin-1.0.data/scripts/standin.bat": "launcher",
        }.items():
            archive.writestr(name, text)
    return stream.getvalue()


class PythonToolTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "앱 데이터" / "tools"
        self.wheel = _wheel()
        self.tool = self.pin(self.wheel)
        machine = patch.object(
            python_tools.platform, "machine", return_value="Test-CPU"
        )
        machine.start()
        self.addCleanup(machine.stop)

    def pin(self, wheel: bytes, module: str = "standin"):
        return python_tools.Tool(
            "Stand-in",
            module,
            "1.0",
            {
                f"{sys.platform}-test-cpu": python_tools.Wheel(
                    "aa/standin.whl", len(wheel), sha256(wheel).hexdigest()
                )
            },
        )

    def serve(self, data: bytes, url: str = "https://files.example/standin.whl"):
        response = io.BytesIO(data)
        response.geturl = lambda: url
        return patch.object(downloads, "urlopen", return_value=response)

    def leftovers(self):
        return list(self.root.iterdir()) if self.root.exists() else []

    def test_installs_once_and_repairs_damage(self):
        messages = []
        with self.serve(self.wheel) as request:
            folder = python_tools.install(self.tool, self.root, messages.append)
        self.assertEqual(
            request.call_args.args, (f"{python_tools.HOST}aa/standin.whl",)
        )
        self.assertTrue(request.call_args.kwargs["context"].check_hostname)
        self.assertEqual(
            {
                p.relative_to(folder).as_posix()
                for p in folder.rglob("*")
                if p.is_file()
            },
            {
                python_tools.MANIFEST,
                "standin/__init__.py",
                "standin.libs/core.dll",
                "standin-1.0.dist-info/METADATA",
                "lib/core-1.0.dll",
                "share/doc/LICENSE.txt",
            },
        )
        self.assertEqual(messages[0], "Stand-in 1.0 내려받는 중")
        self.assertEqual(messages[-1], "Stand-in 1.0 설치 중")
        self.assertEqual(self.leftovers(), [folder])
        with self.serve(b"unused") as request:
            self.assertEqual(python_tools.install(self.tool, self.root), folder)
            request.assert_not_called()

        def change():
            (folder / "lib/core-1.0.dll").write_text("damaged")

        for damage in (
            change,
            (folder / "standin/__init__.py").unlink,
            (folder / python_tools.MANIFEST).unlink,
            lambda: (folder / python_tools.MANIFEST).write_text("[]"),
        ):
            damage()
            self.assertIsNone(python_tools.installed(self.tool, self.root))
            with self.serve(self.wheel):
                python_tools.install(self.tool, self.root)
            self.assertEqual(python_tools.installed(self.tool, self.root), folder)

    def test_failed_or_cancelled_installs_leave_nothing(self):
        def cancel_at(text):
            def progress(message):
                if text in message:
                    raise ValueError("취소")

            return {"progress": progress}

        for context, message, options in (
            (self.serve(_wheel("tampered")), "SHA-256", {}),
            (self.serve(self.wheel[:-1]), "SHA-256", {}),
            (self.serve(self.wheel + b"x"), "SHA-256", {}),
            (self.serve(self.wheel, "http://mirror.example/a"), "안전하지", {}),
            (
                patch.object(downloads, "urlopen", side_effect=URLError("offline")),
                "인터넷 연결",
                {},
            ),
            (self.serve(self.wheel), "취소", cancel_at("MB")),
            (self.serve(self.wheel), "취소", cancel_at("설치 중")),
        ):
            with (
                self.subTest(message),
                context,
                self.assertRaisesRegex(ValueError, message),
            ):
                python_tools.install(self.tool, self.root, **options)
            self.assertEqual(self.leftovers(), [])

        with (
            self.serve(self.wheel),
            patch.object(python_tools, "_unpack", side_effect=OSError("disk full")),
            self.assertRaisesRegex(ValueError, "저장 공간.*disk full"),
        ):
            python_tools.install(self.tool, self.root)
        self.assertEqual(self.leftovers(), [])
        with self.assertRaisesRegex(ValueError, "지원하지 않습니다"):
            python_tools.install(self.tool._replace(wheels={}), self.root)

    def test_abandoned_unpack_folders_are_cleaned_but_recent_ones_kept(self):
        for name, age in ((".unpack-old", 7200), (".unpack-new", 0)):
            folder = self.root / name
            folder.mkdir(parents=True)
            stamp = python_tools.time() - age
            os.utime(folder, (stamp, stamp))
        with self.serve(self.wheel):
            python_tools.install(self.tool, self.root)
        self.assertEqual(
            {p.name for p in self.leftovers()}, {".unpack-new", "standin-1.0"}
        )

    def test_own_python_package_wins_except_in_a_packaged_app(self):
        script = Path("worker.py")
        own = self.pin(self.wheel, "json")
        with self.serve(self.wheel) as request:
            self.assertEqual(
                python_tools.worker_command(own, script, "--flag", self.root),
                [sys.executable, "-P", "worker.py", ""],
            )
            request.assert_not_called()
            with patch.object(sys, "frozen", True, create=True):
                self.assertEqual(
                    python_tools.worker_command(own, script, "--flag", self.root),
                    [sys.executable, "--flag", str(self.root / "json-1.0")],
                )

    def test_step_import_installs_then_runs_the_reader(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("OCP/__init__.py", READER)
        wheel = stream.getvalue()
        tool = self.pin(wheel, "OCP")
        messages = []
        with (
            patch("app.importers.step.STEP_READER", tool),
            patch.object(python_tools, "find_spec", return_value=None),
            self.serve(wheel),
            self.assertRaisesRegex(ValueError, "stand-in reader was loaded"),
        ):
            read_step(
                EXAMPLES / "rocket.step", tools=self.root, progress=messages.append
            )
        self.assertIn("내려받는 중", messages[0])
        self.assertEqual(messages[-1], "")

        # A file that is not STEP is refused before anything is downloaded.
        wrong = self.root / "model.step"
        wrong.write_text("not step")
        with self.serve(wheel) as request, self.assertRaisesRegex(ValueError, "16 MiB"):
            read_step(wrong, tools=self.root)
        request.assert_not_called()

    def test_window_shows_and_stops_the_download(self):
        bridge = DesktopBridge(library_dir=self.root.parent)
        payload = (EXAMPLES / "design.json").read_text(encoding="utf-8")
        started, release = threading.Event(), threading.Event()

        class Stream(io.BytesIO):
            def geturl(self):
                return "https://files.example/standin.whl"

            def read(self, size=-1):
                data = super().read(64)
                started.set()
                release.wait(5)
                return data

        errors = []

        def run():
            try:
                bridge.import_step_rocket(payload)
            except ValueError as error:
                errors.append(str(error))

        self.assertEqual(bridge.import_status(), "")
        with (
            patch("app.importers.step.STEP_READER", self.pin(self.wheel, "OCP")),
            patch.object(python_tools, "find_spec", return_value=None),
            patch.object(downloads, "urlopen", return_value=Stream(self.wheel)),
            patch.object(
                DesktopBridge, "_choose_input", return_value=EXAMPLES / "rocket.step"
            ),
        ):
            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(started.wait(5))
            self.assertIn("내려받는 중", bridge.import_status())
            with self.assertRaisesRegex(ValueError, "다른 STEP"):
                bridge.import_step_rocket(payload)
            bridge.cancel_import()
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, ["STEP 가져오기를 취소했습니다."])
        self.assertEqual(bridge.import_status(), "")
        self.assertFalse(list(self.root.parent.rglob("standin*")))


class PinnedWheelTests(unittest.TestCase):
    def test_release_platforms_are_pinned(self):
        for system, machine in (
            ("win32", "AMD64"),
            ("linux", "x86_64"),
            ("darwin", "arm64"),
        ):
            for tool in (python_tools.STEP_READER, python_tools.MESHER):
                with (
                    self.subTest(system=system, tool=tool.name),
                    patch.object(sys, "platform", system),
                    patch.object(
                        python_tools.platform, "machine", return_value=machine
                    ),
                ):
                    wheel = python_tools._wheel(tool)
                    self.assertIn(tool.version, wheel.path)
                    self.assertRegex(wheel.sha256, r"^[0-9a-f]{64}$")
                    self.assertGreater(wheel.size, 30_000_000)
        self.assertEqual(
            len({w.sha256 for w in python_tools.STEP_READER.wheels.values()}), 5
        )


class WorkerModeTests(unittest.TestCase):
    def test_missing_linux_libraries_are_named(self):
        from app.su2 import Su2Job

        script = (
            "import sys; sys.exit('OSError: libGLU.so.1: cannot open shared "
            "object file: No such file or directory')"
        )
        with (
            tempfile.TemporaryDirectory() as temporary,
            self.assertRaisesRegex(ValueError, "apt install libglu1-mesa"),
        ):
            Su2Job(Path(temporary))._run(
                [sys.executable, "-c", script], Path(temporary) / "mesh.log", 20
            )

    def test_entry_point_runs_the_step_worker(self):
        import app.__main__ as entry

        with tempfile.TemporaryDirectory() as temporary:
            (Path(temporary) / "OCP.py").write_text(READER)
            previous = Path.cwd()
            os.chdir(temporary)
            try:
                with (
                    patch.object(
                        sys, "argv", ["UARC", "--step-worker", temporary, "0"]
                    ),
                    patch.object(sys, "path", [p for p in sys.path if p]),
                    patch.dict(sys.modules),
                    patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b""))),
                ):
                    for name in [m for m in sys.modules if m.split(".")[0] == "OCP"]:
                        del sys.modules[name]
                    sys.path.insert(0, temporary)
                    entry.main()
                result = json.loads(Path("result.json").read_bytes())
            finally:
                os.chdir(previous)
        self.assertIn("stand-in reader was loaded", result["error"])
