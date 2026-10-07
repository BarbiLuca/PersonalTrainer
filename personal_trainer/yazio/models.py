"""Typed views over YAZIO responses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

# Kind of diary entry. ``product`` and ``recipe`` are also the keys under which the meal
# plan file of ``pt diary write`` (#12, #13) takes a food id, so callers use ``kind`` as is.
MealEntryKind = Literal["product", "recipe", "quick"]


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
        return cls(
            day=date.fromisoformat(row["date"]),
            kcal=round(row.get("energy") or 0),
            protein_g=round(row.get("protein") or 0),
            carb_g=round(row.get("carb") or 0),
            fat_g=round(row.get("fat") or 0),
            goal_kcal=_round_or_none(row.get("energy_goal")),
        )


@dataclass(frozen=True)
class DailyGoals:
    """Daily goals set in the app for one day, in kcal and grams; ``None`` when a goal is not set."""

    day: date
    kcal: int | None
    protein_g: int | None
    carb_g: int | None
    fat_g: int | None

    @classmethod
    def from_api(cls, day: date, goals: dict[str, float]) -> "DailyGoals":
        """Map a ``/user/goals`` response.

        @param day: Day the goals were read for.
        @param goals: Raw map with ``energy.energy`` and ``nutrient.*`` keys.
        @return: Parsed goals, values rounded to integers.
        """
        return cls(
            day=day,
            kcal=_round_or_none(goals.get("energy.energy")),
            protein_g=_round_or_none(goals.get("nutrient.protein")),
            carb_g=_round_or_none(goals.get("nutrient.carb")),
            fat_g=_round_or_none(goals.get("nutrient.fat")),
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
    entry_id: str
    food_id: str | None
    kind: MealEntryKind

    @classmethod
    def from_nutrients(
        cls,
        day: date,
        meal: str,
        name: str,
        amount: float | None,
        unit: str | None,
        nutrients: dict[str, float],
        factor: float,
        entry_id: str,
        food_id: str | None,
        kind: MealEntryKind,
    ) -> "MealEntry":
        """Build an entry from YAZIO nutrient keys multiplied by ``factor``.

        @param day: Day of the diary.
        @param meal: YAZIO meal slot (``breakfast``, ``lunch``, ``snack``, ``dinner``).
        @param name: Food, recipe or quick entry label.
        @param amount: Quantity eaten, ``None`` for quick entries.
        @param unit: Unit of ``amount`` (``g``, ``ml``, ``portion``), ``None`` for quick entries.
        @param nutrients: Map with ``energy.energy`` and ``nutrient.*`` keys; missing keys count as zero.
        @param factor: Multiplier turning ``nutrients`` into the amount eaten (grams, portions, or 1).
        @param entry_id: Id of the diary entry, the one ``YazioClient.delete_consumed_items`` takes.
        @param food_id: Id of the product or recipe logged, ``None`` for quick entries.
        @param kind: ``product``, ``recipe`` or ``quick``; tells what ``food_id`` points to,
            since a recipe can be shown in grams like a product.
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
            entry_id=entry_id,
            food_id=food_id,
            kind=kind,
        )


def _round_or_none(value: float | None) -> int | None:
    return None if value is None else round(value)


@dataclass(frozen=True)
class PlanEntry:
    """One product of a meal plan, validated and ready to be written to the diary."""

    meal: str
    product_id: str
    name: str
    grams: float


@dataclass(frozen=True)
class WrittenEntry:
    """One diary entry created from a meal plan; ``entry_id`` is what deletes it."""

    meal: str
    name: str
    grams: float
    entry_id: str
