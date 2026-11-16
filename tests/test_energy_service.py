from datetime import date

from personal_trainer.energy.service import EnergyBalanceService
from personal_trainer.garmin.models import UserProfile
from personal_trainer.garmin.service import GarminService
from personal_trainer.yazio.service import YazioService

PROFILE = {"userData": {"gender": "MALE", "birthDate": "1983-06-06", "height": 185.0}}


class FakeGarminClient:
    """Returns every weigh-in and activity whatever the range: the service must split them by week."""

    def __init__(self, weigh_ins, activities):
        self._weigh_ins = weigh_ins
        self._activities = activities
        self.ranges = []

    def get_user_profile(self):
        return PROFILE

    def get_weigh_ins(self, start, end):
        self.ranges.append((start, end))
        return {"dailyWeightSummaries": [{"allWeightMetrics": self._weigh_ins}]}

    def get_activities_by_date(self, start, end):
        return self._activities


class FakeYazioClient:
    def __init__(self, rows, trainings):
        self._rows = rows
        self._trainings = trainings

    def get_nutrients_daily(self, start, end):
        return self._rows

    def get_exercises(self, day):
        rows = [t for t in self._trainings if t["date"].startswith(day.isoformat())]
        return {"training": rows, "custom_training": [], "activity": {"energy": 329.057, "steps": 8847}}


def weigh_in(day, kg, body_fat=None):
    return {"calendarDate": day, "weight": kg * 1000, "bodyFat": body_fat}


def ride(day, total, bmr):
    return {"startTimeLocal": f"{day} 09:00:00", "activityType": {"typeKey": "road_biking"}, "calories": total, "bmrCalories": bmr}


def training(started, name, minutes, energy):
    return {"date": started, "name": name, "duration": minutes, "energy": energy, "gateway": "apple_health"}


def intake(day, kcal):
    return {"date": day, "energy": kcal, "protein": 150, "carb": 200, "fat": 70}


def service(weigh_ins=(), activities=(), intakes=(), trainings=(), cardio_types=("running", "cycling")):
    garmin = FakeGarminClient(list(weigh_ins), list(activities))
    yazio = YazioService(FakeYazioClient(list(intakes), list(trainings)))
    return EnergyBalanceService(GarminService(garmin), yazio, cardio_types), garmin


def test_weekly_trend_averages_weeks_and_balances_energy():
    energy, _ = service(
        weigh_ins=[
            weigh_in("2026-10-08", 89.0, 20.0), weigh_in("2026-10-12", 89.4),
            weigh_in("2026-10-15", 88.6, 19.0), weigh_in("2026-10-20", 88.8, 20.0),
        ],
        activities=[ride("2026-10-11", 1000, 150), ride("2026-10-18", 1400, 100)],
        trainings=[
            training("2026-10-11 09:00:00", "cycling", 95, 850.0),
            training("2026-10-13 14:00:00", "strengthtraining", 45, 230.0),
            training("2026-10-16 18:00:00", "running", 30, 337.9325),
            training("2026-10-18 09:00:00", "cycling", 120, 1300.0),
        ],
        intakes=[
            intake("2026-10-08", 2400), intake("2026-10-09", 600), intake("2026-10-10", 2200),
            intake("2026-10-15", 2000), intake("2026-10-16", 2100), intake("2026-10-17", 1900),
        ],
    )

    trend = energy.weekly_trend(date(2026, 10, 8), date(2026, 10, 21))

    assert trend.age == 43
    assert trend.profile == UserProfile("male", date(1983, 6, 6), 185.0)
    assert trend.incomplete_days == [date(2026, 10, 9)]
    first, second = trend.weeks
    assert (first.start, first.end, second.start, second.end) == (
        date(2026, 10, 8), date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 21)
    )
    # Body fat from the one weigh-in that has it: 89.0 kg at 20 % -> 17.8 kg fat, 71.2 kg lean.
    assert (first.weigh_ins, first.weight_kg, first.body_fat_pct, first.fat_mass_kg, first.lean_mass_kg) == (
        2, 89.2, 20.0, 17.8, 71.2
    )
    # 600 kcal on 10-09 is an incomplete log: (2400 + 2200) / 2.
    assert (first.intake_kcal, first.intake_days) == (2300, 2)
    # Mifflin-St Jeor, male: 10 x 89.2 + 6.25 x 185 - 5 x 43 + 5 = 1838.25.
    assert first.resting_kcal == 1838
    # The 850 kcal ride over 7 days; the 230 kcal gym session is not cardio.
    assert first.training_kcal == 121
    assert first.estimated_balance_kcal == 2300 - 1838 - 121
    assert first.trend_balance_kcal is None
    # 88.6 at 19 % and 88.8 at 20 %: fat 16.834 and 17.76 kg.
    assert (second.weight_kg, second.body_fat_pct, second.fat_mass_kg, second.lean_mass_kg) == (88.7, 19.5, 17.3, 71.4)
    assert (second.intake_kcal, second.intake_days) == (2000, 3)
    assert second.resting_kcal == 1833
    # Ride 1300 + run 337.9325 = 1637.9325 over 7 days: the run is in no Garmin activity.
    assert second.training_kcal == 234
    assert second.estimated_balance_kcal == 2000 - 1833 - 234
    assert trend.cardio_types == ["running", "cycling"]
    assert (trend.garmin_days_without_cardio, trend.duplicate_cardio_days) == ([], [])
    # Weekly mean 89.2 -> 88.7 kg: -0.5 kg x 7700 kcal/kg over 7 days.
    assert second.trend_balance_kcal == -550


