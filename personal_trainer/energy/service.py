"""Weekly weight and energy balance ("Giving diet advice", rules 2-3 of CLAUDE.md).

``EnergyBalanceService`` is the one service built on other services instead of on a client:
its numbers cross Garmin and YAZIO, and each source keeps its own parsing (README, "Structure").
"""

from __future__ import annotations

import math
import statistics
from datetime import date, timedelta
from typing import Sequence

from personal_trainer.energy.models import EnergyTrend, WeekTrend
from personal_trainer.garmin.models import Activity, Sex, UserProfile, WeighIn
from personal_trainer.garmin.service import GarminService
from personal_trainer.yazio.models import DailyIntake
from personal_trainer.yazio.service import YazioService

DAYS_PER_WEEK = 7
# Energy of one kg of body weight change: Wishnofsky 1958 (3500 kcal per lb). It overstates
# the change over months (Hall 2008, Int J Obes 32:573), so it fits week-to-week trends only.
KCAL_PER_KG_BODY_WEIGHT = 7700
# Mifflin-St Jeor 1990 (Am J Clin Nutr 51:241), resting energy in kcal per day:
# 10 x weight kg + 6.25 x height cm - 5 x age years + a constant by sex.
MIFFLIN_ST_JEOR_SEX_CONSTANT = {"male": 5, "female": -161}


class EnergyBalanceService:
    """Weekly averages of weight, intake and energy use, from Garmin and the YAZIO diary."""

    def __init__(self, garmin: GarminService, yazio: YazioService) -> None:
        """
        @param garmin: Garmin service of a logged-in client (profile, weigh-ins, activities).
        @param yazio: YAZIO service of a logged-in client (daily intake).
        """
        self._garmin = garmin
        self._yazio = yazio

    def weekly_trend(self, start: date, end: date) -> EnergyTrend:
        """Seven-day weeks ending on ``end``, back to the one holding ``start``.

        The weeks are whole: the first one may begin before ``start``, so the latest week,
        the one advice reads first, is never cut short.

        @param start: A day of the first week.
        @param end: Last day of the last week.
        @return: The weeks, oldest first, with the profile and the days left out.
        @throws ValueError: If ``start`` is after ``end``.
        @throws IncompleteProfileError: If the Garmin profile lacks sex, birth date or height.
        """
        weeks = week_windows(start, end)
        first = weeks[0][0]
        profile = self._garmin.user_profile()
        return energy_trend(
            profile,
            age_on(profile.birth_date, end),
            weeks,
            self._garmin.weigh_ins(first, end),
            self._garmin.activities(first, end),
            self._yazio.daily_intake(first, end),
        )


