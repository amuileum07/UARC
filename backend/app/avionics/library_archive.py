"""Bounded, data-only import of one Arduino or PlatformIO library per ZIP."""

import io
import json
import re
import stat
import zipfile
import zlib
from pathlib import Path

from app.schemas.libraries import LibraryKey

MAX_ARCHIVE = 32 * 1024**2
MAX_CONTENT = 96 * 1024**2
MAX_FILES = 5000
_RESERVED = re.compile(r"^(?:aux|con|prn|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?$", re.I)


def _parts(info: zipfile.ZipInfo) -> tuple[str, ...]:
    name = info.orig_filename
    parts = tuple(name.removesuffix("/").split("/"))
    if (
        len(name) > 400
        or len(parts) > 30
        or any(not p or p[-1] in ". " or _RESERVED.fullmatch(p) for p in parts)
        or re.search(r'[\x00-\x1f\\:*?"<>|]', name)
        or info.flag_bits & 1
        or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
    ):
        raise ValueError("Unsupported ZIP path, link, encryption or compression.")
    return parts


def _metadata(dest: Path) -> LibraryKey:
    properties = dest / "library.properties"
    metadata = dest / "library.json"
    if properties.is_file():
        if properties.stat().st_size > 128 * 1024:
            raise ValueError("Oversized library.properties.")
        fields = {}
        for line in properties.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep:
                fields[key.strip()] = value.strip()
    elif metadata.is_file():
        if metadata.stat().st_size > 128 * 1024:
            raise ValueError("Oversized library.json.")
        fields = json.loads(metadata.read_bytes())
        if not isinstance(fields, dict):
            raise ValueError("Invalid library.json.")
        fields = {
            key: value.strip() if isinstance(value, str) else value
            for key, value in fields.items()
        }
    else:
        raise ValueError("ZIP에 library.properties 또는 library.json이 필요합니다.")
    return LibraryKey(name=fields.get("name"), version=fields.get("version"))


def unpack(data: bytes, dest: Path) -> LibraryKey:
    """Extract into a fresh staging directory. Never run package hooks."""
    if len(data) > MAX_ARCHIVE:
        raise ValueError("ZIP exceeds 32 MiB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_CONTENT:
                raise ValueError("Library has too many files or exceeds 96 MiB.")
            entries = [(_parts(i), i) for i in infos]
            files = [(parts, i) for parts, i in entries if not i.is_dir()]
            if not files:
                raise ValueError("Empty archive.")
            strip = int(all(len(p) > 1 and p[0] == files[0][0][0] for p, _ in files))
            dest.mkdir()
            seen = set()
            for parts, info in files:
                target = dest.joinpath(*parts[strip:])
                key = target.relative_to(dest).as_posix().casefold()
                if key in seen or not target.resolve().is_relative_to(dest.resolve()):
                    raise ValueError("Ambiguous or unsafe archive path.")
                seen.add(key)
                if target.exists():
                    raise ValueError("Ambiguous or unsafe archive path.")
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as src, target.open("xb") as out:
                    written = 0
                    while chunk := src.read(65536):
                        written += out.write(chunk)
                        if written > info.file_size:
                            raise ValueError("ZIP size mismatch.")
                    if written != info.file_size:
                        raise ValueError("Incomplete ZIP member.")
            return _metadata(dest)
    except (
        zipfile.BadZipFile,
        FileExistsError,
        IsADirectoryError,
        NotADirectoryError,
        PermissionError,
        zlib.error,
        EOFError,
        RuntimeError,
        NotImplementedError,
    ) as error:
        raise ValueError("Invalid or conflicting library ZIP contents.") from error
