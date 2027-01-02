"""CAD import, whole-rocket STEP conversion, SU2 CFD, and measurement handlers."""

from collections.abc import Callable
from pathlib import Path
from threading import Event
from uuid import uuid4

from app.bridge_handlers._common import bridge_method
from app.schemas import RocketDesign
from app.schemas.aerodynamics import Su2Options


class _StepImport:
    """Progress of a STEP reader download that the window can show and stop."""

    def __init__(self):
        self.cancel = Event()
        self.status = ""

    def progress(self, status: str) -> None:
        if self.cancel.is_set():
            raise ValueError("STEP 가져오기를 취소했습니다.")
        self.status = status


class CadCfdBridgeMixin:
    def _read_step(self, read: Callable[[Path, dict], object]) -> dict | None:
        """Let the user pick a file, then install the STEP reader if it is missing."""
        path = self._choose_input("STEP (*.step;*.stp)")
        if not path:
            return None
        job = _StepImport()
        with self._import_lock:
            if self._import is not None:
                raise ValueError("다른 STEP 파일을 가져오고 있습니다.")
            self._import = job
        tools = self._su2_root.parent / "tools" if self._su2_root else None
        try:
            options = {"tools": tools, "progress": job.progress}
            return read(path, options).model_dump(mode="json")
        finally:
            with self._import_lock:
                self._import = None

    def import_status(self) -> str:
        with self._import_lock:
            return self._import.status if self._import else ""

    def cancel_import(self) -> None:
        with self._import_lock:
            if self._import:
                self._import.cancel.set()

    @bridge_method
    def import_cad_part(
        self, payload_json: str, unit: str, material: str
    ) -> dict | None:
        from app.importers.stl import add_stl

        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        if path := self._choose_input("STL (*.stl)"):
            return add_stl(design, path, unit, material).model_dump(mode="json")
        return None

    @bridge_method
    def import_step_part(
        self, payload_json: str, material: str, index: int
    ) -> dict | None:
        from app.importers.step import add_step

        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        return self._read_step(
            lambda path, options: add_step(design, path, material, index, **options)
        )

    @bridge_method
    def import_step_rocket(self, payload_json: str) -> dict | None:
        from app.importers.step_rocket import import_step_rocket

        self._check_payload(payload_json)
        template = RocketDesign.model_validate_json(payload_json)
        return self._read_step(
            lambda path, options: import_step_rocket(template, path, **options)
        )

    @bridge_method
    def check_assembly(self, payload_json: str) -> dict:
        from app.interference import check_assembly

        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        return check_assembly(design).model_dump(mode="json")

    @bridge_method
    def solve_su2(self, payload_json: str, options_json: str) -> dict:
        """The WebView dispatches calls on worker threads. The two native
        executables run separately and can be stopped during this request.
        """
        from app.su2 import Su2Job

        self._check_payload(payload_json)
        self._check_payload(options_json)
        design = RocketDesign.model_validate_json(payload_json)
        options = Su2Options.model_validate_json(options_json)
        if self._su2_root is None:
            raise ValueError("SU2 작업 폴더가 없습니다.")
        job = Su2Job(self._su2_root / uuid4().hex, self._su2_root.parent / "tools")
        with self._su2_lock:
            if self._su2_job is not None:
                raise ValueError("다른 SU2 해석이 진행 중입니다.")
            self._su2_job = job
        try:
            return job.solve(design, options).model_dump(mode="json")
        finally:
            with self._su2_lock:
                self._su2_job = None

    def su2_status(self) -> str:
        with self._su2_lock:
            return self._su2_job.status if self._su2_job else ""

    def cancel_su2(self) -> None:
        with self._su2_lock:
            if self._su2_job:
                self._su2_job.cancel.set()

    @bridge_method
    def import_component_drag(self) -> dict | None:
        from app.importers.measurements import read_component_drag

        if path := self._choose_input("Drag table (*.csv)"):
            return read_component_drag(path).model_dump(mode="json")
        return None

    @bridge_method
    def import_flight_record(self) -> dict | None:
        from app.importers.flight_record import read_flight_record

        if path := self._choose_input("Flight record (*.csv)"):
            return read_flight_record(path).model_dump(mode="json")
        return None

    @bridge_method
    def import_measurements(self) -> dict | None:
        from app.importers.measurements import read_measurements

        if path := self._choose_input("Measurements (*.csv)"):
            return read_measurements(path).model_dump(mode="json")
        return None
