"""Typed views over YAZIO responses."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

# Kind of diary entry. ``product`` and ``recipe`` are also the keys under which the meal
# plan file of ``pt diary write`` (#12, #13) takes a food id, so callers use ``kind`` as is.
MealEntryKind = Literal["product", "recipe", "quick"]
# Food a meal plan entry points to; quick entries cannot be planned.
PlanFoodKind = Literal["product", "recipe"]
# Where the entries of a slot in a plan preview come from.
PreviewSource = Literal["diary", "plan"]
# A diary day below this is an incomplete log, not a fast (GLOSSARY.md, "Complete day").
COMPLETE_DAY_MIN_KCAL = 1000


def is_complete_day(kcal: int) -> bool:
    """Tell a complete day from an incomplete log (GLOSSARY.md, "Complete day").

    @param kcal: The day's kcal, every entry counted.
    @return: True at ``COMPLETE_DAY_MIN_KCAL`` or more.
    """
    return kcal >= COMPLETE_DAY_MIN_KCAL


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

    @property
    def complete(self) -> bool:
        """Whether the day is a complete day (``COMPLETE_DAY_MIN_KCAL`` or more), not an incomplete log."""
        return is_complete_day(self.kcal)


@dataclass(frozen=True)
class Training:
    """One workout of ``/user/exercises``, as YAZIO received it (from Apple Health, for one).

    Read for its energy only: pace, heart rate, sets and loads are in the full reports
    (``pt activities``, ``pt workouts``).
    """

    started_at: datetime
    # YAZIO's name of the kind of workout: ``running``, ``cycling``, ``strengthtraining``, ``walking``...
    training_type: str
    duration_min: int
    # Energy above resting, unrounded: for a ride it equals Garmin's active kcal (verified 2026-11-16).
    active_kcal: float
    # Where YAZIO got the workout from, e.g. ``apple_health``.
    gateway: str | None

    @classmethod
    def from_api(cls, row: dict[str, Any]) -> "Training":
        """Map one row of ``training``.

        @param row: Raw row with ``date`` as ``YYYY-MM-DD HH:MM:SS`` (local time) and ``name``.
        @return: Parsed workout.
        @throws KeyError: If ``date`` or ``name`` is missing.
        @throws ValueError: If ``date`` is not a date and time.
        """
        return cls(
            started_at=datetime.fromisoformat(row["date"]),
            # Lower case, as ``YAZIO_CARDIO_TRAININGS`` is read: the two are compared as they are.
            training_type=row["name"].lower(),
            duration_min=round(row.get("duration") or 0),
            active_kcal=float(row.get("energy") or 0),
            gateway=row.get("gateway"),
        )

    @property
    def day(self) -> date:
        """The day the workout started on."""
        return self.started_at.date()

    @property
    def ended_at(self) -> datetime:
        """Start plus duration."""
        return self.started_at + timedelta(minutes=self.duration_min)

    def overlaps(self, other: "Training") -> bool:
        """Whether the two workouts share any time."""
        return self.started_at < other.ended_at and other.started_at < self.ended_at


@dataclass(frozen=True)
class CardioLog:
    """The workouts of a period, sorted into what counts as cardio energy and what does not.

    Each list is ordered by start time; every workout is in exactly one of them.
    """

    # The ``training_type`` values that count (``YAZIO_CARDIO_TRAININGS``).
    cardio_types: tuple[str, ...]
    counted: list[Training]
    # A workout overlapping a longer one of its type (the same session imported twice), of any type.
    duplicates: list[Training]
    # Of a type that is not cardio, duplicates left out.
    not_cardio: list[Training]

    @property
    def cardio_duplicates(self) -> list[Training]:
        """The duplicates of a cardio type: the ones that would have counted."""
        return [t for t in self.duplicates if t.training_type in self.cardio_types]

    def kcal(self, first: date, last: date) -> float:
        """Active kcal of the counted sessions started between two days, both included.

        @param first: First day.
        @param last: Last day.
        @return: The sum, unrounded; 0 without sessions.
        """
        return sum(t.active_kcal for t in self.counted if first <= t.day <= last)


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

    def to_api(self) -> dict[str, float]:
        """The ``/user/goals`` keys of the four goals, the reverse of ``from_api``; weight, steps and water are left out.

        @return: Map with ``energy.energy`` and the three ``nutrient.*`` keys.
        @throws ValueError: A goal is ``None``: there is nothing to write for it.
        """
        values = {"energy.energy": self.kcal, "nutrient.protein": self.protein_g, "nutrient.carb": self.carb_g, "nutrient.fat": self.fat_g}
        missing = sorted(key for key, value in values.items() if value is None)
        if missing:
            raise ValueError(f"No value for the goals {missing}")
        return {key: value for key, value in values.items() if value is not None}


@dataclass(frozen=True)
class MealEntry:
    """One food logged in a meal slot, with its nutrients already scaled to the amount eaten.

    ``fibre_g``, ``sugars_g``, ``saturated_fat_g`` and ``salt_g`` are ``None`` when YAZIO
    has no value for the food (a missing value is never turned into 0, a real 0 stays 0)
    and always ``None`` for quick entries: coverage of these nutrients is partial, and
    ``None`` is how a reader measures it.
    """

    day: date
    meal: str
    name: str
    amount: float | None
    unit: str | None
    kcal: int
    protein_g: int
    carb_g: int
    fat_g: int
    fibre_g: float | None
    sugars_g: float | None
    saturated_fat_g: float | None
    salt_g: float | None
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
        @param nutrients: Map with ``energy.energy`` and ``nutrient.*`` keys; a missing kcal or macro key counts as zero.
        @param factor: Multiplier turning ``nutrients`` into the amount eaten (grams, portions, or 1).
        @param entry_id: Id of the diary entry, the one ``YazioClient.delete_consumed_items`` takes.
        @param food_id: Id of the product or recipe logged, ``None`` for quick entries.
        @param kind: ``product``, ``recipe`` or ``quick``; tells what ``food_id`` points to,
            since a recipe can be shown in grams like a product.
        @return: Entry with kcal and macros rounded to integers; fibre, sugars, saturated
            fat and salt rounded to one decimal, ``None`` when missing from ``nutrients``
            and always ``None`` for quick entries.
        """
        scaled = lambda key: scaled_value(nutrients, key, factor)  # noqa: E731
        # A quick entry is the person's own estimate, not a food YAZIO describes.
        detail = lambda key: None if kind == "quick" else _scaled_or_none(nutrients.get(key), factor)  # noqa: E731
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
            fibre_g=detail("nutrient.dietaryfiber"),
            sugars_g=detail("nutrient.sugar"),
            saturated_fat_g=detail("nutrient.saturated"),
            salt_g=detail("nutrient.salt"),
            entry_id=entry_id,
            food_id=food_id,
            kind=kind,
        )


