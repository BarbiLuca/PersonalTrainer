import json
from datetime import date

import pytest

from personal_trainer.cli import build_parser, main
from personal_trainer.cli.goals import EXIT_MACRO_CONSTRAINTS, run_goals_estimate, run_goals_set
from personal_trainer.yazio.models import DailyGoals

# The calibration case of LB-92 (Mifflin-St Jeor 1838), cardio recorded on Garmin.
LUCA = [
    "goals", "estimate", "--sex", "male", "--age", "43", "--height", "185", "--weight", "89.2",
    "--pal", "1.4", "--goal", "lose", "--weights", "--cardio-hours", "3", "--cardio-garmin",
]


def run(argv):
    return run_goals_estimate(build_parser().parse_args(argv))


def test_goals_estimate_prints_the_target_then_the_steps(capsys):
    assert run(LUCA) == 0

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].split() == ["kcal", "protein_g", "carb_g", "fat_g"]
    kcal, protein, carb, fat = (int(value) for value in lines[2].split())
    assert abs(kcal - 1968) <= 1 and protein == 161
    assert abs(4 * protein + 9 * fat + 4 * carb - kcal) <= 2
    assert "Mifflin-St Jeor 1838" in out and "PAL 1.4" in out
    # Cardio on Garmin: the rest-day target, the cardio goal comes from ride-goal.md.
    assert "ride-goal.md" in out


def test_goals_estimate_json_holds_answers_target_and_steps(capsys):
    assert run([*LUCA, "--json"]) == 0

    data = json.loads(capsys.readouterr().out)
    assert data["answers"]["pal"] == 1.4 and data["answers"]["cardio_on_garmin"] is True
    assert data["target"]["protein_g"] == 161 and data["target"]["mifflin_kcal"] == 1838
    assert any("ride-goal.md" in step for step in data["steps"])


def test_goals_estimate_adds_the_cardio_of_another_device_to_the_day(capsys):
    on_watch = [arg for arg in LUCA if arg != "--cardio-garmin"] + ["--device-kcal-per-day", "300", "--json"]
    run([*LUCA, "--json"])
    garmin_kcal = json.loads(capsys.readouterr().out)["target"]["kcal"]

    assert run(on_watch) == 0

    target = json.loads(capsys.readouterr().out)["target"]
    assert target["cardio_kcal"] == 150 and abs(target["kcal"] - garmin_kcal - 150) <= 1


def test_goals_estimate_does_not_force_fat_and_exits_with_its_own_code(capsys):
    # The LB-92 case: 60 kg, 6 h of cardio a week, about 1650 kcal (Mifflin-St Jeor 1345 - 10 %
    # x PAL 1.6 - 15 % = 1647). 300 g of carbs and 96 g of protein leave fat far under 20 %.
    argv = [
        "goals", "estimate", "--sex", "female", "--age", "25", "--height", "165", "--weight", "60",
        "--pal", "1.6", "--goal", "lose", "--cardio-hours", "6", "--cardio-garmin",
    ]

    assert run(argv) == EXIT_MACRO_CONSTRAINTS

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "1647 kcal with 96 g of protein and at least 300 g of carbs" in captured.err
    assert "smaller deficit" in captured.err


@pytest.mark.parametrize(
    "person, floor",
    [
        # Mifflin-St Jeor 1008 - 10 % x PAL 1.4 = 1270; - 15 % = 1079, under 1200.
        (["--sex", "female", "--age", "60", "--height", "155", "--weight", "50"], 1200),
        # Mifflin-St Jeor 1286 - 10 % x PAL 1.4 = 1621; - 15 % = 1378, under 1500.
        (["--sex", "male", "--age", "70", "--height", "165", "--weight", "60"], 1500),
    ],
)
def test_goals_estimate_stops_the_target_at_the_floor(capsys, person, floor):
    assert run(["goals", "estimate", *person, "--pal", "1.4", "--goal", "lose", "--json"]) == 0

    assert json.loads(capsys.readouterr().out)["target"]["kcal"] == floor


