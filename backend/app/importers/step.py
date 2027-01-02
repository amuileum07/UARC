"""Read STEP solids once. Saved designs need only their portable triangle data."""

import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from app.importers.stl import make_part, read_stl
from app.python_tools import STEP_READER, worker_command
from app.schemas.design import CadPartDesign, CadSolid, RocketDesign

LIMIT = 16 * 1024**2


def read_step(
    path: Path,
    index: int = 0,
    *,
    airframe: bool = False,
    tools: Path | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> tuple[list[CadSolid], dict[str, list]]:
    """Return solids and, for an airframe, its cylinder and curved-face records.

    The STEP reader is installed into `tools` first when this PC lacks it.
    `progress` reports that download and may raise to cancel it.
    """
    if (
        path.suffix.lower() not in (".step", ".stp")
        or type(index) is not int
        or not 0 <= index <= 128
    ):
        raise ValueError("STEP 파일과 솔리드 번호(0–128)를 확인하세요.")
    with path.open("rb") as f:
        raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT or not raw.lstrip().startswith(b"ISO-10303-21;"):
        raise ValueError("16 MiB 이하의 STEP 파일을 선택하세요.")
    digest = hashlib.sha256(raw).hexdigest()
    worker = Path(__file__).resolve().with_name("step_worker.py")
    command = worker_command(STEP_READER, worker, "--step-worker", tools, progress)
    progress("")
    solids = []
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        try:
            finished = subprocess.run(
                [*command, str(index), *(["--airframe"] if airframe else [])],
                cwd=folder,
                input=raw,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("STEP 변환 제한 시간 60초를 초과했습니다.") from exc
        report = folder / "result.json"
        if finished.returncode or not report.is_file():
            raise ValueError(
                "STEP 변환 프로세스가 중단되었습니다. 단순화한 형상을 사용하세요."
            )
        result = json.loads(report.read_bytes())
        if "error" in result:
            raise ValueError(result["error"])
        for key, volume in result["volumes"].items():
            number = int(key)
            body = read_stl(folder / f"{number}.stl", "mm")
            solids.append(
                body.model_copy(
                    update={
                        "filename": path.name,
                        "sha256": digest,
                        "step_index": number,
                        "step_volume_m3": volume,
                    }
                )
            )
    return solids, {key: result.get(key, []) for key in ("cylinders", "curved")}


def add_step(
    design: RocketDesign, path: Path, material: str, index: int = 0, **options
) -> CadPartDesign:
    solids, _ = read_step(path, index, **options)
    name = f"{path.stem} #{index}" if index else path.stem
    return make_part(design, name, material, solids)
