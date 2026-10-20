"""SQLite copies of Hevy routines, saved before every write so a lost field can be put back."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hevy_routine_backups (
    backup_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    routine_id TEXT NOT NULL,
    title      TEXT NOT NULL,
    saved_at   TEXT NOT NULL,   -- ISO datetime, UTC
    routine    TEXT NOT NULL    -- the routine object of GET /v1/routines/{id}, as JSON
);
"""


class BackupNotFoundError(LookupError):
    """No backup has the requested id."""


@dataclass(frozen=True)
class RoutineBackup:
    """One saved copy of a routine, as Hevy returned it before a write."""

    backup_id: int
    routine_id: str
    title: str
    saved_at: datetime
    routine: dict[str, Any]


class RoutineBackupRepository:
    """Store and read routine backups; rows are only added, never changed."""

    def __init__(self, db_path: Path) -> None:
        """
        @param db_path: SQLite file, created with the table on first use.
        """
        self._path = db_path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute(_SCHEMA)
        return conn

    def save(self, routine: dict[str, Any], saved_at: datetime) -> int:
        """Store a copy of a routine.

        @param routine: The routine object of a GET, with ``id`` and ``title``.
        @param saved_at: When the copy is taken (aware, UTC).
        @return: The new backup's id.
        @throws KeyError: If the routine has no ``id`` or ``title``.
        @throws sqlite3.Error: If the database cannot be written.
        """
        row = (routine["id"], routine["title"], saved_at.isoformat(), json.dumps(routine))
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO hevy_routine_backups (routine_id, title, saved_at, routine) VALUES (?, ?, ?, ?)", row
            )
            backup_id = cursor.lastrowid
        assert backup_id is not None  # always set after an INSERT
        return backup_id

    def get(self, backup_id: int) -> RoutineBackup:
        """One backup by id.

        @param backup_id: The id printed when it was saved.
        @return: The backup.
        @throws BackupNotFoundError: If no backup has that id.
        @throws sqlite3.Error: If the database cannot be read.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT backup_id, routine_id, title, saved_at, routine FROM hevy_routine_backups WHERE backup_id = ?",
                (backup_id,),
            ).fetchone()
        if row is None:
            raise BackupNotFoundError(f"no routine backup with id {backup_id}")
        return _to_backup(row)

    def list(self, title: str | None = None) -> list[RoutineBackup]:
        """Backups, newest first, optionally of one routine only.

        @param title: Routine title, matched ignoring case; ``None`` for every routine.
        @return: Matching backups.
        @throws sqlite3.Error: If the database cannot be read.
        """
        where, params = ("WHERE lower(title) = lower(?)", [title]) if title is not None else ("", [])
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT backup_id, routine_id, title, saved_at, routine FROM hevy_routine_backups {where} "
                "ORDER BY backup_id DESC",
                params,
            ).fetchall()
        return [_to_backup(r) for r in rows]


def _to_backup(row: tuple[Any, ...]) -> RoutineBackup:
    backup_id, routine_id, title, saved_at, routine = row
    return RoutineBackup(backup_id, routine_id, title, datetime.fromisoformat(saved_at), json.loads(routine))
