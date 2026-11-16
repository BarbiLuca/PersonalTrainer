"""Business-level access to the YAZIO food diary."""

from __future__ import annotations

import math
import statistics
import uuid
from dataclasses import astuple, replace
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Collection, Literal, Mapping, Sequence, TypeVar

from personal_trainer.config import YazioSearchSettings
from personal_trainer.yazio.client import YazioClient, YazioError, YazioNotFoundError, YazioWriteError
from personal_trainer.yazio.models import (
    CardioLog,
    DailyGoals,
    DailyIntake,
    EntriesSum,
    Macros,
    MealEntry,
    PlanEntry,
    PlanFoodKind,
    PlanPreview,
    PreviewSource,
    ProductCandidate,
    ProductDetail,
    RecipeDetail,
    SlotMedian,
    SlotMedians,
    SlotTotals,
    Training,
    UsualFood,
    WrittenEntry,
    is_complete_day,
    scaled_value,
)

PlanKey = TypeVar("PlanKey", bound=str)
# How a plan entry gives its quantity.
PlanUnit = Literal["grams", "portions"]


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


def meal_rank(meal: str) -> int:
    """Position of a slot in ``MEAL_ORDER``, for sorting; unknown slots go last.

    @param meal: A YAZIO meal slot.
    @return: 0 for breakfast up to 3 for dinner, 4 for any other slot.
    """
    return MEAL_ORDER.index(meal) if meal in MEAL_ORDER else len(MEAL_ORDER)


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

    def set_goals(self, goals: DailyGoals) -> None:
        """Change the kcal and macro goals in the app from ``goals.day`` on; weight, steps and water stay as they are.

        @param goals: The new goals and the first day they apply to.
        @throws ValueError: A goal is ``None``.
        @throws YazioAuthError: If the client is not logged in.
        @throws YazioError: The write failed.
        """
        self._client.update_goals(goals.day, goals.to_api())

    def search_products(
        self, query: str, settings: YazioSearchSettings, with_eans: bool = False
    ) -> list[ProductCandidate]:
        """Products of the YAZIO food database matching a name, in YAZIO's order (best match first).

        The results can mix languages (``countries=IT`` returns German products too for ``zucchine``): each
        candidate carries its ``language``, and the choice is left to the reader.

        @param query: Words to search; surrounding spaces are ignored.
        @param settings: ``sex``, ``countries`` and ``locales`` sent with the query.
        @param with_eans: Also read each result's EANs, one product detail call per result
            (about 2 s for 50 results, measured 2026-10-20): search rows carry none.
        @return: Candidates with name, brand, id and values per 100 g (or ml), and with
            ``with_eans`` their EANs (empty when the detail has none or is gone); empty when nothing matches.
        @throws ValueError: If ``query`` is blank; YAZIO is not called.
        @throws YazioAuthError: If the client is not logged in.
        """
        words = query.strip()
        if not words:
            raise ValueError("the search query is empty")
        rows = self._client.search_products(words, settings.sex, settings.countries, settings.locales)
        candidates = [ProductCandidate.from_api(row) for row in rows]
        if not with_eans:
            return candidates
        return [replace(c, eans=self._eans(c.product_id)) for c in candidates]

    def product(self, product_id: str) -> ProductDetail:
        """One product of the YAZIO food database, with its EANs and servings.

        @param product_id: YAZIO product id (a UUID; YAZIO answers a malformed one with HTTP 405).
        @return: Product with values per 100 g (or ml).
        @throws YazioNotFoundError: No product with this id (a recipe id is not a product id).
        @throws YazioAuthError: If the client is not logged in.
        """
        return ProductDetail.from_api(product_id, self._client.get_product(product_id))

    def recipe(self, recipe_id: str) -> RecipeDetail:
        """One YAZIO recipe, the person's own or a public one, with its ingredients.

        @param recipe_id: YAZIO recipe id (a UUID; YAZIO answers a malformed one with HTTP 405).
        @return: Recipe with values per portion and, when it is logged in cooked grams, per 100 g cooked.
        @throws YazioNotFoundError: No recipe with this id (a product id is not a recipe id).
        @throws YazioAuthError: If the client is not logged in.
        """
        raw = self._client.get_recipe(recipe_id)
        return RecipeDetail.from_api(recipe_id, raw, recipe_grams_per_portion(raw))

    def find_product_by_ean(self, ean: str, settings: YazioSearchSettings) -> ProductCandidate | None:
        """The YAZIO product carrying a barcode, found by searching the EAN as a name.

        YAZIO has no barcode endpoint (``GET /products/barcode/<ean>`` answers 404, checked
        2026-10-17), but its search matches EANs: a result is taken only if its detail lists
        the EAN in ``eans``. Two products can share one EAN; the first in YAZIO order wins.

        @param ean: Barcode digits.
        @param settings: ``sex``, ``countries`` and ``locales`` sent with the search.
        @return: The product with name, brand and id, or ``None`` when no result carries the EAN.
        @throws ValueError: If ``ean`` is blank; YAZIO is not called.
        @throws YazioAuthError: If the client is not logged in.
        @throws YazioError: If the search or a detail read fails.
        """
        for candidate in self.search_products(ean, settings):
            if ean.strip() in self._eans(candidate.product_id):
                return candidate
        return None

    def _eans(self, product_id: str) -> tuple[str, ...]:
        try:
            detail = self._client.get_product(product_id)
        except YazioNotFoundError:
            # A search result whose detail is gone carries no EAN.
            return ()
        return tuple(detail.get("eans") or ())

    def trainings(self, start: date, end: date) -> list[Training]:
        """Every workout YAZIO holds for the range, oldest first; one call per day.

        Only the ``training`` rows, the workouts YAZIO knows by type: the day's ``activity``
        total (steps, kcal) is not a workout, and ``custom_training`` (typed in by hand in the
        app, with a free name) has no type to tell cardio by.

        @param start: First day.
        @param end: Last day.
        @return: The workouts; a day without one adds nothing.
        @throws ValueError: If ``start`` is after ``end``.
        @throws YazioAuthError: If called before ``login``.
        """
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        days = (start + timedelta(days=n) for n in range((end - start).days + 1))
        rows = [row for day in days for row in self._client.get_exercises(day).get("training") or []]
        return sorted((Training.from_api(row) for row in rows), key=_training_order)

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
                grams = recipe_grams_per_portion(recipe)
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
        # Stable sort keeps the diary order inside a meal.
        return sorted(entries, key=lambda e: (e.day, meal_rank(e.meal)))

    def usual_foods(self, start: date, end: date, excluded_food_ids: Collection[str]) -> list[UsualFood]:
        """The usual foods of the diary in the range (see the module function ``usual_foods``).

        @param start: First day.
        @param end: Last day.
        @param excluded_food_ids: Ids left out, e.g. the supplements' ``yazio_id``.
        @return: Foods by number of entries, then by share of the period's kcal.
        @throws ValueError: If ``start`` is after ``end``.
        """
        return usual_foods(self.meal_entries(start, end), excluded_food_ids)

    def slot_medians(self, start: date, end: date, excluded_food_ids: Collection[str]) -> SlotMedians:
        """The slot medians of the diary in the range (see the module function ``slot_medians``).

        @param start: First day.
        @param end: Last day.
        @param excluded_food_ids: Ids left out of every slot, e.g. fixed foods and supplements.
        @return: The medians per slot, with the complete and incomplete days.
        @throws ValueError: If ``start`` is after ``end``.
        """
        return slot_medians(self.meal_entries(start, end), excluded_food_ids)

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
        """Write a day's meal plan of products and recipes to the diary, all entries or none.

        Every entry is checked before the first write, so a typo in one id cannot
        leave the day half written.

        @param plan: Parsed plan file: ``date`` (ISO) and ``entries``, each with ``meal``
            (a ``MEAL_TIMES`` key), one of ``product`` or ``recipe`` (YAZIO id) and one of
            ``grams`` or ``portions``. Products take grams. Recipes logged with the
            cooked-weight method take cooked grams, turned into portions the way ``meal_entries``
            turns portions into grams; recipes with real portions take portions.
        @param today: Reference day; plans for earlier days are rejected.
        @param allow_filled: Also add to slots that already have entries on that day;
            without it they are rejected, so running the same plan twice does not log it twice.
        @return: The created entries, in plan order.
        @throws InvalidPlanError: One or more checks failed; nothing was written.
        @throws PlanWriteError: A write failed; the entries already written were deleted,
            or are listed in ``leftover_ids`` when the deletion failed too.
        @throws YazioError: Reading the diary, a product or a recipe failed during validation; nothing was written.
        """
        day, entries = self._validate_plan(plan, today, allow_filled)
        written: list[WrittenEntry] = []
        for number, entry in enumerate(entries, start=1):
            try:
                entry_id = self._add(day, entry)
            except YazioWriteError as exc:
                # The failed entry may have been saved anyway (a timeout after the save): delete it
                # too, which is harmless if it was not.
                ids = [w.entry_id for w in written] + [exc.entry_id]
                raise self._roll_back(ids, f"writing entry {number} ({entry.name}) failed: {exc}") from exc
            written.append(entry.written(entry_id))
        return written

    def preview_plan(self, plan: Mapping[str, Any], today: date, allow_filled: bool = False) -> PlanPreview:
        """What the day would hold with the plan written, against its YAZIO goals; writes nothing.

        The plan is checked as ``write_plan`` checks it, before anything else is read. Its
        values come from the products and recipes that check reads, rounded per entry as the
        diary will round them.

        @param plan: Parsed plan file, as ``write_plan`` takes it.
        @param today: Reference day; plans for earlier days are rejected.
        @param allow_filled: As in ``write_plan``; the slot then shows its diary and its plan rows.
        @return: Slot totals of the diary and of the plan, the day, the goals and what they leave.
        @throws InvalidPlanError: One or more checks failed; goals and diary entries were not read.
        @throws YazioError: Reading the diary, a product, a recipe or the goals failed.
        """
        day, entries = self._validate_plan(plan, today, allow_filled)
        return plan_preview(day, self.meal_entries(day, day), entries, self.daily_goals(day))

    def _add(self, day: date, entry: PlanEntry) -> str:
        moment = _meal_time(day, entry.meal)
        if entry.kind == "recipe":
            return self._client.add_recipe_portion(moment, entry.meal, entry.food_id, entry.amount)
        return self._client.add_product(moment, entry.meal, entry.food_id, entry.amount)

    def delete_entries(self, entry_ids: Sequence[str]) -> None:
        """Remove diary entries by id, e.g. to fix a written plan (delete, then write again).

        @param entry_ids: Ids as printed by ``write_plan`` or listed by the diary.
        @throws ValueError: If no id is given.
        @throws InvalidEntryIdsError: One or more ids are not YAZIO ids; nothing was deleted.
        @throws YazioError: YAZIO rejected the deletion.
        """
        if not entry_ids:
            raise ValueError("delete_entries needs at least one entry id")
        problems = [invalid_id_problem(entry_id) for entry_id in entry_ids if not is_yazio_id(entry_id)]
        if problems:
            raise InvalidEntryIdsError(problems)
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
        foods: dict[tuple[str, str], dict[str, Any] | None] = {}
        entries: list[PlanEntry] = []
        for number, raw in enumerate(raw_entries, start=1):
            entry_problems: list[str] = []
            entry = self._validate_entry(raw, day, filled, foods, entry_problems)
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
        self,
        raw: Any,
        day: date | None,
        filled: frozenset[str],
        foods: dict[tuple[str, str], dict[str, Any] | None],
        problems: list[str],
    ) -> PlanEntry | None:
        """Check one plan entry; products and recipes are looked up once per id and kept in ``foods``."""
        if not isinstance(raw, dict):
            problems.append("must be an object with meal, product or recipe, and grams or portions")
            return None
        meal = raw.get("meal")
        if not isinstance(meal, str) or meal not in MEAL_TIMES:
            problems.append(_unknown_meal(meal))
            meal = None
        elif meal in filled:
            problems.append(f"{meal} of {day} already has entries; pass --allow-filled to add to it")
        unit: PlanUnit | None = _one_of(raw, "grams", "portions", problems)
        quantity = _positive_number(raw.get(unit), unit, problems) if unit is not None else None
        kind: PlanFoodKind | None = _one_of(raw, "product", "recipe", problems)
        food_id = raw.get(kind) if kind is not None else None
        food = self._food(kind, food_id, foods, problems) if kind is not None else None
        if problems or meal is None or unit is None or quantity is None or kind is None or food is None or not isinstance(food_id, str):
            return None
        amount = _amount(kind, food, unit, quantity, problems)
        if amount is None:
            return None
        nutrients = food.get("nutrients") or {}
        macros = (scaled_value(nutrients, key, amount) for key in ("energy.energy", "nutrient.protein", "nutrient.carb", "nutrient.fat"))
        return PlanEntry(meal, kind, food_id, food["name"], amount, quantity if unit == "grams" else None, *macros)

    def _food(
        self, kind: PlanFoodKind, food_id: Any, foods: dict[tuple[str, str], dict[str, Any] | None], problems: list[str]
    ) -> dict[str, Any] | None:
        if not isinstance(food_id, str) or not food_id:
            problems.append(f"needs a {kind} id")
            return None
        if not is_yazio_id(food_id):
            # YAZIO answers a malformed id with HTTP 405, not 404: catch it before the call.
            problems.append(f"{food_id!r} is not a YAZIO id")
            return None
        key = (kind, food_id)
        if key not in foods:
            fetch = self._client.get_product if kind == "product" else self._client.get_recipe
            try:
                foods[key] = fetch(food_id)
            except YazioNotFoundError:
                foods[key] = None
        if foods[key] is None:
            problems.append(f"{kind} {food_id} not found in YAZIO")
        return foods[key]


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


