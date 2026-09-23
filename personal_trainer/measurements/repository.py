"""SQLite persistence for circumference readings."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterable, Sequence

from personal_trainer.measurements.models import Measurement

_SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
    day      TEXT NOT NULL,   -- ISO date
    site     TEXT NOT NULL,   -- one of models.SITES
    value_cm REAL NOT NULL,
    PRIMARY KEY (day, site)
);
"""


class MeasurementRepository:
    """Read and write ``Measurement`` rows. One row per (day, site); re-adding the same pair overwrites it."""

    def __init__(self, db_path: Path) -> None:
        self._path = db_path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute(_SCHEMA)
        return conn

    def save(self, measurements: Iterable[Measurement]) -> None:
        """Insert or replace the given readings in one transaction.

        @param measurements: Readings to persist.
        @throws sqlite3.Error: If the database cannot be written.
        """
        rows = [(m.day.isoformat(), m.site, m.value_cm) for m in measurements]
        with self._connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO measurements (day, site, value_cm) VALUES (?, ?, ?)", rows)

    def list(self, start: date | None = None, end: date | None = None) -> Sequence[Measurement]:
        """Return readings ordered by day then site, optionally restricted to a date range.

        @param start: First day to include, or ``None`` for no lower bound.
        @param end: Last day to include, or ``None`` for no upper bound.
        @return: Matching readings, oldest first.
        @throws sqlite3.Error: If the database cannot be read.
        """
        clauses, params = [], []
        if start is not None:
            clauses.append("day >= ?")
            params.append(start.isoformat())
        if end is not None:
            clauses.append("day <= ?")
            params.append(end.isoformat())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            cursor = conn.execute(f"SELECT day, site, value_cm FROM measurements {where} ORDER BY day, site", params)
            return [Measurement(date.fromisoformat(d), s, v) for d, s, v in cursor.fetchall()]
