"""Energy balance command: ``trend``, weekly averages across Garmin and the YAZIO diary."""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict
from datetime import date, timedelta
from typing import Callable, Protocol

from personal_trainer.cli import garmin, yazio
from personal_trainer.config import load_yazio_cardio_settings
from personal_trainer.cli.common import UsageError, add_command, dump_json, remote_errors_to_exit_codes, render_table
from personal_trainer.energy.models import EnergyTrend
from personal_trainer.energy.service import DAYS_PER_WEEK, KCAL_PER_KG_BODY_WEIGHT, EnergyBalanceService
from personal_trainer.garmin.models import IncompleteProfileError
from personal_trainer.yazio.models import COMPLETE_DAY_MIN_KCAL

DEFAULT_WEEKS = 4


class TrendSource(Protocol):
    """What ``run_trend`` needs of ``EnergyBalanceService``."""

    def weekly_trend(self, start: date, end: date) -> EnergyTrend: ...


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``trend``.

    @param sub: Subparsers of the root parser.
    """
    cmd = add_command(
        sub,
        "trend",
        "Weekly averages for diet advice, from Garmin and the YAZIO diary: weigh-ins, weight, body fat, fat and "
        f"lean mass; intake of the complete days ({COMPLETE_DAY_MIN_KCAL} kcal or more) and how many; resting "
        "energy (Mifflin-St Jeor on the week's mean weight, sex, birth date and height from the Garmin profile); "
        f"training energy (active kcal of the cardio workouts in YAZIO, which receives them from Apple Health, over "
        f"{DAYS_PER_WEEK} days; the types of YAZIO_CARDIO_TRAININGS in .env, default running and cycling; gym sessions "
        "and walks left out by choice; 'pt cardio-kcal' lists the sessions); the "
        "balance estimated as intake - (resting + training) and the one implied by the change of the weekly mean "
        "weight. Energies in kcal per day, a balance below 0 is a deficit, '-' where the week lacks the data. "
        f"Weeks of {DAYS_PER_WEEK} days end on --to, so the first may start before --from. The assumptions are "
        "printed under the table (in 'notes' with --json), with a WARNING for each day that has a Garmin activity "
        "and no cardio session in YAZIO: its kcal are not counted, Garmin's are never added. A Garmin profile "
        "without sex, birth date or height exits with code 2.",
        "pt trend --from 2026-10-08\n  pt trend --from 2026-09-24 --to 2026-10-21 --json",
    )
    cmd.add_argument(
        "--from",
        dest="start",
        type=date.fromisoformat,
        help=f"A day of the first week, YYYY-MM-DD. Default: the last {DEFAULT_WEEKS} weeks up to --to.",
    )
    cmd.add_argument(
        "--to",
        dest="end",
        type=date.fromisoformat,
        help="Last day of the last week, YYYY-MM-DD. Default: yesterday, as today's diary is still open "
        "(a plan written ahead would count as a complete day).",
    )
    cmd.add_argument(
        "--json",
        action="store_true",
        help="Print JSON: weeks, profile, age, incomplete_days, cardio_types, garmin_days_without_cardio, "
        "duplicate_cardio_days, notes.",
    )
    cmd.set_defaults(handler=remote_errors_to_exit_codes(_handle_trend))


def _handle_trend(args: argparse.Namespace) -> int:
    # Settings first: a bad YAZIO_CARDIO_TRAININGS exits 2 before the logins.
    cardio_types = load_yazio_cardio_settings().trainings
    return run_trend(
        args, lambda: EnergyBalanceService(garmin._garmin_service(), yazio._yazio_service(), cardio_types), date.today()
    )


def run_trend(args: argparse.Namespace, make_service: Callable[[], TrendSource], today: date) -> int:
    """Handle ``trend``: print the weeks as a table followed by their assumptions, or as JSON.

    @param args: Parsed ``trend`` arguments.
    @param make_service: Builds the trend source; called after the dates are checked, as it logs in to Garmin and YAZIO.
    @param today: The day the command runs; the default last day is the one before.
    @return: Exit code 0, or 2 when the Garmin profile lacks sex, birth date or height.
    @throws UsageError: If --from is after --to.
    """
    end = args.end or today - timedelta(days=1)
    start = args.start or end - timedelta(days=DEFAULT_WEEKS * DAYS_PER_WEEK - 1)
    if start > end:
        raise UsageError(f"--from {start} is after --to {end}")
    try:
        trend = make_service().weekly_trend(start, end)
    except IncompleteProfileError as exc:
        print(f"Garmin profile: {exc}", file=sys.stderr)
        return 2
    notes = trend_notes(trend, end)
    if args.json:
        print(dump_json({**asdict(trend), "notes": notes}))
    else:
        print(render_table(trend.weeks))
        print()
        print("\n".join(f"- {note}" for note in notes))
    return 0


def trend_notes(trend: EnergyTrend, end: date) -> list[str]:
    """The assumptions behind the numbers, as "Giving diet advice" rule 3 of CLAUDE.md asks.

    @param trend: The weekly trend.
    @param end: Last day of the period, the day the age is taken on.
    @return: One sentence per assumption.
    """
    profile = trend.profile
    first = trend.weeks[0].start
    notes = [
        f"Weeks of {DAYS_PER_WEEK} days ending on {end}, the first from {first}. Energies in kcal per day; "
        "a balance below 0 is a deficit.",
        "body_fat_pct, fat_mass_kg, lean_mass_kg: means over the weigh-ins with a body fat reading.",
        f"intake_kcal: mean of the complete days ({COMPLETE_DAY_MIN_KCAL} kcal or more), intake_days of them; "
        f"incomplete logs left out: {_days(trend.incomplete_days)}. Days with nothing logged count as missing, not 0.",
        f"resting_kcal: Mifflin-St Jeor on the week's mean weight, {profile.sex}, {profile.height_cm:g} cm, "
        f"{trend.age} years on {end} (Garmin profile, born {profile.birth_date}).",
        f"training_kcal: active kcal of the cardio workouts in YAZIO (received from Apple Health) / {DAYS_PER_WEEK}; "
        f"types counted: {', '.join(trend.cardio_types)} (YAZIO_CARDIO_TRAININGS). Every other type (by "
        "default gym sessions and walks) is left out by choice. YAZIO is the only source: Garmin's kcal are never added. Sessions: pt cardio-kcal.",
        "estimated_balance_kcal = intake - (resting + training): movement outside the recorded activities and "
        "digestion are not in it, so it reads higher than the real balance.",
        f"trend_balance_kcal: change of the weekly mean weight since the week before x {KCAL_PER_KG_BODY_WEIGHT} kcal "
        f"per kg / {DAYS_PER_WEEK} (Wishnofsky 1958); '-' without weigh-ins in both weeks. Water moves one week's "
        "mean by up to about 1 kg: read it over several weeks.",
    ]
    if trend.duplicate_cardio_days:
        notes.append(f"Cardio workouts imported twice, counted once: {_days(trend.duplicate_cardio_days)}.")
    if trend.garmin_days_without_cardio:
        notes.append(
            "WARNING: Garmin activity without a cardio session in YAZIO, no kcal counted: "
            f"{_days(trend.garmin_days_without_cardio)}. The Apple Health sync did not reach YAZIO, or the activity "
            "is of a type that is not counted: training_kcal of that week reads low."
        )
    return notes


def _days(days: list[date]) -> str:
    return ", ".join(day.isoformat() for day in days) or "none"
