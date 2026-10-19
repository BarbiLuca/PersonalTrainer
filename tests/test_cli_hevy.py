from datetime import date

import pytest

from personal_trainer.cli import build_parser
from personal_trainer.cli import hevy as hevy_cli
from personal_trainer.cli import technogym as technogym_cli


def test_render_workouts_lists_sets_per_exercise():
    from datetime import datetime
    from personal_trainer.technogym.models import Exercise, WorkSet, WorkoutSession

    s = WorkoutSession(datetime(2026, 9, 21, 18, 30), "Seduta 2", "P", 30, 150, [
        Exercise("Panca", "Manubri", "StrengthLoad", 14, [WorkSet(8, 17.5, None), WorkSet(8, 17.5, None)]),
        Exercise("Band", "Power band", "StrengthNoLoad", 4, [WorkSet(None, None, 30)]),
    ])
    from personal_trainer.cli.hevy import render_workouts
    lines = render_workouts([s]).splitlines()
    assert lines[0] == "2026-09-21 18:30  Seduta 2  30 min  150 kcal  volume 280 kg"
    assert lines[1] == "    Panca [Manubri]: 8x17.5kg, 8x17.5kg"
    assert lines[2] == "    Band [Power band]: 30s"


def test_render_workouts_shows_utc_start_in_local_time():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    from personal_trainer.cli.hevy import render_workouts
    from personal_trainer.technogym.models import WorkoutSession

    # Hevy reports UTC: 12:04 UTC on a summer day is 14:04 in Italy (CEST, UTC+2).
    s = WorkoutSession(datetime(2026, 9, 23, 12, 4, tzinfo=timezone.utc), "Seduta A", "Hevy", 47, None, [])
    first = render_workouts([s], tz=ZoneInfo("Europe/Rome")).splitlines()[0]
    assert first.startswith("2026-09-23 14:04  Seduta A")


def test_parser_workouts_source_defaults_to_hevy():
    args = build_parser().parse_args(["workouts"])
    assert args.source == "hevy"


def test_parser_workouts_source_can_select_technogym():
    args = build_parser().parse_args(["workouts", "--source", "technogym"])
    assert args.source == "technogym"


def test_parser_rejects_unknown_workouts_source():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["workouts", "--source", "garmin"])


def test_main_routes_workouts_to_hevy_by_default(monkeypatch):
    import personal_trainer.cli as cli_module

    calls = []
    monkeypatch.setattr(hevy_cli, "_run_hevy", lambda start, end: calls.append(("hevy", start, end)) or [])
    monkeypatch.setattr(
        technogym_cli,
        "_run_technogym",
        lambda start, end: (_ for _ in ()).throw(AssertionError("technogym should not be called")),
    )
    assert cli_module.main(["workouts", "--from", "2026-09-01", "--to", "2026-09-02"]) == 0
    assert calls == [("hevy", date(2026, 9, 1), date(2026, 9, 2))]


def test_main_routes_workouts_to_technogym_when_source_flag_set(monkeypatch):
    import personal_trainer.cli as cli_module

    calls = []
    monkeypatch.setattr(
        hevy_cli,
        "_run_hevy",
        lambda start, end: (_ for _ in ()).throw(AssertionError("hevy should not be called")),
    )
    monkeypatch.setattr(technogym_cli, "_run_technogym", lambda start, end: calls.append(("technogym", start, end)) or [])
    assert cli_module.main(["workouts", "--source", "technogym", "--from", "2026-09-01", "--to", "2026-09-02"]) == 0
    assert calls == [("technogym", date(2026, 9, 1), date(2026, 9, 2))]


def test_main_maps_hevy_auth_error_to_exit_code_3(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.hevy.client import HevyAuthError

    def raise_auth_error(start, end):
        raise HevyAuthError("bad key")

    monkeypatch.setattr(hevy_cli, "_run_hevy", raise_auth_error)
    assert cli_module.main(["workouts"]) == 3
    assert "Authentication failed" in capsys.readouterr().err


def test_main_maps_hevy_api_error_to_exit_code_5(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.hevy.client import HevyApiError

    def raise_api_error(start, end):
        raise HevyApiError("Pro required (HTTP 403)")

    monkeypatch.setattr(hevy_cli, "_run_hevy", raise_api_error)
    assert cli_module.main(["workouts"]) == 5
    assert "Remote service error" in capsys.readouterr().err
