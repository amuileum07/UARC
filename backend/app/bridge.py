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

from app.avionics.firmware import FirmwareTests
from app.avionics.libraries import LibraryStore
from app.bridge_handlers import (
    AvionicsBridgeMixin,
    CadCfdBridgeMixin,
    EnvironmentBridgeMixin,
    SimulationBridgeMixin,
)
from app.config import bundled_file
from app.desktop_runtime import open_external_url
from app.schemas import (
    CadPartDesign,
    Circuit,
    ComponentDrag,
    DesignPreview,
    DesignReport,
    EnvironmentConfig,
    FlightConfig,
    FlightRecord,
    FlightSummary,
    ImportedFile,
    LocationResult,
    MeasurementEstimate,
    MotorConfig,
    MultiStageTelemetry,
    OpenRocketImport,
    OpenRocketOptions,
    RocketConfig,
    RocketDesign,
    RunRecord,
    SavedDesignRecord,
    SimulationConfig,
    TelemetryResult,
    WeatherProfile,
    WeatherRequest,
    WeatherTable,
)
from app.schemas.analysis import SensorPreset
from app.schemas.design import StepRocketImport
from app.schemas.diagnostics import FrontendError
from app.schemas.firmware import FirmwareInventory
from app.schemas.libraries import LibraryInventory, LibraryRelease
from app.simulation.jobs import JobManager
from app.storage import MAX_PAYLOAD_BYTES
from app.weather import fetch_weather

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
    "multistage_telemetry": MultiStageTelemetry,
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
    "flight_record": FlightRecord,
    "sensor_preset": SensorPreset,
    "firmware_inventory": FirmwareInventory,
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


def _bind_logged_methods(cls: type) -> type:
    """Wrap domain-mixin @bridge_method endpoints inside bridge.py for uniform logging."""
    for name in dir(cls):
        if name.startswith("_"):
            continue
        method = getattr(cls, name)
        if callable(method) and getattr(method, "_bridge_logged", False):
            wrapped = _logged_call(method)
            wrapped._bridge_logged = False
            setattr(cls, name, wrapped)
    return cls


@_bind_logged_methods
class DesktopBridge(
    CadCfdBridgeMixin,
    AvionicsBridgeMixin,
    EnvironmentBridgeMixin,
    SimulationBridgeMixin,
):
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
        self._firmware_tests = (
            FirmwareTests(
                self._libraries.root.parent / "firmware",
                self._libraries.root,
                jobs.input_path if jobs else None,
            )
            if library_dir is not None
            else None
        )
        self._su2_root = (
            jobs.data_directory / "su2"
            if jobs
            else (library_dir / "su2" if library_dir else None)
        )
        self._su2_lock = Lock()
        self._su2_job = None
        self._import_lock = Lock()
        self._import = None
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

    @staticmethod
    def _choose_input(pattern: str) -> Path | None:
        import webview

        files = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=False, file_types=(pattern,)
        )
        return Path(files[0]) if files else None

    @staticmethod
    def _fetch_weather(request: WeatherRequest) -> WeatherProfile:
        return fetch_weather(request)

    @staticmethod
    def _open_external_url(url: str) -> bool:
        return open_external_url(url)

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
    def get_initial_design(self) -> dict | None:
        """The design this launch was asked to open; normally there is none."""
        if self._initial_design is None:
            return None
        return self._initial_design.model_dump(mode="json")

    @_logged_call
    def get_new_design(self) -> dict:
        """The example's launch site and flight settings, without a rocket."""
        design = RocketDesign.model_validate_json(
            json.dumps(
                {
                    **self.get_example_design(),
                    "name": "New rocket",
                    "materials": {
                        "stock": {"name": "Custom material", "density": 1000}
                    },
                    "components": [],
                    "motor": None,
                    "motor_position": 0,
                    "power_on_drag": 0.5,
                    "rail_buttons": None,
                }
            )
        )
        return design.model_dump(mode="json")

    @_logged_call
    def get_example_design(self) -> dict:
        """Bundled example rocket at the default launch site."""
        design = RocketDesign.model_validate_json(
            bundled_file("examples/design.json").read_text(encoding="utf-8")
        )
        # Automatic terrain at the example's 0°, 0° would be Atlantic seabed.
        design.environment.latitude = 35.573527
        design.environment.longitude = 129.1898563
        design.environment.timezone = "Asia/Seoul"
        design.environment.elevation_mode = "terrain"
        # The synthetic constants in the starter design represent Cd at 0°.
        design.angle_of_attack_drag = "niskanen_v1"
        return design.model_dump(mode="json")

    @_logged_call
    def get_material_catalog(self) -> dict:
        from app.materials import material_catalog

        return material_catalog()

    @_logged_call
    def get_sensor_presets(self) -> list[dict]:
        from app.sensor_presets import PRESETS

        return [preset.model_dump(mode="json") for preset in PRESETS]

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
