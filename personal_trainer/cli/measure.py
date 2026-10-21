"""Tape-measure commands: ``measure add|list``, stored locally, no remote service."""

from __future__ import annotations

import argparse
import sys
from datetime import date

from personal_trainer.cli.common import add_command, render_table, to_json
from personal_trainer.config import load_database_path
from personal_trainer.measurements.models import SITES, InvalidMeasurementError, parse_assignment
from personal_trainer.measurements.repository import MeasurementRepository


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``measure``.

    @param sub: Subparsers of the root parser.
    """
    measure = add_command(sub, "measure", "Body circumferences (tape measure), stored locally. Subcommands: add, list.")
    measure.set_defaults(handler=_handle_measure)
    measure_sub = measure.add_subparsers(
        dest="measure_command", required=True, metavar="<subcommand>", help="Run 'pt measure <subcommand> --help' for its options."
    )

    add = add_command(
        measure_sub, "add", f"Record readings in cm. Sites: {', '.join(SITES)}.", "pt measure add waist=90 hips=100 --date 2026-09-28"
    )
    add.add_argument("readings", nargs="+", metavar="SITE=CM", help="One or more readings, e.g. waist=90 hips=100.")
    add.add_argument("--date", dest="day", type=date.fromisoformat, help="Day of the readings, YYYY-MM-DD. Default: today.")

    show = add_command(measure_sub, "list", "Show recorded readings, oldest first.", "pt measure list --from 2026-09-01")
    show.add_argument("--from", dest="start", type=date.fromisoformat, help="First day, YYYY-MM-DD. Default: no lower bound.")
    show.add_argument("--to", dest="end", type=date.fromisoformat, help="Last day, YYYY-MM-DD. Default: no upper bound.")
    show.add_argument("--json", action="store_true", help="Print JSON instead of a table.")


def _handle_measure(args: argparse.Namespace) -> int:
    return run_measure(args, MeasurementRepository(load_database_path()))


def run_measure(args: argparse.Namespace, repo: MeasurementRepository) -> int:
    """Handle ``measure add`` and ``measure list``; no remote service involved.

    @param args: Parsed CLI arguments for the ``measure`` command.
    @param repo: Storage for the readings.
    @return: Process exit code.
    """
    if args.measure_command == "add":
        day = args.day or date.today()
        try:
            readings = [parse_assignment(token, day) for token in args.readings]
        except InvalidMeasurementError as exc:
            print(f"Invalid reading: {exc}", file=sys.stderr)
            return 2
        repo.save(readings)
        print(f"Saved {len(readings)} reading(s) for {day}.")
        return 0

    rows = repo.list(args.start, args.end)
    print(to_json(rows) if args.json else render_table(rows))
    return 0
