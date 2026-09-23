"""Business-level access to Technogym gym sessions."""

from __future__ import annotations

from datetime import date

from personal_trainer.technogym.client import TechnogymClient
from personal_trainer.technogym.models import GYM_SESSION_TYPE, WorkoutSession


class TechnogymService:
    """Turns raw client responses into ``WorkoutSession`` models."""

    def __init__(self, client: TechnogymClient) -> None:
        """
        @param client: Logged-in Technogym client.
        """
        self._client = client

    def workout_sessions(self, start: date, end: date) -> list[WorkoutSession]:
        """Gym sessions in the range, oldest first, with exercises and sets.

        Activities imported from Garmin are skipped: the Garmin service is
        their source of truth.

        @param start: First day.
        @param end: Last day.
        @return: Parsed sessions.
        @throws ValueError: If ``start`` is after ``end``.
        """
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        items = self._client.get_activity_history(start, end)
        sessions = [
            WorkoutSession.from_api(self._client.get_workout_session(int(item["idCr"])))
            for item in items
            if item.get("type") == GYM_SESSION_TYPE and item.get("idCr") is not None
        ]
        return sorted(sessions, key=lambda s: s.started_at)