class InvalidEntryIdsError(ValueError):
    """Diary entry ids failed validation; ``problems`` lists every bad id."""

    def __init__(self, problems: list[str]) -> None:
        """
        @param problems: One line per id that is not a YAZIO id.
        """
        super().__init__("invalid entry ids:\n" + "\n".join(f"  {p}" for p in problems))
        self.problems = problems


def is_yazio_id(value: str) -> bool:
    """Tell whether a value has the shape of a YAZIO id; checked before a call, since YAZIO
    answers a malformed id with HTTP 400 or 405 instead of 404.

    @param value: A product, recipe or diary entry id as given.
    @return: True for a UUID, the shape of every YAZIO id.
    """
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def invalid_id_problem(value: str) -> str:
    """Describe a value ``is_yazio_id`` rejects.

    @param value: The id as given.
    @return: One line naming the value, with a hint when it holds whitespace.
    """
    # A shell variable expanded without word splitting (zsh's default) hands over
    # several ids as one argument; YAZIO answers that with a bare HTTP 400.
    hint = " (contains whitespace: several ids in one argument?)" if any(c.isspace() for c in value) else ""
    return f"{value!r} is not a YAZIO id{hint}"


def _meal_time(day: date, meal: str) -> datetime:
    """Nominal time of a meal slot on a day; the diary needs one for every entry."""
    return datetime.combine(day, MEAL_TIMES[meal])


