from datetime import date, datetime, timezone

import pytest

from personal_trainer.hevy.service import HevyService
from personal_trainer.technogym.models import Exercise, WorkSet, WorkoutSession


def workout(id_, start, end=None, title="Push day", exercises=None):
    return {
        "id": id_,
        "title": title,
        "start_time": start,
        "end_time": end,
        "exercises": exercises or [],
    }


def exercise(title="Bench press", sets=None):
    return {"title": title, "sets": sets or []}


def a_set(reps=None, weight_kg=None, duration_seconds=None, **extra):
    return {"reps": reps, "weight_kg": weight_kg, "duration_seconds": duration_seconds, **extra}


class FakeClient:
    """Serves ``get_workouts`` from a fixed list of pages."""

    def __init__(self, pages):
        self._pages = pages
        self.calls = []

    def get_workouts(self, page=1, page_size=10):
        self.calls.append((page, page_size))
        return self._pages[page - 1]


def test_workout_sessions_maps_fields_onto_shared_models():
    raw = workout(
        "w1",
        "2026-09-21T16:30:00+00:00",
        "2026-09-21T17:00:00+00:00",
        title="Seduta 2",
        exercises=[exercise("Bench press", sets=[a_set(reps=8, weight_kg=17.5), a_set(reps=8, weight_kg=17.5, type="warmup")])],
    )
    client = FakeClient([{"page": 1, "page_count": 1, "workouts": [raw]}])
    sessions = HevyService(client).workout_sessions(date(2026, 9, 20), date(2026, 9, 22))
    assert sessions == [
        WorkoutSession(
            started_at=datetime(2026, 9, 21, 16, 30, 0, tzinfo=timezone.utc),
            name="Seduta 2",
            program="Hevy",
            duration_min=30,
            kcal=None,
            exercises=[
                Exercise(
                    "Bench press", "", "", None,
                    [WorkSet(8, 17.5, None), WorkSet(8, 17.5, None, set_type="warmup")],
                )
            ],
        )
    ]


def test_workout_sessions_duration_none_without_end_time():
    raw = workout("w1", "2026-09-21T16:30:00+00:00", end=None)
    client = FakeClient([{"page": 1, "page_count": 1, "workouts": [raw]}])
    sessions = HevyService(client).workout_sessions(date(2026, 9, 21), date(2026, 9, 21))
    assert sessions[0].duration_min is None


def test_workout_sessions_skips_newer_and_stops_on_older_across_pages():
    newer = workout("too-new", "2026-09-25T10:00:00+00:00", "2026-09-25T10:30:00+00:00")
    in_range = workout("in-range", "2026-09-20T10:00:00+00:00", "2026-09-20T10:30:00+00:00")
    older = workout("too-old", "2026-09-01T10:00:00+00:00", "2026-09-01T10:30:00+00:00")
    client = FakeClient(
        [
            {"page": 1, "page_count": 2, "workouts": [newer, in_range]},
            {"page": 2, "page_count": 2, "workouts": [older]},
        ]
    )
    sessions = HevyService(client).workout_sessions(date(2026, 9, 10), date(2026, 9, 21))
    assert [s.name for s in sessions] == ["Push day"]
    assert client.calls == [(1, 10), (2, 10)]


def test_workout_sessions_stops_on_empty_page():
    client = FakeClient([{"page": 1, "page_count": 5, "workouts": []}])
    sessions = HevyService(client).workout_sessions(date(2026, 9, 1), date(2026, 9, 21))
    assert sessions == []
    assert client.calls == [(1, 10)]


def test_workout_sessions_sorted_oldest_first():
    a = workout("a", "2026-09-15T10:00:00+00:00", title="A")
    b = workout("b", "2026-09-20T10:00:00+00:00", title="B")
    client = FakeClient([{"page": 1, "page_count": 1, "workouts": [b, a]}])
    sessions = HevyService(client).workout_sessions(date(2026, 9, 1), date(2026, 9, 21))
    assert [s.name for s in sessions] == ["A", "B"]


def test_service_rejects_inverted_range():
    with pytest.raises(ValueError):
        HevyService(FakeClient([])).workout_sessions(date(2026, 9, 2), date(2026, 9, 1))


class FakeTemplatesClient:
    def __init__(self, pages):
        self._pages = pages
        self.calls = []

    def get_exercise_templates(self, page=1, page_size=100):
        self.calls.append((page, page_size))
        return self._pages[page - 1]


def test_all_exercise_templates_pages_through_catalog():
    client = FakeTemplatesClient(
        [
            {"page": 1, "page_count": 2, "exercise_templates": [{"id": "t1"}]},
            {"page": 2, "page_count": 2, "exercise_templates": [{"id": "t2"}]},
        ]
    )
    templates = HevyService(client).all_exercise_templates()
    assert [t["id"] for t in templates] == ["t1", "t2"]
    assert client.calls == [(1, 100), (2, 100)]


class FakeRoutinesClient:
    def __init__(self, pages):
        self._pages = pages
        self.calls = []

    def get_routines(self, page=1, page_size=10):
        self.calls.append((page, page_size))
        return self._pages[page - 1]


def test_routines_pages_through_all_routines():
    client = FakeRoutinesClient(
        [
            {"page": 1, "page_count": 2, "routines": [{"id": "r1"}]},
            {"page": 2, "page_count": 2, "routines": [{"id": "r2"}]},
        ]
    )
    routines = HevyService(client).routines()
    assert [r["id"] for r in routines] == ["r1", "r2"]
    assert client.calls == [(1, 10), (2, 10)]


def test_workout_sessions_keep_set_type_rpe_exercise_notes_and_description():
    raw = workout(
        "w1",
        "2026-10-19T12:00:00+00:00",
        "2026-10-19T12:40:00+00:00",
        title="Seduta B",
        exercises=[
            {
                "title": "Incline Bench Press (Dumbbell)",
                "notes": "Manubri da 25 non disponibili.",
                "sets": [
                    a_set(reps=10, weight_kg=12, type="warmup", rpe=None),
                    a_set(reps=8, weight_kg=24, type="normal", rpe=8.5),
                    a_set(reps=6, weight_kg=22, type="failure", rpe=10),
                ],
            },
            exercise("Seated Row (Machine)", sets=[a_set(reps=8, weight_kg=70)]),
        ],
    )
    raw["description"] = "Gambe stanche dalla bici."
    client = FakeClient([{"page": 1, "page_count": 1, "workouts": [raw]}])

    [session] = HevyService(client).workout_sessions(date(2026, 10, 19), date(2026, 10, 19))

    assert session.description == "Gambe stanche dalla bici."
    bench, row = session.exercises
    assert bench.notes == "Manubri da 25 non disponibili."
    assert bench.sets == [
        WorkSet(10, 12, None, set_type="warmup", rpe=None),
        WorkSet(8, 24, None, set_type="normal", rpe=8.5),
        WorkSet(6, 22, None, set_type="failure", rpe=10),
    ]
    assert row.notes is None
    assert row.sets == [WorkSet(8, 70, None)]


def test_workout_sessions_empty_description_is_none():
    raw = workout("w1", "2026-10-19T12:00:00+00:00")
    raw["description"] = ""
    client = FakeClient([{"page": 1, "page_count": 1, "workouts": [raw]}])

    [session] = HevyService(client).workout_sessions(date(2026, 10, 19), date(2026, 10, 19))

    assert session.description is None
