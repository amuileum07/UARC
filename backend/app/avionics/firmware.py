"""Keep each microcontroller's code folder and test it in a separate process."""

import json
import multiprocessing
import re
import shutil
import sys
import tempfile
from argparse import Namespace
from datetime import UTC, datetime
from multiprocessing.connection import Connection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread

from app.config import bundled_file
from app.design import compile_design
from app.schemas import RocketDesign, SensorSuite
from app.schemas.firmware import (
    FirmwareCase,
    FirmwareInventory,
    FirmwareResult,
    Mcu,
    McuSettings,
)
from app.storage import atomic_json
from app.storage_snapshots import collect_input_references

from .bench_build import CompileError, build_native, is_flight_tree
from .labels import ISSUES, label
from .libraries import LibraryStore
from .toolchain import find_compiler

MAX_MCUS = 16
SERIAL_CHARS = 4000


def code_kind(folder: Path) -> str:
    """Recognise the club's flight tree, else a sketch, else explain."""
    from .sketch import read_project

    if is_flight_tree(folder):
        return "flight"
    read_project(folder)
    return "sketch"


def prepare_design(design: RocketDesign) -> RocketDesign:
    """A single full flight of the design, with sensors for the code to read."""
    design = design.model_copy(deep=True)
    default = SensorSuite.model_validate_json(
        bundled_file("examples/avionics-sensors.json").read_bytes()
    )
    sensors = design.flight.sensors or default
    for kind in ("barometer", "accelerometer", "gyroscope"):
        if getattr(sensors, kind) is None:
            setattr(sensors, kind, getattr(default, kind))
    design.flight.sensors = sensors
    design.flight.monte_carlo = None
    design.flight.simulation_mode = "6 DOF"
    design.flight.terminate_on_apogee = False
    config, _ = compile_design(design)
    if len(config.rocket.parachutes) != 1:
        raise ValueError(
            f"낙하산이 1개인 설계로 시험하세요. 지금은 {len(config.rocket.parachutes)}개입니다."
        )
    if design.flight.initial_solution is not None:
        raise ValueError("초기 상태를 비우고 발사대에서 시작하는 설계로 시험하세요.")
    if config.environment.atmosphere_type not in {
        "standard_atmosphere",
        "custom_atmosphere",
    }:
        raise ValueError("표준 대기나 적용한 기상 자료로 시험하세요.")
    return design


def resolve_inputs(design: RocketDesign, resolve) -> RocketDesign:
    """Turn imported asset names into this application's own input files."""
    payload = design.model_dump(mode="json")
    view = {**payload, "rocket": payload}
    for model, field in collect_input_references(view):
        if isinstance(model[field], str):
            model[field] = str(resolve(model[field]))
    return RocketDesign.model_validate_json(json.dumps(payload))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _case(name, issues, offset) -> FirmwareCase:
    return FirmwareCase(
        name=name,
        label=label(name),
        passed=not issues,
        issues=[ISSUES.get(key, key) for key in issues],
        offset_s=offset,
    )


def _test_flight_tree(folder, design, compiler, output, progress) -> FirmwareResult:
    from .offline import run_suite

    with TemporaryDirectory(prefix="uarc-firmware-") as temporary:
        build = Path(temporary) / "build"
        manifest = build_native(folder, build, compiler, offline=True)
        passed = run_suite(
            Namespace(
                design=design,
                sensors=None,
                short_design=None,
                monte_carlo=None,
                criteria=bundled_file("examples/avionics-criteria.json"),
                original=build,
                candidate=None,
                output=output,
                replay=[],
                radios=None,
                realtime=False,
            ),
            progress,
        )
    summary = json.loads((output / "summary.json").read_bytes())
    return FirmwareResult(
        state="passed" if passed else "failed",
        finished_at=_now(),
        code="flight",
        source_id=manifest["source_id"],
        message=""
        if summary["source_separation"] is not False
        else "빌드 설정에 물리 출력과 시험 입력이 함께 켜져 있습니다.",
        cases=[
            _case(
                case["name"],
                [key for key, met in case["checks"].items() if not met],
                case.get("offset_s"),
            )
            for case in summary["cases"]
        ],
    )