def _unknown_meal(meal: object) -> str:
    return f"unknown meal {meal!r}; expected one of {', '.join(MEAL_TIMES)}"


def _one_of(raw: Mapping[str, Any], first: PlanKey, second: PlanKey, problems: list[str]) -> PlanKey | None:
    """The one of two alternative plan keys the entry has; both or neither is a problem."""
    present = [key for key in (first, second) if key in raw]
    if len(present) == 2:
        problems.append(f"give {first} or {second}, not both")
        return None
    if not present:
        problems.append(f"needs {first} or {second}")
        return None
    return present[0]


def _positive_number(value: Any, key: str, problems: list[str]) -> float | None:
    # bool is an int subclass, and json.loads accepts NaN and Infinity: reject them too.
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        problems.append(f"{key} must be a number above 0, got {value!r}")
        return None
    return value


def _amount(kind: PlanFoodKind, food: dict[str, Any], unit: PlanUnit, quantity: float, problems: list[str]) -> float | None:
    """What YAZIO takes for an entry: grams for a product, portions for a recipe.

    Cooked grams of a recipe become portions through ``recipe_grams_per_portion``, the
    conversion ``meal_entries`` runs the other way.
    """
    if kind == "product":
        if unit == "portions":
            problems.append("a product takes grams, not portions")
            return None
        return quantity
    if unit == "portions":
        return quantity
    per_portion = recipe_grams_per_portion(food)
    if per_portion is None:
        problems.append(
            f"recipe {food['name']!r} is not logged in cooked grams (real portions, or an ingredient "
            "not weighed in g or ml): give portions instead of grams"
        )
        return None
    return quantity / per_portion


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


