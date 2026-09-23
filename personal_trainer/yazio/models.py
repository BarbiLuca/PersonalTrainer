"""Typed views over YAZIO responses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class DailyIntake:
    """Food logged on one day, totals in kcal and grams, plus the goal set in the app."""

    day: date
    kcal: int
    protein_g: int
    carb_g: int
    fat_g: int
    goal_kcal: int | None

    @classmethod
    def from_api(cls, row: dict[str, Any]) -> "DailyIntake":
        """Map one ``nutrients-daily`` row.

        @param row: Raw row with ``date`` as ``YYYY-MM-DD``.
        @return: Parsed intake, values rounded to integers.
        @throws KeyError: If ``date`` is missing.
        """
        goal = row.get("energy_goal")
        return cls(
            day=date.fromisoformat(row["date"]),
            kcal=round(row.get("energy") or 0),
            protein_g=round(row.get("protein") or 0),
            carb_g=round(row.get("carb") or 0),
            fat_g=round(row.get("fat") or 0),
            goal_kcal=None if goal is None else round(goal),
        )