@dataclass(frozen=True)
class UsualFood:
    """A product or recipe of the diary of a period, summed up over its entries (``pt foods usual``).

    ``kcal`` and the macros are per ``per`` (``100 g``, ``100 ml`` or ``1 portion``), taken
    from the entry with the largest ``amount``: per-entry values are rounded to the unit,
    so the largest entry gives the closest values.
    """

    name: str
    kind: PlanFoodKind
    times: int  # diary entries in the period
    typical_amount: float  # median amount of those entries, in ``unit``
    unit: str | None
    per: str
    kcal: float
    protein_g: float
    carb_g: float
    fat_g: float
    meals: tuple[str, ...]  # slots it was logged in, in the order meals are eaten
    last_day: date
    kcal_share: float  # percent of the kcal of every entry of the period, quick entries included
    food_id: str


@dataclass(frozen=True)
class EntriesSum:
    """The totals of some diary entries (``pt meals --sum``), e.g. the grams of one food since a day.

    ``amount`` and ``unit`` are ``None`` unless every entry has the same unit: grams,
    millilitres and portions do not add up, and quick entries have no amount.
    """

    count: int  # entries added up
    amount: float | None
    unit: str | None
    kcal: int
    protein_g: int
    carb_g: int
    fat_g: int


@dataclass(frozen=True)
class SlotMedian:
    """The slot median of one meal slot (GLOSSARY.md): the median of its daily totals over the complete days."""

    meal: str
    kcal: int
    protein_g: int
    carb_g: int
    fat_g: int
    empty_days: int  # complete days with nothing left in the slot, each counted as 0