def week_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Whole seven-day weeks ending on ``end`` and reaching back to ``start``.

    @param start: A day of the first week.
    @param end: Last day of the last week.
    @return: ``(first day, last day)`` of each week, oldest first.
    @throws ValueError: If ``start`` is after ``end``.
    """
    if start > end:
        raise ValueError(f"start ({start}) is after end ({end})")
    count = math.ceil(((end - start).days + 1) / DAYS_PER_WEEK)
    return [
        (end - timedelta(days=DAYS_PER_WEEK * n - 1), end - timedelta(days=DAYS_PER_WEEK * (n - 1)))
        for n in range(count, 0, -1)
    ]


def age_on(birth_date: date, day: date) -> int:
    """Age in whole years on a day.

    @param birth_date: Day of birth.
    @param day: Day the age is taken on.
    @return: Completed years.
    """
    before_birthday = (day.month, day.day) < (birth_date.month, birth_date.day)
    return day.year - birth_date.year - before_birthday


def resting_kcal(profile: UserProfile, age: int, weight_kg: float) -> float:
    """Resting energy by Mifflin-St Jeor.

    @param profile: Sex and height.
    @param age: Age in years.
    @param weight_kg: Body weight.
    @return: kcal per day, unrounded.
    """
    return mifflin_st_jeor(profile.sex, profile.height_cm, age, weight_kg)


def mifflin_st_jeor(sex: Sex, height_cm: float, age: int, weight_kg: float) -> float:
    """Resting energy by Mifflin-St Jeor, from plain values for callers without a Garmin profile.

    @param sex: ``male`` or ``female``.
    @param height_cm: Height.
    @param age: Age in years.
    @param weight_kg: Body weight.
    @return: kcal per day, unrounded.
    """
    return 10 * weight_kg + 6.25 * height_cm - 5 * age + MIFFLIN_ST_JEOR_SEX_CONSTANT[sex]


def energy_trend(
    profile: UserProfile,
    age: int,
    weeks: Sequence[tuple[date, date]],
    weigh_ins: Sequence[WeighIn],
    activities: Sequence[Activity],
    intakes: Sequence[DailyIntake],
) -> EnergyTrend:
    """Split the data of a period into weeks and average each one.

    @param profile: Sex, birth date and height.
    @param age: Age used for resting energy in every week.
    @param weeks: ``(first day, last day)`` of each week, oldest first.
    @param weigh_ins: Weigh-ins of the period.
    @param activities: Activities of the period.
    @param intakes: Diary days of the period; days with nothing logged are absent.
    @return: The weeks with what was left out.
    """
    rows: list[WeekTrend] = []
    for first, last in weeks:
        inside = lambda day: first <= day <= last  # noqa: E731
        previous = rows[-1].weight_kg if rows else None
        rows.append(
            _week(
                profile,
                age,
                first,
                last,
                [w for w in weigh_ins if inside(w.day)],
                [a for a in activities if inside(a.started_at.date())],
                [i for i in intakes if inside(i.day)],
                previous,
            )
        )
    return EnergyTrend(
        profile=profile,
        age=age,
        weeks=rows,
        incomplete_days=[i.day for i in intakes if not i.complete],
        activities_without_active_kcal=[a.started_at.date() for a in activities if a.active_kcal is None],
    )


def _week(
    profile: UserProfile,
    age: int,
    first: date,
    last: date,
    weigh_ins: Sequence[WeighIn],
    activities: Sequence[Activity],
    intakes: Sequence[DailyIntake],
    previous_weight_kg: float | None,
) -> WeekTrend:
    weight = statistics.fmean(w.weight_kg for w in weigh_ins) if weigh_ins else None
    # (weight, body fat %) of each weigh-in with a body fat reading.
    fat = [(w.weight_kg, w.body_fat_pct) for w in weigh_ins if w.body_fat_pct is not None]
    complete = [i.kcal for i in intakes if i.complete]
    intake = round(statistics.fmean(complete)) if complete else None
    resting = None if weight is None else round(resting_kcal(profile, age, weight))
    # Rest days count as 0: the mean is over the 7 days, not over the activity days.
    training = round(sum(a.active_kcal for a in activities if a.active_kcal is not None) / DAYS_PER_WEEK)
    shown_weight = None if weight is None else round(weight, 2)
    trend = None
    if shown_weight is not None and previous_weight_kg is not None:
        trend = round((shown_weight - previous_weight_kg) * KCAL_PER_KG_BODY_WEIGHT / DAYS_PER_WEEK)
    return WeekTrend(
        start=first,
        end=last,
        weigh_ins=len(weigh_ins),
        weight_kg=shown_weight,
        body_fat_pct=round(statistics.fmean(pct for _, pct in fat), 1) if fat else None,
        fat_mass_kg=round(statistics.fmean(kg * pct / 100 for kg, pct in fat), 1) if fat else None,
        lean_mass_kg=round(statistics.fmean(kg * (1 - pct / 100) for kg, pct in fat), 1) if fat else None,
        intake_kcal=intake,
        intake_days=len(complete),
        resting_kcal=resting,
        training_kcal=training,
        estimated_balance_kcal=None if intake is None or resting is None else intake - resting - training,
        trend_balance_kcal=trend,
    )
