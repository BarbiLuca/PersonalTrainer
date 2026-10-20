"""Business-level access to Hevy gym sessions and, thinly, routines and the exercise catalogue.

Reuses the ``WorkoutSession`` / ``Exercise`` / ``WorkSet`` dataclasses defined
in ``personal_trainer.technogym.models``: their fields are source-agnostic (only the
``from_api`` classmethods on those dataclasses are Technogym-shaped, and this
module does not use them). Moving the dataclasses to a shared module was left
for a follow-up rather than done here; see the implementation report.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from personal_trainer.hevy.client import HevyClient
from personal_trainer.technogym.models import Exercise, WorkSet, WorkoutSession

PROGRAM_NAME = "Hevy"
WORKOUTS_PAGE_SIZE = 10
TEMPLATES_PAGE_SIZE = 100
ROUTINES_PAGE_SIZE = 10
MAX_PAGES = 50


class HevyService:
    """Turns raw Hevy client responses into ``WorkoutSession`` models."""

    def __init__(self, client: HevyClient) -> None:
        """
        @param client: Hevy client.
        """
        self._client = client

    def workout_sessions(self, start: date, end: date) -> list[WorkoutSession]:
        """Gym sessions in the range, oldest first, with exercises and sets.

        Hevy paginates newest-first with a fixed page size, so pages are
        walked (unlike ``TechnogymClient``, which follows its own pager)
        until a page contains a workout older than ``start`` or pages run
        out. Hevy timestamps are UTC (``...Z``/``+00:00``); they are kept as
        aware UTC datetimes rather than converted to local time, so the date
        window is also compared in UTC.

        @param start: First day (UTC).
        @param end: Last day (UTC).
        @return: Parsed sessions.
        @throws ValueError: If ``start`` is after ``end``.
        """
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        matched: list[dict[str, Any]] = []
        page = 1
        while page <= MAX_PAGES:
            body = self._client.get_workouts(page=page, page_size=WORKOUTS_PAGE_SIZE)
            items = body.get("workouts") or []
            if not items:
                break
            matched.extend(w for w in items if start <= _started_on(w) <= end)
            reached_start = any(_started_on(w) < start for w in items)
            page_count = body.get("page_count") or page
            if reached_start or page >= page_count:
                break
            page += 1
        sessions = sorted((_to_workout_session(w) for w in matched), key=lambda s: s.started_at)
        return sessions

    def all_exercise_templates(self) -> list[dict[str, Any]]:
        """The full exercise catalogue (built-in and custom), all pages merged.

        @return: Raw exercise template objects.
        """
        templates: list[dict[str, Any]] = []
        page = 1
        while page <= MAX_PAGES:
            body = self._client.get_exercise_templates(page=page, page_size=TEMPLATES_PAGE_SIZE)
            items = body.get("exercise_templates") or []
            templates.extend(items)
            page_count = body.get("page_count") or page
            if not items or page >= page_count:
                break
            page += 1
        return templates

    def routines(self) -> list[dict[str, Any]]:
        """All saved routines, all pages merged.

        @return: Raw routine objects.
        """
        items: list[dict[str, Any]] = []
        page = 1
        while page <= MAX_PAGES:
            body = self._client.get_routines(page=page, page_size=ROUTINES_PAGE_SIZE)
            page_items = body.get("routines") or []
            items.extend(page_items)
            page_count = body.get("page_count") or page
            if not page_items or page >= page_count:
                break
            page += 1
        return items


def _started_on(raw: dict[str, Any]) -> date:
    return _parse_datetime(raw["start_time"]).date()


def _to_workout_session(raw: dict[str, Any]) -> WorkoutSession:
    started_at = _parse_datetime(raw["start_time"])
    end_time = raw.get("end_time")
    duration_min = None
    if end_time:
        duration_min = round((_parse_datetime(end_time) - started_at).total_seconds() / 60)
    return WorkoutSession(
        started_at=started_at,
        name=raw.get("title") or "?",
        program=PROGRAM_NAME,
        duration_min=duration_min,
        kcal=None,  # Hevy does not report energy per workout.
        exercises=[_to_exercise(e) for e in raw.get("exercises") or []],
        description=raw.get("description") or None,
    )


def _to_exercise(raw: dict[str, Any]) -> Exercise:
    # Hevy's workout payload has no equipment/type per exercise (that lives on
    # the exercise template catalogue instead), so these are left blank.
    return Exercise(
        name=raw.get("title") or "?",
        equipment="",
        kind="",
        kcal=None,
        sets=[_to_set(s) for s in raw.get("sets") or []],
        notes=raw.get("notes") or None,
    )


def _to_set(raw: dict[str, Any]) -> WorkSet:
    duration = raw.get("duration_seconds")
    return WorkSet(
        reps=raw.get("reps"),
        weight_kg=raw.get("weight_kg"),
        duration_s=None if duration is None else int(duration),
        set_type=raw.get("type"),
        rpe=raw.get("rpe"),
    )


def _parse_datetime(text: str) -> datetime:
    return datetime.fromisoformat(text)
