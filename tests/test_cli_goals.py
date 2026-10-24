import json

import pytest

from personal_trainer.cli import build_parser, main
from personal_trainer.cli.goals import EXIT_MACRO_CONSTRAINTS, run_goals_estimate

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
    # 60 kg, 6 h of cardio a week: 300 g of carbs do not fit in her ~1500 kcal with 20 % fat.
    argv = [
        "goals", "estimate", "--sex", "female", "--age", "30", "--height", "165", "--weight", "60",
        "--pal", "1.5", "--goal", "lose", "--cardio-hours", "6", "--cardio-garmin",
    ]

    assert run(argv) == EXIT_MACRO_CONSTRAINTS

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "at least 300 g of carbs" in captured.err and "smaller deficit" in captured.err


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
