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
    # 4 x 96 + 4 x 300 = 1584 kcal at 80 % of the day: 1980. The maintenance is 1937, so no
    # smaller deficit makes them fit.
    assert "they fit from 1980 kcal" in captured.err
    assert "maintenance 1937 kcal" in captured.err


@pytest.mark.parametrize(
    "mode, maintenance",
    [
        # The case above with 400 active kcal a day on another device: half of them, 200, is in
        # the target, so a deficit can shrink up to 1937 + 200 = 2137 kcal.
        (["--age", "25", "--pal", "1.6", "--device-kcal-per-day", "400"], 2137),
        # A goal change: the given maintenance is the ceiling.
        (["--maintenance", "2100"], 2100),
    ],
)
def test_goals_estimate_exit_6_names_the_maintenance_a_smaller_deficit_can_reach(capsys, mode, maintenance):
    argv = [
        "goals", "estimate", "--sex", "female", "--height", "165", "--weight", "60", "--goal", "lose",
        "--cardio-hours", "6", *mode,
    ]

    assert run(argv) == EXIT_MACRO_CONSTRAINTS

    err = capsys.readouterr().err
    assert "they fit from 1980 kcal" in err
    assert f"maintenance {maintenance} kcal" in err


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

    def set_goals(self, goals):
        self.writes.append(goals)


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

    assert service.writes == [DailyGoals(date(2026, 10, 27), 1968, 161, 215, 66)]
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


def test_main_routes_goals_set_to_the_yazio_service(monkeypatch):
    from personal_trainer.cli import yazio as yazio_cli

    service = FakeGoalsService()
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: service)

    assert main(SET[:-2]) == 0

    assert service.writes == [DailyGoals(date.today(), 1968, 161, 215, 66)]


def test_goals_set_rejects_a_goal_not_above_zero():
    with pytest.raises(SystemExit) as exit_info:
        build_parser().parse_args([*SET, "--fat", "0"])

    assert exit_info.value.code == 2


# The goal change of target-check.md: a maintenance given, rules 3, 5 and 6 only. Federica's
# numbers (LB-94, LB-96): the female floor of 1200 kcal leaves the 15 % deficit whole.
FEDERICA = ["--sex", "female", "--height", "165", "--weight", "65"]


@pytest.mark.parametrize(
    "maintenance, goal, kcal",
    [
        # 1664 - 15 % = 1414.4 (LB-94, planned balance -250).
        ("1664", "lose", 1414),
        # 1750 - 15 % = 1487.5; back to maintaining, no deficit (LB-96).
        ("1750", "lose", 1488),
        ("1750", "maintain", 1750),
    ],
)
def test_goals_estimate_from_a_maintenance_takes_the_deficit_off_it(capsys, maintenance, goal, kcal):
    assert run(["goals", "estimate", "--maintenance", maintenance, *FEDERICA, "--goal", goal, "--json"]) == 0

    target = json.loads(capsys.readouterr().out)["target"]
    assert target["kcal"] == kcal
    assert abs(4 * target["protein_g"] + 9 * target["fat_g"] + 4 * target["carb_g"] - kcal) <= 2


@pytest.mark.parametrize(
    "maintenance, sex, kcal",
    [
        # 1350 - 15 % = 1147.5, under the female floor: 1200.
        ("1350", "female", 1200),
        # 1700 - 15 % = 1445, under the male floor: 1500.
        ("1700", "male", 1500),
        # 15 % of 4000 is 600: the deficit stops at 500.
        ("4000", "male", 3500),
    ],
)
def test_goals_estimate_from_a_maintenance_keeps_the_floor_and_the_largest_deficit(capsys, maintenance, sex, kcal):
    argv = ["goals", "estimate", "--maintenance", maintenance, "--sex", sex, "--height", "160", "--weight", "50", "--goal", "lose", "--json"]

    assert run(argv) == 0

    assert json.loads(capsys.readouterr().out)["target"]["kcal"] == kcal


def test_goals_estimate_from_a_maintenance_prints_the_given_number_and_skips_the_estimate_steps(capsys):
    assert run(["goals", "estimate", "--maintenance", "1750", *FEDERICA, "--goal", "lose", "--cardio-hours", "2", "--json"]) == 0

    data = json.loads(capsys.readouterr().out)
    assert data["answers"]["maintenance_kcal"] == 1750 and data["answers"]["cardio_hours"] == 2
    assert data["target"]["maintenance_kcal"] == 1750 and data["target"]["deficit_kcal"] == 262
    assert data["target"]["mifflin_kcal"] is None and data["target"]["cardio_kcal"] is None
    assert data["steps"][0] == "Maintenance given: 1750 kcal."
    assert not any("Mifflin" in step or "Estimate" in step for step in data["steps"])


