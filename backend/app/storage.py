"""Single-owner run metadata and immutable, atomically published result files."""

import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import BoundedSemaphore, Event, RLock
from typing import TextIO
from uuid import UUID, uuid4

import numpy as np

from app.schemas import (
    TELEMETRY_COLUMNS,
    CsvSource,
    RocketDesign,
    RunRecord,
    SavedDesignRecord,
    SensorKind,
    SimulationConfig,
    TelemetryQuery,
)
from app.storage_snapshots import (
    copy_input_asset,
    editable_design_payload,
    publish_new,
    snapshot_payload_files,
    sync_directory,
)
from app.storage_telemetry import (
    export_csv_file,
    query_multistage_telemetry,
    query_telemetry,
    save_sensors,
    validate_csv_source,
    write_csv_stream,
)

TERMINAL_STATES = frozenset(
    {"succeeded", "failed", "cancelled", "timed_out", "interrupted"}
)
MAX_PAYLOAD_BYTES = 2 * 1024**2
MAX_INPUT_FILE_BYTES = 64 * 1024**2


def atomic_json(path: Path, value: object, *, overwrite: bool = True) -> None:
    """Publish a complete JSON file; failed writes leave the old file intact."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, allow_nan=False, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, path)
        else:
            publish_new(temporary, path, os.link)
        sync_directory(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _save_array(path: Path, values: np.ndarray) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp", delete=False
        ) as stream:
            temporary = Path(stream.name)
            np.save(stream, values, allow_pickle=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def save_result(
    directory: Path,
    solution: np.ndarray,
    summary: dict,
    *,
    sensors: dict[SensorKind, np.ndarray] | None = None,
    instruments: np.ndarray | None = None,
    stage_tracks: list[tuple[str, str, int, np.ndarray]] | None = None,
    tether_tracks: list[tuple[str, str, str, float, np.ndarray]] | None = None,
) -> None:
    """Publish the completion marker only after all result files are durable."""
    if (directory / "complete.json").exists():
        raise FileExistsError("A published run cannot be overwritten.")
    _save_array(directory / "telemetry.npy", solution)
    if instruments is not None:
        _save_array(directory / "instruments.npy", instruments)
    if sensors:
        save_sensors(directory, sensors)
    if stage_tracks or tether_tracks:
        stages_manifest = []
        for idx, (stage_id, name, order, arr) in enumerate(stage_tracks or ()):
            filename = f"stage_{idx}.npy"
            _save_array(directory / filename, arr)
            stages_manifest.append(
                {
                    "stage_id": stage_id,
                    "name": name,
                    "order": order,
                    "file": filename,
                }
            )
        tethers_manifest = []
        for idx, (low_id, up_id, name, length_m, arr) in enumerate(tether_tracks or ()):
            filename = f"tether_{idx}.npy"
            _save_array(directory / filename, arr)
            tethers_manifest.append(
                {
                    "lower_stage_id": low_id,
                    "upper_stage_id": up_id,
                    "name": name,
                    "length_m": length_m,
                    "file": filename,
                }
            )
        atomic_json(
            directory / "multistage.json",
            {"stages": stages_manifest, "tethers": tethers_manifest},
        )
    atomic_json(directory / "summary.json", summary)
    atomic_json(
        directory / "complete.json",
        {
            "version": 1,
            "rows": len(solution),
            "columns": list(TELEMETRY_COLUMNS),
        },
    )


class RunStore:
    def __init__(self, directory: Path):
        self.directory = directory.expanduser().resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.runs = self.directory / "runs"
        self.inputs = self.directory / "inputs"
        self.designs = self.directory / "designs"
        self.runs.mkdir(exist_ok=True)
        self.inputs.mkdir(exist_ok=True)
        self.designs.mkdir(exist_ok=True)
        self._lock = RLock()
        self._read_slots = BoundedSemaphore(2)
        self.history_changed = Event()
        self._closed = False
        self._owner = (self.directory / ".owner.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                self._owner.write(b"\0")
                self._owner.flush()
                self._owner.seek(0)
                msvcrt.locking(self._owner.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self._owner.close()
            raise RuntimeError("This data directory is already in use.") from error
        try:
            self._db = sqlite3.connect(
                self.directory / "uarc.sqlite3", check_same_thread=False
            )
            self._db.row_factory = sqlite3.Row
            with self._db:
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS runs (
                        run_id TEXT PRIMARY KEY,
                        state TEXT NOT NULL CHECK (state IN (
                            'queued', 'running', 'cancelling', 'succeeded', 'failed',
                            'cancelled', 'timed_out', 'interrupted'
                        )),
                        stage TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        started_at TEXT,
                        finished_at TEXT,
                        worker_pid INTEGER,
                        peak_rss_bytes INTEGER NOT NULL DEFAULT 0,
                        error TEXT
                    )
                """)
                self._db.execute(
                    "CREATE INDEX IF NOT EXISTS runs_created ON runs (created_at DESC, run_id)"
                )
                self._db.execute(
                    "CREATE TABLE IF NOT EXISTS designs (design_id TEXT PRIMARY KEY, "
                    "name TEXT NOT NULL, created_at TEXT NOT NULL)"
                )
                self._db.execute(
                    "CREATE INDEX IF NOT EXISTS designs_created ON designs (created_at DESC, design_id)"
                )
                self._db.execute(
                    "UPDATE runs SET state='interrupted', stage='interrupted', "
                    "finished_at=?, error='Application exited before completion.' "
                    "WHERE state IN ('queued', 'running', 'cancelling')",
                    (datetime.now(UTC).isoformat(),),
                )
        except Exception:
            if hasattr(self, "_db"):
                self._db.close()
            self._owner.close()
            raise

    def run_directory(self, run_id: str) -> Path:
        return self._document_directory(self.runs, run_id, "run")

    @staticmethod
    def _document_directory(root: Path, run_id: str, kind: str) -> Path:
        if not isinstance(run_id, str) or len(run_id) != 32:
            raise ValueError(f"Invalid {kind} ID.")
        try:
            if UUID(hex=run_id).hex != run_id:
                raise ValueError(f"Invalid {kind} ID.")
        except ValueError as error:
            raise ValueError(f"Invalid {kind} ID.") from error
        path = (root / run_id).resolve()
        if path.parent != root:
            raise ValueError(
                "Document directory must remain inside the data directory."
            )
        return path

    @staticmethod
    def _editable_payload(design: RocketDesign, payload: dict) -> dict:
        return editable_design_payload(design, payload)

    def create(
        self,
        config: SimulationConfig,
        *,
        design: RocketDesign | None = None,
        report: dict | None = None,
    ) -> str:
        if (design is None) != (report is None):
            raise ValueError(
                "A parametric design and its report must be stored together."
            )
        payload = config.model_dump(mode="json")
        if len(json.dumps(payload).encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError("Simulation input exceeds the 2 MiB payload limit.")
        if (
            design is not None
            and len(design.model_dump_json().encode("utf-8")) > MAX_PAYLOAD_BYTES
        ):
            raise ValueError("Design input exceeds the 2 MiB payload limit.")
        run_id = uuid4().hex
        directory = self.run_directory(run_id)
        directory.mkdir()
        try:
            self._snapshot_files(payload, directory)
            atomic_json(directory / "input.json", payload)
            if design is not None:
                editable = self._editable_payload(design, payload)
                atomic_json(directory / "design.json", editable)
                atomic_json(directory / "design_report.json", report)
            with self._lock, self._db:
                self._db.execute(
                    "INSERT INTO runs (run_id, state, stage, created_at) "
                    "VALUES (?, 'queued', 'queued', ?)",
                    (run_id, datetime.now(UTC).isoformat()),
                )
        except Exception:
            shutil.rmtree(directory)
            raise
        self.history_changed.set()
        return run_id

    def save_design(self, design: RocketDesign, config: SimulationConfig) -> dict:
        """Save a new immutable design snapshot without creating a simulation run."""
        if len(design.model_dump_json().encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError("Design input exceeds the 2 MiB payload limit.")
        design_id = uuid4().hex
        directory = self._document_directory(self.designs, design_id, "design")
        directory.mkdir()
        record = SavedDesignRecord(
            design_id=design_id,
            name=design.name,
            created_at=datetime.now(UTC).isoformat(),
        ).model_dump(mode="json")
        try:
            payload = config.model_dump(mode="json")
            self._snapshot_files(payload, directory)
            atomic_json(
                directory / "design.json", self._editable_payload(design, payload)
            )
            with self._lock, self._db:
                self._db.execute(
                    "INSERT INTO designs (design_id, name, created_at) VALUES (?, ?, ?)",
                    (design_id, record["name"], record["created_at"]),
                )
        except Exception:
            shutil.rmtree(directory)
            raise
        self.history_changed.set()
        return record

    def get_saved_design(self, design_id: str) -> dict:
        directory = self._document_directory(self.designs, design_id, "design")
        with self._lock:
            if (
                self._db.execute(
                    "SELECT 1 FROM designs WHERE design_id=?", (design_id,)
                ).fetchone()
                is None
            ):
                raise ValueError("Unknown design ID.")
        return read_json(directory / "design.json")

    def list_designs(self, limit: int = 50, offset: int = 0) -> list[dict]:
        self._pagination(limit, offset)
        with self._lock:
            return [
                dict(row)
                for row in self._db.execute(
                    "SELECT * FROM designs ORDER BY created_at DESC, design_id LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
            ]

    def import_file(self, source: Path) -> dict:
        """Copy a CLI- or native-dialog-selected file into the authorized input root."""
        return copy_input_asset(
            source,
            self.inputs,
            max_bytes=MAX_INPUT_FILE_BYTES,
            link_fn=os.link,
        )

    def input_path(self, name: str) -> Path:
        """Resolve an already-authorized asset, never arbitrary bridge paths."""
        if not isinstance(name, str) or not name:
            raise ValueError("An input asset path is required.")
        source = Path(name)
        if not source.is_absolute():
            source = self.inputs / source
        source = source.resolve(strict=True)
        if not self._authorized_input(source):
            raise ValueError("Input path is outside the authorized data directory.")
        return source

    def _authorized_input(self, source: Path) -> bool:
        if not source.is_file():
            return False
        if source.is_relative_to(self.inputs):
            return True
        # Permit only copied input assets of known runs, never their metadata or
        # arbitrary files. This keeps saved designs editable after originals move.
        if source.parent.parent == self.runs and re.fullmatch(
            r"input-\d+(?:\.[^/]+)?", source.name
        ):
            self.get(source.parent.name)
            return self.run_directory(source.parent.name) == source.parent
        if source.parent.parent == self.designs and re.fullmatch(
            r"input-\d+(?:\.[^/]+)?", source.name
        ):
            self.get_saved_design(source.parent.name)
            return (
                self._document_directory(self.designs, source.parent.name, "design")
                == source.parent
            )
        return False

    def _snapshot_files(self, payload: dict, directory: Path) -> None:
        snapshot_payload_files(
            payload,
            directory,
            inputs_root=self.inputs,
            authorize=self._authorized_input,
            max_bytes=MAX_INPUT_FILE_BYTES,
        )

    def get(self, run_id: str) -> dict:
        self.run_directory(run_id)
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM runs WHERE run_id=?", (run_id,)
            ).fetchone()
        if row is None:
            raise ValueError("Unknown run ID.")
        return RunRecord.model_validate(dict(row)).model_dump(mode="json")

    def list_runs(self, limit: int = 50, offset: int = 0) -> list[dict]:
        self._pagination(limit, offset)
        with self._lock:
            # OFFSET scans preceding metadata rows; use cursor pagination if
            # histories grow large enough for deep pages to become expensive.
            rows = self._db.execute(
                "SELECT * FROM runs ORDER BY created_at DESC, run_id LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [
            RunRecord.model_validate(dict(row)).model_dump(mode="json") for row in rows
        ]

    @staticmethod
    def _pagination(limit: int, offset: int) -> None:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be an integer between 1 and 1000.")
        if type(offset) is not int or not 0 <= offset <= 2**31 - 1:
            raise ValueError("offset must be a nonnegative 32-bit integer.")

    def update(
        self,
        run_id: str,
        state: str,
        *,
        stage: str | None = None,
        error: str | None = None,
        pid: int | None = None,
        peak_rss_bytes: int = 0,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock, self._db:
            self._db.execute(
                "UPDATE runs SET state=?, stage=?, error=?, "
                "worker_pid=COALESCE(?, worker_pid), "
                "peak_rss_bytes=MAX(peak_rss_bytes, ?), "
                "started_at=CASE WHEN ?='running' THEN COALESCE(started_at, ?) ELSE started_at END, "
                "finished_at=CASE WHEN ? THEN ? ELSE finished_at END WHERE run_id=?",
                (
                    state,
                    stage or state,
                    error,
                    pid,
                    peak_rss_bytes,
                    state,
                    now,
                    state in TERMINAL_STATES,
                    now,
                    run_id,
                ),
            )
        self.history_changed.set()

    def get_summary(self, run_id: str) -> dict:
        if self.get(run_id)["state"] != "succeeded":
            raise ValueError("Results are available only for succeeded runs.")
        return read_json(self.run_directory(run_id) / "summary.json")

    def get_design(self, run_id: str) -> dict:
        self.get(run_id)
        path = self.run_directory(run_id) / "design.json"
        if not path.is_file():
            raise ValueError("This run has no parametric design.")
        return read_json(path)

    def get_design_report(self, run_id: str) -> dict:
        self.get_design(run_id)
        return read_json(self.run_directory(run_id) / "design_report.json")

    def get_telemetry(self, run_id: str, query: TelemetryQuery) -> dict:
        summary = self.get_summary(run_id)
        if not self._read_slots.acquire(blocking=False):
            raise RuntimeError(
                "Too many telemetry reads; retry after a request completes."
            )
        try:
            return query_telemetry(self.run_directory(run_id), summary, query)
        finally:
            self._read_slots.release()

    def get_multistage_telemetry(self, run_id: str, max_points: int = 1500) -> dict:
        summary = self.get_summary(run_id)
        if not self._read_slots.acquire(blocking=False):
            raise RuntimeError(
                "Too many telemetry reads; retry after a request completes."
            )
        try:
            return query_multistage_telemetry(
                self.run_directory(run_id), summary, max_points=max_points
            )
        finally:
            self._read_slots.release()

    def _write_csv(
        self, run_id: str, source: CsvSource, summary: dict, stream: TextIO
    ) -> None:
        write_csv_stream(self.run_directory(run_id), source, summary, stream)

    def export_csv(
        self, run_id: str, destination: Path, *, source: CsvSource = "telemetry"
    ) -> Path:
        """Publish a new file only after a successful write."""
        summary = self.get_summary(run_id)
        validate_csv_source(summary, source)
        destination = destination.expanduser().absolute()
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(
                "Choose a new export filename; existing files are preserved."
            )
        if not self._read_slots.acquire(blocking=False):
            raise RuntimeError(
                "Too many telemetry reads; retry after a request completes."
            )
        try:
            return export_csv_file(
                self.run_directory(run_id),
                destination,
                source,
                summary,
                link_fn=os.link,
            )
        finally:
            self._read_slots.release()

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._db.close()
                self._owner.close()
                self._closed = True
