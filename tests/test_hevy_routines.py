import copy
from datetime import datetime, timezone

import pytest

from personal_trainer.hevy.backups import BackupNotFoundError, RoutineBackupRepository
from personal_trainer.hevy.routines import (
    ExerciseChange,
    ExerciseNotFoundError,
    RoutineEditor,
    RoutineNotFoundError,
    UnknownRoutineFieldError,
    put_payload,
)

NOW = datetime(2026, 10, 20, 18, 30, tzinfo=timezone.utc)
ROUTINE_ID = "ae872352-e3d9-45ef-ab2c-30494e0cfc99"


def a_set(index, type_="normal", weight_kg=None, reps=None, rep_range=None):
    s = {
        "index": index,
        "type": type_,
        "weight_kg": weight_kg,
        "reps": reps,
        "distance_meters": None,
        "duration_seconds": None,
        "custom_metric": None,
    }
    if rep_range is not None:
        s["rep_range"] = {"start": rep_range[0], "end": rep_range[1]}
    return s


def seduta_b():
    """A routine shaped like the live GET of "Seduta B" (2026-10-20), with a superset added."""
    return {
        "id": ROUTINE_ID,
        "title": "Seduta B",
        "folder_id": None,
        "updated_at": "2026-10-19T13:15:58.250Z",
        "created_at": "2026-09-22T18:44:47.822Z",
        "exercises": [
            {
                "index": 0,
                "title": "Band Pullaparts",
                "notes": "Riscaldamento con power band.",
                "exercise_template_id": "E8D86EE8",
                "superset_id": None,
                "sets": [a_set(0, "warmup", reps=20)],
                "rest_seconds": 30,
            },
            {
                "index": 1,
                "title": "Incline Bench Press (Dumbbell)",
                "notes": "Carico per manubrio. +2 kg a 3x8.",
                "exercise_template_id": "07B38369",
                "superset_id": None,
                "sets": [
                    a_set(0, "warmup", weight_kg=12, reps=10),
                    a_set(1, weight_kg=24, rep_range=(6, 8)),
                    a_set(2, weight_kg=24, rep_range=(6, 8)),
                    a_set(3, weight_kg=22, rep_range=(6, 8)),
                ],
                "rest_seconds": 120,
            },
            {
                "index": 2,
                "title": "Seated Row (Machine)",
                "notes": "Low Row Biostrength.",
                "exercise_template_id": "1DF4A847",
                "superset_id": 1,
                "sets": [a_set(i, weight_kg=w, rep_range=(6, 8)) for i, w in enumerate((66, 68, 70))],
                "rest_seconds": 90,
            },
            {
                "index": 3,
                "title": "Romanian Deadlift (Dumbbell)",
                "notes": "Schiena neutra.",
                "exercise_template_id": "72CFFAD5",
                "superset_id": 1,
                "sets": [a_set(i, weight_kg=24, rep_range=(10, 12)) for i in range(3)],
                "rest_seconds": 60,
            },
        ],
    }


class FakeRoutineClient:
    """Hevy client holding one routine: GET serves it, PUT stores the payload and answers like Hevy."""

    def __init__(self, routine):
        self.routine = routine
        self.puts = []

    def get_routines(self, page=1, page_size=10):
        return {"page": 1, "page_count": 1, "routines": [copy.deepcopy(self.routine)]}

    def get_routine(self, routine_id):
        assert routine_id == self.routine["id"]
        return {"routine": copy.deepcopy(self.routine)}

    def update_routine(self, routine_id, payload):
        self.puts.append((routine_id, copy.deepcopy(payload)))
        body = payload["routine"]
        stored = {**self.routine, "title": body["title"], "exercises": []}
        for i, (old, new) in enumerate(zip(self.routine["exercises"], body["exercises"])):
            sets = [{"index": j, **s} for j, s in enumerate(new["sets"])]
            stored["exercises"].append({"index": i, "title": old["title"], **new, "sets": sets})
        self.routine = stored
        # Hevy wraps the updated routine in a one-item list.
        return {"routine": [copy.deepcopy(stored)]}


def make_editor(tmp_path, routine=None):
    client = FakeRoutineClient(routine or seduta_b())
    backups = RoutineBackupRepository(tmp_path / "pt.db")
    return RoutineEditor(client, backups, now=lambda: NOW), client, backups


def put_exercises(client):
    return client.puts[-1][1]["routine"]["exercises"]


