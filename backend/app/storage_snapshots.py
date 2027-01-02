"""Bounded input asset copying and immutable run/design file snapshotting."""

import errno
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from app.schemas import RocketDesign


def sync_directory(directory: Path) -> None:
    if os.name != "nt":
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


# FAT, exFAT and many network drives have no hard links. Windows reports EINVAL.
_NO_HARD_LINKS = {
    errno.EINVAL,
    errno.ENOSYS,
    errno.ENOTSUP,
    errno.EOPNOTSUPP,
    errno.EPERM,
}


def publish_new(
    source: Path, destination: Path, link_fn: Callable[[Path, Path], None]
) -> None:
    """Give a finished temporary file its name; an existing file is never replaced."""
    try:
        link_fn(source, destination)
        return
    except FileExistsError:
        raise
    except OSError as error:
        if error.errno not in _NO_HARD_LINKS:
            raise
    with source.open("rb") as reader, destination.open("xb") as writer:
        try:
            shutil.copyfileobj(reader, writer)
            writer.flush()
            os.fsync(writer.fileno())
        except BaseException:
            writer.close()
            destination.unlink(missing_ok=True)
            raise


def editable_design_payload(design: RocketDesign, payload: dict) -> dict:
    editable = design.model_dump(mode="json")
    for field in ("environment", "motor", "tanks"):
        editable[field] = payload[field]
    for field in ("power_off_drag", "power_on_drag"):
        editable[field] = payload["rocket"][field]
    if editable.get("stages") and payload.get("stages"):
        for dst, src in zip(editable["stages"], payload["stages"], strict=False):
            if dst.get("motor") is not None and src.get("motor") is not None:
                dst["motor"] = src["motor"]
            if dst.get("tanks") and src.get("tanks"):
                dst["tanks"] = src["tanks"]
            for drag_field in ("power_off_drag", "power_on_drag"):
                if dst.get(drag_field) is not None and src.get("rocket"):
                    dst[drag_field] = src["rocket"][drag_field]
    return editable


def copy_input_asset(
    source: Path,
    inputs_root: Path,
    *,
    max_bytes: int,
    link_fn: Callable[[Path, Path], None] = os.link,
) -> dict:
    """Copy a CLI- or native-dialog-selected file into the authorized input root."""
    source = source.expanduser().resolve(strict=True)
    if not source.is_file():
        raise ValueError("Select a regular input file.")
    suffix = source.suffix.lower()
    suffix = suffix if re.fullmatch(r"\.[a-z0-9]{1,12}", suffix) else ""
    destination = inputs_root / f"{uuid4().hex}{suffix}"
    temporary = None
    try:
        with (
            source.open("rb") as reader,
            tempfile.NamedTemporaryFile(dir=inputs_root, delete=False) as writer,
        ):
            temporary = Path(writer.name)
            before = os.fstat(reader.fileno())
            size = 0
            while chunk := reader.read(65_536):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError("Input file exceeds the 64 MiB limit.")
                writer.write(chunk)
            after = os.fstat(reader.fileno())
            if (before.st_size, before.st_mtime_ns) != (
                after.st_size,
                after.st_mtime_ns,
            ):
                raise ValueError("An input file changed while it was being copied.")
            writer.flush()
            os.fsync(writer.fileno())
        publish_new(temporary, destination, link_fn)
        sync_directory(destination.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {
        "path": destination.name,
        "original_name": source.name,
        "size_bytes": size,
    }


def collect_input_references(payload: dict) -> list[tuple[dict, str]]:
    """List every external input file reference inside a serialized simulation payload."""
    references: list[tuple[dict, str]] = [
        (payload["environment"], key)
        for key in ("pressure", "temperature", "wind_u", "wind_v")
    ] + [(payload["rocket"], key) for key in ("power_off_drag", "power_on_drag")]
    if payload["motor"] is not None:
        references.append((payload["motor"], "thrust_source"))
    for tank in payload["tanks"]:
        references.extend((tank, key) for key in ("liquid_mass", "gas_mass"))
    for stage in payload.get("stages", ()):
        references.extend(
            (stage["rocket"], key) for key in ("power_off_drag", "power_on_drag")
        )
        if stage.get("motor") is not None:
            references.append((stage["motor"], "thrust_source"))
        for tank in stage.get("tanks", ()):
            references.extend((tank, key) for key in ("liquid_mass", "gas_mass"))
    for stack in payload.get("upper_stacks", ()):
        references.extend(
            (stack["rocket"], key) for key in ("power_off_drag", "power_on_drag")
        )
    weather = payload["environment"]
    profile = weather.get("weather_profile")
    if profile and profile.get("source_asset"):
        references.append((profile, "source_asset"))
    source = weather["atmosphere_file"]
    if source is not None and (
        weather["atmosphere_type"] not in {"forecast", "ensemble", "windy"}
        # A model such as GFS, not a file. Imported files are named like 0f.nc.
        or re.fullmatch(r"[A-Za-z0-9_-]+", source) is None
    ):
        references.append((weather, "atmosphere_file"))
    return references


def snapshot_payload_files(
    payload: dict,
    directory: Path,
    *,
    inputs_root: Path,
    authorize: Callable[[Path], bool],
    max_bytes: int,
) -> None:
    """Copy authorized payload input files into a run or design snapshot directory."""
    remaining = max_bytes
    copied: dict[Path, Path] = {}
    for index, (model, field) in enumerate(collect_input_references(payload)):
        if not isinstance(model[field], str):
            continue
        source = Path(model[field]).expanduser()
        if not source.is_absolute():
            source = inputs_root / source
        if field == "source_asset" and not (source.is_file() and authorize(source)):
            # Only a record of where the levels came from. The file stays behind when
            # a design moves to another computer, and the flight does not read it.
            continue
        source = source.resolve(strict=True)
        if not authorize(source):
            raise ValueError(
                "Input files must be under data-dir/inputs or be a known run's copied input asset."
            )
        if source in copied:
            model[field] = str(copied[source])
            continue
        destination = directory / f"input-{index}{source.suffix}"
        with source.open("rb") as reader, destination.open("xb") as writer:
            before = os.fstat(reader.fileno())
            if before.st_size > remaining:
                raise ValueError("Input files exceed the 64 MiB snapshot limit.")
            while chunk := reader.read(64 * 1024):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ValueError("Input files exceed the 64 MiB snapshot limit.")
                writer.write(chunk)
            after = os.fstat(reader.fileno())
            if (before.st_size, before.st_mtime_ns) != (
                after.st_size,
                after.st_mtime_ns,
            ):
                raise ValueError("An input file changed while it was being copied.")
            writer.flush()
            os.fsync(writer.fileno())
        model[field] = str(destination)
        copied[source] = destination
