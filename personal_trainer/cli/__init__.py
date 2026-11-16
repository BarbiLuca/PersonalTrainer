"""Command line entry point: ``python -m personal_trainer.cli <command> [options]``.

One module per data source registers its commands (``add_commands``) and holds their
``run_*`` / ``render_*`` functions; each command runs the ``handler`` it sets as a parser
default. Helpers shared by the modules are in ``common``.
"""

from __future__ import annotations

import argparse
from typing import Sequence

from personal_trainer.cli import cardio, catalog, diary, garmin, grocy, hevy, measure, pubmed, trend, yazio
from personal_trainer.cli.common import PROG, UsageError


def build_parser() -> argparse.ArgumentParser:
    """Define the CLI commands and options; every command and option carries help text.

    @return: Configured argument parser.
    """
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=(
            "Query Garmin, Hevy, Technogym, YAZIO, the EasyCoop catalogue, PubMed and the Grocy pantry. "
            "Run 'pt <command> --help' for a command's options."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>", help="One of the commands below.")
    # The order of the calls is the order of the commands in 'pt --help'.
    garmin.add_commands(sub)
    trend.add_commands(sub)
    cardio.add_commands(sub)
    hevy.add_commands(sub)
    diary.add_commands(sub, after_write=grocy.sync_grocy_after_diary_write)
    yazio.add_commands(sub)
    measure.add_commands(sub)
    catalog.add_commands(sub)
    pubmed.add_commands(sub)
    grocy.add_commands(sub)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI.

    @param argv: Arguments without the program name; ``None`` reads ``sys.argv``.
    @return: Process exit code.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except UsageError as exc:
        parser.error(str(exc))
