"""Hevy commands: ``workouts``, which also reads the older Technogym history with ``--source technogym``."""

from __future__ import annotations

import argparse
from datetime import date, tzinfo
from typing import Sequence

from personal_trainer.cli import technogym
from personal_trainer.cli.common import (
    add_command,
    add_range_options,
    cell,
    remote_errors_to_exit_codes,
    resolve_range,
    to_json,
)
from personal_trainer.config import load_hevy_settings
from personal_trainer.hevy.client import HevyClient
from personal_trainer.hevy.service import HevyService
from personal_trainer.technogym.models import WorkoutSession, WorkSet

WORKOUT_SOURCES = ("hevy", "technogym")


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``workouts``.

    @param sub: Subparsers of the root parser.
    """
    cmd = add_command(
        sub,
        "workouts",
        "Gym sessions with exercises, sets and loads (Hevy by default; --source technogym for the old history).",
        "pt workouts --from 2026-09-22\n  pt workouts --source technogym --from 2026-08-01",
    )
    add_range_options(cmd)
    cmd.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    cmd.add_argument(
        "--source",
        choices=WORKOUT_SOURCES,
        default="hevy",
        help="Workout tracker to read from: hevy (default, from 2026-09-22) or technogym (older history).",
    )
    cmd.set_defaults(handler=remote_errors_to_exit_codes(_handle_workouts))


def _handle_workouts(args: argparse.Namespace) -> int:
    start, end = resolve_range(args.start, args.end, date.today())
    sessions = _run_hevy(start, end) if args.source == "hevy" else technogym._run_technogym(start, end)
    print(to_json(sessions) if args.json else render_workouts(sessions))
    return 0


def _run_hevy(start: date, end: date) -> list[WorkoutSession]:
    client = HevyClient(load_hevy_settings())
    return HevyService(client).workout_sessions(start, end)


def render_workouts(sessions: Sequence[WorkoutSession], tz: tzinfo | None = None) -> str:
    """Format gym sessions as a header line per session plus one line per exercise.

    Start times are shown in local time: Hevy reports UTC, so printing the raw
    value put a 14:00 session at 12:00. Naive datetimes are taken as already local.

    @param sessions: ``WorkoutSession`` instances.
    @param tz: Zone to show start times in; ``None`` means the system's local zone.
    @return: Text, or a placeholder line when there are no sessions.
    """
    if not sessions:
        return "(no data)"
    out: list[str] = []
    for s in sessions:
        out.append(
            f"{s.started_at.astimezone(tz):%Y-%m-%d %H:%M}  {s.name}  {cell(s.duration_min)} min  "
            f"{cell(s.kcal)} kcal  volume {s.volume_kg:.0f} kg"
        )
        for e in s.exercises:
            sets = ", ".join(_format_set(w) for w in e.sets) or "-"
            out.append(f"    {e.name} [{e.equipment}]: {sets}")
    return "\n".join(out)


def _format_set(w: WorkSet) -> str:
    if w.reps is not None and w.weight_kg is not None:
        return f"{w.reps}x{w.weight_kg:g}kg"
    if w.reps is not None:
        return f"{w.reps} reps"
    if w.duration_s is not None:
        return f"{w.duration_s}s"
    return "?"