@pytest.mark.parametrize(
    "argv, message",
    [
        # Rule 3 needs the sex for its floor.
        (["--maintenance", "1750", "--height", "165", "--weight", "65", "--goal", "lose"], "--sex required with --maintenance"),
        # Options of the skipped steps 1, 2 and 4 are refused, not ignored.
        (["--maintenance", "1750", *FEDERICA, "--goal", "lose", "--pal", "1.4", "--met", "7"], "--pal, --met not taken with --maintenance"),
        # The answers still need what steps 1 and 2 take, now that argparse does not require it.
        (["--sex", "female", "--age", "30", "--height", "165", "--weight", "60", "--goal", "lose"], "--pal required without --maintenance"),
    ],
)
def test_goals_estimate_refuses_options_the_mode_does_not_take(capsys, argv, message):
    with pytest.raises(SystemExit) as exit_info:
        main(["goals", "estimate", *argv])

    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err


# The measurement and reviews of target-check.md: kcal given, rules 5 and 6 only.
def test_goals_estimate_from_kcal_keeps_them_and_computes_only_the_macros(capsys):
    argv = ["goals", "estimate", "--kcal", "1900", "--height", "185", "--weight", "89.2", "--goal", "lose", "--weights", "--json"]

    assert run(argv) == 0

    data = json.loads(capsys.readouterr().out)
    target = data["target"]
    # 1.8 g/kg x 89.2 kg, as in the calibration case of LB-92.
    assert target["kcal"] == 1900 and target["protein_g"] == 161
    assert abs(4 * target["protein_g"] + 9 * target["fat_g"] + 4 * target["carb_g"] - 1900) <= 2
    assert target["maintenance_kcal"] is None and target["deficit_kcal"] is None
    assert data["answers"]["kcal"] == 1900 and "sex" not in data["answers"]
    assert data["steps"][0].startswith("kcal given: 1900, unchanged")


def test_goals_estimate_from_kcal_counts_protein_on_the_weight_at_bmi_25_from_bmi_30(capsys):
    # 110 kg at 175 cm is BMI 35.9; BMI 25 is 76.6 kg, x 1.8 = 138 g.
    argv = ["goals", "estimate", "--kcal", "2000", "--height", "175", "--weight", "110", "--goal", "lose", "--weights", "--json"]

    assert run(argv) == 0

    target = json.loads(capsys.readouterr().out)["target"]
    assert (target["protein_g"], target["protein_weight_kg"]) == (138, 76.6)


def test_goals_estimate_from_kcal_does_not_force_fat_and_exits_with_its_own_code(capsys):
    # The LB-92 case again: 60 kg, 6 h of cardio a week, 1650 kcal leave fat under 20 %.
    argv = ["goals", "estimate", "--kcal", "1650", "--height", "165", "--weight", "60", "--goal", "lose", "--cardio-hours", "6"]

    assert run(argv) == EXIT_MACRO_CONSTRAINTS

    assert "1650 kcal with 96 g of protein and at least 300 g of carbs" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv, message",
    [
        # No floor with given kcal: the sex would be ignored.
        (["--kcal", "1900", *FEDERICA, "--goal", "lose"], "--sex not taken with --kcal"),
        (["--kcal", "1900", "--height", "165", "--weight", "65", "--goal", "lose", "--age", "30"], "--age not taken with --kcal"),
        (["--kcal", "1900", "--maintenance", "1750", *FEDERICA, "--goal", "lose"], "not allowed with argument"),
    ],
)
def test_goals_estimate_from_kcal_refuses_options_it_does_not_take(capsys, argv, message):
    with pytest.raises(SystemExit) as exit_info:
        main(["goals", "estimate", *argv])

    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err


def test_goals_estimate_help_shows_an_example_for_each_mode(capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["goals", "estimate", "--help"])

    epilog = capsys.readouterr().out.split("example:")[1]
    examples = [line.strip() for line in epilog.splitlines() if line.strip().startswith("pt goals estimate")]
    assert any("--pal" in line for line in examples)
    assert any("--maintenance" in line for line in examples)
    assert any("--kcal" in line for line in examples)
