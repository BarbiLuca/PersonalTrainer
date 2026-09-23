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


@dataclass(frozen=True)
class MealEntry:
    """One food logged in a meal slot, with its nutrients already scaled to the amount eaten."""

    day: date
    meal: str
    name: str
    amount: float | None
    unit: str | None
    kcal: int
    protein_g: int
    carb_g: int
    fat_g: int

    @classmethod
    def from_nutrients(
        cls, day: date, meal: str, name: str, amount: float | None, unit: str | None, nutrients: dict[str, float], factor: float
    ) -> "MealEntry":
        """Build an entry from YAZIO nutrient keys multiplied by ``factor``.

        @param day: Day of the diary.
        @param meal: YAZIO meal slot (``breakfast``, ``lunch``, ``snack``, ``dinner``).
        @param name: Food, recipe or quick entry label.
        @param amount: Quantity eaten, ``None`` for quick entries.
        @param unit: Unit of ``amount`` (``g``, ``ml``, ``portion``), ``None`` for quick entries.
        @param nutrients: Map with ``energy.energy`` and ``nutrient.*`` keys; missing keys count as zero.
        @param factor: Multiplier turning ``nutrients`` into the amount eaten (grams, portions, or 1).
        @return: Entry with values rounded to integers.
        """
        scaled = lambda key: round((nutrients.get(key) or 0) * factor)  # noqa: E731
        return cls(
            day=day,
            meal=meal,
            name=name,
            amount=amount,
            unit=unit,
            kcal=scaled("energy.energy"),
            protein_g=scaled("nutrient.protein"),
            carb_g=scaled("nutrient.carb"),
            fat_g=scaled("nutrient.fat"),
        )
