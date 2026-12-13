import copy
import re
from datetime import datetime, timezone

import pytest

from personal_trainer.hevy.backups import BackupNotFoundError, RoutineBackupRepository
from personal_trainer.hevy.routines import (
    ExerciseChange,
    ExerciseNotFoundError,
    PinnedNotesMismatchError,
    RoutineEditor,
    RoutineEditError,
    RoutineNotFoundError,
    TemplateNotFoundError,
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


# A slice of the Hevy catalogue (ids, titles and types as the live API gave them on 2026-11-07),
# plus the templates of seduta_b() and one type pt does not handle.
TEMPLATES = [
    {"id": "E8D86EE8", "title": "Band Pullaparts", "type": "reps_only"},
    {"id": "07B38369", "title": "Incline Bench Press (Dumbbell)", "type": "weight_reps"},
    {"id": "1DF4A847", "title": "Seated Row (Machine)", "type": "weight_reps"},
    {"id": "72CFFAD5", "title": "Romanian Deadlift (Dumbbell)", "type": "weight_reps"},
    {"id": "392887AA", "title": "Push Up", "type": "reps_only"},
    {"id": "39C99849", "title": "Incline Push Ups", "type": "reps_only"},
    {"id": "F1E57334", "title": "Dumbbell Row", "type": "weight_reps"},
    {"id": "7593855D", "title": "Suitcase Carry (Dumbbell)", "type": "short_distance_weight"},
    {"id": "C6C9B8A0", "title": "Plank", "type": "duration"},
    {"id": "FL00R5D0", "title": "Stair Machine (Floors)", "type": "floors_duration"},
]


class FakeRoutineClient:
    """Hevy client holding one routine: GET serves it, PUT stores the payload and answers like Hevy."""

    def __init__(self, routine, pinned_notes=False):
        """
        @param pinned_notes: Answer like Hevy since 2026-12: every exercise carries ``pinned_notes``,
            rebuilt from its ``notes`` at each PUT.
        """
        self.routine = routine
        self.puts = []
        self.template_reads = 0
        self.pinned_notes = pinned_notes

    def get_exercise_templates(self, page=1, page_size=100):
        self.template_reads += 1
        return {"page": 1, "page_count": 1, "exercise_templates": copy.deepcopy(TEMPLATES)}

    def get_routines(self, page=1, page_size=10):
        return {"page": 1, "page_count": 1, "routines": [copy.deepcopy(self.routine)]}

    def get_routine(self, routine_id):
        assert routine_id == self.routine["id"]
        return {"routine": copy.deepcopy(self.routine)}

    def update_routine(self, routine_id, payload):
        self.puts.append((routine_id, copy.deepcopy(payload)))
        body = payload["routine"]
        stored = {**self.routine, "title": body["title"], "exercises": []}
        titles = {t["id"]: t["title"] for t in TEMPLATES}
        titles.update({e["exercise_template_id"]: e["title"] for e in self.routine["exercises"]})
        for i, new in enumerate(body["exercises"]):
            sets = [{"index": j, **s} for j, s in enumerate(new["sets"])]
            exercise = {"index": i, "title": titles[new["exercise_template_id"]], **new, "sets": sets}
            if self.pinned_notes:
                exercise["pinned_notes"] = pinned(new.get("notes"))
            stored["exercises"].append(exercise)
        self.routine = stored
        # Hevy wraps the updated routine in a one-item list.
        return {"routine": [copy.deepcopy(stored)]}


def pinned(note):
    """The ``pinned_notes`` Hevy builds from an exercise note (live GET, 2026-12-13)."""
    if not note:
        return []
    return [{"id": "0d2d2e1d-d149-434a-8e2e-e4bf9a0fdad4", "content": note, "created_at": "2026-12-04T09:31:50.238Z"}]


def with_pinned_notes(routine):
    """The routine as Hevy's GET gives it since 2026-12: each exercise also has its note as ``pinned_notes``."""
    for exercise in routine["exercises"]:
        exercise["pinned_notes"] = pinned(exercise.get("notes"))
    return routine


def make_editor(tmp_path, routine=None, pinned_notes=False):
    client = FakeRoutineClient(routine or seduta_b(), pinned_notes=pinned_notes)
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


# --- --template: replace an exercise with another of the catalogue ----------------------------


def test_set_template_swaps_the_exercise_and_keeps_position_rest_superset_and_sets(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "seated row", ExerciseChange(template="Dumbbell Row"))

    before = put_payload(seduta_b())["routine"]["exercises"]
    after = put_exercises(client)
    assert after[2] == {**before[2], "exercise_template_id": "F1E57334", "notes": None}
    assert [after[i] for i in (0, 1, 3)] == [before[i] for i in (0, 1, 3)]


def test_set_template_clears_the_set_values_the_new_type_does_not_take(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "incline bench", ExerciseChange(template="incline push ups"))

    warmup, *working = put_exercises(client)[1]["sets"]
    # reps_only: no load, the warm-up keeps its count, the working sets their range.
    assert (warmup["type"], warmup["weight_kg"], warmup["reps"]) == ("warmup", None, 10)
    assert all(s["weight_kg"] is None and s["rep_range"] == {"start": 6, "end": 8} for s in working)


def test_set_template_to_a_distance_type_takes_load_and_distance_not_reps(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "romanian", ExerciseChange(template="suitcase carry", weight_kg=20, distance_meters=25))

    sets = put_exercises(client)[3]["sets"]
    assert sets == [
        {"type": "normal", "weight_kg": 20, "reps": None, "distance_meters": 25, "duration_seconds": None,
         "custom_metric": None}
        for _ in range(3)
    ]


def test_set_template_keeps_the_note_given_with_it(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "seated row", ExerciseChange(template="F1E57334", notes="Mano sulla sedia."))

    assert put_exercises(client)[2]["notes"] == "Mano sulla sedia."


def test_set_template_dry_run_shows_the_new_exercise_and_its_sets(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    edit = editor.set(
        "Seduta B", "romanian", ExerciseChange(template="suitcase carry", weight_kg=20, distance_meters=25), dry_run=True
    )

    assert edit.changes == [
        "4. Romanian Deadlift (Dumbbell) → Suitcase Carry (Dumbbell)",
        "Suitcase Carry (Dumbbell): weight 24/24/24 → 20/20/20 kg",
        "Suitcase Carry (Dumbbell): reps 10-12/10-12/10-12 → -/-/-",
        "Suitcase Carry (Dumbbell): distance -/-/- → 25/25/25 m",
        "Suitcase Carry (Dumbbell): note 'Schiena neutra.' → None",
    ]
    assert client.puts == []


def test_set_template_reports_the_written_exercise_from_hevys_answer(tmp_path):
    editor, _, _ = make_editor(tmp_path)

    edit = editor.set("Seduta B", "seated row", ExerciseChange(template="dumbbell row", notes="Low Row Biostrength."))

    assert edit.changes == ["3. Seated Row (Machine) → Dumbbell Row"]
    assert edit.backup_id is not None


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (ExerciseChange(template="plank", rep_range=(8, 12)), "Plank (duration) takes no reps"),
        (ExerciseChange(template="incline push ups", weight_kg=10), "Incline Push Ups (reps_only) takes no weight"),
        (ExerciseChange(template="dumbbell row", distance_meters=25), "Dumbbell Row (weight_reps) takes no distance"),
        (ExerciseChange(template="dumbbell row", duration_seconds=30), "Dumbbell Row (weight_reps) takes no duration"),
        (ExerciseChange(template="stair machine"), "type floors_duration of Stair Machine (Floors) is not handled by pt"),
    ],
)
def test_set_template_refuses_what_the_new_type_cannot_hold_and_writes_nothing(tmp_path, change, problem):
    editor, client, backups = make_editor(tmp_path)

    with pytest.raises(RoutineEditError, match=re.escape(problem)):
        editor.set("Seduta B", "seated row", change)

    assert client.puts == []
    assert backups.list() == []


