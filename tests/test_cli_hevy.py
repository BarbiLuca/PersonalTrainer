import json
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from personal_trainer.cli import build_parser
from personal_trainer.cli import hevy as hevy_cli
from personal_trainer.cli import technogym as technogym_cli
from personal_trainer.hevy.routines import ExerciseChange
from tests.test_hevy_routines import make_editor, seduta_b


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


# --- hevy routine show|set|backups|restore -------------------------------------------------

ROME = ZoneInfo("Europe/Rome")


def routine_args(*argv):
    return build_parser().parse_args(["hevy", "routine", *argv])


def test_run_routine_show_prints_sets_rest_supersets_and_notes(tmp_path, capsys):
    editor, _, _ = make_editor(tmp_path)

    assert hevy_cli.run_routine_show(routine_args("show", "Seduta B"), editor, tz=ROME) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Seduta B (ae872352-e3d9-45ef-ab2c-30494e0cfc99), updated 2026-10-19 15:15",
        "1. Band Pullaparts  rest 30 s",
        "   warmup 20",
        "   note: Riscaldamento con power band.",
        "2. Incline Bench Press (Dumbbell)  rest 120 s",
        "   warmup 12 kg × 10 | 24 kg × 6-8 | 24 kg × 6-8 | 22 kg × 6-8",
        "   note: Carico per manubrio. +2 kg a 3x8.",
        "3. Seated Row (Machine)  rest 90 s  superset 1",
        "   66 kg × 6-8 | 68 kg × 6-8 | 70 kg × 6-8",
        "   note: Low Row Biostrength.",
        "4. Romanian Deadlift (Dumbbell)  rest 60 s  superset 1",
        "   24 kg × 10-12 | 24 kg × 10-12 | 24 kg × 10-12",
        "   note: Schiena neutra.",
    ]


def test_run_routine_show_json_prints_the_routine_as_hevy_holds_it(tmp_path, capsys):
    editor, _, _ = make_editor(tmp_path)

    assert hevy_cli.run_routine_show(routine_args("show", "Seduta B", "--json"), editor) == 0

    assert json.loads(capsys.readouterr().out) == seduta_b()


def test_run_routine_set_prints_the_diff_and_the_backup_id(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    args = routine_args("set", "Seduta B", "--exercise", "incline", "--weight", "25", "--reps", "6-8")
    assert hevy_cli.run_routine_set(args, editor) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Seduta B, written to Hevy:",
        "  Incline Bench Press (Dumbbell): weight 12/24/24/22 → 12/25/25/25 kg",
        "Backup 1 holds the routine as it was: pt hevy routine restore 1",
    ]
    assert len(client.puts) == 1


def test_run_routine_set_dry_run_says_nothing_was_written(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    args = routine_args("set", "Seduta B", "--exercise", "2", "--note", "Nuova nota.", "--dry-run")
    assert hevy_cli.run_routine_set(args, editor) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Seduta B, dry run (nothing written):",
        "  Incline Bench Press (Dumbbell): note 'Carico per manubrio. +2 kg a 3x8.' → 'Nuova nota.'",
    ]
    assert client.puts == []


def test_run_routine_set_with_no_real_change_writes_nothing(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    assert hevy_cli.run_routine_set(routine_args("set", "Seduta B", "--exercise", "4", "--weight", "24"), editor) == 0

    assert capsys.readouterr().out.strip() == "Seduta B: nothing to change, nothing written."
    assert client.puts == []


def test_run_routine_set_ambiguous_exercise_exits_2(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    args = routine_args("set", "Seduta B", "--exercise", "dumbbell", "--weight", "25")
    assert hevy_cli.run_routine_set(args, editor) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "more than one exercise matches 'dumbbell'" in captured.err
    assert client.puts == []


def test_routine_set_without_a_change_option_exits_2():
    import personal_trainer.cli as cli_module

    with pytest.raises(SystemExit) as caught:
        cli_module.main(["hevy", "routine", "set", "Seduta B", "--exercise", "incline"])
    assert caught.value.code == 2


@pytest.mark.parametrize("reps", ["0", "8-6", "a-b", "6-"])
def test_routine_set_rejects_bad_reps(reps):
    with pytest.raises(SystemExit):
        routine_args("set", "Seduta B", "--exercise", "incline", "--reps", reps)


def test_run_routine_backups_lists_newest_first(tmp_path, capsys):
    editor, _, backups = make_editor(tmp_path)
    editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))
    editor.set("Seduta B", "incline", ExerciseChange(weight_kg=26))

    assert hevy_cli.run_routine_backups(routine_args("backups", "seduta b"), backups, tz=ROME) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["backup_id", "saved_at", "title", "routine_id", "exercises"]
    assert lines[2].split() == ["2", "2026-10-20", "20:30", "Seduta", "B", "ae872352-e3d9-45ef-ab2c-30494e0cfc99", "4"]
    assert lines[3].split()[0] == "1"


def test_run_routine_backups_json_holds_the_whole_routine(tmp_path, capsys):
    editor, _, backups = make_editor(tmp_path)
    editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    assert hevy_cli.run_routine_backups(routine_args("backups", "--json"), backups) == 0

    [row] = json.loads(capsys.readouterr().out)
    assert row["backup_id"] == 1 and row["routine"] == seduta_b()


def test_run_routine_restore_prints_the_diff_and_the_new_backup(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)
    editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    assert hevy_cli.run_routine_restore(routine_args("restore", "1"), editor) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Seduta B, written to Hevy:",
        "  Incline Bench Press (Dumbbell): weight 12/25/25/25 → 12/24/24/22 kg",
        "Backup 2 holds the routine as it was: pt hevy routine restore 2",
    ]


