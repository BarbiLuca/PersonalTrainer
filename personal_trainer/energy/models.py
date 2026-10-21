"""Results of ``EnergyBalanceService``: one row per week, plus the inputs a reader must see."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from personal_trainer.garmin.models import UserProfile


@dataclass(frozen=True)
class WeekTrend:
    """Seven days of weight and energy, averaged per day. Energies in kcal per day; a balance
    below 0 is a deficit. ``None`` where the week lacks the data (never filled from another week)."""

    start: date
    end: date
    weigh_ins: int
    weight_kg: float | None
    # Averages over the weigh-ins with a body fat reading, not over all of them.
    body_fat_pct: float | None
    fat_mass_kg: float | None
    lean_mass_kg: float | None
    # Mean of the complete days only; ``intake_days`` says how many.
    intake_kcal: int | None
    intake_days: int
    resting_kcal: int | None
    training_kcal: int
    # intake - (resting + training), from the rounded values shown in the row.
    estimated_balance_kcal: int | None
    # Change of the weekly mean weight since the week before, as kcal per day.
    trend_balance_kcal: int | None


@dataclass(frozen=True)
class EnergyTrend:
    """The weeks of a period and what their numbers rest on."""

    profile: UserProfile
    # Age in whole years on the last day of the period, used for every week.
    age: int
    weeks: list[WeekTrend]
    # Diary days under the complete-day threshold, left out of the intake means.
    incomplete_days: list[date]
    # Days of activities Garmin gives no resting share for: their energy is left out.
    activities_without_active_kcal: list[date]
