"""Fetch the pinned official SU2 solver into UARC's data directory on demand.

SU2 is not on PyPI and its release archives contain no compiled Python wrapper.
The OpenMP builds are a single executable that needs neither MPI nor an installer,
so only `SU2_CFD` is kept. Nothing on PATH, the registry or in the archive's
scripts is touched or run.
"""

import io
import os
import platform
import sys
import zipfile
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from typing import NamedTuple

from app.config import default_data_directory
from app.downloads import fetch

VERSION = "8.6.0"
RELEASE = f"https://github.com/su2code/SU2/releases/download/v{VERSION}"


class Build(NamedTuple):
    archive: str
    size: int
    archive_sha256: str
    solver: str
    solver_sha256: str


# Sizes and archive digests are the ones GitHub publishes for the release assets.
BUILDS = {
    "win32": Build(
        f"SU2_v{VERSION}_win64-omp.zip",
        29_350_764,
        "4bc28b656def415b4d22c8274af2473dd719aa5ebfa6bc1c95c08b1bac26508c",
        "SU2_CFD.exe",
        "01f22d0c9de2e9a5feea666f67adf3957f503d2e14ca6fd998a9a28a11417bf7",
    ),
    "linux": Build(
        f"SU2_v{VERSION}_linux64-omp.zip",
        31_553_370,
        "b306dcb7e76caec54e376542916aae14a32abd6c2f6fa8b871ec10ffe80b41ac",
        "SU2_CFD",
        "118b4262d2295d4975e0c51d69938179ec4f277cdfd1564a1c1200c916b59497",
    ),
    # Intel build; Apple silicon runs it through Rosetta 2.
    "darwin": Build(
        f"SU2_v{VERSION}_macos64.zip",
        22_575_435,
        "8f3c0abb25de7d11107920935a258475746500808f22949b6c234d1f27833e8a",
        "SU2_CFD",
        "926a2a230eaa7599be8d7fc42495cc3d6e69bf21933411d78fc112822a24fa71",
    ),
}


def _build() -> Build | None:
    if sys.platform == "linux" and platform.machine().lower() not in {
        "x86_64",
        "amd64",
    }:
        return None
    return BUILDS.get(sys.platform)


def _target(root: Path | None, build: Build) -> Path:
    root = root or default_data_directory() / "tools"
    return root.expanduser().resolve() / f"su2-{VERSION}" / build.solver


def installed(root: Path | None = None) -> Path | None:
    """The managed solver, only while its bytes still match the pinned release."""
    if (build := _build()) is None:
        return None
    path = _target(root, build)
    try:
        intact = sha256(path.read_bytes()).hexdigest() == build.solver_sha256
    except OSError:
        return None
    return path if intact else None


def install(
    root: Path | None = None, progress: Callable[[str], None] = lambda _: None
) -> Path:
    """Return the managed solver, downloading it first when absent or damaged.

    `progress` is called for every received block and may raise to cancel.
    """
    if existing := installed(root):
        return existing
    if (build := _build()) is None:
        raise ValueError(
            "이 운영체제용 SU2 자동 설치는 지원하지 않습니다. SU2 8.x를 설치하고 "
            "SU2_RUN을 bin 폴더로 설정하세요."
        )
    try:
        archive = fetch(
            f"{RELEASE}/{build.archive}",
            build.size,
            build.archive_sha256,
            "SU2",
            VERSION,
            progress,
        )
    except OSError as error:
        raise ValueError(
            "SU2를 내려받지 못했습니다. 인터넷 연결을 확인하거나 직접 설치한 SU2의 "
            f"bin 폴더를 SU2_RUN으로 지정하세요. ({error})"
        ) from error
    progress(f"SU2 {VERSION} 설치 중")
    with zipfile.ZipFile(io.BytesIO(archive)) as contents:
        solver = contents.read(f"bin/{build.solver}")
    if sha256(solver).hexdigest() != build.solver_sha256:
        raise ValueError("SU2 실행 파일의 SHA-256이 일치하지 않아 중단했습니다.")
    target = _target(root, build)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(solver)
        temporary.chmod(0o755)
        # Windows scanners can briefly hold a handle to a new executable.
        for delay in (0.1, 0.4, 1.0, None):
            try:
                os.replace(temporary, target)
                break
            except PermissionError:
                if existing := installed(root):  # another UARC process finished first
                    return existing
                if delay is None:
                    raise
                sleep(delay)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target
