"""EasyCoop catalogue commands: ``catalog sync|reparse|search``."""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict
from datetime import datetime
from typing import NamedTuple

import requests

from personal_trainer.cli.common import add_command, dump_json, render_table
from personal_trainer.config import ConfigError, load_database_path, load_easycoop_settings
from personal_trainer.easycoop.client import EasyCoopClient, EasyCoopError
from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES, Category
from personal_trainer.easycoop.repository import CatalogueRepository
from personal_trainer.easycoop.service import (
    SORT_BY_PRICE,
    SORT_KEYS,
    CatalogueNotSyncedError,
    CatalogueService,
    NutritionCoverage,
    OnCategory,
    SearchQuery,
    SearchResult,
)


class NutrientFilter(NamedTuple):
    """One per-100 g bound option of ``catalog search``."""

    is_minimum: bool
    column: str  # a column of NUTRITION_FIELDS
    option: str
    unit: str

    @property
    def dest(self) -> str:
        """Attribute of the parsed arguments that holds the option's value.

        @return: e.g. ``min_protein_g`` for ``--min-protein``.
        """
        return f"{'min' if self.is_minimum else 'max'}_{self.column}"


NUTRIENT_FILTERS = (
    NutrientFilter(True, "protein_g", "--min-protein", "g"),
    NutrientFilter(False, "kcal", "--max-kcal", "kcal"),
    NutrientFilter(False, "fat_g", "--max-fat", "g"),
    NutrientFilter(False, "saturated_fat_g", "--max-saturated-fat", "g"),
    NutrientFilter(False, "carbs_g", "--max-carbs", "g"),
    NutrientFilter(False, "sugars_g", "--max-sugars", "g"),
    NutrientFilter(True, "fibre_g", "--min-fibre", "g"),
    NutrientFilter(False, "salt_g", "--max-salt", "g"),
)
CATEGORY_NAMES = "; ".join(c.name for c in CATALOGUE_CATEGORIES)


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``catalog``.

    @param sub: Subparsers of the root parser.
    """
    catalog = add_command(
        sub, "catalog", "Local copy of the EasyCoop (Coop Alleanza 3.0) food catalogue. Subcommands: sync, reparse, search."
    )
    catalog.set_defaults(handler=_handle_catalog)
    catalog_sub = catalog.add_subparsers(
        dest="catalog_command", required=True, metavar="<subcommand>", help="Run 'pt catalog <subcommand> --help' for its options."
    )
    sync = add_command(
        catalog_sub,
        "sync",
        "Download the whole in-scope catalogue and replace the local copy (about 10 minutes). "
        "If any category comes back incomplete, nothing is replaced.",
        "pt catalog sync\n  pt catalog sync --prices-only",
    )
    sync.add_argument(
        "--prices-only",
        action="store_true",
        help="Refresh only prices, promo prices and promo dates of the stored products (about 90 s); "
        "attributes and nutrition stay as the last full sync left them. Run it before a cost-optimised "
        "shopping plan. Needs a full sync first.",
    )
    add_command(
        catalog_sub,
        "reparse",
        "Re-read the stored raw nutrition labels into per-100 g values, without the network. "
        "Run it after a fix to the nutrition parser instead of a full sync.",
        "pt catalog reparse",
    )
    search = add_command(
        catalog_sub,
        "search",
        "Find products in the local copy, no network. Sorting uses the regular price; a promo price is "
        "shown in its own columns only until its last day. Out-of-stock products are hidden by default.",
        'pt catalog search --category "Latte, Latticini, Uova" --min-protein 10 --max-fat 3\n'
        '  pt catalog search "petto di pollo" --sort protein-per-euro --json',
    )
    search.add_argument(
        "text",
        nargs="?",
        help="Words that must all appear in the product name, in any order; case is ignored for "
        "unaccented letters only. Optional.",
    )
    search.add_argument(
        "--category",
        help=f"Keep one category, by name (any case): {CATEGORY_NAMES}.",
    )
    for bound in NUTRIENT_FILTERS:
        label = bound.column.removesuffix("_g").replace("_", " ")
        search.add_argument(
            bound.option,
            dest=bound.dest,
            type=float,
            metavar=bound.unit.upper(),
            help=f"{'Minimum' if bound.is_minimum else 'Maximum'} {label} per 100 g, in {bound.unit}. "
            "Products without this value are left out and counted.",
        )
    search.add_argument(
        "--sort",
        choices=SORT_KEYS,
        default=SORT_BY_PRICE,
        help="price: regular price per kg or litre, cheapest first (default); protein: protein per 100 g, "
        "highest first; protein-per-euro: grams of protein per euro at the regular price, highest first. "
        "Products priced per piece sort last on price and protein-per-euro.",
    )
    search.add_argument("--include-out-of-stock", action="store_true", help="Also show products the online warehouse ran out of.")
    search.add_argument("--json", action="store_true", help="Print JSON instead of a table.")


def _catalogue_service() -> CatalogueService:
    settings = load_easycoop_settings()
    repository = CatalogueRepository(load_database_path())
    return CatalogueService(EasyCoopClient(settings), repository, settings.page_size, settings.prices_page_size)


def _handle_catalog(args: argparse.Namespace) -> int:
    try:
        service = _catalogue_service()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    return run_catalog(args, service)


def run_catalog(args: argparse.Namespace, service: CatalogueService) -> int:
    """Handle ``catalog sync`` (crawl, per-category progress, final report; ``--prices-only`` refreshes just the
    prices), ``catalog reparse`` and ``catalog search`` (offline).

    @param args: Parsed CLI arguments for the ``catalog`` command.
    @param service: Catalogue service wired to the EasyCoop client and the local database.
    @return: Process exit code: 0 on success, 1 if search or the price-only sync finds no synced catalogue,
        2 on an unknown search category, 5 if the sync was aborted.
    """
    if args.catalog_command == "search":
        return _run_catalog_search(args, service)
    if args.catalog_command == "reparse":
        coverage = service.reparse_nutrition()
        print(f"Nutrition re-parsed: {coverage.with_label} products with a nutrition label, {_describe_failures(coverage)}.")
        return 0

    def progress(category: Category, count: int) -> None:
        print(f"{category.name}: {count} products", file=sys.stderr)

    if args.prices_only:
        return _run_catalog_sync_prices(service, progress)
    try:
        report = service.sync(on_category=progress)
    except (EasyCoopError, requests.RequestException) as exc:
        # CatalogueIncompleteError is an EasyCoopError too; its message names the category.
        print(f"Catalogue sync aborted, the previous copy is unchanged. {exc}", file=sys.stderr)
        return 5
    print(
        f"Catalogue synced: {report.products} products read ({report.listings} listings), "
        f"{report.nutrition.with_label} with a nutrition label, {_describe_failures(report.nutrition)}, "
        f"{report.attributes_missing} without attributes (the shop's server fails on them), "
        f"at {report.synced_at:%Y-%m-%d %H:%M}."
    )
    return 0


def _run_catalog_sync_prices(service: CatalogueService, progress: OnCategory) -> int:
    try:
        report = service.sync_prices(on_category=progress)
    except CatalogueNotSyncedError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (EasyCoopError, requests.RequestException) as exc:
        print(f"Price sync aborted, the previous prices are unchanged. {exc}", file=sys.stderr)
        return 5
    print(
        f"Prices refreshed: {report.updated} products updated, "
        f"{report.not_listed} no longer listed by the shop (old prices kept), "
        f"{report.not_stored} new on the shop (added by the next full sync), "
        f"at {report.synced_at:%Y-%m-%d %H:%M}."
    )
    return 0


def _run_catalog_search(args: argparse.Namespace, service: CatalogueService) -> int:
    category = None
    if args.category is not None:
        category = next((c for c in CATALOGUE_CATEGORIES if c.name.casefold() == args.category.casefold()), None)
        if category is None:
            print(f"Unknown category {args.category!r}. Categories: {CATEGORY_NAMES}.", file=sys.stderr)
            return 2
    values = {bound: getattr(args, bound.dest) for bound in NUTRIENT_FILTERS}
    given = {bound: value for bound, value in values.items() if value is not None}
    result = service.search(SearchQuery(
        text=args.text,
        category=category,
        minimums={bound.column: value for bound, value in given.items() if bound.is_minimum},
        maximums={bound.column: value for bound, value in given.items() if not bound.is_minimum},
        sort=args.sort,
        include_out_of_stock=args.include_out_of_stock,
    ))
    if result.synced_at is None:
        print("The local catalogue is empty: run 'catalog sync' first.", file=sys.stderr)
        return 1
    print(_search_json(result) if args.json else render_search(result))
    return 0


def render_search(result: SearchResult) -> str:
    """Format a catalogue search as the sync date, a table of products and a count line.

    @param result: Outcome of ``CatalogueService.search`` on a synced catalogue.
    @return: Text for the terminal.
    """
    synced = _format_sync_time(result.synced_at)
    prices = _format_sync_time(result.prices_synced_at)
    summary = f"{len(result.rows)} products found"
    if result.excluded_without_nutrition is not None:
        summary += f"; {result.excluded_without_nutrition} excluded because a filtered nutrient value is missing"
    header = f"Catalogue of the last full sync, {synced}; prices as of {prices}."
    return "\n".join([header, render_table(result.rows), f"{summary}."])


def _format_sync_time(moment: datetime | None) -> str:
    return "-" if moment is None else f"{moment:%Y-%m-%d %H:%M}"


def _search_json(result: SearchResult) -> str:
    return dump_json({
        "synced_at": None if result.synced_at is None else result.synced_at.isoformat(),
        "prices_synced_at": None if result.prices_synced_at is None else result.prices_synced_at.isoformat(),
        "excluded_without_nutrition": result.excluded_without_nutrition,
        "products": [asdict(row) for row in result.rows],
    })


def _describe_failures(coverage: NutritionCoverage) -> str:
    return f"{coverage.parse_failures} parse failures (kcal or protein missing)"
