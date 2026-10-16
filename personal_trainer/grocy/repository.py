"""SQLite record of the YAZIO diary entries already taken off the Grocy stock.

The table lives in the same file as the other local data (``PERSONAL_TRAINER_DB``).
The advisor also reads it with plain SQL, so the column comments below are the
schema documentation.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterable

from personal_trainer.grocy.models import ConsumedEntry

_SCHEMA = """
CREATE TABLE IF NOT EXISTS grocy_consumed (
    entry_id   TEXT PRIMARY KEY,  -- YAZIO diary entry id (`entry_id` of `meals --json`): never taken off twice
    day        TEXT NOT NULL,     -- ISO date of the diary entry
    product_id INTEGER NOT NULL,  -- Grocy product the grams belong to
    grams      REAL NOT NULL,     -- amount of the diary entry in the food's YAZIO unit (g, or ml for
                                  -- a drink), counted as grams: the pantry keeps everything in grams
    synced_at  TEXT NOT NULL      -- ISO timestamp with UTC offset of when the row was recorded
)
"""


class ConsumedRepository:
    """Record and read the diary entries already counted in Grocy. One row per YAZIO ``entry_id``."""

    def __init__(self, db_path: Path) -> None:
        """
        @param db_path: SQLite file, shared with the other local data.
        """
        self._path = db_path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute(_SCHEMA)
        return conn

    def record(self, entries: Iterable[ConsumedEntry]) -> int:
        """Store the entries in one transaction; an ``entry_id`` already recorded keeps its first row.

        @param entries: Diary entries now counted in Grocy.
        @return: How many were new.
        @throws sqlite3.Error: If the database cannot be written; nothing is stored then.
        """
        rows = [(e.entry_id, e.day.isoformat(), e.product_id, e.grams, e.synced_at.isoformat()) for e in entries]
        with closing(self._connect()) as conn, conn:
            before = conn.total_changes
            conn.executemany(
                "INSERT OR IGNORE INTO grocy_consumed (entry_id, day, product_id, grams, synced_at) VALUES (?, ?, ?, ?, ?)",
                rows,
            )
            return conn.total_changes - before

    def entry_ids(self) -> set[str]:
        """Every YAZIO ``entry_id`` already counted in Grocy.

        @return: The recorded ids.
        @throws sqlite3.Error: If the database cannot be read.
        """
        with closing(self._connect()) as conn:
            return {row[0] for row in conn.execute("SELECT entry_id FROM grocy_consumed")}

    def product_ids(self) -> set[int]:
        """Every Grocy product with at least one diary entry counted.

        @return: The product ids.
        @throws sqlite3.Error: If the database cannot be read.
        """
        # Read only, never through _connect: a dry run of `grocy import` calls it and must
        # not create the file or the table.
        if not self._path.exists():
            return set()
        with closing(sqlite3.connect(f"{self._path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            table = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'grocy_consumed'").fetchone()
            if table is None:
                return set()
            return {int(row[0]) for row in conn.execute("SELECT DISTINCT product_id FROM grocy_consumed")}