@pytest.mark.parametrize(
    ("name", "problem"),
    [
        ("burpee", "no exercise template matches 'burpee'"),
        ("push", "more than one exercise template matches 'push': Incline Push Ups; Push Up"),
    ],
)
def test_set_template_that_does_not_pick_one_raises_and_writes_nothing(tmp_path, name, problem):
    editor, client, _ = make_editor(tmp_path)

    with pytest.raises(TemplateNotFoundError, match=re.escape(problem)):
        editor.set("Seduta B", "seated row", ExerciseChange(template=name))

    assert client.puts == []


def test_set_template_prefers_the_exact_title_over_a_longer_one(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "seated row", ExerciseChange(template="push up"))

    assert put_exercises(client)[2]["exercise_template_id"] == "392887AA"


def test_set_without_template_does_not_read_the_catalogue(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    assert client.template_reads == 0


def test_set_distance_and_duration_apply_to_the_working_sets(tmp_path):
    editor, client, _ = make_editor(tmp_path)

    editor.set("Seduta B", "romanian", ExerciseChange(distance_meters=30, duration_seconds=40))

    assert all(
        (s["distance_meters"], s["duration_seconds"]) == (30, 40) for s in put_exercises(client)[3]["sets"]
    )


def test_restore_puts_a_replaced_exercise_back(tmp_path):
    editor, client, _ = make_editor(tmp_path)
    first = editor.set("Seduta B", "romanian", ExerciseChange(template="suitcase carry", distance_meters=25))

    edit = editor.restore(first.backup_id)

    assert edit.changes[0] == "4. Suitcase Carry (Dumbbell) → Romanian Deadlift (Dumbbell)"
    assert client.puts[-1] == (ROUTINE_ID, put_payload(seduta_b()))


# --- pinned_notes (Hevy, 2026-12) ----------------------------------------------------------


def test_set_writes_a_routine_whose_pinned_notes_mirror_its_notes(tmp_path):
    editor, client, _ = make_editor(tmp_path, with_pinned_notes(seduta_b()), pinned_notes=True)

    edit = editor.set("Seduta B", "incline bench", ExerciseChange(weight_kg=25))

    # pinned_notes is rebuilt by Hevy from notes: the PUT carries notes only.
    assert all("pinned_notes" not in e for e in put_exercises(client))
    assert [e["notes"] for e in put_exercises(client)] == [e["notes"] for e in seduta_b()["exercises"]]
    assert edit.changes == ["Incline Bench Press (Dumbbell): weight 12/24/24/22 → 12/25/25/25 kg"]


def test_set_note_on_an_exercise_with_pinned_notes_writes_the_new_note(tmp_path):
    editor, client, _ = make_editor(tmp_path, with_pinned_notes(seduta_b()), pinned_notes=True)

    editor.set("Seduta B", "incline bench", ExerciseChange(notes="Nuova nota."))

    assert put_exercises(client)[1]["notes"] == "Nuova nota."
    assert [p["content"] for p in client.routine["exercises"][1]["pinned_notes"]] == ["Nuova nota."]


@pytest.mark.parametrize(
    "pinned_notes",
    [pinned("Nota cambiata nell'app."), [], pinned("Carico per manubrio. +2 kg a 3x8.") * 2],
)
def test_set_refuses_pinned_notes_that_differ_from_the_note_and_writes_nothing(tmp_path, pinned_notes):
    routine = with_pinned_notes(seduta_b())
    routine["exercises"][1]["pinned_notes"] = pinned_notes
    editor, client, backups = make_editor(tmp_path, routine, pinned_notes=True)

    with pytest.raises(PinnedNotesMismatchError, match="exercise 2 \\(Incline Bench Press \\(Dumbbell\\)\\)"):
        editor.set("Seduta B", "romanian", ExerciseChange(weight_kg=25))

    assert client.puts == []
    assert backups.list() == []


def test_restore_writes_a_backup_that_holds_pinned_notes(tmp_path):
    editor, client, _ = make_editor(tmp_path, with_pinned_notes(seduta_b()), pinned_notes=True)
    first = editor.set("Seduta B", "incline", ExerciseChange(weight_kg=25))

    edit = editor.restore(first.backup_id)

    assert edit.changes == ["Incline Bench Press (Dumbbell): weight 12/25/25/25 → 12/24/24/22 kg"]
    assert client.puts[-1] == (ROUTINE_ID, put_payload(seduta_b()))


# --- remove ----------------------------------------------------------------------------------


def test_remove_drops_the_exercise_and_keeps_every_other_one(tmp_path):
    editor, client, backups = make_editor(tmp_path)

    edit = editor.remove("Seduta B", "seated row")

    before = put_payload(seduta_b())["routine"]["exercises"]
    assert put_exercises(client) == [before[0], before[1], before[3]]
    assert edit.changes == ["3. Seated Row (Machine) → (none)"]
    assert backups.get(edit.backup_id).routine == seduta_b()


def test_remove_by_position_reports_only_the_removed_exercise(tmp_path):
    editor, _, _ = make_editor(tmp_path)

    edit = editor.remove("Seduta B", "2", dry_run=True)

    # Exercises after it shift up a position, but they are the same exercises: no line for them.
    assert edit.changes == ["2. Incline Bench Press (Dumbbell) → (none)"]


def test_remove_dry_run_writes_nothing(tmp_path):
    editor, client, backups = make_editor(tmp_path)

    edit = editor.remove("Seduta B", "romanian", dry_run=True)

    assert edit.changes == ["4. Romanian Deadlift (Dumbbell) → (none)"]
    assert edit.backup_id is None
    assert client.puts == []
    assert backups.list() == []


def test_remove_refuses_the_only_exercise_of_a_routine(tmp_path):
    routine = seduta_b()
    routine["exercises"] = routine["exercises"][:1]
    editor, client, _ = make_editor(tmp_path, routine)

    with pytest.raises(RoutineEditError, match="only exercise"):
        editor.remove("Seduta B", "band")

    assert client.puts == []


def test_remove_refuses_pinned_notes_that_differ_from_the_note(tmp_path):
    routine = with_pinned_notes(seduta_b())
    routine["exercises"][0]["pinned_notes"] = pinned("Cambiata nell'app.")
    editor, client, _ = make_editor(tmp_path, routine, pinned_notes=True)

    with pytest.raises(PinnedNotesMismatchError):
        editor.remove("Seduta B", "romanian")

    assert client.puts == []


def test_restore_puts_a_removed_exercise_back(tmp_path):
    editor, client, _ = make_editor(tmp_path)
    first = editor.remove("Seduta B", "incline")

    edit = editor.restore(first.backup_id)

    assert edit.changes == ["2. (none) → Incline Bench Press (Dumbbell)"]
    assert client.puts[-1] == (ROUTINE_ID, put_payload(seduta_b()))


def test_set_note_overwrites_a_pinned_note_changed_in_the_app(tmp_path):
    routine = with_pinned_notes(seduta_b())
    routine["exercises"][1]["pinned_notes"] = pinned("Nota cambiata nell'app.")
    editor, client, _ = make_editor(tmp_path, routine, pinned_notes=True)

    editor.set("Seduta B", "incline", ExerciseChange(notes="Nota cambiata nell'app."))

    assert put_exercises(client)[1]["notes"] == "Nota cambiata nell'app."


def test_remove_takes_out_an_exercise_whose_pinned_note_was_changed_in_the_app(tmp_path):
    routine = with_pinned_notes(seduta_b())
    routine["exercises"][1]["pinned_notes"] = pinned("Nota cambiata nell'app.")
    editor, client, _ = make_editor(tmp_path, routine, pinned_notes=True)

    editor.remove("Seduta B", "incline")

    assert len(put_exercises(client)) == 3
