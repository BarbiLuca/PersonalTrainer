"""Results of ``EnergyBalanceService`` (one row per week, plus the inputs a reader must see) and of the first-target estimate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from personal_trainer.garmin.models import Sex, UserProfile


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
    # The YAZIO workout types whose active kcal make ``training_kcal`` (``YAZIO_CARDIO_TRAININGS``).
    cardio_types: list[str]
    # Days with a Garmin activity and no counted cardio session in YAZIO (the Apple Health
    # sync did not arrive): a warning only, Garmin's kcal are never added.
    garmin_days_without_cardio: list[date]
    # Days of cardio workouts left out as the same session imported twice.
    duplicate_cardio_days: list[date]


Goal = Literal["lose", "maintain"]
# What the person would rather eat less of; it moves the fat share inside its band.
FewerMacro = Literal["carbs", "fat"]


@dataclass(frozen=True)
class MacroAnswers:
    """The answers rules 3, 5 and 6 take: what ``pt goals estimate --kcal`` and ``--maintenance`` need
    besides the given number (and the sex, for the floor of ``--maintenance``)."""

    height_cm: float
    weight_kg: float
    goal: Goal
    lifts_weights: bool
    # Hours of cardio per week: only the carb minimum of rule 6 reads them here.
    cardio_hours: float = 0
    fewer: FewerMacro | None = None


@dataclass(frozen=True)
class TargetAnswers:
    """The interview answers a first target is estimated from (``pt goals estimate``)."""

    sex: Sex
    age: int
    height_cm: float
    weight_kg: float
    # Physical activity level without exercise: 1.4, 1.5, 1.6 or 1.7.
    pal: float
    goal: Goal
    lifts_weights: bool
    # Hours of cardio per week, whatever records it.
    cardio_hours: float = 0
    # Cardio recorded on Garmin: nothing is added, the cardio goal of each cardio day covers it.
    cardio_on_garmin: bool = False
    # Daily mean of the active kcal of the last 4 weeks, read in the app of a device pt cannot read.
    device_kcal_per_day: float | None = None
    # MET of the cardio (Compendium of Physical Activities), for cardio no device records.
    met: float | None = None
    fewer: FewerMacro | None = None

    @property
    def macro_answers(self) -> MacroAnswers:
        """The part of the answers rules 3, 5 and 6 take."""
        return MacroAnswers(self.height_cm, self.weight_kg, self.goal, self.lifts_weights, self.cardio_hours, self.fewer)


@dataclass(frozen=True)
class TargetEstimate:
    """A daily target and the numbers of each step; energies in kcal per day. A step is
    ``None`` in the modes that skip it: from a given maintenance (steps 1, 2 and 4) or from
    given kcal (steps 1 to 4)."""

    mifflin_kcal: int | None
    resting_kcal: int | None
    # Computed in steps 1-2, or the maintenance given.
    maintenance_kcal: int | None
    deficit_kcal: int | None
    # Added to every day: 0 with cardio on Garmin or no cardio.
    cardio_kcal: int | None
    kcal: int
    protein_g: int
    protein_g_per_kg: float
    # Body weight, or the weight at BMI 25 from BMI 30 up.
    protein_weight_kg: float
    fat_g: int
    fat_pct: int
    carb_g: int
    min_carb_g: int
