import json
from datetime import date

import pytest

from personal_trainer.cli import build_parser, main
from personal_trainer.cli.trend import run_trend
from personal_trainer.energy.models import EnergyTrend, WeekTrend
from personal_trainer.garmin.models import IncompleteProfileError, UserProfile
from tests.test_cli import _subparsers

TODAY = date(2026, 10, 21)
WEEK = WeekTrend(
    start=date(2026, 10, 15), end=date(2026, 10, 21), weigh_ins=5, weight_kg=88.7, body_fat_pct=19.5,
    fat_mass_kg=17.3, lean_mass_kg=71.4, intake_kcal=2000, intake_days=3, resting_kcal=1833,
    training_kcal=186, estimated_balance_kcal=-19, trend_balance_kcal=-550,
)
TREND = EnergyTrend(
    profile=UserProfile("male", date(1983, 6, 6), 185.0), age=43, weeks=[WEEK],
    incomplete_days=[date(2026, 10, 9)], cardio_types=["running", "cycling"],
    garmin_days_without_cardio=[date(2026, 10, 16)], duplicate_cardio_days=[date(2026, 10, 18)],
)


class FakeEnergyService:
    def __init__(self):
        self.ranges = []

    def weekly_trend(self, start, end):
        self.ranges.append((start, end))
        return TREND


def test_trend_help_shows_its_example():
    assert "pt trend --from" in dict(_subparsers(build_parser()))["trend"].epilog


def test_run_trend_defaults_to_four_weeks_up_to_yesterday():
    service = FakeEnergyService()

    assert run_trend(build_parser().parse_args(["trend"]), lambda: service, TODAY) == 0

    # Today's diary is still open: a plan written ahead would pass for a complete day.
    assert service.ranges == [(date(2026, 9, 23), date(2026, 10, 20))]


def test_run_trend_prints_weeks_then_the_assumptions(capsys):
    run_trend(build_parser().parse_args(["trend", "--from", "2026-10-15"]), lambda: FakeEnergyService(), TODAY)

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].split()[:4] == ["start", "end", "weigh_ins", "weight_kg"]
    assert lines[2].split()[:4] == ["2026-10-15", "2026-10-21", "5", "88.7"]
    assert "Mifflin-St Jeor" in out and "male, 185 cm, 43 years" in out
    assert "7700 kcal per kg" in out
    assert "left out: 2026-10-09" in out
    # One source for training energy, named with what it counts and what it leaves out by choice.
    assert "cardio workouts in YAZIO" in out and "running, cycling (YAZIO_CARDIO_TRAININGS)" in out
    assert "Every other type (by default gym sessions and walks) is left out by choice" in out
    assert "Garmin activity without a cardio session in YAZIO, no kcal counted: 2026-10-16" in out
    assert "imported twice, counted once: 2026-10-18" in out


def test_trend_without_missing_sessions_or_duplicates_prints_no_warning(capsys):
    from dataclasses import replace

    clean = replace(TREND, garmin_days_without_cardio=[], duplicate_cardio_days=[])

    class Clean:
        def weekly_trend(self, start, end):
            return clean

    run_trend(build_parser().parse_args(["trend"]), Clean, TODAY)

    out = capsys.readouterr().out
    assert "WARNING" not in out and "imported twice" not in out


def test_run_trend_json_holds_the_weeks_and_the_assumptions(capsys):
    run_trend(build_parser().parse_args(["trend", "--json"]), lambda: FakeEnergyService(), TODAY)

    data = json.loads(capsys.readouterr().out)
    assert data["weeks"][0]["trend_balance_kcal"] == -550
    assert data["incomplete_days"] == ["2026-10-09"]
    assert data["cardio_types"] == ["running", "cycling"]
    assert data["garmin_days_without_cardio"] == ["2026-10-16"]
    assert data["duplicate_cardio_days"] == ["2026-10-18"]
    assert data["profile"] == {"sex": "male", "birth_date": "1983-06-06", "height_cm": 185.0}
    assert any("Mifflin-St Jeor" in note for note in data["notes"])


def test_trend_with_from_after_to_is_a_usage_error(capsys, monkeypatch):
    from personal_trainer.cli import trend as trend_cli
    from personal_trainer.config import YazioCardioSettings

    # Not this machine's .env: the test must not depend on its YAZIO_CARDIO_TRAININGS.
    monkeypatch.setattr(trend_cli, "load_yazio_cardio_settings", lambda: YazioCardioSettings.from_env({}))
    with pytest.raises(SystemExit) as exit_info:
        main(["trend", "--from", "2026-10-22", "--to", "2026-10-21"])

    assert exit_info.value.code == 2
    assert "--from 2026-10-22 is after --to 2026-10-21" in capsys.readouterr().err


def test_trend_with_an_incomplete_garmin_profile_exits_2(capsys):
    class NoProfile:
        def weekly_trend(self, start, end):
            raise IncompleteProfileError("Garmin profile lacks birthDate or height: set them in Garmin Connect")

    assert run_trend(build_parser().parse_args(["trend"]), NoProfile, TODAY) == 2

    assert "set them in Garmin Connect" in capsys.readouterr().err
