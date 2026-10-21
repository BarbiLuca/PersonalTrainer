"""Technogym: the older gym history, read by ``workouts --source technogym`` (command in ``cli.hevy``)."""

from __future__ import annotations

from datetime import date

from personal_trainer.config import load_technogym_settings
from personal_trainer.technogym.client import TechnogymClient
from personal_trainer.technogym.models import WorkoutSession
from personal_trainer.technogym.service import TechnogymService


def _run_technogym(start: date, end: date) -> list[WorkoutSession]:
    client = TechnogymClient(load_technogym_settings())
    client.login()
    return TechnogymService(client).workout_sessions(start, end)