def _test_sketch(
    folder, design, compiler, output, progress, mcu, libraries
) -> FirmwareResult:
    from .firmware_sensors import SensorPair
    from .offline import write_rows
    from .report import render_sketch_report
    from .sketch import build_sketch, cases, describe_modules, judge, run_case

    if not mcu.deploy_pins:
        raise ValueError("사출 신호가 나가는 핀 번호를 먼저 입력하세요.")
    config, _ = compile_design(design)
    output.mkdir(parents=True)
    results, records, serial = [], [], ""
    with TemporaryDirectory(prefix="uarc-firmware-") as temporary:
        build = Path(temporary) / "build"
        build.mkdir()
        source_id = build_sketch(
            folder,
            build,
            compiler,
            mcu.board,
            SensorPair.from_suite(design.flight.sensors),
            libraries,
        )
        for name, armed, fault in cases(mcu):
            progress(name)
            log = output / f"{name}.serial.txt"
            try:
                result, rows = run_case(
                    name, armed, fault, build, source_id, config, mcu, log
                )
            finally:
                if name == "nominal" and log.is_file():
                    serial = log.read_text("utf-8", "replace")[-SERIAL_CHARS:]
            write_rows(output / f"{name}.csv", rows)
            issues = judge(name, result, rows, mcu)
            results.append(_case(name, issues, result["offset_s"]))
            records.append((results[-1], result, rows))
    (output / "index.html").write_text(
        render_sketch_report(mcu, records, source_id, design.flight.sensors),
        encoding="utf-8",
    )
    return FirmwareResult(
        state="passed" if all(case.passed for case in results) else "failed",
        finished_at=_now(),
        code="sketch",
        source_id=source_id,
        cases=results,
        serial_text=serial,
        modules=describe_modules(records[0][1]["modules"], mcu),
    )


def run_test(
    folder: Path,
    design: RocketDesign,
    mcu: McuSettings,
    output: Path,
    libraries: LibraryStore | None = None,
    progress=lambda name: None,
) -> FirmwareResult:
    compiler = find_compiler()
    if compiler is None:
        raise ValueError("C++ 컴파일러가 없습니다. 설치한 뒤 다시 확인하세요.")
    kind = code_kind(folder)
    design = prepare_design(design)
    if kind == "flight":
        return _test_flight_tree(folder, design, compiler, output, progress)
    return _test_sketch(folder, design, compiler, output, progress, mcu, libraries)


def _worker(
    folder: str,
    design_json: str,
    mcu_json: str,
    output: str,
    libraries: str,
    temporary: str,
    sender: Connection,
) -> None:
    """Child process entry. A cancelled test never touches the application."""
    from app.simulation.worker import _watch_parent

    Thread(target=_watch_parent, name="parent-watch", daemon=True).start()
    # The parent removes this folder even when it stops this process.
    tempfile.tempdir = temporary
    try:
        result = run_test(
            Path(folder),
            RocketDesign.model_validate_json(design_json),
            McuSettings.model_validate_json(mcu_json),
            Path(output),
            LibraryStore(Path(libraries)),
            lambda name: sender.send(("progress", label(name))),
        )
    except (CompileError, ValueError, RuntimeError, ArithmeticError, OSError) as error:
        result = FirmwareResult(
            state="error", finished_at=_now(), message=str(error)[:6000]
        )
    sender.send(("result", result.model_dump_json()))


