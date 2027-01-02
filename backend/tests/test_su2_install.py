"""Hermetic tests of the on-demand SU2 download; no test contacts GitHub."""

import io
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from app import cli, downloads, su2_install
from app.design_files import validate_design_file
from app.schemas import Su2Options
from app.su2 import Su2Job, executable

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SOLVER = b"official solver"


def _archive(solver: bytes = SOLVER) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("bin/SU2_CFD.py", "raise SystemExit('never run')")
        archive.writestr("bin/SU2_CFD.test", solver)
    return stream.getvalue()


class Su2InstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive = _archive()
        self.build = su2_install.Build(
            "SU2.zip",
            len(self.archive),
            sha256(self.archive).hexdigest(),
            "SU2_CFD.test",
            sha256(SOLVER).hexdigest(),
        )
        for active in (
            patch.object(su2_install, "_build", side_effect=lambda: self.build),
            patch.dict("os.environ", {"PATH": ""}),
        ):
            active.start()
            self.addCleanup(active.stop)
        su2_install.os.environ.pop("SU2_RUN", None)

    def serve(self, data: bytes, url: str = "https://release-assets.example/SU2.zip"):
        response = io.BytesIO(data)
        response.geturl = lambda: url
        return patch.object(downloads, "urlopen", return_value=response)

    def test_installs_once_and_repairs_a_damaged_solver(self):
        self.assertIsNone(executable(self.root))
        messages = []
        with self.serve(self.archive) as request:
            path = su2_install.install(self.root, messages.append)
        self.assertEqual(
            request.call_args.args, (f"{su2_install.RELEASE}/{self.build.archive}",)
        )
        self.assertTrue(request.call_args.kwargs["context"].check_hostname)
        self.assertEqual(path.read_bytes(), SOLVER)
        self.assertEqual([p.name for p in path.parent.iterdir()], ["SU2_CFD.test"])
        self.assertIn("내려받는 중", messages[0])
        self.assertEqual(executable(self.root), str(path))
        with self.serve(b"unused") as request:
            self.assertEqual(su2_install.install(self.root), path)
            request.assert_not_called()

        path.write_bytes(b"damaged")
        self.assertIsNone(executable(self.root))
        with self.serve(self.archive):
            su2_install.install(self.root)
        self.assertEqual(path.read_bytes(), SOLVER)

    def test_rejects_untrusted_or_failed_downloads_without_leaving_files(self):
        def cancel(_):
            raise ValueError("취소")

        cases = (
            (self.serve(_archive(b"tampered")), "SHA-256", {}),
            (self.serve(self.archive[:-1]), "SHA-256", {}),
            (self.serve(self.archive + b"x" * 10), "SHA-256", {}),
            (self.serve(self.archive, "http://mirror.example/a"), "안전하지", {}),
            (
                patch.object(downloads, "urlopen", side_effect=URLError("offline")),
                "SU2_RUN",
                {},
            ),
            (self.serve(self.archive), "취소", {"progress": cancel}),
        )
        for context, message, options in cases:
            with (
                self.subTest(message),
                context,
                self.assertRaisesRegex(ValueError, message),
            ):
                su2_install.install(self.root, **options)
            self.assertEqual(list(self.root.iterdir()), [])

        self.build = self.build._replace(solver_sha256="0" * 64)
        with (
            self.serve(self.archive),
            self.assertRaisesRegex(ValueError, "실행 파일의 SHA-256"),
        ):
            su2_install.install(self.root)
        self.assertEqual(list(self.root.iterdir()), [])

        self.build = None
        with self.assertRaisesRegex(ValueError, "지원하지 않습니다"):
            su2_install.install(self.root)

    def test_job_installs_only_when_needed_and_after_checking_the_shape(self):
        design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())
        options = Su2Options(mach=[0.1, 0.3])

        class ReachedMesherError(Exception):
            pass

        def solve(name, target=design):
            Su2Job(self.root / name, self.root / "tools").solve(target, options)

        with (
            patch.object(Su2Job, "_run", side_effect=ReachedMesherError),
            patch.object(Su2Job, "mesher", return_value=["mesher"]),
            self.serve(self.archive) as request,
        ):
            with self.assertRaises(ValueError):
                solve("no-airframe", design.model_copy(update={"step_airframe": None}))
            request.assert_not_called()
            for name in ("first", "second"):
                with self.assertRaises(ReachedMesherError):
                    solve(name)
            request.assert_called_once()

        # An explicit SU2_RUN never falls back to a different solver.
        with (
            patch.dict("os.environ", {"SU2_RUN": str(self.root / "missing")}),
            self.assertRaisesRegex(ValueError, "SU2_RUN"),
        ):
            solve("explicit")

    def test_cancelled_job_stops_the_download(self):
        design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())
        job = Su2Job(self.root / "job", self.root / "tools")

        class Stream(io.BytesIO):
            def geturl(self):
                return "https://release-assets.example/SU2.zip"

            def read(self, size=-1):
                job.cancel.set()
                return super().read(size)

        with (
            patch.object(downloads, "urlopen", return_value=Stream(self.archive)),
            self.assertRaisesRegex(ValueError, "취소"),
        ):
            job.solve(design, Su2Options(mach=[0.1, 0.3]))
        self.assertIn("내려받는 중", job.status)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cli_installs_into_the_data_directory(self):
        stdout = io.StringIO()
        with (
            self.serve(self.archive),
            patch.object(
                sys, "argv", ["uarc-data", "--data-dir", str(self.root), "install-su2"]
            ),
            redirect_stdout(stdout),
        ):
            cli.main()
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["version"], su2_install.VERSION)
        self.assertEqual(report["path"], executable(self.root / "tools"))


class PinnedBuildTests(unittest.TestCase):
    def test_supported_platforms(self):
        for system, machine, expected in (
            ("win32", "AMD64", "win64-omp"),
            ("linux", "x86_64", "linux64-omp"),
            ("linux", "aarch64", None),
            ("darwin", "arm64", "macos64"),
            ("freebsd", "amd64", None),
        ):
            with (
                self.subTest(system=system, machine=machine),
                patch.object(su2_install.sys, "platform", system),
                patch.object(su2_install.platform, "machine", return_value=machine),
            ):
                build = su2_install._build()
                self.assertEqual(build and expected in build.archive, expected and True)


if __name__ == "__main__":
    unittest.main()
