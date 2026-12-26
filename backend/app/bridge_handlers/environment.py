"""Terrain, elevation, location search, and weather bridge handlers."""

from pathlib import Path

from app.bridge_handlers._common import bridge_method
from app.schemas import (
    EnvironmentConfig,
    LocationSearch,
    TerrainImportOptions,
    TerrainRequest,
    WeatherImportOptions,
    WeatherRequest,
)
from app.terrain import check_elevation, fetch_terrain
from app.weather import search_locations


class EnvironmentBridgeMixin:
    @bridge_method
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

    @bridge_method
    def open_terrain_portal(self, provider: str) -> bool:
        from app.terrain_sources import PORTALS

        if provider not in PORTALS:
            raise ValueError("지원하지 않는 데이터 발급 사이트입니다.")
        if not self._open_external_url(PORTALS[provider]):
            raise RuntimeError(
                "기본 브라우저를 열 수 없습니다. 표시된 사이트 주소를 직접 여세요."
            )
        return True

    @bridge_method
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

    @bridge_method
    def check_elevation(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        return check_elevation(EnvironmentConfig.model_validate_json(payload_json))

    @bridge_method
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

    @bridge_method
    def get_weather(self, payload_json: str) -> dict:
        self._check_payload(payload_json)
        request = WeatherRequest.model_validate_json(payload_json)
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError(
                "장소·기상 요청이 진행 중입니다. 잠시 후 다시 요청하세요."
            )
        try:
            return self._fetch_weather(request).model_dump(mode="json")
        finally:
            self._site_slots.release()

    @bridge_method
    def preview_weather_file(self, asset_path: str, sheet: str | None = None) -> dict:
        if sheet is not None and (not isinstance(sheet, str) or len(sheet) > 128):
            raise ValueError("Invalid sheet name.")
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError("기상 요청이 진행 중입니다.")
        try:
            return self._manager().preview_weather_file(asset_path, sheet)
        finally:
            self._site_slots.release()

    @bridge_method
    def import_weather_file(self, asset_path: str, options_json: str) -> dict:
        self._check_payload(options_json)
        options = WeatherImportOptions.model_validate_json(options_json)
        if not self._site_slots.acquire(blocking=False):
            raise RuntimeError("기상 요청이 진행 중입니다.")
        try:
            return self._manager().import_weather_file(asset_path, options)
        finally:
            self._site_slots.release()