def test_run_routine_restore_unknown_backup_exits_2(tmp_path, capsys):
    editor, _, _ = make_editor(tmp_path)

    assert hevy_cli.run_routine_restore(routine_args("restore", "7"), editor) == 2
    assert "no routine backup with id 7" in capsys.readouterr().err


def test_render_workouts_shows_set_type_rpe_notes_and_description():
    from datetime import datetime
    from personal_trainer.technogym.models import Exercise, WorkSet, WorkoutSession

    s = WorkoutSession(
        datetime(2026, 10, 19, 14, 0), "Seduta B", "Hevy", 40, None,
        [Exercise("Panca", "", "", None, [
            WorkSet(10, 12, None, set_type="warmup"),
            WorkSet(8, 24, None, set_type="normal", rpe=8.5),
            WorkSet(6, 22, None, set_type="failure", rpe=10),
        ], notes="Manubri da 25 non disponibili.")],
        description="Gambe stanche.",
    )
    lines = hevy_cli.render_workouts([s]).splitlines()
    assert lines == [
        "2026-10-19 14:00  Seduta B  40 min  - kcal  volume 444 kg",
        "    description: Gambe stanche.",
        "    Panca []: warmup 10x12kg, 8x24kg @8.5, failure 6x22kg @10",
        "        note: Manubri da 25 non disponibili.",
    ]


def test_workouts_json_has_set_type_rpe_notes_and_description():
    from datetime import datetime
    from personal_trainer.cli.common import to_json
    from personal_trainer.technogym.models import Exercise, WorkSet, WorkoutSession

    s = WorkoutSession(
        datetime(2026, 10, 19, 14, 0), "Seduta B", "Hevy", 40, None,
        [Exercise("Panca", "", "", None, [WorkSet(8, 24, None, set_type="normal", rpe=8.5)], notes="Nota.")],
        description="Gambe stanche.",
    )
    [row] = json.loads(to_json([s]))
    assert row["description"] == "Gambe stanche."
    assert row["exercises"][0]["notes"] == "Nota."
    assert row["exercises"][0]["sets"] == [{"reps": 8, "weight_kg": 24, "duration_s": None, "set_type": "normal", "rpe": 8.5}]


def test_run_routine_set_dry_run_with_no_real_change_says_nothing_to_change(tmp_path, capsys):
    editor, _, _ = make_editor(tmp_path)

    assert hevy_cli.run_routine_set(routine_args("set", "Seduta B", "--exercise", "4", "--weight", "24", "--dry-run"), editor) == 0

    assert capsys.readouterr().out.strip() == "Seduta B: nothing to change, nothing written."


def test_run_routine_set_template_with_distance_prints_the_new_exercise(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    args = routine_args(
        "set", "Seduta B", "--exercise", "4", "--template", "suitcase carry", "--distance", "25",
        "--note", "Busto dritto.", "--dry-run",
    )
    assert hevy_cli.run_routine_set(args, editor) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Seduta B, dry run (nothing written):",
        "  4. Romanian Deadlift (Dumbbell) → Suitcase Carry (Dumbbell)",
        "  Suitcase Carry (Dumbbell): reps 10-12/10-12/10-12 → -/-/-",
        "  Suitcase Carry (Dumbbell): distance -/-/- → 25/25/25 m",
        "  Suitcase Carry (Dumbbell): note 'Schiena neutra.' → 'Busto dritto.'",
    ]
    assert client.puts == []


def test_run_routine_set_template_the_type_cannot_hold_exits_2(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    args = routine_args("set", "Seduta B", "--exercise", "4", "--template", "plank", "--reps", "8-12")
    assert hevy_cli.run_routine_set(args, editor) == 2

    assert "Plank (duration) takes no reps" in capsys.readouterr().err
    assert client.puts == []


def test_routine_set_maps_template_distance_and_duration_into_the_change():
    args = routine_args("set", "Seduta B", "--exercise", "4", "--template", "Plank", "--distance", "25", "--duration", "40")

    assert hevy_cli.exercise_change(args) == ExerciseChange(template="Plank", distance_meters=25, duration_seconds=40)


@pytest.mark.parametrize("option", ["--distance", "--duration"])
@pytest.mark.parametrize("value", ["0", "-5", "abc", "2.5"])
def test_routine_set_rejects_bad_distance_and_duration(option, value):
    with pytest.raises(SystemExit):
        routine_args("set", "Seduta B", "--exercise", "4", option, value)


def test_run_routine_remove_prints_the_diff_and_the_backup_id(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    assert hevy_cli.run_routine_remove(routine_args("remove", "Seduta B", "--exercise", "seated row"), editor) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Seduta B, written to Hevy:",
        "  3. Seated Row (Machine) → (none)",
        "Backup 1 holds the routine as it was: pt hevy routine restore 1",
    ]
    assert len(client.puts) == 1


def test_run_routine_remove_dry_run_writes_nothing(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    args = routine_args("remove", "Seduta B", "--exercise", "2", "--dry-run")
    assert hevy_cli.run_routine_remove(args, editor) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Seduta B, dry run (nothing written):",
        "  2. Incline Bench Press (Dumbbell) → (none)",
    ]
    assert client.puts == []


def test_run_routine_remove_ambiguous_exercise_exits_2(tmp_path, capsys):
    editor, client, _ = make_editor(tmp_path)

    assert hevy_cli.run_routine_remove(routine_args("remove", "Seduta B", "--exercise", "(dumbbell)"), editor) == 2

    assert "more than one exercise matches" in capsys.readouterr().err
    assert client.puts == []


def test_routine_remove_requires_the_exercise():
    with pytest.raises(SystemExit):
        routine_args("remove", "Seduta B")
