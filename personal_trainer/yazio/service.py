"""Business-level access to the YAZIO food diary."""

from __future__ import annotations

import math
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Mapping, Sequence

from personal_trainer.yazio.client import YazioClient, YazioError, YazioNotFoundError, YazioWriteError
from personal_trainer.yazio.models import DailyGoals, DailyIntake, MealEntry, PlanEntry, WrittenEntry


MEAL_TIMES = {
    "breakfast": time(8, 0),
    "lunch": time(13, 0),
    "dinner": time(20, 0),
    "snack": time(16, 30),
}
# Order meals are eaten in; the entry timestamps are logging times and cannot be used.
MEAL_ORDER = ("breakfast", "lunch", "snack", "dinner")
# The cooked-weight method (see README): the person sets a recipe's portion count to its
# cooked weight in grams, or to a tenth of it when the dish is over 999 g (YAZIO's
# portion cap). Which one applies is inferred from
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
            raise ValueError(_unknown_meal(meal))
        if kcal <= 0:
            raise ValueError("kcal must be positive")
        nutrients: dict[str, float] = {"energy.energy": kcal}
        for key, value in (("nutrient.protein", protein_g), ("nutrient.carb", carb_g), ("nutrient.fat", fat_g)):
            if value is not None:
                nutrients[key] = value
        return self._client.add_simple_product(_meal_time(day, meal), meal, name, nutrients)

    def write_plan(self, plan: Mapping[str, Any], today: date, allow_filled: bool = False) -> list[WrittenEntry]:
        """Write a day's meal plan of products to the diary, all entries or none.

        Every entry is checked before the first write, so a typo in one id cannot
        leave the day half written.

        @param plan: Parsed plan file: ``date`` (ISO) and ``entries``, each with ``meal``
            (a ``MEAL_TIMES`` key), ``product`` (YAZIO id) and ``grams``.
        @param today: Reference day; plans for earlier days are rejected.
        @param allow_filled: Also add to slots that already have entries on that day;
            without it they are rejected, so running the same plan twice does not log it twice.
        @return: The created entries, in plan order.
        @throws InvalidPlanError: One or more checks failed; nothing was written.
        @throws PlanWriteError: A write failed; the entries already written were deleted,
            or are listed in ``leftover_ids`` when the deletion failed too.
        @throws YazioError: Reading the diary or a product failed during validation; nothing was written.
        """
        day, entries = self._validate_plan(plan, today, allow_filled)
        written: list[WrittenEntry] = []
        for number, entry in enumerate(entries, start=1):
            try:
                entry_id = self._client.add_product(_meal_time(day, entry.meal), entry.meal, entry.product_id, entry.grams)
            except YazioWriteError as exc:
                # The failed entry may have been saved anyway (a timeout after the save): delete it
                # too, which is harmless if it was not.
                ids = [w.entry_id for w in written] + [exc.entry_id]
                raise self._roll_back(ids, f"writing entry {number} ({entry.name}) failed: {exc}") from exc
            written.append(WrittenEntry(entry.meal, entry.name, entry.grams, entry_id))
        return written

    def delete_entries(self, entry_ids: Sequence[str]) -> None:
        """Remove diary entries by id, e.g. to fix a written plan (delete, then write again).

        @param entry_ids: Ids as printed by ``write_plan`` or listed by the diary.
        @throws ValueError: If no id is given.
        @throws YazioError: YAZIO rejected the deletion.
        """
        if not entry_ids:
            raise ValueError("delete_entries needs at least one entry id")
        self._client.delete_consumed_items(list(entry_ids))

    def _roll_back(self, entry_ids: list[str], failure: str) -> PlanWriteError:
        """Delete what a failed plan write left; ``entry_ids`` ends with the failed entry's id."""
        try:
            self._client.delete_consumed_items(entry_ids)
        except YazioError as exc:
            return PlanWriteError(
                f"{failure}; deleting the entries written so far failed too: {exc}. "
                "The last id may not exist; deleting it is harmless",
                entry_ids,
            )
        return PlanWriteError(f"{failure}; the entries written so far were deleted, the diary is as before", [])

    def _validate_plan(self, plan: Mapping[str, Any], today: date, allow_filled: bool) -> tuple[date, list[PlanEntry]]:
        problems: list[str] = []
        day = _plan_day(plan.get("date"), today, problems)
        filled = self._filled_slots(day) if day is not None and not allow_filled else frozenset()
        raw_entries = plan.get("entries")
        if not isinstance(raw_entries, list) or not raw_entries:
            problems.append("the plan has no entries")
            raw_entries = []
        names: dict[str, str | None] = {}
        entries: list[PlanEntry] = []
        for number, raw in enumerate(raw_entries, start=1):
            entry_problems: list[str] = []
            entry = self._validate_entry(raw, day, filled, names, entry_problems)
            problems.extend(f"entry {number}: {p}" for p in entry_problems)
            if entry is not None:
                entries.append(entry)
        if problems or day is None:
            raise InvalidPlanError(problems)
        return day, entries

    def _filled_slots(self, day: date) -> frozenset[str]:
        diary = self._client.get_consumed_items(day)
        return frozenset(item["daytime"] for kind in ("products", "recipe_portions", "simple_products") for item in diary.get(kind, []))

    def _validate_entry(
        self, raw: Any, day: date | None, filled: frozenset[str], names: dict[str, str | None], problems: list[str]
    ) -> PlanEntry | None:
        """Check one plan entry; product names are looked up once per id and kept in ``names``."""
        if not isinstance(raw, dict):
            problems.append("must be an object with meal, product and grams")
            return None
        meal = raw.get("meal")
        if not isinstance(meal, str) or meal not in MEAL_TIMES:
            problems.append(_unknown_meal(meal))
            meal = None
        elif meal in filled:
            problems.append(f"{meal} of {day} already has entries; pass --allow-filled to add to it")
        grams = raw.get("grams")
        # bool is an int subclass, and json.loads accepts NaN and Infinity: reject them too.
        if isinstance(grams, bool) or not isinstance(grams, (int, float)) or not math.isfinite(grams) or grams <= 0:
            problems.append(f"grams must be a number above 0, got {grams!r}")
            grams = None
        product_id = raw.get("product")
        name = None
        if "recipe" in raw:
            problems.append("recipes are not supported yet; use a product")
        else:
            name = self._product_name(product_id, names, problems)
        if problems or meal is None or grams is None or name is None or not isinstance(product_id, str):
            return None
        return PlanEntry(meal, product_id, name, grams)

    def _product_name(self, product_id: Any, names: dict[str, str | None], problems: list[str]) -> str | None:
        if not isinstance(product_id, str) or not product_id:
            problems.append("needs a product id")
            return None
        try:
            uuid.UUID(product_id)
        except ValueError:
            # YAZIO answers a malformed id with HTTP 405, not 404: catch it before the call.
            problems.append(f"{product_id!r} is not a YAZIO id")
            return None
        if product_id not in names:
            try:
                names[product_id] = self._client.get_product(product_id)["name"]
            except YazioNotFoundError:
                names[product_id] = None
        if names[product_id] is None:
            problems.append(f"product {product_id} not found in YAZIO")
        return names[product_id]


