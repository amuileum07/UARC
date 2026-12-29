"""Avionics schematic import and firmware library management handlers."""

from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from app.bridge_handlers._common import bridge_method
from app.schemas import RocketDesign
from app.schemas.firmware import McuSettings
from app.schemas.libraries import InstallRequest


class AvionicsBridgeMixin:
    @bridge_method
    def import_schematic(self, payload_json: str) -> dict | None:
        from app.avionics.schematic import apply_circuit

        return self._import_circuit(payload_json, apply_circuit)

    @bridge_method
    def import_ground_schematic(self, payload_json: str) -> dict | None:
        from app.avionics.schematic import apply_ground_circuit

        return self._import_circuit(payload_json, apply_ground_circuit)

    def _import_circuit(self, payload_json: str, apply) -> dict | None:
        from app.avionics.schematic import read_circuit

        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        path = self._choose_input("Circuit (*.tel;*.kicad_sch;*.net;*.xml;*.csv)")
        if not path:
            return None
        updated = apply(design, read_circuit(path))
        self._check_payload(updated.model_dump_json())
        return updated.model_dump(mode="json")

    @bridge_method
    def firmware_inventory(self) -> dict:
        return self._firmware().inventory().model_dump(mode="json")

    @bridge_method
    def save_mcu(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        try:
            settings = McuSettings.model_validate_json(payload_json)
        except ValidationError as error:
            # Show our own sentence without the technical text around it.
            cause = error.errors()[0].get("ctx", {}).get("error")
            raise ValueError(
                str(cause or "입력한 값이 허용 범위를 벗어났습니다.")
            ) from error
        self._firmware().save(settings)
        return self.firmware_inventory()

    @bridge_method
    def remove_mcu(self, identifier: str) -> dict:
        self._firmware().remove(identifier)
        return self.firmware_inventory()

    @bridge_method
    def select_firmware_folder(self, identifier: str) -> dict | None:
        """Only this native dialog can choose code that UARC will compile."""
        import webview

        selected = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
        if not selected:
            return None
        self._firmware().choose(identifier, Path(selected[0]))
        return self.firmware_inventory()

    @bridge_method
    def test_firmware(self, identifier: str, payload_json: str) -> dict:
        """Runs in this worker thread until the separate test process ends."""
        self._check_payload(payload_json)
        design = RocketDesign.model_validate_json(payload_json)
        self._firmware().run(identifier, design)
        return self.firmware_inventory()

    def firmware_status(self) -> str:
        return self._firmware_tests.status if self._firmware_tests else ""

    def cancel_firmware(self) -> None:
        if self._firmware_tests:
            self._firmware_tests.cancel()

    @bridge_method
    def open_firmware_report(self, identifier: str) -> bool:
        path = self._firmware().report_file(identifier)
        return self._open_external_url(path.as_uri())

    def _firmware(self):
        if self._firmware_tests is None:
            raise RuntimeError("Firmware tests are not configured.")
        return self._firmware_tests

    @bridge_method
    def library_inventory(self) -> dict:
        return self._libraries.inventory().model_dump(mode="json")

    @bridge_method
    def search_libraries(self, query: str) -> list[dict]:
        if not isinstance(query, str) or len(query) > 500:
            raise ValueError("라이브러리 이름을 입력하세요.")
        if not self._library_slot.acquire(blocking=False):
            raise RuntimeError("라이브러리 작업이 진행 중입니다.")
        try:
            return [r.model_dump(mode="json") for r in self._libraries.search(query)]
        finally:
            self._library_slot.release()

    @bridge_method
    def install_library(self, request_json: str) -> list[dict]:
        self._check_payload(request_json)
        request = TypeAdapter(InstallRequest).validate_json(request_json)
        if not self._library_slot.acquire(blocking=False):
            raise RuntimeError("라이브러리 작업이 진행 중입니다.")
        try:
            return [r.model_dump(mode="json") for r in self._libraries.install(request)]
        finally:
            self._library_slot.release()

    @bridge_method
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
