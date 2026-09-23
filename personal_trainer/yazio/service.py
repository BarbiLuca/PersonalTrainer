"""Business-level access to the YAZIO food diary."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Callable

from personal_trainer.yazio.client import YazioClient
from personal_trainer.yazio.models import DailyIntake, MealEntry


MEAL_TIMES = {
    "breakfast": time(8, 0),
    "lunch": time(13, 0),
    "dinner": time(20, 0),
    "snack": time(16, 30),
}
# Order meals are eaten in; the entry timestamps are logging times and cannot be used.
MEAL_ORDER = ("breakfast", "lunch", "snack", "dinner")


class YazioService:
    """Turns raw client responses into ``DailyIntake`` models."""

    def __init__(self, client: YazioClient) -> None:
        """
        @param client: Logged-in YAZIO client.
        """
        self._client = client

    def daily_intake(self, start: date, end: date) -> list[DailyIntake]:
        """Logged intake for each day in the range that has entries, oldest first.

        Days with nothing logged are absent from the API response and therefore
        from the result; callers must not read absence as zero intake.

        @param start: First day.
        @param end: Last day.
        @return: Parsed daily totals.
        @throws ValueError: If ``start`` is after ``end``.
        """
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        rows = self._client.get_nutrients_daily(start, end)
        return sorted((DailyIntake.from_api(r) for r in rows), key=lambda d: d.day)

    def meal_entries(self, start: date, end: date) -> list[MealEntry]:
        """Every food logged in the range, day by day and meal by meal, with scaled nutrients.

        One diary call per day plus one call per distinct product or recipe; lookups
        are reused across the range because the same foods repeat daily.

        @param start: First day.
        @param end: Last day.
        @return: Entries ordered by day, then ``MEAL_ORDER``, then diary order.
        @throws ValueError: If ``start`` is after ``end``.
        """
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        products: dict[str, dict[str, Any]] = {}
        recipes: dict[str, dict[str, Any]] = {}
        entries: list[MealEntry] = []
        day = start
        while day <= end:
            diary = self._client.get_consumed_items(day)
            for item in diary.get("products", []):
                food = _cached(products, item["product_id"], self._client.get_product)
                entries.append(
                    MealEntry.from_nutrients(
                        day, item["daytime"], food["name"], item["amount"], food.get("base_unit"), food["nutrients"], item["amount"]
                    )
                )
            for item in diary.get("recipe_portions", []):
                recipe = _cached(recipes, item["recipe_id"], self._client.get_recipe)
                portions = item["portion_count"]
                entries.append(
                    MealEntry.from_nutrients(day, item["daytime"], recipe["name"], portions, "portion", recipe["nutrients"], portions)
                )
            for item in diary.get("simple_products", []):
                entries.append(MealEntry.from_nutrients(day, item["daytime"], item["name"], None, None, item["nutrients"], 1))
            day += timedelta(days=1)
        # Stable sort keeps the diary order inside a meal; unknown slots go last.
        return sorted(entries, key=lambda e: (e.day, MEAL_ORDER.index(e.meal) if e.meal in MEAL_ORDER else len(MEAL_ORDER)))

    def log_quick_entry(
        self,
        day: date,
        meal: str,
        name: str,
        kcal: float,
        protein_g: float | None = None,
        carb_g: float | None = None,
        fat_g: float | None = None,
    ) -> str:
        """Record an estimated meal as a quick entry, e.g. for a day logged only partially.

        @param day: Day of the meal.
        @param meal: One of ``MEAL_TIMES`` keys; sets the diary slot and a nominal time.
        @param name: Label shown in the diary.
        @param kcal: Energy estimate.
        @param protein_g: Protein estimate, optional.
        @param carb_g: Carbohydrate estimate, optional.
        @param fat_g: Fat estimate, optional.
        @return: Id of the created entry.
        @throws ValueError: If ``meal`` is unknown or ``kcal`` is not positive.
        """
        if meal not in MEAL_TIMES:
            raise ValueError(f"unknown meal {meal!r}; expected one of {', '.join(MEAL_TIMES)}")
        if kcal <= 0:
            raise ValueError("kcal must be positive")
        nutrients: dict[str, float] = {"energy.energy": kcal}
        for key, value in (("nutrient.protein", protein_g), ("nutrient.carb", carb_g), ("nutrient.fat", fat_g)):
            if value is not None:
                nutrients[key] = value
        return self._client.add_simple_product(datetime.combine(day, MEAL_TIMES[meal]), meal, name, nutrients)


def _cached(cache: dict[str, dict[str, Any]], key: str, fetch: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    if key not in cache:
        cache[key] = fetch(key)
    return cache[key]
