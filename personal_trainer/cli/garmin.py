"""Garmin commands: ``login``, ``summary``, ``weight``, ``sleep``, ``activities``; the Garmin login shared by ``trend``."""

from __future__ import annotations

import argparse
from datetime import date
from typing import Any, Callable, Sequence

from personal_trainer.cli.common import (
    add_command,
    add_range_options,
    remote_errors_to_exit_codes,
    render_table,
    resolve_range,
    to_json,
)
from personal_trainer.config import GarminSettings, load_garmin_settings
from personal_trainer.garmin.client import GarminClient
from personal_trainer.garmin.service import GarminService

GARMIN_COMMANDS = {
    "summary": "Daily steps, calories, resting HR, stress, body battery (Garmin).",
    "weight": "Weigh-ins on Garmin: from the scale and entered by hand in Garmin Connect (weight only, no body fat).",
    "sleep": "Sleep duration, stages and score per night (Garmin).",
    "activities": "Recorded rides and other Garmin activities.",
}
EXAMPLES = {
    "summary": "pt summary --from 2026-09-01",
    "weight": "pt weight --from 2026-09-10",
    "sleep": "pt sleep --from 2026-09-10",
    "activities": "pt activities --from 2026-09-01 --json",
}


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register the Garmin commands.

    @param sub: Subparsers of the root parser.
    """
    login = add_command(sub, "login", "Authenticate to Garmin once and save the session tokens.", "pt login")
    login.set_defaults(handler=remote_errors_to_exit_codes(_handle_login))
    for name, help_text in GARMIN_COMMANDS.items():
        cmd = add_command(sub, name, help_text, EXAMPLES[name])
        add_range_options(cmd)
        cmd.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
        cmd.set_defaults(handler=remote_errors_to_exit_codes(_handle_query))


def _handle_login(args: argparse.Namespace) -> int:
    _run_garmin("login", date.today(), date.today())
    return 0


def _handle_query(args: argparse.Namespace) -> int:
    start, end = resolve_range(args.start, args.end, date.today())
    rows = _run_garmin(args.command, start, end)
    print(to_json(rows) if args.json else render_table(rows))
    return 0


def _run_garmin(command: str, start: date, end: date) -> Sequence[Any]:
    if command == "login":
        settings = load_garmin_settings()
        _login(settings)
        print(f"Logged in. Tokens saved to {settings.tokenstore}")
        return []
    service = _garmin_service()
    handlers: dict[str, Callable[[date, date], Sequence[Any]]] = {
        "summary": service.daily_summaries,
        "weight": service.weigh_ins,
        "sleep": service.sleep_nights,
        "activities": service.activities,
    }
    return handlers[command](start, end)


def _garmin_service() -> GarminService:
    return GarminService(_login(load_garmin_settings()))


def _login(settings: GarminSettings) -> GarminClient:
    client = GarminClient(settings)
    client.login(prompt_mfa=lambda: input("Garmin MFA code: "))
    return client
