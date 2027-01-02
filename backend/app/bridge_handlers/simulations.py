"""Design persistence, OpenRocket import, simulation jobs, and export handlers."""

import logging
from pathlib import Path

from pydantic import TypeAdapter

from app.bridge_handlers._common import bridge_method
from app.design import compile_design, parts_report
from app.schemas import (
    CsvSource,
    OpenRocketOptions,
    RocketDesign,
    SimulationConfig,
    TelemetryQuery,
)

_LOGGER = logging.getLogger(__name__)


def _save_path(selected) -> Path:
    """pywebview's save dialog returns a string on macOS and a tuple elsewhere."""
    return Path(selected if isinstance(selected, str) else selected[0])


class SimulationBridgeMixin:
    @bridge_method
    def submit_simulation(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        config = SimulationConfig.model_validate_json(payload_json)
        return self._manager().submit(config)

    @bridge_method
    def preview_design(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        if not self._preview_slots.acquire(blocking=False):
            raise RuntimeError(
                "A design preview is already running; retry after it finishes."
            )
        try:
            config, stability, problem = None, None, ""
            if design.has_airframe:
                config, report = compile_design(design)
                stability, problem = self._stability(config)
            else:
                report = parts_report(design)
            circuit = design.flight.ignition
            ignition = None
            if circuit is not None:
                from app.simulation.ignition import ignition_report

                ignition = ignition_report(circuit).model_dump(mode="json")
            return {
                "simulation": config.model_dump(mode="json") if config else None,
                "mass_properties": report,
                "stability": stability,
                "stability_error": problem,
                "ignition": ignition,
            }
        finally:
            self._preview_slots.release()

    def _stability(self, config: SimulationConfig) -> tuple[dict | None, str]:
        """A motor RocketPy rejects must not hide the rest of the preview."""
        from app.stability import stability_report

        resolve = self._jobs.input_path if self._jobs is not None else None
        try:
            report = stability_report(config, resolve=resolve)
        except Exception as error:
            _LOGGER.warning("Stability preview failed", exc_info=True)
            return None, f"{type(error).__name__}: {error}"[:4096]
        return report.model_dump(mode="json"), ""

    @bridge_method
    def submit_design(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        return self._manager().submit_design(
            RocketDesign.model_validate_json(payload_json)
        )

    @bridge_method
    def get_design(self, run_id: str) -> dict:
        return self._manager().get_design(run_id)

    @bridge_method
    def get_design_report(self, run_id: str) -> dict:
        return self._manager().get_design_report(run_id)

    @bridge_method
    def save_design(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        return self._manager().save_design(
            RocketDesign.model_validate_json(payload_json)
        )

    @bridge_method
    def get_saved_design(self, design_id: str) -> dict:
        return self._manager().get_saved_design(design_id)

    @bridge_method
    def list_designs(self, limit: int = 50, offset: int = 0) -> list[dict]:
        return self._manager().list_designs(limit, offset)

    @bridge_method
    def import_design_file(self) -> dict | None:
        import webview

        from app.design_files import read_design_file

        selected = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("UARC design (*.uarc;*.json)",),
        )
        return read_design_file(Path(selected[0])) if selected else None

    @bridge_method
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
            str(write_design_file(_save_path(selected), payload_json))
            if selected
            else None
        )

    @bridge_method
    def select_input_file(self) -> dict | None:
        """Only a file explicitly selected in the native dialog may enter inputs/."""
        import webview

        selected = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=False
        )
        return self._manager().import_file(Path(selected[0])) if selected else None

    @bridge_method
    def import_openrocket(self, asset_path: str, options_json: str) -> dict:
        self._check_payload(options_json)
        options = OpenRocketOptions.model_validate_json(options_json)
        return self._manager().import_openrocket(asset_path, options)

    @bridge_method
    def export_csv(self, run_id: str, source: CsvSource = "telemetry") -> str | None:
        """A native save dialog authorizes the destination; existing files survive."""
        import webview

        summary = self._manager().get_summary(run_id)
        source = TypeAdapter(CsvSource).validate_python(source)
        if source == "sensors" and not summary.get("sensor_samples"):
            raise ValueError("This run has no sensor recordings.")
        if source == "monte_carlo" and not summary.get("monte_carlo"):
            raise ValueError("This run has no Monte Carlo trials.")
        if source == "tethers" and not summary.get("tethers"):
            raise ValueError("This run has no tether recordings.")
        if source == "stages" and not summary.get("stages"):
            raise ValueError("This run has no multi-stage recordings.")
        suffix = "" if source == "telemetry" else f"-{source}"
        selected = webview.windows[0].create_file_dialog(
            webview.FileDialog.SAVE, save_filename=f"{run_id}{suffix}.csv"
        )
        if not selected:
            return None
        return str(
            self._manager().export_csv(run_id, _save_path(selected), source=source)
        )

    @bridge_method
    def rerun(self, run_id: str) -> dict:
        return self._manager().rerun(run_id)

    @bridge_method
    def get_run(self, run_id: str) -> dict:
        return self._manager().get_run(run_id)

    @bridge_method
    def list_runs(self, limit: int = 50, offset: int = 0) -> list[dict]:
        return self._manager().list_runs(limit, offset)

    @bridge_method
    def cancel_run(self, run_id: str) -> dict:
        return self._manager().cancel(run_id)

    @bridge_method
    def get_summary(self, run_id: str) -> dict:
        return self._manager().get_summary(run_id)

    @bridge_method
    def get_telemetry(self, run_id: str, query_json: str = "{}") -> dict:
        self._check_payload(query_json)
        return self._manager().get_telemetry(
            run_id, TelemetryQuery.model_validate_json(query_json)
        )

    @bridge_method
    def get_multistage_telemetry(self, run_id: str, max_points: int = 1500) -> dict:
        return self._manager().get_multistage_telemetry(run_id, max_points=max_points)