def test_goals_estimate_exit_code_is_none_of_the_shared_ones():
    # 2 usage or configuration, 3 login, 4 rate limit, 5 remote failure.
    assert EXIT_MACRO_CONSTRAINTS not in (0, 1, 2, 3, 4, 5)


@pytest.mark.parametrize(
    "extra, message",
    [
        (["--met", "7"], "--met needs --cardio-hours"),
        (["--cardio-hours", "3"], "--cardio-hours needs"),
    ],
)
def test_goals_estimate_rejects_cardio_answers_that_do_not_go_together(capsys, extra, message):
    argv = [
        "goals", "estimate", "--sex", "female", "--age", "30", "--height", "165", "--weight", "60",
        "--pal", "1.5", "--goal", "maintain", *extra,
    ]
    with pytest.raises(SystemExit) as exit_info:
        main(argv)

    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err


def test_goals_estimate_takes_one_cardio_source():
    with pytest.raises(SystemExit) as exit_info:
        build_parser().parse_args([*LUCA, "--met", "7"])

    assert exit_info.value.code == 2


def test_goals_estimate_takes_only_the_four_pal_values():
    with pytest.raises(SystemExit):
        build_parser().parse_args([*LUCA[:10], "--pal", "1.45", *LUCA[12:]])


class FakeGoalsService:
    """The YAZIO goals of the app: what ``goals set`` reads and writes."""

    def __init__(self):
        self.read_days, self.writes = [], []

    def daily_goals(self, day):
        self.read_days.append(day)
        return DailyGoals(day, 1900, 170, 166, None)

    def set_goals(self, day, kcal, protein_g, carb_g, fat_g):
        self.writes.append((day, kcal, protein_g, carb_g, fat_g))


SET = ["goals", "set", "--kcal", "1968", "--protein", "161", "--carb", "215", "--fat", "66", "--date", "2026-10-27"]


def run_set(argv, service):
    return run_goals_set(build_parser().parse_args(argv), service)


def test_goals_set_dry_run_prints_current_and_new_goals_and_writes_nothing(capsys):
    service = FakeGoalsService()

    assert run_set([*SET, "--dry-run"], service) == 0

    assert service.writes == []
    assert service.read_days == [date(2026, 10, 27)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["goal", "current", "new"]
    # A goal not set in the app reads as '-'.
    assert [line.split() for line in lines[2:6]] == [
        ["kcal", "1900", "1968"], ["protein_g", "170", "161"], ["carb_g", "166", "215"], ["fat_g", "-", "66"],
    ]
    assert "nothing written" in lines[-1] and "2026-10-27" in lines[-1]


def test_goals_set_writes_the_four_goals_from_the_day(capsys):
    service = FakeGoalsService()

    assert run_set(SET, service) == 0

    assert service.writes == [(date(2026, 10, 27), 1968, 161, 215, 66)]
    assert "Goals set in YAZIO from 2026-10-27 on." in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv, day",
    [
        (SET[:-2], None),
        (SET, date(2026, 10, 27)),
        # The date given before the subcommand is not lost to the subcommand's default.
        (["goals", "--date", "2026-11-02", *SET[1:-2]], date(2026, 11, 2)),
    ],
)
def test_goals_set_takes_the_date_given_and_otherwise_today(argv, day):
    assert build_parser().parse_args(argv).day == day


def test_main_routes_goals_set_to_the_yazio_service(monkeypatch, capsys):
    from personal_trainer.cli import yazio as yazio_cli

    service = FakeGoalsService()
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: service)

    assert main(SET[:-2]) == 0

    assert service.writes == [(date.today(), 1968, 161, 215, 66)]


def test_goals_set_rejects_a_goal_not_above_zero(capsys):
    with pytest.raises(SystemExit) as exit_info:
        build_parser().parse_args([*SET, "--fat", "0"])

    assert exit_info.value.code == 2
