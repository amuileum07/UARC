"""Small JSON boundary exposed to the desktop UI through pywebview."""

import json
import logging
from functools import wraps
from inspect import signature
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic
from typing import Literal
from uuid import uuid4

from pydantic import TypeAdapter

from app.avionics.libraries import LibraryStore
from app.config import bundled_file
from app.design import compile_design
from app.desktop_runtime import open_external_url
from app.schemas import (
    CadPartDesign,
    Circuit,
    ComponentDrag,
    CsvSource,
    DesignPreview,
    DesignReport,
    EnvironmentConfig,
    FlightConfig,
    FlightSummary,
    ImportedFile,
    LocationResult,
    LocationSearch,
    MeasurementEstimate,
    MotorConfig,
    OpenRocketImport,
    OpenRocketOptions,
    RocketConfig,
    RocketDesign,
    RunRecord,
    SavedDesignRecord,
    SimulationConfig,
    TelemetryQuery,
    TelemetryResult,
    TerrainImportOptions,
    TerrainRequest,
    WeatherImportOptions,
    WeatherProfile,
    WeatherRequest,
    WeatherTable,
)
from app.schemas.aerodynamics import Su2Options
from app.schemas.analysis import SensorPreset
from app.schemas.design import StepRocketImport
from app.schemas.diagnostics import FrontendError
from app.schemas.libraries import InstallRequest, LibraryInventory, LibraryRelease
from app.simulation.jobs import JobManager
from app.storage import MAX_PAYLOAD_BYTES
from app.terrain import check_elevation, fetch_terrain
from app.weather import fetch_weather, search_locations

ConfigKind = Literal[
    "environment",
    "motor",
    "rocket",
    "flight",
    "simulation",
    "design",
    "openrocket_options",
]
_CONFIG_ADAPTERS = {
    "environment": TypeAdapter(EnvironmentConfig),
    "motor": TypeAdapter(MotorConfig),
    "rocket": TypeAdapter(RocketConfig),
    "flight": TypeAdapter(FlightConfig),
    "simulation": TypeAdapter(SimulationConfig),
    "design": TypeAdapter(RocketDesign),
    "openrocket_options": TypeAdapter(OpenRocketOptions),
}
_RESULT_MODELS = {
    "run": RunRecord,
    "summary": FlightSummary,
    "telemetry": TelemetryResult,
    "design_report": DesignReport,
    "design_preview": DesignPreview,
    "saved_design": SavedDesignRecord,
    "imported_file": ImportedFile,
    "openrocket": OpenRocketImport,
    "location": LocationResult,
    "weather": WeatherProfile,
    "weather_table": WeatherTable,
    "cad_part": CadPartDesign,
    "step_rocket": StepRocketImport,
    "circuit": Circuit,
    "component_drag": ComponentDrag,
    "measurement_estimate": MeasurementEstimate,
    "sensor_preset": SensorPreset,
    "library_inventory": LibraryInventory,
    "library_release": LibraryRelease,
}


_LOGGER = logging.getLogger(__name__)


def _logged_call(method):
    call_signature = signature(method)

    @wraps(method)
    def call(self, *args, **kwargs):
        call_id = uuid4().hex[:12]
        started = monotonic()
        try:
            # Keep payload contents and file paths out of the application log.
            parameters = {
                name: {"type": type(value).__name__, "length": len(value)}
                if isinstance(value, (str, list, dict))
                else {"type": type(value).__name__}
                for name, value in call_signature.bind(
                    self, *args, **kwargs
                ).arguments.items()
                if name != "self"
            }
            _LOGGER.info(
                "Bridge started method=%s call=%s parameters=%s",
                method.__name__,
                call_id,
                json.dumps(parameters),
            )
            result = method(self, *args, **kwargs)
        except Exception:
            _LOGGER.exception(
                "Bridge failed method=%s call=%s elapsed_ms=%.1f",
                method.__name__,
                call_id,
                (monotonic() - started) * 1000,
            )
            raise
        run_id = result.get("run_id") if isinstance(result, dict) else None
        _LOGGER.info(
            "Bridge completed method=%s call=%s elapsed_ms=%.1f run_id=%s",
            method.__name__,
            call_id,
            (monotonic() - started) * 1000,
            run_id,
        )
        return result

    # pywebview 6.2 uses getfullargspec(), which ignores functools.wraps alone.
    call.__signature__ = call_signature
    return call