def test_week_without_weigh_ins_has_no_weight_resting_energy_or_balances():
    energy, _ = service(
        weigh_ins=[weigh_in("2026-10-03", 89.0), weigh_in("2026-10-17", 88.0)],
        intakes=[intake("2026-10-09", 2200)],
    )

    # 2026-10-01 to 10-21 is 21 days: three weeks, the first from 10-01.
    first, empty, last = energy.weekly_trend(date(2026, 10, 1), date(2026, 10, 21)).weeks

    assert (empty.start, empty.weigh_ins, empty.weight_kg, empty.fat_mass_kg) == (date(2026, 10, 8), 0, None, None)
    assert (empty.intake_kcal, empty.resting_kcal, empty.estimated_balance_kcal) == (2200, None, None)
    assert empty.trend_balance_kcal is None
    # 89.0 two weeks earlier is never compared with 88.0: no mean for the week in between.
    assert (last.weight_kg, last.trend_balance_kcal) == (88.0, None)
    assert first.trend_balance_kcal is None


def test_weekly_trend_takes_whole_weeks_back_from_the_end():
    energy, garmin = service()

    weeks = energy.weekly_trend(date(2026, 10, 10), date(2026, 10, 21)).weeks

    assert [(w.start, w.end) for w in weeks] == [
        (date(2026, 10, 8), date(2026, 10, 14)), (date(2026, 10, 15), date(2026, 10, 21))
    ]
    assert garmin.ranges == [(date(2026, 10, 8), date(2026, 10, 21))]
    assert (weeks[0].intake_kcal, weeks[0].intake_days, weeks[0].training_kcal) == (None, 0, 0)


def test_garmin_activity_without_a_yazio_session_adds_no_kcal_and_is_listed():
    energy, _ = service(
        activities=[ride("2026-10-16", 800, 100), ride("2026-10-18", 770, 70)],
        trainings=[
            training("2026-10-18 09:00:00", "cycling", 80, 700.0),
            # A gym session on the day of the missing ride is not its cardio session.
            training("2026-10-16 14:00:00", "strengthtraining", 45, 230.0),
        ],
    )

    trend = energy.weekly_trend(date(2026, 10, 15), date(2026, 10, 21))

    # Only the 700 kcal YAZIO holds, over 7 days: the 700 active kcal Garmin has for 10-16 are never added.
    assert trend.weeks[0].training_kcal == 100
    assert trend.garmin_days_without_cardio == [date(2026, 10, 16)]


def test_week_without_cardio_has_no_training_energy():
    energy, _ = service(
        weigh_ins=[weigh_in("2026-10-16", 89.2)],
        intakes=[intake("2026-10-16", 2300)],
        trainings=[training("2026-10-16 14:00:00", "strengthtraining", 45, 230.0), training("2026-10-17 08:00:00", "walking", 35, 288.0)],
    )

    week = energy.weekly_trend(date(2026, 10, 15), date(2026, 10, 21)).weeks[0]

    assert (week.training_kcal, week.estimated_balance_kcal) == (0, 2300 - 1838)


def test_cardio_types_decide_what_counts():
    walk = [training("2026-10-17 08:00:00", "walking", 35, 288.0)]

    default, _ = service(trainings=walk)
    with_walks, _ = service(trainings=walk, cardio_types=("running", "cycling", "walking"))

    assert default.weekly_trend(date(2026, 10, 15), date(2026, 10, 21)).weeks[0].training_kcal == 0
    # 288 over 7 days.
    assert with_walks.weekly_trend(date(2026, 10, 15), date(2026, 10, 21)).weeks[0].training_kcal == 41


def test_duplicate_cardio_session_counts_once_and_is_listed():
    energy, _ = service(
        trainings=[training("2026-10-16 18:00:00", "running", 30, 300.0), training("2026-10-16 18:00:20", "running", 31, 350.0)]
    )

    trend = energy.weekly_trend(date(2026, 10, 15), date(2026, 10, 21))

    # The longer one, 350 kcal over 7 days.
    assert trend.weeks[0].training_kcal == 50
    assert trend.duplicate_cardio_days == [date(2026, 10, 16)]
