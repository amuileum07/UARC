"""Install the pinned STEP reader and mesher into UARC's data directory on demand.

Open CASCADE and Gmsh are large, and Gmsh is AGPL, so UARC neither bundles nor
depends on them. The official PyPI wheels are unpacked as plain files: no
installer runs, and the Python environment UARC itself uses is left alone. Only
a separate worker process imports them.
"""

import io
import json
import platform
import shutil
import sys
import zipfile
from collections.abc import Callable
from hashlib import file_digest
from importlib.util import find_spec
from pathlib import Path
from tempfile import mkdtemp
from time import sleep, time
from typing import NamedTuple

from app.config import default_data_directory
from app.downloads import fetch

HOST = "https://files.pythonhosted.org/packages/"
MANIFEST = "uarc-files.json"


class Wheel(NamedTuple):
    path: str
    size: int
    sha256: str


class Tool(NamedTuple):
    name: str
    module: str
    version: str
    wheels: dict[str, Wheel]


_OCP = "cadquery_ocp_novtk-8.0.1.1.0-cp313-cp313"
_GMSH = "gmsh-5.0.0-py2.py3-none"

# Sizes and digests are the ones PyPI publishes for these files.
STEP_READER = Tool(
    "Open CASCADE",
    "OCP",
    "8.0.1.1.0",
    {
        "win32-x86_64": Wheel(
            "b7/e8/5ddcb4b0633eccd81bda22e9a30d5eaa668088fdcfa65bbd6bc9f501bb1f/"
            f"{_OCP}-win_amd64.whl",
            47_750_971,
            "7dec43cd08a4600d970ee60a358a4c4e0f88a64261ac38e5fe55a29704f18f81",
        ),
        "darwin-arm64": Wheel(
            "c0/b3/3b898e721d70d2781835a5e7721a0f01c60d7ac91684a5ffee6e1b8b210b/"
            f"{_OCP}-macosx_11_0_arm64.whl",
            63_092_379,
            "78b9033a47d72049b290c18e2c4c80bffc56c055b52eb60f49aca76550a9ddc8",
        ),
        "darwin-x86_64": Wheel(
            "24/dc/cdb537c26b5eab1b4ae7ca7fc08072e112aa77c8c899d7f56491c2e9776c/"
            f"{_OCP}-macosx_11_0_x86_64.whl",
            67_945_939,
            "d0f3747b7e486f315793d4d4166daf5146ad6088beae8ddc950193d2513b1ca8",
        ),
        "linux-x86_64": Wheel(
            "92/2a/2c6847d6a1e73c6aeea20271709ac1aae24092b898ff3cf23f3b1587ca83/"
            f"{_OCP}-manylinux_2_28_x86_64.whl",
            66_809_073,
            "65c56795870b1249a0ad9ef0814a38844be64bcdc2b86beaab01f9416edcc14b",
        ),
        "linux-arm64": Wheel(
            "2d/8f/bcd627f307f4eb90861aeb536b687b9133f28e999827123178e1c6577020/"
            f"{_OCP}-manylinux_2_28_aarch64.whl",
            61_496_158,
            "3f47080e5e4381f0ad8bed14cd19fd16f006550abec441db54f7ec417ebb1ac0",
        ),
    },
)
MESHER = Tool(
    "Gmsh",
    "gmsh",
    "5.0.0",
    {
        "win32-x86_64": Wheel(
            "05/fd/7206b41ca0b1d2e5b17ea5ce4b7a9071ccb5bc3d04221e01fb54a02f2198/"
            f"{_GMSH}-win_amd64.whl",
            47_916_102,
            "f1883d840c1bccfd23b15076d039f20d1ddc04789ff142e12120f6e29d1b0ff8",
        ),
        "darwin-arm64": Wheel(
            "98/36/0baa49459a99df2724914e987b61d329a7fbe626f5959c6be7e3617f9e24/"
            f"{_GMSH}-macosx_12_0_arm64.whl",
            42_163_068,
            "0d1fa485effbaf8a6c11b1510f66480f0dbc01a670660cc83df48771778bb257",
        ),
        "darwin-x86_64": Wheel(
            "73/c1/9a2c69f38909a1b2b62f32cdba19f170de0809354fce1b290becc5941503/"
            f"{_GMSH}-macosx_10_15_x86_64.whl",
            46_229_917,
            "d29001dcf9719a1694ba56291c19366aab7daea4f11df4c1112a6f759722932f",
        ),
        "linux-x86_64": Wheel(
            "f6/f6/444292fa35882bda23429132be558dfe4cbef042c81a8eef2a6d6b1cadcd/"
            f"{_GMSH}-manylinux_2_24_x86_64.whl",
            38_239_028,
            "7560085811efe641a2f8dbc842f0751b2e0768829882e1e8f0d51843325ce551",
        ),
    },
)


