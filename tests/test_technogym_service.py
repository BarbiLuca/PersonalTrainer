from datetime import date, datetime, timedelta, timezone

import pytest

from personal_trainer.technogym.models import Exercise, WorkSet, WorkoutSession
from personal_trainer.technogym.service import TechnogymService

TZ = timezone(timedelta(hours=2))


def prop(name, value):
    return {"physicalProperty": name, "value": value}


SESSION_90 = {
    "startedOn": "2026-09-21 13:58:28 +02:00",
    "displayName": "Seduta 2",
    "tpName": "Programma di Luca",
    "displayDurationDoneShort": "29 min",
    "doneSummary": [prop("Calories", 151.0), prop("Move", 271.0)],
    "physicalActivities": [
        {
            "physicalActivityShortName": "Distensioni - panca inclinata",
            "equipmentName": "Manubri",
            "physicalActivityType": "StrengthLoad",
            "displayCaloriesDoneShort": "14 kcal",
            "performedPhysicalActivity": {"data": {"steps": [
                {"data": [prop("IsoReps", 8.0), prop("IsoWeight", 22.5)]},
                {"data": [prop("IsoReps", 8.0), prop("IsoWeight", 22.5)]},
            ]}},
        },
        {
            "physicalActivityName": "Power band: Circonduzioni",
            "equipmentName": "Power band",
            "physicalActivityType": "StrengthNoLoad",
            "displayCaloriesDoneShort": "4 kcal",
            "performedPhysicalActivity": {"data": {"steps": [{"data": [prop("Duration", 30.0)]}]}},
        },
    ],
}


class FakeClient:
    def __init__(self, items, sessions):
        self._items, self._sessions = items, sessions
        self.requested = []

    def get_activity_history(self, start, end):
        return self._items

    def get_workout_session(self, id_cr):
        self.requested.append(id_cr)
        return self._sessions[id_cr]


def test_workout_session_from_api_parses_sets_and_volume():
    session = WorkoutSession.from_api(SESSION_90)
    assert session.started_at == datetime(2026, 9, 21, 13, 58, 28, tzinfo=TZ)
    assert (session.name, session.program, session.duration_min, session.kcal) == ("Seduta 2", "Programma di Luca", 29, 151)
    assert session.exercises[0] == Exercise(
        "Distensioni - panca inclinata", "Manubri", "StrengthLoad", 14,
        [WorkSet(8, 22.5, None), WorkSet(8, 22.5, None)],
    )
    assert session.exercises[1].sets == [WorkSet(None, None, 30)]
    assert session.volume_kg == 360.0


def test_service_skips_garmin_imports_and_sorts_oldest_first():
    older = dict(SESSION_90, startedOn="2026-09-17 10:00:00 +02:00", displayName="Seduta 1")
    client = FakeClient(
        items=[
            {"type": "WorkoutSession", "idCr": 90},
            {"type": "Activity", "name": "Cycling", "thirdParties": "gar"},
            {"type": "WorkoutSession", "idCr": 89},
        ],
        sessions={90: SESSION_90, 89: older},
    )
    sessions = TechnogymService(client).workout_sessions(date(2026, 9, 1), date(2026, 9, 21))
    assert client.requested == [90, 89]
    assert [s.name for s in sessions] == ["Seduta 1", "Seduta 2"]


def test_service_rejects_inverted_range():
    with pytest.raises(ValueError):
        TechnogymService(FakeClient([], {})).workout_sessions(date(2026, 9, 2), date(2026, 9, 1))
