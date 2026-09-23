"""Business-level access to the YAZIO food diary."""

from __future__ import annotations

from datetime import date, datetime, time

from personal_trainer.yazio.client import YazioClient
from personal_trainer.yazio.models import DailyIntake


MEAL_TIMES = {
    "breakfast": time(8, 0),
    "lunch": time(13, 0),
    "dinner": time(20, 0),
    "snack": time(16, 30),
}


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
