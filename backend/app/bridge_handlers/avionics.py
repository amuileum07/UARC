"""Avionics schematic import and firmware library management handlers."""

from pathlib import Path

from pydantic import TypeAdapter

from app.bridge_handlers._common import bridge_method
from app.schemas import RocketDesign
from app.schemas.libraries import InstallRequest


class AvionicsBridgeMixin:
    @bridge_method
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
