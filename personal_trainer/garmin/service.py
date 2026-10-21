"""Business-level access to Garmin data over date ranges."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterator

from personal_trainer.garmin.client import GarminClient
from personal_trainer.garmin.models import Activity, DailySummary, SleepNight, UserProfile, WeighIn


def _days(start: date, end: date) -> Iterator[date]:
    if start > end:
        raise ValueError(f"start ({start}) is after end ({end})")
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


class GarminService:
    """Turns raw client responses into models, one call per day where Garmin
    only offers per-day endpoints."""

    def __init__(self, client: GarminClient) -> None:
        """
        @param client: Logged-in Garmin client.
        """
        self._client = client

    def daily_summaries(self, start: date, end: date) -> list[DailySummary]:
        """Wellness summary for each day in the range, inclusive.

        @param start: First day.
        @param end: Last day.
        @return: One summary per day, oldest first.
        @throws ValueError: If ``start`` is after ``end``.
        """
        return [
            DailySummary.from_api(day, self._client.get_user_summary(day))
            for day in _days(start, end)
        ]

    def weigh_ins(self, start: date, end: date) -> list[WeighIn]:
        """All weigh-ins in the range, oldest first.

        @param start: First day.
        @param end: Last day.
        @return: Parsed weigh-ins; empty when nothing was recorded.
        @throws ValueError: If ``start`` is after ``end``.
        """
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        payload = self._client.get_weigh_ins(start, end)
        entries = [
            metric
            for summary in payload.get("dailyWeightSummaries") or []
            for metric in summary.get("allWeightMetrics") or []
        ]
        return sorted((WeighIn.from_api(e) for e in entries), key=lambda w: w.day)

    def sleep_nights(self, start: date, end: date) -> list[SleepNight]:
        """Sleep detail for each night in the range, inclusive.

        @param start: First day.
        @param end: Last day.
        @return: One entry per day, oldest first, with ``None`` metrics for untracked nights.
        @throws ValueError: If ``start`` is after ``end``.
        """
        return [
            SleepNight.from_api(day, self._client.get_sleep_data(day))
            for day in _days(start, end)
        ]

    def activities(self, start: date, end: date) -> list[Activity]:
        """Workouts recorded in the range, oldest first.

        @param start: First day.
        @param end: Last day.
        @return: Parsed activities.
        @throws ValueError: If ``start`` is after ``end``.
        """
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        return [Activity.from_api(a) for a in self._client.get_activities_by_date(start, end)]

    def user_profile(self) -> UserProfile:
        """Sex, birth date and height set in Garmin Connect.

        @return: Parsed profile.
        @throws IncompleteProfileError: If the profile lacks one of the three or has an unknown gender.
        """
        return UserProfile.from_api(self._client.get_user_profile())