@dataclass(frozen=True)
class SlotMedians:
    """The slot medians of a diary period (``pt meals slots``), with the days they stand on.

    ``slots`` follows the order meals are eaten and is empty without complete days.
    """

    complete_days: list[date]
    incomplete_days: list[date]  # days with entries under ``COMPLETE_DAY_MIN_KCAL``; days with none are in neither list
    slots: list[SlotMedian]


@dataclass(frozen=True)
class ProductCandidate:
    """One product of a YAZIO name search, values per 100 of its ``base_unit`` (g or ml).

    ``language`` is the language YAZIO gives the product (``it``, ``de``...); picking the
    Italian product among the candidates is left to the reader. ``eans`` is ``None`` when
    the search did not read them (search rows carry none; see ``YazioService.search_products``).
    """

    name: str
    brand: str | None
    product_id: str
    language: str | None
    verified: bool
    base_unit: str | None
    kcal: int
    protein_g: float
    carb_g: float
    fat_g: float
    eans: tuple[str, ...] | None = None

    @property
    def diary_name(self) -> str:
        """The product as the YAZIO diary shows it, "Name (Brand)", or the name alone without a brand."""
        return f"{self.name} ({self.brand})" if self.brand else self.name

    @classmethod
    def from_api(cls, row: dict[str, Any]) -> "ProductCandidate":
        """Map one row of ``YazioClient.search_products``.

        @param row: Raw row with ``product_id``, ``name`` and ``nutrients`` per one base unit.
        @return: Candidate with kcal rounded to an integer and macros to one decimal; a
            missing nutrient counts as zero.
        @throws KeyError: If ``product_id`` or ``name`` is missing.
        """
        nutrients = row.get("nutrients") or {}
        per_100 = lambda key: (nutrients.get(key) or 0) * 100  # noqa: E731
        return cls(
            name=row["name"],
            brand=row.get("producer") or None,
            product_id=row["product_id"],
            language=row.get("language"),
            verified=bool(row.get("is_verified")),
            base_unit=row.get("base_unit"),
            kcal=round(per_100("energy.energy")),
            protein_g=round(per_100("nutrient.protein"), 1),
            carb_g=round(per_100("nutrient.carb"), 1),
            fat_g=round(per_100("nutrient.fat"), 1),
        )


def scaled_value(nutrients: dict[str, float], key: str, factor: float) -> int:
    """One YAZIO nutrient for the amount eaten, rounded as the diary entries round it.

    @param nutrients: Map with ``energy.energy`` and ``nutrient.*`` keys, per base unit or portion.
    @param key: The nutrient key; a missing one counts as zero.
    @param factor: Grams (or ml) for a product, portions for a recipe.
    @return: The value rounded to an integer.
    """
    return round((nutrients.get(key) or 0) * factor)