def test_set_changes_only_the_named_exercise_and_keeps_every_other_field(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "incline bench", ExerciseChange(weight_kg=25))

    assert len(client.puts) == 1
    routine_id, payload = client.puts[0]
    assert routine_id == ROUTINE_ID
    # Written by hand from seduta_b(): the PUT fields only, index/title/id/dates left out.
    assert payload == {
        "routine": {
            "title": "Seduta B",
            "folder_id": None,
            "exercises": [
                {
                    "exercise_template_id": "E8D86EE8",
                    "superset_id": None,
                    "rest_seconds": 30,
                    "notes": "Riscaldamento con power band.",
                    "sets": [
                        {"type": "warmup", "weight_kg": None, "reps": 20, "distance_meters": None,
                         "duration_seconds": None, "custom_metric": None},
                    ],
                },
                {
                    "exercise_template_id": "07B38369",
                    "superset_id": None,
                    "rest_seconds": 120,
                    "notes": "Carico per manubrio. +2 kg a 3x8.",
                    "sets": [
                        # The warm-up set keeps its load.
                        {"type": "warmup", "weight_kg": 12, "reps": 10, "distance_meters": None,
                         "duration_seconds": None, "custom_metric": None},
                        *[
                            {"type": "normal", "weight_kg": 25, "reps": None, "distance_meters": None,
                             "duration_seconds": None, "custom_metric": None, "rep_range": {"start": 6, "end": 8}}
                            for _ in range(3)
                        ],
                    ],
                },
                {
                    "exercise_template_id": "1DF4A847",
                    "superset_id": 1,
                    "rest_seconds": 90,
                    "notes": "Low Row Biostrength.",
                    "sets": [
                        {"type": "normal", "weight_kg": w, "reps": None, "distance_meters": None,
                         "duration_seconds": None, "custom_metric": None, "rep_range": {"start": 6, "end": 8}}
                        for w in (66, 68, 70)
                    ],
                },
                {
                    "exercise_template_id": "72CFFAD5",
                    "superset_id": 1,
                    "rest_seconds": 60,
                    "notes": "Schiena neutra.",
                    "sets": [
                        {"type": "normal", "weight_kg": 24, "reps": None, "distance_meters": None,
                         "duration_seconds": None, "custom_metric": None, "rep_range": {"start": 10, "end": 12}}
                        for _ in range(3)
                    ],
                },
            ],
        }
    }


def test_set_backs_up_the_routine_as_it_was_and_reports_the_diff(tmp_path):
    editor, _, backups = make_editor(tmp_path)

    edit = editor.set("seduta b", "Incline Bench", ExerciseChange(weight_kg=25, notes="Carico per manubrio. +2 kg a 3x8. Nuova frase."))

    assert edit.changes == [
        "Incline Bench Press (Dumbbell): weight 12/24/24/22 → 12/25/25/25 kg",
        "Incline Bench Press (Dumbbell): note 'Carico per manubrio. +2 kg a 3x8.' → "
        "'Carico per manubrio. +2 kg a 3x8. Nuova frase.'",
    ]
    saved = backups.get(edit.backup_id)
    assert saved.routine == seduta_b()
    assert saved.saved_at == NOW
    assert (saved.routine_id, saved.title) == (ROUTINE_ID, "Seduta B")


def test_set_dry_run_reports_the_diff_without_backup_or_put(tmp_path):
    editor, client, backups = make_editor(tmp_path)

    edit = editor.set("Seduta B", "seated row", ExerciseChange(weight_kg=70), dry_run=True)

    assert edit.changes == ["Seated Row (Machine): weight 66/68/70 → 70/70/70 kg"]
    assert edit.backup_id is None
    assert client.puts == []
    assert backups.list() == []


def test_set_with_no_real_change_writes_nothing(tmp_path):
    editor, client, backups = make_editor(tmp_path)

    edit = editor.set("Seduta B", "romanian", ExerciseChange(weight_kg=24))

    assert edit.changes == []
    assert client.puts == []
    assert backups.list() == []