def cardio_log(trainings: Sequence[Training], cardio_types: Collection[str]) -> CardioLog:
    """Sort workouts into counted cardio sessions, duplicates and types that are not cardio.

    Workouts of one type that overlap in time are one session imported twice: the longest
    stays (the earlier one when equal), taken first so that a chain of overlaps resolves
    the same way whatever the input order.

    @param trainings: Workouts of a period, in any order.
    @param cardio_types: The ``training_type`` values that count as cardio.
    @return: The log, each list ordered by start time.
    """
    kept: list[Training] = []
    duplicates: list[Training] = []
    for training in sorted(trainings, key=lambda t: (-t.duration_min, *_training_order(t))):
        same_session = any(k.training_type == training.training_type and k.overlaps(training) for k in kept)
        (duplicates if same_session else kept).append(training)
    kept.sort(key=_training_order)
    return CardioLog(
        cardio_types=tuple(cardio_types),
        counted=[t for t in kept if t.training_type in cardio_types],
        duplicates=sorted(duplicates, key=_training_order),
        not_cardio=[t for t in kept if t.training_type not in cardio_types],
    )


def _training_order(training: Training) -> tuple[datetime, str, float]:
    return training.started_at, training.training_type, training.active_kcal


def usual_foods(entries: Sequence[MealEntry], excluded_food_ids: Collection[str]) -> list[UsualFood]:
    """The usual foods of a diary period: one row per product or recipe, quick entries and excluded ids left out.

    @param entries: Every diary entry of the period, as ``YazioService.meal_entries`` gives them.
    @param excluded_food_ids: Ids left out, e.g. the ``yazio_id`` of each supplement: those
        enter a plan as supplements, never a second time as foods.
    @return: Foods by number of entries, then by share of the period's kcal, most first.
    """
    period_kcal = sum(e.kcal for e in entries)
    groups: dict[str, list[MealEntry]] = {}
    for entry in entries:
        if entry.kind != "quick" and entry.food_id is not None and entry.food_id not in excluded_food_ids:
            groups.setdefault(entry.food_id, []).append(entry)
    foods = [_usual_food(food_id, group, period_kcal) for food_id, group in groups.items()]
    return sorted(foods, key=lambda f: (-f.times, -f.kcal_share))


