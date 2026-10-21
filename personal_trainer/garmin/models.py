"""Typed views over the Garmin Connect responses we care about."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

Sex = Literal["male", "female"]
_SEXES: dict[str, Sex] = {"MALE": "male", "FEMALE": "female"}


class IncompleteProfileError(ValueError):
    """The Garmin profile lacks sex, birth date or height; the person sets them in Garmin Connect."""


def _seconds_to_minutes(value: int | None) -> int | None:
    return None if value is None else round(value / 60)


@dataclass(frozen=True)
class DailySummary:
    """One day of wellness data (from ``get_user_summary``)."""

    day: date
    steps: int | None
    total_kcal: int | None
    active_kcal: int | None
    bmr_kcal: int | None
    resting_hr: int | None
    avg_stress: int | None
    body_battery_high: int | None
    body_battery_low: int | None

    @classmethod
    def from_api(cls, day: date, data: dict[str, Any]) -> "DailySummary":
        """Map a ``usersummary-service`` response onto the model.

        @param day: The day that was requested; Garmin echoes it in ``calendarDate``.
        @param data: Raw response.
        @return: Parsed summary. Missing metrics become ``None``.
        """
        return cls(
            day=day,
            steps=data.get("totalSteps"),
            total_kcal=_as_int(data.get("totalKilocalories")),
            active_kcal=_as_int(data.get("activeKilocalories")),
            bmr_kcal=_as_int(data.get("bmrKilocalories")),
            resting_hr=data.get("restingHeartRate"),
            avg_stress=data.get("averageStressLevel"),
            body_battery_high=data.get("bodyBatteryHighestValue"),
            body_battery_low=data.get("bodyBatteryLowestValue"),
        )


@dataclass(frozen=True)
class WeighIn:
    """A single weigh-in (from ``get_weigh_ins``). Garmin stores weight in grams."""

    day: date
    weight_kg: float
    bmi: float | None
    body_fat_pct: float | None

    @classmethod
    def from_api(cls, entry: dict[str, Any]) -> "WeighIn":
        """Map one item of ``allWeightMetrics`` onto the model.

        @param entry: Raw weigh-in with ``calendarDate`` and ``weight`` in grams.
        @return: Parsed weigh-in.
        @throws KeyError: If ``calendarDate`` or ``weight`` is missing.
        """
        return cls(
            day=date.fromisoformat(entry["calendarDate"]),
            weight_kg=round(entry["weight"] / 1000, 2),
            bmi=None if entry.get("bmi") is None else round(entry["bmi"], 1),
            body_fat_pct=entry.get("bodyFat"),
        )


@dataclass(frozen=True)
class UserProfile:
    """The account data resting energy needs (from ``get_user_profile`` → ``userData``)."""

    sex: Sex
    birth_date: date
    height_cm: float

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "UserProfile":
        """Map a ``user-settings`` response onto the model.

        @param data: Raw response with ``userData.gender`` (``MALE`` or ``FEMALE``), ``birthDate``
            as ``YYYY-MM-DD`` and ``height`` in cm.
        @return: Parsed profile.
        @throws IncompleteProfileError: If the gender is neither ``MALE`` nor ``FEMALE``, or a value is missing:
            resting energy depends on all three, so none is guessed.
        """
        user = data.get("userData") or {}
        sex = _SEXES.get(user.get("gender") or "")
        if sex is None:
            raise IncompleteProfileError(
                f"Garmin profile gender is {user.get('gender')!r}, expected MALE or FEMALE: set it in Garmin Connect"
            )
        if not user.get("birthDate") or not user.get("height"):
            raise IncompleteProfileError("Garmin profile lacks birthDate or height: set them in Garmin Connect")
        return cls(sex=sex, birth_date=date.fromisoformat(user["birthDate"]), height_cm=float(user["height"]))


@dataclass(frozen=True)
class SleepNight:
    """One night of sleep (from ``get_sleep_data`` → ``dailySleepDTO``)."""

    day: date
    total_min: int | None
    deep_min: int | None
    light_min: int | None
    rem_min: int | None
    awake_min: int | None
    score: int | None
    avg_hrv: float | None

    @classmethod
    def from_api(cls, day: date, data: dict[str, Any]) -> "SleepNight":
        """Map a ``sleep-service`` response onto the model.

        @param day: The requested day.
        @param data: Raw response; ``dailySleepDTO`` may be absent when no sleep was tracked.
        @return: Parsed night. All metrics are ``None`` when nothing was recorded.
        """
        dto = data.get("dailySleepDTO") or {}
        scores = dto.get("sleepScores") or {}
        overall = scores.get("overall") or {}
        return cls(
            day=day,
            total_min=_seconds_to_minutes(dto.get("sleepTimeSeconds")),
            deep_min=_seconds_to_minutes(dto.get("deepSleepSeconds")),
            light_min=_seconds_to_minutes(dto.get("lightSleepSeconds")),
            rem_min=_seconds_to_minutes(dto.get("remSleepSeconds")),
            awake_min=_seconds_to_minutes(dto.get("awakeSleepSeconds")),
            score=overall.get("value"),
            avg_hrv=dto.get("avgSleepHRV"),
        )


@dataclass(frozen=True)
class Activity:
    """A recorded workout (from ``get_activities_by_date``)."""

    started_at: datetime
    activity_type: str
    name: str | None
    duration_min: int | None
    distance_km: float | None
    total_kcal: int | None
    # Energy above resting metabolism. Totals include the resting kcal of the activity's
    # minutes, which Mifflin-St Jeor already counts: add only this one to resting energy.
    active_kcal: int | None
    avg_hr: int | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "Activity":
        """Map one activity summary onto the model.

        @param data: Raw activity with ``startTimeLocal`` as ``YYYY-MM-DD HH:MM:SS``.
        @return: Parsed activity.
        @throws KeyError: If ``startTimeLocal`` is missing.
        """
        distance_m = data.get("distance")
        return cls(
            started_at=datetime.fromisoformat(data["startTimeLocal"]),
            activity_type=(data.get("activityType") or {}).get("typeKey", "unknown"),
            name=data.get("activityName"),
            duration_min=_seconds_to_minutes(data.get("duration")),
            distance_km=None if distance_m is None else round(distance_m / 1000, 2),
            total_kcal=_as_int(data.get("calories")),
            active_kcal=_active_kcal(data.get("calories"), data.get("bmrCalories")),
            avg_hr=_as_int(data.get("averageHR")),
        )


def _as_int(value: float | int | None) -> int | None:
    return None if value is None else round(value)


def _active_kcal(total: float | int | None, bmr: float | int | None) -> int | None:
    if total is None or bmr is None:
        return None
    return round(total - bmr)
