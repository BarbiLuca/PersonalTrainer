"""YAZIO food database commands: ``yazio search``; the YAZIO login shared by the diary and pantry commands."""

from __future__ import annotations

import argparse

from personal_trainer.cli.common import add_command, remote_errors_to_exit_codes, render_table, to_json
from personal_trainer.config import YazioSearchSettings, load_yazio_search_settings, load_yazio_settings
from personal_trainer.yazio.client import YazioClient
from personal_trainer.yazio.service import YazioService


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``yazio``.

    @param sub: Subparsers of the root parser.
    """
    yazio = add_command(sub, "yazio", "Read-only lookups in the YAZIO food database. Subcommands: search.")
    yazio_sub = yazio.add_subparsers(
        dest="yazio_command", required=True, metavar="<subcommand>", help="Run 'pt yazio search --help' for its options."
    )
    yazio_search = add_command(
        yazio_sub,
        "search",
        "Find YAZIO products by name, best match first (up to 50): name, brand, product_id, language, "
        "verified, base_unit, then kcal, protein, carbs and fat per 100 g (per 100 ml when base_unit is ml). "
        "Results can mix languages (with YAZIO_SEARCH_COUNTRIES=IT, 'zucchine' returns German products too): pick the Italian one. "
        "Needs YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES in .env. A blank query exits with code 2.",
        'pt yazio search "zucchine"\n  pt yazio search "petto di pollo" --json',
    )
    yazio_search.add_argument("query", type=search_query, metavar="QUERY", help="Words to search, e.g. a food name.")
    yazio_search.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    yazio_search.set_defaults(handler=remote_errors_to_exit_codes(_handle_search))


def search_query(value: str) -> str:
    """Check a ``yazio search`` query; used as an argparse ``type``, so a blank one exits with code 2 before the login.

    @param value: The query as typed.
    @return: The query without surrounding spaces.
    @throws argparse.ArgumentTypeError: The query is blank.
    """
    words = value.strip()
    if not words:
        raise argparse.ArgumentTypeError("the search query is empty")
    return words


def _yazio_service() -> YazioService:
    client = YazioClient(load_yazio_settings())
    client.login()
    return YazioService(client)


def _handle_search(args: argparse.Namespace) -> int:
    # Settings first: a missing one exits 2 before the login round-trip.
    search_settings = load_yazio_search_settings()
    return run_yazio_search(args, _yazio_service(), search_settings)


def run_yazio_search(args: argparse.Namespace, service: YazioService, settings: YazioSearchSettings) -> int:
    """Handle ``yazio search``: print the products matching a name as a table or JSON.

    @param args: Parsed CLI arguments for the ``yazio search`` command.
    @param service: YAZIO service with a logged-in client.
    @param settings: ``sex``, ``countries`` and ``locales`` sent with the query.
    @return: Process exit code 0; a blank query never gets here (``search_query`` rejects it).
    @throws YazioError: The search failed; ``main`` maps it to exit code 3 or 5.
    """
    candidates = service.search_products(args.query, settings)
    print(to_json(candidates) if args.json else render_table(candidates))
    return 0