def _usual_food(food_id: str, group: list[MealEntry], period_kcal: int) -> UsualFood:
    largest = max(group, key=lambda e: e.amount or 0)
    # Per 100 g or ml as on a label; a recipe with real portions per portion.
    base = 100 if largest.unit in WEIGHED_UNITS else 1
    scale = base / largest.amount if largest.amount else 0
    per_base = lambda value: round(value * scale, 1)  # noqa: E731
    slots = {e.meal for e in group}
    return UsualFood(
        food_id=food_id,
        kind="recipe" if largest.kind == "recipe" else "product",
        name=largest.name,
        times=len(group),
        typical_amount=statistics.median(e.amount or 0 for e in group),
        unit=largest.unit,
        per=f"{base} {largest.unit or 'unit'}",
        kcal=per_base(largest.kcal),
        protein_g=per_base(largest.protein_g),
        carb_g=per_base(largest.carb_g),
        fat_g=per_base(largest.fat_g),
        meals=tuple(sorted(slots, key=meal_rank)),
        last_day=max(e.day for e in group),
        kcal_share=round(100 * sum(e.kcal for e in group) / period_kcal, 1) if period_kcal else 0.0,
    )


def slot_medians(entries: Sequence[MealEntry], excluded_food_ids: Collection[str]) -> SlotMedians:
    """The slot median of every meal slot over the complete days of a diary period (GLOSSARY.md).

    A day is complete on the kcal of all its entries, before anything is left out: leaving
    out a fixed food must not turn a complete day into an incomplete log. Quick entries
    stay in: they are food the person ate.

    @param entries: Every diary entry of the period, as ``YazioService.meal_entries`` gives them.
    @param excluded_food_ids: Ids left out of every slot, e.g. the fixed foods and the
        supplements: the caller counts those at their real grams.
    @return: Per slot of ``MEAL_ORDER``, the medians of kcal, protein, carbs and fat taken
        one by one and rounded to the unit, a complete day with the slot empty counting 0.
    """
    by_day: dict[date, list[MealEntry]] = {}
    for entry in entries:
        by_day.setdefault(entry.day, []).append(entry)
    # The sum of the rounded entries can differ from the day's intake by 1-2 kcal (CLAUDE.md, rule 7).
    complete = sorted(day for day, items in by_day.items() if is_complete_day(sum(e.kcal for e in items)))
    incomplete = sorted(by_day.keys() - set(complete))
    if not complete:
        return SlotMedians(complete, incomplete, [])
    slots = []
    for meal in MEAL_ORDER:
        kept = [[e for e in by_day[day] if e.meal == meal and e.food_id not in excluded_food_ids] for day in complete]
        kcal, protein, carb, fat = (round(statistics.median(column)) for column in zip(*(_sums(items) for items in kept)))
        slots.append(SlotMedian(meal, kcal, protein, carb, fat, empty_days=sum(1 for items in kept if not items)))
    return SlotMedians(complete, incomplete, slots)