def _wheel(tool: Tool) -> Wheel | None:
    machine = platform.machine().lower()
    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    return tool.wheels.get(f"{sys.platform}-{machine}")


def _target(tool: Tool, root: Path | None) -> Path:
    root = root or default_data_directory() / "tools"
    return root.expanduser().resolve() / f"{tool.module.lower()}-{tool.version}"


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def installed(tool: Tool, root: Path | None = None) -> Path | None:
    """The managed folder, only while every file is as it was unpacked."""
    target = _target(tool, root)
    try:
        files = json.loads((target / MANIFEST).read_bytes())
        intact = files and all(_digest(target / n) == d for n, d in files.items())
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return target if intact else None


def _needed(name: str) -> bool:
    """Skip Gmsh's headers, import library, tutorials and launcher scripts."""
    _, data, rest = name.partition(".data/")
    if not data:
        return True
    return (
        rest.startswith("data/share/doc/")
        and "license" in rest.lower()
        or (rest.startswith("data/lib/") and not rest.endswith((".lib", ".jl")))
    )


def _unpack(wheel: bytes, folder: Path, check: Callable[[], None]) -> None:
    files = {}
    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        for entry in archive.infolist():
            if entry.is_dir() or not _needed(entry.filename):
                continue
            check()
            # An installer would copy "<package>.data/data/*" into sys.prefix.
            entry.filename = entry.filename.rpartition(".data/data/")[2]
            path = Path(archive.extract(entry, folder))
            files[path.relative_to(folder).as_posix()] = _digest(path)
    (folder / MANIFEST).write_text(json.dumps(files), encoding="utf-8")


def _publish(tool: Tool, folder: Path, root: Path | None) -> None:
    target = _target(tool, root)
    # Windows scanners can briefly hold handles to newly written libraries.
    for delay in (0.1, 0.4, 1.0, 3.0, None):
        try:
            if target.exists():
                shutil.rmtree(target)
            folder.rename(target)
            return
        except OSError:
            if installed(tool, root):  # another UARC process finished first
                return
            if delay is None:
                raise
            sleep(delay)


def install(
    tool: Tool,
    root: Path | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> Path:
    """Return the managed folder, downloading it first when absent or damaged.

    `progress` is called for every received block and may raise to cancel.
    """
    if existing := installed(tool, root):
        return existing
    if (wheel := _wheel(tool)) is None:
        raise ValueError(
            f"이 컴퓨터용 {tool.name} 자동 설치는 지원하지 않습니다. "
            "다른 컴퓨터에서 변환하거나 해석한 .uarc 파일은 열 수 있습니다."
        )
    try:
        data = fetch(
            HOST + wheel.path,
            wheel.size,
            wheel.sha256,
            tool.name,
            tool.version,
            progress,
        )
    except OSError as error:
        raise ValueError(
            f"{tool.name} 파일을 내려받지 못했습니다. 인터넷 연결을 확인한 뒤 다시 "
            f"시도하세요. ({error})"
        ) from error
    target = _target(tool, root)
    message = f"{tool.name} {tool.version} 설치 중"
    folder = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        for stale in target.parent.glob(".unpack-*"):  # left by a closed app
            if stale.stat().st_mtime < time() - 3600:
                shutil.rmtree(stale, ignore_errors=True)
        folder = Path(mkdtemp(prefix=".unpack-", dir=target.parent))
        _unpack(data, folder, lambda: progress(message))
        _publish(tool, folder, root)
    except OSError as error:
        raise ValueError(
            f"{tool.name} 파일을 설치하지 못했습니다. 남은 저장 공간과 앱 데이터 "
            f"폴더의 쓰기 권한을 확인하세요. ({error})"
        ) from error
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
    return target


def worker_command(
    tool: Tool,
    script: Path,
    flag: str,
    root: Path | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> list[str]:
    """Start `script` where it can import `tool`, installing the tool if needed.

    A package the user added to their own Python environment takes precedence.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, flag, str(install(tool, root, progress))]
    own = find_spec(tool.module) is not None
    packages = "" if own else str(install(tool, root, progress))
    return [sys.executable, "-P", str(script), packages]