class DesktopBridge:
    """Public methods are exposed as window.pywebview.api methods.

    Calls validate or submit work promptly; solvers run in disposable processes.
    """

    def __init__(
        self,
        jobs: JobManager | None = None,
        *,
        initial_design: RocketDesign | None = None,
        library_dir: Path | None = None,
    ):
        self._jobs = jobs
        self._initial_design = initial_design
        if library_dir is None and jobs is not None:
            library_dir = jobs.data_directory / "libraries"
        self._libraries = LibraryStore(library_dir)
        self._su2_root = (
            jobs.data_directory / "su2"
            if jobs
            else (library_dir / "su2" if library_dir else None)
        )
        self._su2_lock = Lock()
        self._su2_job = None
        self._library_slot = BoundedSemaphore(1)
        self._preview_slots = BoundedSemaphore(1)
        self._site_slots = BoundedSemaphore(2)
        self._error_lock = Lock()
        self._error_window = monotonic()
        self._error_count = 0

    def report_frontend_error(self, payload_json: str) -> bool:
        """Accept bounded diagnostics without accepting a destination path."""
        if not isinstance(payload_json, str) or len(payload_json) > 32_768:
            raise ValueError("Frontend diagnostic exceeds 32 KiB.")
        if len(payload_json.encode("utf-8")) > 32_768:
            raise ValueError("Frontend diagnostic exceeds 32 KiB.")
        report = FrontendError.model_validate_json(payload_json)
        with self._error_lock:
            now = monotonic()
            if now - self._error_window >= 60:
                self._error_window, self._error_count = now, 0
            self._error_count += 1
            if self._error_count > 60:
                if self._error_count == 61:
                    _LOGGER.warning(
                        "Frontend diagnostics rate limit reached (60/minute)"
                    )
                return False
            _LOGGER.error("Frontend error %s", report.model_dump_json())
        return True

    @staticmethod
    def _check_payload(payload: str) -> None:
        if not isinstance(payload, str):
            raise TypeError("The payload must be JSON text.")
        if (
            len(payload) > MAX_PAYLOAD_BYTES
            or len(payload.encode("utf-8")) > MAX_PAYLOAD_BYTES
        ):
            raise ValueError("JSON payload exceeds the 2 MiB limit.")

    def _manager(self) -> JobManager:
        if self._jobs is None:
            raise RuntimeError("Simulation services are not configured.")
        return self._jobs

    @_logged_call
    def validate_config(self, kind: ConfigKind, payload_json: str) -> dict[str, object]:
        """Validate JSON from JS without relaxing strict Python DTO validation.

        JSON mode accepts arrays for tuple fields, such as inertia and curves.
        Validation errors propagate as rejected JavaScript promises.
        """
        self._check_payload(payload_json)
        try:
            adapter = _CONFIG_ADAPTERS[kind]
        except KeyError as error:
            raise ValueError(f"Unknown configuration kind: {kind}") from error
        config = adapter.validate_json(payload_json)
        return json.loads(config.model_dump_json())

    @_logged_call
    def get_config_schema(self, kind: ConfigKind) -> dict:
        try:
            return _CONFIG_ADAPTERS[kind].json_schema()
        except KeyError as error:
            raise ValueError(f"Unknown configuration kind: {kind}") from error

    @_logged_call
    def get_result_schema(self, kind: str) -> dict:
        try:
            return _RESULT_MODELS[kind].model_json_schema()
        except KeyError as error:
            raise ValueError(f"Unknown result kind: {kind}") from error

    @_logged_call
    def get_example_design(self) -> dict:
        """Bundled starting design with terrain-following enabled for the editor."""
        if self._initial_design is not None:
            return self._initial_design.model_dump(mode="json")
        design = RocketDesign.model_validate_json(
            bundled_file("examples/design.json").read_text(encoding="utf-8")
        )
        design.environment.elevation_mode = "terrain"
        return design.model_dump(mode="json")

    @_logged_call
    def get_material_catalog(self) -> dict:
        from app.materials import material_catalog

        return material_catalog()

    @_logged_call
    def get_sensor_presets(self) -> list[dict]:
        from app.sensor_presets import PRESETS

        return [preset.model_dump(mode="json") for preset in PRESETS]

    @staticmethod
    def _choose_input(pattern: str) -> Path | None:
        import webview

        files = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=False, file_types=(pattern,)
        )
        return Path(files[0]) if files else None

    @_logged_call
    def import_cad_part(
        self, payload_json: str, unit: str, material: str
    ) -> dict | None:
        from app.importers.stl import add_stl

        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        if path := self._choose_input("STL (*.stl)"):
            return add_stl(design, path, unit, material).model_dump(mode="json")
        return None

    @_logged_call
    def import_step_part(
        self, payload_json: str, material: str, index: int
    ) -> dict | None:
        from app.importers.step import add_step

        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        if path := self._choose_input("STEP (*.step;*.stp)"):
            return add_step(design, path, material, index).model_dump(mode="json")
        return None

    @_logged_call
    def import_step_rocket(self, payload_json: str) -> dict | None:
        from app.importers.step_rocket import import_step_rocket

        self._check_payload(payload_json)
        template = RocketDesign.model_validate_json(payload_json)
        if path := self._choose_input("STEP (*.step;*.stp)"):
            return import_step_rocket(template, path).model_dump(mode="json")
        return None

    @_logged_call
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
        job = Su2Job(self._su2_root / uuid4().hex)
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

    @_logged_call
    def import_component_drag(self) -> dict | None:
        from app.importers.measurements import read_component_drag

        if path := self._choose_input("Drag table (*.csv)"):
            return read_component_drag(path).model_dump(mode="json")
        return None

    @_logged_call
    def import_measurements(self) -> dict | None:
        from app.importers.measurements import read_measurements

        if path := self._choose_input("Measurements (*.csv)"):
            return read_measurements(path).model_dump(mode="json")
        return None

    @_logged_call
    def import_schematic(self, payload_json: str) -> dict | None:
        from app.avionics.schematic import apply_circuit, read_circuit

        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        path = self._choose_input("Circuit (*.tel;*.kicad_sch;*.net;*.xml;*.csv)")
        if not path:
            return None
        updated = apply_circuit(design, read_circuit(path))
        self._check_payload(updated.model_dump_json())
        return updated.model_dump(mode="json")

    @_logged_call
    def library_inventory(self) -> dict:
        return self._libraries.inventory().model_dump(mode="json")

    @_logged_call
    def search_libraries(self, query: str) -> list[dict]:
        if not isinstance(query, str) or len(query) > 500:
            raise ValueError("라이브러리 이름을 입력하세요.")
        if not self._library_slot.acquire(blocking=False):
            raise RuntimeError("라이브러리 작업이 진행 중입니다.")
        try:
            return [r.model_dump(mode="json") for r in self._libraries.search(query)]
        finally:
            self._library_slot.release()

    @_logged_call
    def install_library(self, request_json: str) -> list[dict]:
        self._check_payload(request_json)
        request = TypeAdapter(InstallRequest).validate_json(request_json)
        if not self._library_slot.acquire(blocking=False):
            raise RuntimeError("라이브러리 작업이 진행 중입니다.")
        try:
            return [r.model_dump(mode="json") for r in self._libraries.install(request)]
        finally:
            self._library_slot.release()

    @_logged_call
    def select_library_zip(self) -> list[dict]:
        import webview

        if not self._library_slot.acquire(blocking=False):
            raise RuntimeError("라이브러리 작업이 진행 중입니다.")
        try:
            selected = webview.windows[0].create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=("Arduino / PlatformIO (*.zip)",),
            )
            return (
                [self._libraries.local(Path(selected[0])).model_dump(mode="json")]
                if selected
                else []
            )
        finally:
            self._library_slot.release()

    @_logged_call
    def open_sensor_reference(self, kind: str, preset_id: str) -> bool:
        from app.sensor_presets import sensor_preset

        if not open_external_url(sensor_preset(kind, preset_id).url):
            raise RuntimeError("기본 브라우저에서 데이터시트를 열 수 없습니다.")
        return True

    @_logged_call
    def open_material_reference(self, reference_id: str) -> bool:
        from app.materials import material_catalog

        sources = material_catalog()["sources"]
        if reference_id not in sources:
            raise ValueError("등록되지 않은 재질 자료입니다.")
        if not open_external_url(sources[reference_id]["url"]):
            raise RuntimeError("기본 브라우저에서 자료를 열 수 없습니다.")
        return True

    @_logged_call
    def get_terrain(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        request = TerrainRequest.model_validate_json(payload_json)
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError(
                "장소·기상·지형 요청이 진행 중입니다. 잠시 후 다시 요청하세요."
            )
        try:
            return fetch_terrain(request).model_dump(mode="json")
        finally:
            self._site_slots.release()

    @_logged_call
    def open_terrain_portal(self, provider: str) -> bool:
        from app.terrain_sources import PORTALS

        if provider not in PORTALS:
            raise ValueError("지원하지 않는 데이터 발급 사이트입니다.")
        if not open_external_url(PORTALS[provider]):
            raise RuntimeError(
                "기본 브라우저를 열 수 없습니다. 표시된 사이트 주소를 직접 여세요."
            )
        return True

    @_logged_call
    def select_terrain_file(self, payload_json: str) -> dict | None:
        """Read only a native-dialog-authorized raster; freeze the sampled window."""
        import webview

        from app.terrain_sources import import_dem

        self._check_payload(payload_json)
        options = TerrainImportOptions.model_validate_json(payload_json)
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError("지형 요청이 진행 중입니다. 잠시 후 다시 요청하세요.")
        try:
            selected = webview.windows[0].create_file_dialog(
                webview.FileDialog.OPEN, allow_multiple=False
            )
            return (
                import_dem(Path(selected[0]), options).model_dump(mode="json")
                if selected
                else None
            )
        finally:
            self._site_slots.release()

    @_logged_call
    def check_elevation(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        return check_elevation(EnvironmentConfig.model_validate_json(payload_json))

    @_logged_call
    def search_locations(self, payload_json: str) -> list[dict]:
        self._check_payload(payload_json)
        request = LocationSearch.model_validate_json(payload_json)
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError(
                "장소·기상 요청이 진행 중입니다. 잠시 후 다시 요청하세요."
            )
        try:
            return [item.model_dump(mode="json") for item in search_locations(request)]
        finally:
            self._site_slots.release()

    @_logged_call
    def get_weather(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        request = WeatherRequest.model_validate_json(payload_json)
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError(
                "장소·기상 요청이 진행 중입니다. 잠시 후 다시 요청하세요."
            )
        try:
            return fetch_weather(request).model_dump(mode="json")
        finally:
            self._site_slots.release()

    @_logged_call
    def preview_weather_file(self, asset_path: str, sheet: str | None = None) -> dict:
        if sheet is not None and (not isinstance(sheet, str) or len(sheet) > 128):
            raise ValueError("Invalid sheet name.")
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError("기상 요청이 진행 중입니다.")
        try:
            return self._manager().preview_weather_file(asset_path, sheet)
        finally:
            self._site_slots.release()

    @_logged_call
    def import_weather_file(self, asset_path: str, options_json: str) -> dict:
        self._check_payload(options_json)
        options = WeatherImportOptions.model_validate_json(options_json)
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError("기상 요청이 진행 중입니다.")
        try:
            return self._manager().import_weather_file(asset_path, options)
        finally:
            self._site_slots.release()

    @_logged_call
    def submit_simulation(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        config = SimulationConfig.model_validate_json(payload_json)
        return self._manager().submit(config)

    @_logged_call
    def preview_design(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        if not self._preview_slots.acquire(blocking=False):
            raise RuntimeError(
                "A design preview is already running; retry after it finishes."
            )
        try:
            config, report = compile_design(design)
            return {
                "simulation": config.model_dump(mode="json"),
                "mass_properties": report,
            }
        finally:
            self._preview_slots.release()

    @_logged_call
    def submit_design(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        return self._manager().submit_design(
            RocketDesign.model_validate_json(payload_json)
        )

    @_logged_call
    def get_design(self, run_id: str) -> dict:
        return self._manager().get_design(run_id)

    @_logged_call
    def get_design_report(self, run_id: str) -> dict:
        return self._manager().get_design_report(run_id)

    @_logged_call
    def save_design(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        return self._manager().save_design(
            RocketDesign.model_validate_json(payload_json)
        )

    @_logged_call
    def get_saved_design(self, design_id: str) -> dict:
        return self._manager().get_saved_design(design_id)

    @_logged_call
    def list_designs(self, limit: int = 50, offset: int = 0) -> list[dict]:
        return self._manager().list_designs(limit, offset)

    @_logged_call
    def import_design_file(self) -> dict | None:
        import webview

        from app.design_files import read_design_file

        selected = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("UARC design (*.uarc;*.json)",),
        )
        return read_design_file(Path(selected[0])) if selected else None

    @_logged_call
    def export_design_file(self, payload_json: str) -> str | None:
        import webview

        from app.design_files import (
            design_filename,
            validate_design_file,
            write_design_file,
        )

        self._check_payload(payload_json)
        design = validate_design_file(payload_json)
        selected = webview.windows[0].create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=design_filename(design.name),
            file_types=("UARC design (*.uarc)",),
        )
        return (
            str(write_design_file(Path(selected[0]), payload_json))
            if selected
            else None
        )

    @_logged_call
    def select_input_file(self) -> dict | None:
        """Only a file explicitly selected in the native dialog may enter inputs/."""
        import webview

        selected = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=False
        )
        return self._manager().import_file(Path(selected[0])) if selected else None

    @_logged_call
    def import_openrocket(self, asset_path: str, options_json: str) -> dict:
        self._check_payload(options_json)
        options = OpenRocketOptions.model_validate_json(options_json)
        return self._manager().import_openrocket(asset_path, options)

    @_logged_call
    def export_csv(self, run_id: str, source: CsvSource = "telemetry") -> str | None:
        """A native save dialog authorizes the destination; existing files survive."""
        import webview

        summary = self._manager().get_summary(run_id)
        source = TypeAdapter(CsvSource).validate_python(source)
        if source == "sensors" and not summary.get("sensor_samples"):
            raise ValueError("This run has no sensor recordings.")
        if source == "monte_carlo" and not summary.get("monte_carlo"):
            raise ValueError("This run has no Monte Carlo trials.")
        suffix = "" if source == "telemetry" else f"-{source}"
        selected = webview.windows[0].create_file_dialog(
            webview.FileDialog.SAVE, save_filename=f"{run_id}{suffix}.csv"
        )
        if not selected:
            return None
        return str(self._manager().export_csv(run_id, Path(selected[0]), source=source))

    @_logged_call
    def rerun(self, run_id: str) -> dict:
        return self._manager().rerun(run_id)

    @_logged_call
    def get_run(self, run_id: str) -> dict:
        return self._manager().get_run(run_id)

    @_logged_call
    def list_runs(self, limit: int = 50, offset: int = 0) -> list[dict]:
        return self._manager().list_runs(limit, offset)

    @_logged_call
    def cancel_run(self, run_id: str) -> dict:
        return self._manager().cancel(run_id)

    @_logged_call
    def get_summary(self, run_id: str) -> dict:
        return self._manager().get_summary(run_id)

    @_logged_call
    def get_telemetry(self, run_id: str, query_json: str = "{}") -> dict:
        self._check_payload(query_json)
        return self._manager().get_telemetry(
            run_id, TelemetryQuery.model_validate_json(query_json)
        )