def select_entries(entries: Sequence[MealEntry], food: str | None = None, meal: str | None = None) -> list[MealEntry]:
    """The diary entries of one food and/or one meal slot (``pt meals --food --meal``).

    @param entries: Diary entries, as ``YazioService.meal_entries`` gives them.
    @param food: A YAZIO id, matched against ``food_id``; any other text is looked for in
        the name, case ignored. ``None`` keeps every food.
    @param meal: A meal slot; ``None`` keeps every slot.
    @return: The matching entries, in their order.
    """
    if food is None:
        matches_food: Callable[[MealEntry], bool] = lambda e: True  # noqa: E731
    elif is_yazio_id(food):
        matches_food = lambda e: e.food_id == food  # noqa: E731
    else:
        text = food.casefold()
        matches_food = lambda e: text in e.name.casefold()  # noqa: E731
    return [e for e in entries if matches_food(e) and meal in (None, e.meal)]


def sum_entries(entries: Sequence[MealEntry]) -> EntriesSum:
    """Add up diary entries (``pt meals --sum``).

    @param entries: The entries to add up.
    @return: Their count, kcal and macros (the rounded per-entry values, as the diary shows
        them), and their amount when they all share one unit.
    """
    units = {e.unit for e in entries}
    unit = units.pop() if len(units) == 1 else None
    amount = round(sum(e.amount or 0 for e in entries), 1) if unit is not None else None
    return EntriesSum(len(entries), amount, unit, *_sums(entries))


def plan_preview(day: date, diary: Sequence[MealEntry], planned: Sequence[PlanEntry], goals: DailyGoals) -> PlanPreview:
    """Sum diary and plan entries by slot and source, then the day, against the goals.

    @param day: The planned day.
    @param diary: The entries already in the diary of ``day``.
    @param planned: The validated plan entries.
    @param goals: The YAZIO goals of the day.
    @return: The preview; per-entry values are added as they are, so the rows always sum.
    """
    slots: dict[tuple[str, PreviewSource], list[MealEntry | PlanEntry]] = {}
    sources: tuple[tuple[PreviewSource, Sequence[MealEntry | PlanEntry]], ...] = (("diary", diary), ("plan", planned))
    for source, entries in sources:
        for entry in entries:
            slots.setdefault((entry.meal, source), []).append(entry)
    # Slots in the order meals are eaten; the diary's row before the plan's.
    ordered = sorted(slots.items(), key=lambda item: (meal_rank(item[0][0]), item[0][1] == "plan"))
    meals = [SlotTotals(meal, source, *_sums(group)) for (meal, source), group in ordered]
    total = Macros(*_sums(meals))
    target = Macros(goals.kcal, goals.protein_g, goals.carb_g, goals.fat_g)
    left = Macros(*(None if g is None else g - t for g, t in zip(astuple(target), astuple(total))))
    return PlanPreview(day, meals, total, target, left)


def _sums(items: Sequence[MealEntry | PlanEntry | SlotTotals]) -> tuple[int, int, int, int]:
    return (
        sum(i.kcal for i in items),
        sum(i.protein_g for i in items),
        sum(i.carb_g for i in items),
        sum(i.fat_g for i in items),
    )


def _cached(cache: dict[str, dict[str, Any]], key: str, fetch: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    if key not in cache:
        cache[key] = fetch(key)
    return cache[key]


def recipe_grams_per_portion(recipe: dict[str, Any]) -> int | None:
    """Cooked grams one portion of a YAZIO recipe stands for; ``None`` when it keeps portions.

    The one conversion ``meal_entries`` (portions to grams) and ``write_plan`` (grams to
    portions) share, so a planned 120 g shows up as 120 g.

    @param recipe: Raw recipe as returned by ``YazioClient.get_recipe``.
    @return: 1 or 10, or ``None`` for real portions or ingredients not weighed.
    """
    return grams_per_portion(_raw_weight(recipe), recipe.get("portion_count") or 0)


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