class PlanWriteError(YazioError):
    """A meal plan write failed halfway; ``leftover_ids`` are entries still in the diary."""

    def __init__(self, message: str, leftover_ids: list[str]) -> None:
        """
        @param message: What failed and what the rollback did.
        @param leftover_ids: Entries the rollback could not delete; empty when the diary is back as it was.
        """
        super().__init__(message)
        self.leftover_ids = leftover_ids


class InvalidPlanError(ValueError):
    """A meal plan failed validation; ``problems`` lists every failed check."""

    def __init__(self, problems: list[str]) -> None:
        """
        @param problems: One line per failed check, prefixed with the entry number.
        """
        super().__init__("invalid plan:\n" + "\n".join(f"  {p}" for p in problems))
        self.problems = problems


def _meal_time(day: date, meal: str) -> datetime:
    """Nominal time of a meal slot on a day; the diary needs one for every entry."""
    return datetime.combine(day, MEAL_TIMES[meal])


def _unknown_meal(meal: object) -> str:
    return f"unknown meal {meal!r}; expected one of {', '.join(MEAL_TIMES)}"


def _plan_day(value: Any, today: date, problems: list[str]) -> date | None:
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        problems.append(f"date {value!r} is not an ISO date (YYYY-MM-DD)")
        return None
    if day < today:
        problems.append(f"date {day} is before today ({today}): the diary takes plans, not past meals")
        return None
    return day


def _cached(cache: dict[str, dict[str, Any]], key: str, fetch: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    if key not in cache:
        cache[key] = fetch(key)
    return cache[key]


def grams_per_portion(raw_g: float, portion_count: float) -> int | None:
    """Cooked grams one recipe portion stands for, under the cooked-weight method (see README).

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
