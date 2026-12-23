"""UARC's private library store. Downloads never trigger builds or hooks."""

import gzip
import hashlib
import io
import json
import os
import re
import time
import zlib
from functools import lru_cache
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener

from app.avionics.library_archive import MAX_ARCHIVE, unpack
from app.config import default_data_directory
from app.http import https_context
from app.schemas.libraries import (
    ArduinoInstall,
    DriverInstall,
    GithubInstall,
    InstallRequest,
    LibraryInventory,
    LibraryRelease,
)

INDEX = "https://downloads.arduino.cc/libraries/library_index.json.gz"
INDEX_LIMIT = 16 * 1024**2
JSON_LIMIT = 128 * 1024**2


def _driver(name: str, version: str, owner: str, digest: str) -> LibraryRelease:
    filename = f"{name.replace(' ', '_')}-{version}.zip"
    return LibraryRelease(
        name=name,
        version=version,
        sha256=digest,
        source="arduino",
        origin=f"https://downloads.arduino.cc/libraries/github.com/{owner}/{filename}",
    )


# Archives from the Arduino Library Manager index. Only this pinned set can
# participate in the optional external-driver flight verification build.
DRIVERS = (
    _driver(
        "MPU9250",
        "0.4.8",
        "hideakitai",
        "75ec82326b95bcecda6d4418a3809e775d7e0a5254612f4794e36746b314307b",
    ),
    _driver(
        "Adafruit BMP5xx Library",
        "1.0.2",
        "adafruit",
        "28fe6b10961629f81d41a73f909c9ce55d596a7dc32f6ca16ccff8aabbeb51d6",
    ),
    _driver(
        "Adafruit BusIO",
        "1.17.4",
        "adafruit",
        "c7bab1b6c6eee64b50964c8e149b795719a01f1d9dfcdcef170b35daa696349b",
    ),
    _driver(
        "Adafruit Unified Sensor",
        "1.1.15",
        "adafruit",
        "d64cdec0b817535f568fc3b8b8d44e7e097749f5ab8040aea573f412a3cbaec6",
    ),
)


# The standalone radio test is independent of the flight driver build.
RADIO_DRIVER = _driver(
    "RadioLib",
    "7.4.0",
    "jgromes",
    "9d4f3e87c194a1a2ca0547ac2292724ff34a3ad48544c8e300eee09a770c9fe5",
)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected library download redirect.")


def _download(url: str, maximum: int = MAX_ARCHIVE) -> bytes:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc not in ("downloads.arduino.cc", "codeload.github.com")
        or parsed.fragment
        or parsed.query
    ):
        raise ValueError("Only Arduino and GitHub library downloads are supported.")
    opener = build_opener(_NoRedirect(), HTTPSHandler(context=https_context()))
    deadline = time.monotonic() + 90
    try:
        with opener.open(url, timeout=25) as stream:
            data = bytearray()
            while chunk := stream.read(65536):
                data.extend(chunk)
                if len(data) > maximum:
                    raise ValueError("Library download exceeds the size limit.")
                if time.monotonic() > deadline:
                    raise TimeoutError("Library download timed out.")
            return bytes(data)
    except (HTTPException, OSError) as error:
        raise RuntimeError(f"라이브러리를 받지 못했습니다. {error}") from error


def _github_url(request: GithubInstall) -> str:
    repo = request.repository.strip().removesuffix("/").removesuffix(".git")
    repo = repo.removeprefix("https://github.com/")
    if (
        not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9._-]*", repo)
        or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9._/-]*", request.ref)
        or ".." in request.ref
        or "//" in request.ref
        or request.ref.endswith("/")
    ):
        raise ValueError("GitHub 저장소와 태그, 브랜치 또는 커밋을 확인하세요.")
    return f"https://codeload.github.com/{repo}/zip/{request.ref}"