@dataclass(frozen=True)
class NutrientValues:
    """Kcal and nutrients of an amount of food, in kcal and grams.

    ``fibre_g``, ``sugars_g``, ``saturated_fat_g`` and ``salt_g`` are ``None`` when YAZIO
    has no value for the food, as in ``MealEntry``; a missing kcal or macro counts as 0.
    """

    kcal: int
    protein_g: float
    carb_g: float
    fat_g: float
    fibre_g: float | None
    sugars_g: float | None
    saturated_fat_g: float | None
    salt_g: float | None

    @classmethod
    def scaled(cls, nutrients: dict[str, float], factor: float) -> "NutrientValues":
        """Build values from YAZIO nutrient keys multiplied by ``factor``.

        @param nutrients: Map with ``energy.energy`` and ``nutrient.*`` keys, per one unit.
        @param factor: Units the values are for, e.g. 100 for values per 100 g of a product.
        @return: Values with kcal rounded to an integer, the others to one decimal.
        """
        # float(): a missing value becomes 0.0, so every macro prints with its decimal.
        macro = lambda key: round(float(nutrients.get(key) or 0) * factor, 1)  # noqa: E731
        return cls(
            kcal=round((nutrients.get("energy.energy") or 0) * factor),
            protein_g=macro("nutrient.protein"),
            carb_g=macro("nutrient.carb"),
            fat_g=macro("nutrient.fat"),
            fibre_g=_scaled_or_none(nutrients.get("nutrient.dietaryfiber"), factor),
            sugars_g=_scaled_or_none(nutrients.get("nutrient.sugar"), factor),
            saturated_fat_g=_scaled_or_none(nutrients.get("nutrient.saturated"), factor),
            salt_g=_scaled_or_none(nutrients.get("nutrient.salt"), factor),
        )


@dataclass(frozen=True)
class Serving:
    """One serving a YAZIO product offers in the app, e.g. ``portion`` of 100 g or ``bottle`` of 350 ml."""

    serving: str
    # In the product's base unit (g or ml).
    amount: float

    def __str__(self) -> str:
        return f"{self.serving} {self.amount:g}"


@dataclass(frozen=True)
class ProductDetail:
    """One product of the YAZIO food database, values per 100 of its ``base_unit`` (g or ml).

    ``fibre_g``, ``sugars_g``, ``saturated_fat_g`` and ``salt_g`` are ``None`` when YAZIO
    has no value for the product, as in ``MealEntry``; a missing kcal or macro counts as 0.
    """

    name: str
    brand: str | None
    product_id: str
    eans: tuple[str, ...]
    base_unit: str | None
    verified: bool
    kcal: int
    protein_g: float
    carb_g: float
    fat_g: float
    fibre_g: float | None
    sugars_g: float | None
    saturated_fat_g: float | None
    salt_g: float | None
    servings: tuple[Serving, ...]

    @classmethod
    def from_api(cls, product_id: str, raw: dict[str, Any]) -> "ProductDetail":
        """Map a ``YazioClient.get_product`` response.

        @param product_id: Id the product was read with; the response does not repeat it.
        @param raw: Raw product with ``name`` and ``nutrients`` per one base unit.
        @return: Product with kcal rounded to an integer, the other values to one decimal.
        @throws KeyError: If ``name`` is missing, or a serving lacks ``serving`` or ``amount``.
        """
        return cls(
            name=raw["name"],
            brand=raw.get("producer") or None,
            product_id=product_id,
            eans=tuple(raw.get("eans") or ()),
            base_unit=raw.get("base_unit"),
            verified=bool(raw.get("is_verified")),
            # Flat fields, so the product is one row of a table.
            **asdict(NutrientValues.scaled(raw.get("nutrients") or {}, 100)),
            servings=tuple(Serving(s["serving"], s["amount"]) for s in raw.get("servings") or ()),
        )


@dataclass(frozen=True)
class Ingredient:
    """One ingredient of a YAZIO recipe; ``amount`` is in ``base_unit`` (``g``, ``ml``, or a count such as ``piece``)."""

    name: str
    brand: str | None
    amount: float | None
    base_unit: str | None
    product_id: str | None