class FirmwareTests:
    """The user's microcontroller list and at most one running test."""

    def __init__(self, root: Path, libraries: Path, resolve=None):
        self.root = root
        self.libraries = libraries
        self._resolve = resolve
        self._lock = Lock()
        self._process = None
        self._testing: str | None = None
        self._cancelled = False
        self.status = ""

    @property
    def _path(self) -> Path:
        return self.root / "mcus.json"

    def _load(self) -> dict[str, Mcu]:
        if not self._path.is_file():
            return {}
        entries = [
            Mcu.model_validate(item) for item in json.loads(self._path.read_bytes())
        ]
        return {entry.settings.id: entry for entry in entries}

    def _save(self, entries: dict[str, Mcu]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        atomic_json(self._path, [e.model_dump(mode="json") for e in entries.values()])

    def _entry(self, entries: dict[str, Mcu], identifier: str) -> Mcu:
        if identifier not in entries:
            raise ValueError("목록에서 MCU를 찾을 수 없습니다.")
        return entries[identifier]

    def inventory(self) -> FirmwareInventory:
        with self._lock:
            entries, testing = list(self._load().values()), self._testing
        system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
        return FirmwareInventory(
            compiler=find_compiler(),
            platform=system,
            testing=testing,
            mcus=entries,
        )

    def save(self, settings: McuSettings) -> None:
        """Changed settings invalidate the earlier result."""
        from .sketch import BOARDS, SERIAL_PORTS

        limit = BOARDS[settings.board][0]
        if any(pin > limit for pin in settings.pins):
            raise ValueError(f"이 보드의 핀 번호는 {limit}번까지입니다.")
        ports = SERIAL_PORTS[settings.board]
        if max(settings.gps_serial or 0, settings.lora_serial or 0) > ports:
            raise ValueError(f"이 보드의 시리얼 포트는 Serial{ports}까지입니다.")
        with self._lock:
            entries = self._load()
            old = entries.get(settings.id)
            if old is None and len(entries) >= MAX_MCUS:
                raise ValueError(f"MCU는 {MAX_MCUS}개까지 추가할 수 있습니다.")
            if old is None:
                entries[settings.id] = Mcu(settings=settings)
            elif old.settings != settings:
                same = {"name", "reference"}
                changed = old.settings.model_dump(exclude=same) != settings.model_dump(
                    exclude=same
                )
                entries[settings.id] = old.model_copy(
                    update={
                        "settings": settings,
                        **({"result": None} if changed else {}),
                    }
                )
            self._save(entries)

    def remove(self, identifier: str) -> None:
        """Forget the entry and its report. The code folder stays untouched."""
        with self._lock:
            entries = self._load()
            self._entry(entries, identifier)
            del entries[identifier]
            self._save(entries)
        shutil.rmtree(self._report(identifier), ignore_errors=True)

    def choose(self, identifier: str, folder: Path) -> None:
        kind = code_kind(folder)
        with self._lock:
            entries = self._load()
            entry = self._entry(entries, identifier)
            entries[identifier] = entry.model_copy(
                update={"folder": str(folder), "code": kind, "result": None}
            )
            self._save(entries)

    def _report(self, identifier: str) -> Path:
        if not re.fullmatch("[0-9a-f]{32}", identifier):
            raise ValueError("목록에서 MCU를 찾을 수 없습니다.")
        return self.root / "reports" / identifier

    def report_file(self, identifier: str) -> Path:
        path = self._report(identifier) / "index.html"
        if not path.is_file():
            raise ValueError("먼저 시험을 실행하세요.")
        return path

    def run(self, identifier: str, design: RocketDesign) -> None:
        with self._lock:
            if self._process is not None:
                raise ValueError("다른 펌웨어 시험이 진행 중입니다.")
            entry = self._entry(self._load(), identifier)
            if entry.folder is None:
                raise ValueError("이 MCU의 코드 폴더를 먼저 선택하세요.")
            if self._resolve is not None:
                design = resolve_inputs(design, self._resolve)
            output = self._report(identifier)
            shutil.rmtree(output, ignore_errors=True)
            temporary = TemporaryDirectory(
                prefix="uarc-firmware-", ignore_cleanup_errors=True
            )
            context = multiprocessing.get_context("spawn")
            receiver, sender = context.Pipe(duplex=False)
            process = context.Process(
                target=_worker,
                args=(
                    entry.folder,
                    design.model_dump_json(),
                    entry.settings.model_dump_json(),
                    str(output),
                    str(self.libraries),
                    temporary.name,
                    sender,
                ),
                name="firmware-test",
                daemon=True,
            )
            process.start()
            sender.close()
            self._process, self._testing = process, identifier
            self._cancelled, self.status = False, ""
        result = None
        count = 0
        try:
            while result is None:
                kind, value = receiver.recv()
                if kind == "result":
                    result = FirmwareResult.model_validate_json(value)
                else:
                    count += 1
                    self.status = f"{count} · {value}"
        except EOFError:
            result = FirmwareResult(
                state="error",
                finished_at=_now(),
                message="시험을 취소했습니다."
                if self._cancelled
                else "시험 프로세스가 중단되었습니다.",
            )
        finally:
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
            process.close()
            receiver.close()
            temporary.cleanup()
            with self._lock:
                self._process = None
        with self._lock:
            self._testing, self.status = None, ""
            entries = self._load()
            current = entries.get(identifier)
            # Settings or the folder may have changed while the test ran.
            if current and (current.settings, current.folder) == (
                entry.settings,
                entry.folder,
            ):
                entries[identifier] = current.model_copy(
                    update={"result": result, "code": result.code or current.code}
                )
                self._save(entries)

    def cancel(self) -> None:
        with self._lock:
            if self._process is not None:
                self._cancelled = True
                self._process.terminate()
