"""Business-level access to the YAZIO food diary."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Callable

from personal_trainer.yazio.client import YazioClient
from personal_trainer.yazio.models import DailyGoals, DailyIntake, MealEntry


MEAL_TIMES = {
    "breakfast": time(8, 0),
    "lunch": time(13, 0),
    "dinner": time(20, 0),
    "snack": time(16, 30),
}
# Order meals are eaten in; the entry timestamps are logging times and cannot be used.
MEAL_ORDER = ("breakfast", "lunch", "snack", "dinner")
# Luca sets a recipe's portion count to its cooked weight in grams, or to a tenth of it
# when the dish is over 999 g (YAZIO's portion cap). Which one applies is inferred from
# the cooked/raw yield each reading implies: cakes and roasts lose water (~0.7-0.9),
# pasta and rice gain it (~2-3). The two readings differ 10x, the band only 6x, so at
# most one fits; recipes with real portions (e.g. 4 slices) fit neither.
GRAMS_PER_PORTION_CANDIDATES = (1, 10)
MIN_COOKED_YIELD = 0.5
MAX_COOKED_YIELD = 3.0
WEIGHED_UNITS = frozenset({"g", "ml"})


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

    def daily_goals(self, day: date) -> DailyGoals:
        """Kcal and macro goals set in the app, as of one day.

        @param day: Calendar day.
        @return: Parsed goals; a goal not set in the app is ``None``.
        @throws YazioAuthError: If the client is not logged in.
        """
        return DailyGoals.from_api(day, self._client.get_goals(day))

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
                        day,
                        item["daytime"],
                        food["name"],
                        item["amount"],
                        food.get("base_unit"),
                        food["nutrients"],
                        item["amount"],
                        entry_id=item["id"],
                        food_id=item["product_id"],
                        kind="product",
                    )
                )
            for item in diary.get("recipe_portions", []):
                recipe = _cached(recipes, item["recipe_id"], self._client.get_recipe)
                eaten = item["portion_count"]
                grams = grams_per_portion(_raw_weight(recipe), recipe.get("portion_count") or 0)
                amount, unit = (eaten, "portion") if grams is None else (round(eaten * grams, 1), "g")
                entries.append(
                    MealEntry.from_nutrients(
                        day,
                        item["daytime"],
                        recipe["name"],
                        amount,
                        unit,
                        recipe["nutrients"],
                        eaten,
                        entry_id=item["id"],
                        food_id=item["recipe_id"],
                        kind="recipe",
                    )
                )
            for item in diary.get("simple_products", []):
                entries.append(
                    MealEntry.from_nutrients(
                        day,
                        item["daytime"],
                        item["name"],
                        None,
                        None,
                        item["nutrients"],
                        1,
                        entry_id=item["id"],
                        food_id=None,
                        kind="quick",
                    )
                )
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


def grams_per_portion(raw_g: float, portion_count: float) -> int | None:
    """Cooked grams one recipe portion stands for, under Luca's cooked-weight method.

    @param raw_g: Total raw weight of the ingredients.
    @param portion_count: Portions the recipe is split into in YAZIO.
    @return: 1 or 10, or ``None`` when neither gives a plausible cooking yield
        (real portions, or missing weights): show portions then.
    """
    if raw_g <= 0 or portion_count <= 0:
        return None
    for grams in GRAMS_PER_PORTION_CANDIDATES:
        if MIN_COOKED_YIELD <= portion_count * grams / raw_g <= MAX_COOKED_YIELD:
            return grams
    return None


def _raw_weight(recipe: dict[str, Any]) -> float:
    """Sum of ingredient weights; 0 when any ingredient is counted in pieces or servings."""
    servings = recipe.get("servings") or []
    if not servings or any(s.get("base_unit") not in WEIGHED_UNITS or not s.get("amount") for s in servings):
        return 0
    return sum(s["amount"] for s in servings)