@dataclass(frozen=True)
class RecipeDetail:
    """One YAZIO recipe with its ingredients and values.

    Under the cooked-weight method (see README) a portion stands for ``grams_per_portion``
    cooked grams (1 or 10) and ``per_100g_cooked`` holds the values a plan in grams uses;
    a recipe with real portions (e.g. "Humus di ceci") has ``None`` in both and in ``cooked_g``.
    """

    recipe_id: str
    name: str
    portion_count: float
    grams_per_portion: int | None
    cooked_g: float | None
    per_portion: NutrientValues
    per_100g_cooked: NutrientValues | None
    ingredients: tuple[Ingredient, ...]

    @classmethod
    def from_api(cls, recipe_id: str, raw: dict[str, Any], grams_per_portion: int | None) -> "RecipeDetail":
        """Map a ``YazioClient.get_recipe`` response.

        @param recipe_id: Id the recipe was read with.
        @param raw: Raw recipe with ``name``, ``portion_count``, ``nutrients`` per ONE portion and ``servings`` (ingredients).
        @param grams_per_portion: Cooked grams one portion stands for, from ``recipe_grams_per_portion``; ``None`` for real portions.
        @return: Recipe with values per portion and, in cooked grams, per 100 g cooked.
        @throws KeyError: If ``name`` is missing.
        """
        nutrients = raw.get("nutrients") or {}
        portion_count = raw.get("portion_count") or 0
        cooked_g, per_100g_cooked = None, None
        if grams_per_portion is not None:
            cooked_g = portion_count * grams_per_portion
            per_100g_cooked = NutrientValues.scaled(nutrients, 100 / grams_per_portion)
        return cls(
            recipe_id=recipe_id,
            name=raw["name"],
            portion_count=portion_count,
            grams_per_portion=grams_per_portion,
            cooked_g=cooked_g,
            per_portion=NutrientValues.scaled(nutrients, 1),
            per_100g_cooked=per_100g_cooked,
            ingredients=tuple(
                Ingredient(s.get("name") or "", s.get("producer") or None, s.get("amount"), s.get("base_unit"), s.get("product_id"))
                for s in raw.get("servings") or ()
            ),
        )


def _round_or_none(value: float | None) -> int | None:
    return None if value is None else round(value)


def _scaled_or_none(value: float | None, factor: float) -> float | None:
    # ``is None``, not falsiness: a real 0 g stays 0.0 and counts as covered.
    return None if value is None else round(value * factor, 1)


@dataclass(frozen=True)
class WrittenEntry:
    """One diary entry created from a meal plan; ``entry_id`` is what deletes it.

    ``grams`` is ``None`` for a recipe given in portions, ``portions`` is ``None`` for a product.
    """

    meal: str
    name: str
    grams: float | None
    portions: float | None
    entry_id: str


@dataclass(frozen=True)
class PlanEntry:
    """One product or recipe of a meal plan, validated and ready to be written to the diary."""

    meal: str
    kind: PlanFoodKind
    food_id: str
    name: str
    # What YAZIO takes: grams for a product, portions for a recipe.
    amount: float
    # As the plan gave them; ``None`` for a recipe given in portions.
    grams: float | None
    # For the amount, rounded as the diary entry will be.
    kcal: int
    protein_g: int
    carb_g: int
    fat_g: int

    def written(self, entry_id: str) -> WrittenEntry:
        """The diary entry this plan entry became.

        @param entry_id: Id of the created diary entry.
        @return: Entry with grams and, for a recipe, the portions written.
        """
        return WrittenEntry(self.meal, self.name, self.grams, self.amount if self.kind == "recipe" else None, entry_id)


@dataclass(frozen=True)
class Macros:
    """Kcal and macros of a day, its goals or what the goals leave; ``None`` where a goal is not set."""

    kcal: int | None
    protein_g: int | None
    carb_g: int | None
    fat_g: int | None


@dataclass(frozen=True)
class SlotTotals:
    """The entries of one meal slot from one source, summed: those already in the diary, or the plan's."""

    meal: str
    source: PreviewSource
    kcal: int
    protein_g: int
    carb_g: int
    fat_g: int


@dataclass(frozen=True)
class PlanPreview:
    """What a day would hold with a plan written (``diary write --dry-run``), against the YAZIO goals of the day.

    ``meals`` has one row per slot and source, in the order meals are eaten, the diary's
    before the plan's; a slot with neither is absent. ``day`` sums them; ``left`` is
    ``goals`` minus ``day``, negative past a goal.
    """

    date: date
    meals: list[SlotTotals]
    day: Macros
    goals: Macros
    left: Macros
