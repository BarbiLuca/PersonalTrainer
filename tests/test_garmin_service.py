from datetime import date, datetime

import pytest

from personal_trainer.garmin.models import IncompleteProfileError, Activity, DailySummary, SleepNight, UserProfile, WeighIn
from personal_trainer.garmin.service import GarminService


class FakeClient:
    def __init__(self, summaries=None, weigh_ins=None, sleep=None, activities=None, profile=None):
        self._profile = profile or {}
        self._summaries = summaries or {}
        self._weigh_ins = weigh_ins or {}
        self._sleep = sleep or {}
        self._activities = activities or []

    def get_user_summary(self, day):
        return self._summaries[day]

    def get_weigh_ins(self, start, end):
        return self._weigh_ins

    def get_sleep_data(self, day):
        return self._sleep.get(day, {})

    def get_activities_by_date(self, start, end):
        return self._activities

    def get_user_profile(self):
        return self._profile


def test_daily_summaries_returns_one_model_per_day():
    client = FakeClient(summaries={
        date(2026, 9, 19): {"totalSteps": 8000, "totalKilocalories": 2400.4, "activeKilocalories": 500.6,
                            "bmrKilocalories": 1900, "restingHeartRate": 52, "averageStressLevel": 30,
                            "bodyBatteryHighestValue": 90, "bodyBatteryLowestValue": 20},
        date(2026, 9, 20): {},
    })
    rows = GarminService(client).daily_summaries(date(2026, 9, 19), date(2026, 9, 20))
    assert rows == [
        DailySummary(date(2026, 9, 19), 8000, 2400, 501, 1900, 52, 30, 90, 20),
        DailySummary(date(2026, 9, 20), None, None, None, None, None, None, None, None),
    ]


def test_daily_summaries_rejects_inverted_range():
    with pytest.raises(ValueError):
        GarminService(FakeClient()).daily_summaries(date(2026, 9, 20), date(2026, 9, 19))


def test_weigh_ins_flattens_and_sorts_by_day():
    client = FakeClient(weigh_ins={"dailyWeightSummaries": [
        {"allWeightMetrics": [{"calendarDate": "2026-09-20", "weight": 81250, "bmi": 24.099999618530273, "bodyFat": 18.5}]},
        {"allWeightMetrics": [{"calendarDate": "2026-09-18", "weight": 81800}]},
    ]})
    rows = GarminService(client).weigh_ins(date(2026, 9, 1), date(2026, 9, 20))
    assert rows == [
        WeighIn(date(2026, 9, 18), 81.8, None, None),
        WeighIn(date(2026, 9, 20), 81.25, 24.1, 18.5),
    ]


def test_weigh_ins_returns_empty_list_when_no_data():
    assert GarminService(FakeClient(weigh_ins={})).weigh_ins(date(2026, 9, 1), date(2026, 9, 2)) == []


def test_sleep_nights_converts_seconds_to_minutes_and_reads_score():
    client = FakeClient(sleep={date(2026, 9, 20): {"dailySleepDTO": {
        "sleepTimeSeconds": 25200, "deepSleepSeconds": 5400, "lightSleepSeconds": 14400,
        "remSleepSeconds": 5400, "awakeSleepSeconds": 600, "avgSleepHRV": 45.0,
        "sleepScores": {"overall": {"value": 78}},
    }}})
    rows = GarminService(client).sleep_nights(date(2026, 9, 20), date(2026, 9, 21))
    assert rows[0] == SleepNight(date(2026, 9, 20), 420, 90, 240, 90, 10, 78, 45.0)
    assert rows[1] == SleepNight(date(2026, 9, 21), None, None, None, None, None, None, None)


def test_activities_maps_units():
    client = FakeClient(activities=[{
        "startTimeLocal": "2026-09-20 07:30:00", "activityType": {"typeKey": "running"},
        "activityName": "Morning run", "duration": 1830.2, "distance": 5120.0,
        "calories": 410.7, "bmrCalories": 45.7, "averageHR": 148.3,
    }])
    rows = GarminService(client).activities(date(2026, 9, 20), date(2026, 9, 20))
    assert rows == [Activity(datetime(2026, 9, 20, 7, 30), "running", "Morning run", 31, 5.12, 411, 365, 148)]


def test_activities_active_kcal_is_none_without_bmr():
    client = FakeClient(activities=[{
        "startTimeLocal": "2026-09-20 07:30:00", "calories": 410.7,
    }])
    rows = GarminService(client).activities(date(2026, 9, 20), date(2026, 9, 20))
    assert rows[0].total_kcal == 411
    assert rows[0].active_kcal is None


def test_user_profile_reads_sex_birth_date_and_height():
    client = FakeClient(profile={"userData": {"gender": "MALE", "birthDate": "1983-06-06", "height": 185.0, "weight": 88970.0}})
    assert GarminService(client).user_profile() == UserProfile("male", date(1983, 6, 6), 185.0)


def test_user_profile_rejects_unknown_sex():
    client = FakeClient(profile={"userData": {"gender": None, "birthDate": "1983-06-06", "height": 185.0}})
    with pytest.raises(IncompleteProfileError, match="gender"):
        GarminService(client).user_profile()


def test_user_profile_rejects_missing_height():
    client = FakeClient(profile={"userData": {"gender": "MALE", "birthDate": "1983-06-06"}})
    with pytest.raises(IncompleteProfileError, match="height"):
        GarminService(client).user_profile()
