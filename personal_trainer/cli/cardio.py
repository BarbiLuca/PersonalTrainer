"""Cardio energy command: ``cardio-kcal``, the active kcal of the cardio workouts YAZIO receives from Apple Health."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import date
from typing import Callable, Collection, Protocol

from personal_trainer.cli import yazio
from personal_trainer.cli.common import (
    UsageError,
    add_command,
    add_range_options,
    dump_json,
    remote_errors_to_exit_codes,
    render_table,
    resolve_range,
)
from personal_trainer.config import load_yazio_cardio_settings
from personal_trainer.yazio.models import Training
from personal_trainer.yazio.service import cardio_log

COUNTED = "yes"
DUPLICATE = "no: duplicate"
NOT_CARDIO = "no: not cardio"


class TrainingsSource(Protocol):
    """What ``run_cardio_kcal`` needs of ``YazioService``."""

    def trainings(self, start: date, end: date) -> list[Training]: ...


@dataclass(frozen=True)
class CardioRow:
    """One workout as ``cardio-kcal`` prints it."""

    day: date
    # Start time, HH:MM.
    start: str
    training_type: str
    duration_min: int
    active_kcal: int
    # ``yes``, or why not: a duplicate, or a type that is not cardio.
    counted: str


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``cardio-kcal``.

    @param sub: Subparsers of the root parser.
    """
    cmd = add_command(
        sub,
        "cardio-kcal",
        "Active kcal of the cardio sessions, the one source of training energy: the workouts YAZIO receives from "
        "Apple Health (Apple Watch runs, and the Garmin rides, which arrive with Garmin's active kcal). One row per "
        "workout: day, start, training_type, duration_min, active_kcal, counted; then the total of the counted "
        "sessions, summed before rounding (it can differ by 1 from the sum of the rows). A workout counts when its type is in YAZIO_CARDIO_TRAININGS of .env (default running,cycling: gym "
        "sessions and walks are left out by choice). Workouts of one type that overlap in time are one session "
        "imported twice: the longest counts, the others are shown as 'no: duplicate'. --all adds the workouts of "
        "the other types, as 'no: not cardio'. Read it for the kcal only: pace, heart rate and distance are in "
        "'pt activities', sets and loads in 'pt workouts'. One YAZIO call per day of the range.",
        "pt cardio-kcal --from 2026-10-19 --to 2026-11-15\n  pt cardio-kcal --from 2026-11-09 --all --json",
    )
    add_range_options(cmd)
    cmd.add_argument("--all", action="store_true", help="Also list the workouts of the types that are not cardio.")
    cmd.add_argument(
        "--json",
        action="store_true",
        help="Print JSON: from, to, cardio_types, sessions, cardio_sessions, total_active_kcal.",
    )
    cmd.set_defaults(handler=remote_errors_to_exit_codes(_handle_cardio_kcal))


def _handle_cardio_kcal(args: argparse.Namespace) -> int:
    # Settings first: a bad YAZIO_CARDIO_TRAININGS exits 2 before the login.
    cardio_types = load_yazio_cardio_settings().trainings
    return run_cardio_kcal(args, yazio._yazio_service, cardio_types, date.today())


def run_cardio_kcal(
    args: argparse.Namespace, make_service: Callable[[], TrainingsSource], cardio_types: Collection[str], today: date
) -> int:
    """Handle ``cardio-kcal``: print the workouts of the range and the total of the counted cardio sessions.

    @param args: Parsed ``cardio-kcal`` arguments.
    @param make_service: Builds the YAZIO service; called after the dates are checked, as it logs in.
    @param cardio_types: The workout types that count as cardio.
    @param today: The day the command runs, the default last day.
    @return: Exit code 0.
    @throws UsageError: If --from is after --to.
    @throws YazioError: A read failed; ``main`` maps it to exit code 3 or 5.
    """
    start, end = resolve_range(args.start, args.end, today)
    if start > end:
        raise UsageError(f"--from {start} is after --to {end}")
    log = cardio_log(make_service().trainings(start, end), cardio_types)
    shown = [
        *((t, COUNTED) for t in log.counted),
        *((t, DUPLICATE) for t in (log.duplicates if args.all else log.cardio_duplicates)),
        *((t, NOT_CARDIO) for t in (log.not_cardio if args.all else [])),
    ]
    rows = [
        CardioRow(t.day, f"{t.started_at:%H:%M}", t.training_type, t.duration_min, round(t.active_kcal), counted)
        for t, counted in sorted(shown, key=lambda item: (item[0].started_at, item[0].training_type))
    ]
    # Summed unrounded and rounded once, like the weekly numbers of ``trend``.
    total = round(log.kcal(start, end))
    if args.json:
        print(
            dump_json(
                {
                    "from": start,
                    "to": end,
                    "cardio_types": list(log.cardio_types),
                    "sessions": [asdict(row) for row in rows],
                    "cardio_sessions": len(log.counted),
                    "total_active_kcal": total,
                }
            )
        )
        return 0
    print(render_table(rows))
    print()
    print(f"Total: {len(log.counted)} cardio sessions, {total} active kcal from {start} to {end}.")
    print(
        f"Types counted: {', '.join(log.cardio_types)} (YAZIO_CARDIO_TRAININGS); source: YAZIO, from Apple Health. "
        "Every other type (by default gym sessions and walks) is left out by choice" + ("." if args.all else ": --all lists them.")
    )
    return 0