def test_set_rep_range_replaces_reps_on_working_sets_only(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    edit = editor.set("Seduta B", "incline", ExerciseChange(rep_range=(8, 10)))

    assert edit.changes == ["Incline Bench Press (Dumbbell): reps 10/6-8/6-8/6-8 → 10/8-10/8-10/8-10"]
    warmup, *working = put_exercises(client)[1]["sets"]
    assert "rep_range" not in warmup and warmup["reps"] == 10
    assert all(s["rep_range"] == {"start": 8, "end": 10} and s["reps"] is None for s in working)


def test_set_rep_count_drops_the_rep_range(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "4", ExerciseChange(reps=12))

    assert all("rep_range" not in s and s["reps"] == 12 for s in put_exercises(client)[3]["sets"])


def test_set_refuses_a_field_unknown_to_pt_and_writes_nothing(tmp_path):
    routine = seduta_b()
    routine["exercises"][2]["sets"][0]["tempo"] = "3-1-1"
    editor, client, backups = make_editor(tmp_path, routine)

    with pytest.raises(UnknownRoutineFieldError, match="exercise 3, set 1 holds field\\(s\\) tempo"):
        editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    assert client.puts == []
    assert backups.list() == []


@pytest.mark.parametrize(
    ("name", "problem"),
    [("squat", "no exercise matches 'squat'"), ("(dumbbell)", "more than one exercise matches"), ("9", "no exercise at position 9")],
)
def test_set_names_the_exercises_when_the_name_does_not_pick_one(tmp_path, name, problem):
    editor, client, _ = make_editor(tmp_path)

    with pytest.raises(ExerciseNotFoundError) as caught:
        editor.set("Seduta B", name, ExerciseChange(weight_kg=25))

    assert problem in str(caught.value)
    assert "2. Incline Bench Press (Dumbbell)" in str(caught.value)
    assert client.puts == []


def test_set_unknown_routine_lists_the_titles(tmp_path):
    editor, _, _ = make_editor(tmp_path)

    with pytest.raises(RoutineNotFoundError, match="routines: 'Seduta B'"):
        editor.set("Seduta C", "incline", ExerciseChange(weight_kg=25))


def test_restore_puts_the_backup_back_after_backing_up_the_current_routine(tmp_path):
    editor, client, backups = make_editor(tmp_path)
    first = editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))
    changed = copy.deepcopy(client.routine)

    edit = editor.restore(first.backup_id)

    assert edit.changes == ["Incline Bench Press (Dumbbell): weight 12/25/25/25 → 12/24/24/22 kg"]
    assert client.puts[-1] == (ROUTINE_ID, put_payload(seduta_b()))
    assert backups.get(edit.backup_id).routine == changed
    assert [b.backup_id for b in backups.list("Seduta B")] == [edit.backup_id, first.backup_id]


def test_restore_dry_run_writes_nothing(tmp_path):
    editor, client, backups = make_editor(tmp_path)
    first = editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    edit = editor.restore(first.backup_id, dry_run=True)

    assert edit.changes == ["Incline Bench Press (Dumbbell): weight 12/25/25/25 → 12/24/24/22 kg"]
    assert edit.backup_id is None
    assert len(client.puts) == 1
    assert len(backups.list()) == 1


def test_restore_unknown_backup_raises(tmp_path):
    editor, _, _ = make_editor(tmp_path)

    with pytest.raises(BackupNotFoundError):
        editor.restore(99)


def test_set_reports_the_write_when_hevy_answers_with_a_field_unknown_to_pt(tmp_path):
    editor, client, backups = make_editor(tmp_path)
    put = client.update_routine

    def answer_with_new_field(routine_id, payload):
        answer = put(routine_id, payload)
        answer["routine"][0]["exercises"][1]["sets"][1]["tempo"] = "3-1-1"
        return answer

    client.update_routine = answer_with_new_field

    edit = editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    assert edit.changes == ["Incline Bench Press (Dumbbell): weight 12/24/24/22 → 12/25/25/25 kg"]
    assert edit.backup_id == backups.list()[0].backup_id


def test_set_reads_the_routine_again_when_the_put_answer_has_no_routine(tmp_path):
    editor, client, _ = make_editor(tmp_path)
    put = client.update_routine
    client.update_routine = lambda routine_id, payload: put(routine_id, payload) and {}

    edit = editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    assert edit.changes == ["Incline Bench Press (Dumbbell): weight 12/24/24/22 → 12/25/25/25 kg"]
    assert edit.backup_id is not None


def test_set_leaves_drop_sets_at_their_load(tmp_path):
    routine = seduta_b()
    routine["exercises"][2]["sets"].append(a_set(3, "dropset", weight_kg=50, reps=10))
    editor, client, _ = make_editor(tmp_path, routine)

    editor.set("Seduta B", "seated row", ExerciseChange(weight_kg=72, reps=8))

    *working, drop = put_exercises(client)[2]["sets"]
    assert [(s["weight_kg"], s["reps"]) for s in working] == [(72, 8)] * 3
    assert (drop["weight_kg"], drop["reps"]) == (50, 10)


def test_routine_with_a_title_shared_by_two_routines_raises(tmp_path):
    editor, client, _ = make_editor(tmp_path)
    twin = {**seduta_b(), "id": "another-id"}
    client.get_routines = lambda page=1, page_size=10: {"page": 1, "page_count": 1, "routines": [seduta_b(), twin]}

    with pytest.raises(RoutineNotFoundError, match="2 routines are titled 'Seduta B'"):
        editor.routine("Seduta B")
