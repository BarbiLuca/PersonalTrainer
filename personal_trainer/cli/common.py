"""Helpers shared by the command modules: parser building, date ranges, tables, JSON, exit codes."""

from __future__ import annotations

import argparse
import functools
import json
import sys
from dataclasses import asdict, fields, is_dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Callable, Collection, Sequence

import requests
from garminconnect import (
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

from personal_trainer.config import ConfigError
from personal_trainer.grocy.client import GrocyAuthError, GrocyError
from personal_trainer.hevy.client import HevyAuthError, HevyError
from personal_trainer.technogym.client import TechnogymAuthError, TechnogymError
from personal_trainer.yazio.client import YazioAuthError, YazioError

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

PROG = "pt"
DEFAULT_DAYS = 7

Handler = Callable[[argparse.Namespace], int]
"""What a command runs: takes the parsed arguments, returns the process exit code."""


class UsageError(Exception):
    """An argument combination argparse cannot express; ``main`` reports it as a usage error, exit code 2."""


def add_command(
    sub: argparse._SubParsersAction, name: str, help_text: str, example: str | None = None
) -> argparse.ArgumentParser:
    """Add a command whose help shows ``help_text`` and, at the bottom, a usage example.

    @param sub: Subparsers of the parent command.
    @param name: Command name.
    @param help_text: One-paragraph description, shown in the parent's list and in the command's help.
    @param example: Example command line(s), without the leading indent; ``None`` for a command that only groups subcommands.
    @return: The command's parser.
    """
    return sub.add_parser(
        name,
        help=help_text,
        description=help_text,
        epilog=f"example:\n  {example}" if example else None,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def add_range_options(cmd: argparse.ArgumentParser) -> None:
    """Add ``--from`` and ``--to``, read by ``resolve_range``.

    @param cmd: Parser of a command that reads a date range.
    """
    cmd.add_argument(
        "--from",
        dest="start",
        type=date.fromisoformat,
        help=f"First day, YYYY-MM-DD. Default: the last {DEFAULT_DAYS} days up to --to.",
    )
    cmd.add_argument("--to", dest="end", type=date.fromisoformat, help="Last day, YYYY-MM-DD. Default: today.")


def read_json_object(path: str, fields: str) -> dict[str, object]:
    """Load a JSON file holding one object; used by argparse ``type`` functions, so errors exit with code 2.

    @param path: Path of the JSON file.
    @param fields: The keys the object should have, named in the error message.
    @return: The parsed top-level object.
    @throws argparse.ArgumentTypeError: Unreadable file, invalid JSON, or not a JSON object.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise argparse.ArgumentTypeError(f"cannot read {path}: {exc.strerror}") from exc
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise argparse.ArgumentTypeError(f"{path} must be a JSON object with {fields}")
    return data


def positive_int(value: str) -> int:
    """Parse a whole number above 0; used as an argparse ``type``, so errors exit with code 2.

    @param value: The number as typed.
    @return: The number.
    @throws argparse.ArgumentTypeError: Not a whole number, or 0 or less.
    """
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number") from exc
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, got {number}")
    return number


def positive_float(value: str) -> float:
    """Parse a number above 0; used as an argparse ``type``, so errors exit with code 2.

    @param value: The number as typed.
    @return: The number.
    @throws argparse.ArgumentTypeError: Not a number, or 0 or less.
    """
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from exc
    if not number > 0:
        raise argparse.ArgumentTypeError(f"must be above 0, got {value}")
    return number


def resolve_range(start: date | None, end: date | None, today: date) -> tuple[date, date]:
    """Fill in missing bounds: default is the last ``DEFAULT_DAYS`` days up to today.

    @param start: Explicit first day or ``None``.
    @param end: Explicit last day or ``None``.
    @param today: Reference day for the defaults.
    @return: ``(start, end)`` with both bounds set.
    """
    end = end or today
    start = start or end - timedelta(days=DEFAULT_DAYS - 1)
    return start, end


def render_table(rows: Sequence[DataclassInstance], skip: Collection[str] = ()) -> str:
    """Format flat dataclass instances as an aligned text table.

    @param rows: Dataclass instances of the same type.
    @param skip: Field names left out of the table, e.g. free text too long for a column.
    @return: Table text, or a placeholder line when there are no rows.
    """
    if not rows:
        return "(no data)"
    names = [f.name for f in fields(rows[0]) if f.name not in skip]
    return render_grid(names, [[cell(getattr(r, n)) for n in names] for r in rows])


def render_grid(names: Sequence[str], cells: Sequence[Sequence[str]]) -> str:
    """Format a header and rows of text cells as an aligned text table.

    @param names: Column names.
    @param cells: One list of cell texts per row, in the order of ``names``.
    @return: Table text with a dashed line under the header.
    """
    widths = [max(len(n), *(len(c[i]) for c in cells)) for i, n in enumerate(names)]
    line = lambda values: "  ".join(v.ljust(w) for v, w in zip(values, widths))  # noqa: E731
    return "\n".join([line(names), line(["-" * w for w in widths]), *(line(c) for c in cells)])


def cell(value: object) -> str:
    """Format one value for a text column.

    @param value: Any value.
    @return: ``-`` for ``None`` or an empty tuple, the items of a tuple joined by ", ", else the value as text.
    """
    if isinstance(value, tuple):
        return ", ".join(str(item) for item in value) or "-"
    return "-" if value is None else str(value)


def to_json(rows: Sequence[object]) -> str:
    """Format rows as a JSON array, dataclasses as objects.

    @param rows: Dataclass instances or plain JSON values.
    @return: Indented JSON text.
    """
    return dump_json([asdict(r) if is_dataclass(r) and not isinstance(r, type) else r for r in rows])


def dump_json(data: object) -> str:
    """Format a value as indented JSON; dates and other non-JSON values become text.

    @param data: Any JSON-like value.
    @return: Indented JSON text.
    """
    return json.dumps(data, default=str, indent=2)


def remote_errors_to_exit_codes(handler: Handler) -> Handler:
    """Wrap a command that calls Garmin, Hevy, Technogym, YAZIO or Grocy: their failures become an exit code.

    @param handler: The command.
    @return: The command, exiting with 2 on a configuration error, 3 on a rejected login or key,
        4 on the Garmin rate limit, 5 on any other remote or network failure.
    """

    @functools.wraps(handler)
    def run(args: argparse.Namespace) -> int:
        try:
            return handler(args)
        except ConfigError as exc:
            print(f"Configuration error: {exc}", file=sys.stderr)
            return 2
        except (GarminConnectAuthenticationError, TechnogymAuthError, YazioAuthError, HevyAuthError, GrocyAuthError) as exc:
            print(f"Authentication failed: {exc}", file=sys.stderr)
            return 3
        except GarminConnectTooManyRequestsError:
            print("Garmin rate limit hit, retry later.", file=sys.stderr)
            return 4
        except (GarminConnectConnectionError, TechnogymError, YazioError, HevyError, GrocyError, requests.RequestException) as exc:
            print(f"Remote service error: {exc}", file=sys.stderr)
            return 5

    return run