def _parse_index(data: bytes) -> tuple[LibraryRelease, ...]:
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as zipped:
            raw = zipped.read(JSON_LIMIT + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise ValueError("Invalid Arduino library index.") from error
    if len(raw) > JSON_LIMIT:
        raise ValueError("Arduino library index exceeds the size limit.")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError("Invalid Arduino library index.") from error
    items = payload.get("libraries") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("Invalid Arduino library index.")
    releases = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        checksum = item.get("checksum")
        name = item.get("name")
        version = item.get("version")
        if (
            isinstance(url, str)
            and isinstance(checksum, str)
            and isinstance(name, str)
            and isinstance(version, str)
            and url.startswith("https://downloads.arduino.cc/libraries/")
            and re.fullmatch(r"SHA-256:[a-fA-F0-9]{64}", checksum)
            and 0 < len(name) <= 150
            and 0 < len(version) <= 100
            and name.strip()
            and version.strip()
            and not re.search(r"[\x00-\x1f\x7f]", name + version)
        ):
            releases.append(
                LibraryRelease(
                    name=name,
                    version=version,
                    source="arduino",
                    origin=url,
                    sha256=checksum[8:].lower(),
                )
            )
    if not releases:
        raise ValueError("Empty Arduino library index.")
    return tuple(releases)


@lru_cache(maxsize=1)
def _cached_index(path: Path, mtime: int) -> tuple[LibraryRelease, ...]:
    return _parse_index(path.read_bytes())


def _version(version: str):
    main, sep, pre = version.partition("-")
    return (tuple(int(n) for n in re.findall(r"\d+", main)), not sep, pre)


def _check(data: bytes, sha256: str) -> None:
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("SHA-256 불일치로 설치 또는 빌드를 중단했습니다.")


class LibraryStore:
    def __init__(self, root: Path | None = None):
        self.root = (
            (root or default_data_directory() / "libraries").expanduser().resolve()
        )
        self.packages = self.root / "packages"

    def _index(self, refresh: bool = False) -> tuple[LibraryRelease, ...]:
        path = self.root / "library_index.json.gz"
        if refresh or not path.exists() or time.time() - path.stat().st_mtime > 86400:
            try:
                data = _download(INDEX, INDEX_LIMIT)
            except RuntimeError:
                if refresh or not path.is_file():
                    raise
            else:
                entries = _parse_index(data)
                self.root.mkdir(parents=True, exist_ok=True)
                temporary = None
                try:
                    with NamedTemporaryFile(dir=self.root, delete=False) as tmp:
                        temporary = Path(tmp.name)
                        tmp.write(data)
                    os.replace(temporary, path)
                    temporary = None
                finally:
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
                _cached_index.cache_clear()
                return entries
        return _cached_index(path, path.stat().st_mtime_ns)

    def search(self, query: str, *, refresh: bool = False) -> list[LibraryRelease]:
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 250:
            raise ValueError("라이브러리 이름을 입력하세요.")
        name, sep, version = query.strip().casefold().partition("@")
        if not name or (sep and not version):
            raise ValueError("Use name or name@version.")
        selected = {}
        for entry in self._index(refresh):
            key = entry.name.casefold()
            if name not in key or (sep and entry.version.casefold() != version):
                continue
            if key not in selected or _version(entry.version) > _version(
                selected[key].version
            ):
                selected[key] = entry
        keys = sorted(selected, key=lambda k: (k != name, not k.startswith(name), k))
        return [selected[k] for k in keys[:30]]

    def _folder(self, digest: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid library identifier.")
        return self.packages / digest

    def archive(self, release: LibraryRelease) -> bytes:
        path = self._folder(release.sha256) / "archive.zip"
        if not path.is_file():
            raise ValueError(f"Install {release.name}@{release.version} first.")
        if path.stat().st_size > MAX_ARCHIVE:
            raise ValueError("Oversized library archive.")
        data = path.read_bytes()
        _check(data, release.sha256)
        return data

    def inventory(self) -> LibraryInventory:
        installed = []
        for path in sorted(self.packages.glob("*/release.json")):
            if not re.fullmatch(r"[0-9a-f]{64}", path.parent.name):
                continue
            record = LibraryRelease.model_validate_json(path.read_bytes())
            if record.sha256 != path.parent.name:
                raise ValueError("Library manifest mismatch.")
            installed.append(record)

        def verified(driver: LibraryRelease) -> bool:
            try:
                self.archive(driver)
            except (ValueError, OSError):
                return False
            return True

        return LibraryInventory(
            directory=str(self.root),
            installed=sorted(installed, key=lambda e: e.name.casefold()),
            drivers=list(DRIVERS),
            ready=all(verified(driver) for driver in DRIVERS),
            radio_driver=RADIO_DRIVER,
            radio_ready=verified(RADIO_DRIVER),
        )

    def _verified_existing(
        self, target: Path, digest: str, expected: LibraryRelease | None
    ) -> LibraryRelease:
        existing = LibraryRelease.model_validate_json(
            (target / "release.json").read_bytes()
        )
        if existing.sha256 != digest:
            raise ValueError("Library manifest mismatch.")
        self.archive(existing)
        if expected and (existing.name, existing.version) != (
            expected.name,
            expected.version,
        ):
            raise ValueError("Unexpected package identity.")
        return existing

    def _publish(
        self,
        data: bytes,
        source: str,
        origin: str,
        expected: LibraryRelease | None = None,
    ) -> LibraryRelease:
        digest = hashlib.sha256(data).hexdigest()
        if expected:
            _check(data, expected.sha256)
        target = self._folder(digest)
        self.packages.mkdir(parents=True, exist_ok=True)
        if target.exists():
            return self._verified_existing(target, digest, expected)
        with TemporaryDirectory(dir=self.packages, prefix=".install-") as tmp:
            staging = Path(tmp) / "entry"
            staging.mkdir()
            identity = unpack(data, staging / "source")
            result = LibraryRelease(
                name=identity.name,
                version=identity.version,
                sha256=digest,
                source=source,
                origin=origin,
            )
            if expected and (identity.name, identity.version) != (
                expected.name,
                expected.version,
            ):
                raise ValueError("Arduino index and ZIP metadata disagree.")
            (staging / "archive.zip").write_bytes(data)
            (staging / "release.json").write_text(
                result.model_dump_json(indent=2), encoding="utf-8"
            )
            # Windows scanners can briefly hold a handle to a new source tree.
            for delay in (0.05, 0.15, 0.4, 0.8, None):
                try:
                    staging.rename(target)
                    break
                except OSError:
                    if target.exists():
                        return self._verified_existing(target, digest, expected)
                    if delay is None:
                        raise
                    time.sleep(delay)
        return result

    def local(self, path: Path) -> LibraryRelease:
        if (
            not path.is_file()
            or path.suffix.lower() != ".zip"
            or path.stat().st_size > MAX_ARCHIVE
        ):
            raise ValueError("32 MiB 이하의 ZIP 파일을 선택하세요.")
        return self._publish(path.read_bytes(), "zip", path.name)

    def _registry(self, entry: LibraryRelease) -> LibraryRelease:
        data = (
            self.archive(entry)
            if self._folder(entry.sha256).exists()
            else _download(entry.origin)
        )
        return self._publish(data, "arduino", entry.origin, entry)

    def install(self, request: InstallRequest) -> list[LibraryRelease]:
        if isinstance(request, DriverInstall):
            if request.source == "radiolib":
                return [self._registry(RADIO_DRIVER)]
            return [self._registry(d) for d in DRIVERS]
        if isinstance(request, ArduinoInstall):
            for release in self._index():
                if (release.name, release.version, release.sha256) == (
                    request.name,
                    request.version,
                    request.sha256,
                ):
                    return [self._registry(release)]
            raise ValueError("Arduino 목록이 바뀌었습니다. 다시 검색하세요.")
        url = _github_url(request)
        data = _download(url)
        if request.sha256:
            _check(data, request.sha256)
        return [self._publish(data, "github", url)]
