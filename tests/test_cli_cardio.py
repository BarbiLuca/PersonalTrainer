import json
from datetime import date, datetime

import pytest

from personal_trainer.cli import build_parser, main
from personal_trainer.cli import cardio as cardio_cli
from personal_trainer.cli.cardio import run_cardio_kcal
from personal_trainer.config import YazioCardioSettings
from personal_trainer.yazio.models import Training
from tests.test_cli import _subparsers

TODAY = date(2026, 11, 16)
CARDIO = ("running", "cycling")
# Real rows of 2026-10-19 -> 2026-11-13, a few of them.
TRAININGS = [
    Training(datetime(2026, 10, 19, 14, 13, 43), "strengthtraining", 42, 239.0267, "apple_health"),
    Training(datetime(2026, 10, 19, 14, 14, 0), "strengthtraining", 43, 228.972, "apple_health"),
    Training(datetime(2026, 10, 22, 7, 54, 15), "walking", 22, 80.3365, "apple_health"),
    Training(datetime(2026, 10, 23, 14, 9, 55), "cycling", 94, 900.0, "apple_health"),
    Training(datetime(2026, 11, 3, 14, 56, 48), "running", 30, 337.9325, "apple_health"),
    Training(datetime(2026, 11, 13, 14, 12, 36), "running", 40, 452.747, "apple_health"),
    Training(datetime(2026, 11, 13, 14, 13, 0), "running", 39, 440.0, "apple_health"),
]


class FakeTrainingsService:
    def __init__(self, trainings=TRAININGS):
        self.trainings_list, self.ranges = list(trainings), []

    def trainings(self, start, end):
        self.ranges.append((start, end))
        return self.trainings_list


def run(*argv, service=None):
    service = service or FakeTrainingsService()
    return run_cardio_kcal(build_parser().parse_args(["cardio-kcal", *argv]), lambda: service, CARDIO, TODAY)


def test_cardio_kcal_help_shows_its_example():
    assert "pt cardio-kcal --from" in dict(_subparsers(build_parser()))["cardio-kcal"].epilog


def test_cardio_kcal_lists_the_cardio_sessions_and_their_total(capsys):
    service = FakeTrainingsService()

    assert run("--from", "2026-10-19", "--to", "2026-11-15", service=service) == 0

    assert service.ranges == [(date(2026, 10, 19), date(2026, 11, 15))]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["day", "start", "training_type", "duration_min", "active_kcal", "counted"]
    assert [line.split() for line in lines[2:6]] == [
        ["2026-10-23", "14:09", "cycling", "94", "900", "yes"],
        ["2026-11-03", "14:56", "running", "30", "338", "yes"],
        ["2026-11-13", "14:12", "running", "40", "453", "yes"],
        ["2026-11-13", "14:13", "running", "39", "440", "no:", "duplicate"],
    ]
    # 900 + 337.9325 + 452.747 = 1690.6795, rounded once: gym, walk and the duplicate run add nothing.
    assert lines[7] == "Total: 3 cardio sessions, 1691 active kcal from 2026-10-19 to 2026-11-15."
    assert "running, cycling (YAZIO_CARDIO_TRAININGS)" in lines[8]
    assert "strengthtraining" not in "\n".join(lines) and "walking" not in "\n".join(lines[:7])


def test_cardio_kcal_all_shows_what_is_not_counted_and_why(capsys):
    run("--from", "2026-10-19", "--to", "2026-11-15", "--all")

    lines = capsys.readouterr().out.splitlines()
    assert [line.split() for line in lines[2:5]] == [
        ["2026-10-19", "14:13", "strengthtraining", "42", "239", "no:", "duplicate"],
        ["2026-10-19", "14:14", "strengthtraining", "43", "229", "no:", "not", "cardio"],
        ["2026-10-22", "07:54", "walking", "22", "80", "no:", "not", "cardio"],
    ]
    assert len(lines[2:9]) == 7 and lines[10].startswith("Total: 3 cardio sessions, 1691 active kcal")


def test_cardio_kcal_json_holds_sessions_total_and_types(capsys):
    run("--from", "2026-10-19", "--to", "2026-11-15", "--json")

    data = json.loads(capsys.readouterr().out)
    assert data["cardio_types"] == ["running", "cycling"]
    assert (data["from"], data["to"], data["total_active_kcal"], data["cardio_sessions"]) == ("2026-10-19", "2026-11-15", 1691, 3)
    assert data["sessions"][0] == {
        "day": "2026-10-23", "start": "14:09", "training_type": "cycling", "duration_min": 94, "active_kcal": 900, "counted": "yes",
    }
    assert [s["counted"] for s in data["sessions"]] == ["yes", "yes", "yes", "no: duplicate"]


def test_cardio_kcal_without_sessions_says_so_and_totals_zero(capsys):
    assert run("--from", "2026-10-26", "--to", "2026-11-01", service=FakeTrainingsService([])) == 0

    out = capsys.readouterr().out
    assert "(no data)" in out and "Total: 0 cardio sessions, 0 active kcal from 2026-10-26 to 2026-11-01." in out


def test_cardio_kcal_defaults_to_the_last_seven_days():
    service = FakeTrainingsService([])

    run(service=service)

    assert service.ranges == [(date(2026, 11, 10), TODAY)]


def test_cardio_kcal_with_from_after_to_is_a_usage_error(capsys, monkeypatch):
    from personal_trainer.cli import yazio as yazio_cli

    # The dates are checked before the login: reaching YAZIO here would be a bug.
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: pytest.fail("logged in before checking the dates"))
    # Not this machine's .env: the test must not depend on its YAZIO_CARDIO_TRAININGS.
    monkeypatch.setattr(cardio_cli, "load_yazio_cardio_settings", lambda: YazioCardioSettings(trainings=CARDIO))
    with pytest.raises(SystemExit) as exit_info:
        main(["cardio-kcal", "--from", "2026-10-22", "--to", "2026-10-21"])

    assert exit_info.value.code == 2
    assert "--from 2026-10-22 is after --to 2026-10-21" in capsys.readouterr().err
