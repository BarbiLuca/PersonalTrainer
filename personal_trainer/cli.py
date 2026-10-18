"""Command line entry point: ``python -m personal_trainer.cli <command> [options]``."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import asdict, fields, is_dataclass
from datetime import date, datetime, timedelta, tzinfo
from itertools import groupby
from typing import TYPE_CHECKING, Any, Callable, Collection, NamedTuple, Sequence, TextIO

import requests
from garminconnect import (
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

from personal_trainer.config import (
    ConfigError,
    YazioSearchSettings,
    load_database_path,
    load_easycoop_settings,
    load_garmin_settings,
    load_grocy_settings,
    load_hevy_settings,
    load_pubmed_settings,
    load_technogym_settings,
    load_yazio_search_settings,
    load_yazio_settings,
)
from personal_trainer.easycoop.client import EasyCoopClient, EasyCoopError
from personal_trainer.easycoop.repository import CatalogueRepository
from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES, Category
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
from personal_trainer.garmin.client import GarminClient
from personal_trainer.garmin.service import GarminService
from personal_trainer.grocy.client import GrocyAuthError, GrocyClient, GrocyError
from personal_trainer.grocy.ean import EanProductService
from personal_trainer.grocy.importer import ImportRecordError, PantryImporter
from personal_trainer.grocy.models import (
    Consumption,
    EanOutcome,
    EanProduct,
    GrocyRecipe,
    ImportedEntry,
    ImportOutcome,
    NewProduct,
    ProductChanges,
    SetupResult,
    StockChange,
)
from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidInputError, InvalidProductError
from personal_trainer.grocy.stock import NEVER_EXPIRES, DiaryReader, GrocyStockService, StockRecordError, SyncRecordError
from personal_trainer.hevy.client import HevyAuthError, HevyClient, HevyError
from personal_trainer.hevy.service import HevyService
from personal_trainer.measurements.models import SITES, InvalidMeasurementError, parse_assignment
from personal_trainer.measurements.repository import MeasurementRepository
from personal_trainer.plan_inputs import PLAN_INPUTS_PATH, InvalidPlanInputsError, read_pantry
from personal_trainer.pubmed.client import PubMedClient, PubMedError
from personal_trainer.pubmed.models import Paper
from personal_trainer.pubmed.service import PubMedService
from personal_trainer.technogym.client import TechnogymAuthError, TechnogymClient, TechnogymError
from personal_trainer.technogym.models import WorkoutSession, WorkSet
from personal_trainer.technogym.service import TechnogymService
from personal_trainer.yazio.client import YazioAuthError, YazioClient, YazioError
from personal_trainer.yazio.models import MealEntry
from personal_trainer.yazio.service import MEAL_TIMES, InvalidEntryIdsError, InvalidPlanError, PlanWriteError, YazioService

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

DEFAULT_DAYS = 7
WORKOUT_SOURCES = ("hevy", "technogym")

GARMIN_COMMANDS = {
    "summary": "Daily steps, calories, resting HR, stress, body battery (Garmin).",
    "weight": "Weigh-ins (Garmin scale).",
    "sleep": "Sleep duration, stages and score per night (Garmin).",
    "activities": "Recorded rides and other Garmin activities.",
}
WORKOUT_COMMANDS = {
    "workouts": "Gym sessions with exercises, sets and loads (Hevy by default; --source technogym for the old history).",
}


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
YAZIO_COMMANDS = {
    "intake": "Daily calories and macros logged in the food diary (YAZIO).",
    "meals": "Every food logged, grouped by day and meal with per-meal totals (YAZIO).",
}


PROG = "pt"
# Pantry product fields left out of table rows (a description can be a paragraph of HTML,
# barcodes are a list): --json holds them.
PRODUCT_TABLE_SKIP = ("description", "barcodes")
# One usage example per command, shown at the bottom of ``pt <command> --help``.
EXAMPLES = {
    "login": "pt login",
    "summary": "pt summary --from 2026-09-01",
    "weight": "pt weight --from 2026-09-10",
    "sleep": "pt sleep --from 2026-09-10",
    "activities": "pt activities --from 2026-09-01 --json",
    "workouts": "pt workouts --from 2026-09-22\n  pt workouts --source technogym --from 2026-08-01",
    "intake": "pt intake --from 2026-09-16 --to 2026-09-22",
    "meals": "pt meals --from 2026-09-23 --to 2026-09-23",
    "goals": "pt goals --date 2026-10-09 --json",
    "log": 'pt log --date 2026-09-22 --meal dinner --name "Cena fuori (stima)" --kcal 900 --protein 50',
    "write": "pt diary write plan.json\n"
    '  with plan.json: {"date": "2026-10-08", "entries": [\n'
    '    {"meal": "lunch", "product": "<YAZIO product id>", "grams": 80},\n'
    '    {"meal": "snack", "recipe": "<YAZIO recipe id>", "grams": 120}]}',
    "delete": "pt diary delete 5f0c2a9e-1b7d-4c3e-9a51-0d2e7f6b8c41",
    "add": "pt measure add waist=90 hips=100 --date 2026-09-28",
    "list": "pt measure list --from 2026-09-01",
    "sync": "pt catalog sync\n  pt catalog sync --prices-only",
    "reparse": "pt catalog reparse",
    "new": "pt research new --since 2026-09-12\n  pt research new --since 2026-09-01 --until 2026-09-30 --json",
    "setup": "pt grocy setup",
    "grocy list": "pt grocy list --json",
    "grocy product add": 'pt grocy product add "Skyr" --location Fridge --yazio "Skyr (Milbona)" --yazio-id <YAZIO product id> '
    "--always-home\n  pt grocy product add --ean 8001120722416 --location Dispensa",
    "grocy product update": 'pt grocy product update 7 --location Dispensa --note "(P2, report 2026-10-12)"',
    "grocy product delete": "pt grocy product delete 7",
    "grocy stock add": "pt grocy stock add 7 355 --best-before 2027-03-01",
    "grocy stock set": "pt grocy stock set 7 319",
    "grocy sync": "pt grocy sync --dry-run\n  pt grocy sync",
    "grocy import": "pt grocy import --dry-run --location Dispensa\n  pt grocy import --location Dispensa",
    "grocy recipe add": "pt grocy recipe add recipe.json\n"
    '  with recipe.json: {"name": "Piselli allo skyr", "base_servings": 2, "date": "2026-10-18",\n'
    '    "source_url": null, "steps": ["Scalda i piselli.", "Unisci lo skyr."],\n'
    '    "per_serving": {"kcal": 210, "protein_g": 18.5, "carbs_g": 20, "fat_g": 3},\n'
    '    "ingredients": [{"product_id": 9, "grams": 280}, {"product_id": 8, "grams": 150}]}',
    "grocy recipe list": "pt grocy recipe list --json",
    "search": 'pt catalog search --category "Latte, Latticini, Uova" --min-protein 10 --max-fat 3\n'
    '  pt catalog search "petto di pollo" --sort protein-per-euro --json',
    "yazio search": 'pt yazio search "zucchine"\n  pt yazio search "petto di pollo" --json',
}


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

    _add_command(sub, "login", "Authenticate to Garmin once and save the session tokens.")

    for name, help_text in {**GARMIN_COMMANDS, **WORKOUT_COMMANDS, **YAZIO_COMMANDS}.items():
        cmd = _add_command(sub, name, help_text)
        _add_range_options(cmd)
        cmd.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
        if name in WORKOUT_COMMANDS:
            cmd.add_argument(
                "--source",
                choices=WORKOUT_SOURCES,
                default="hevy",
                help="Workout tracker to read from: hevy (default, from 2026-09-22) or technogym (older history).",
            )

    goals = _add_command(sub, "goals", "Daily kcal, protein, carb and fat goals set in the YAZIO app for one day.")
    goals.add_argument("--date", dest="day", type=date.fromisoformat, help="Day to read the goals of, YYYY-MM-DD. Default: today.")
    goals.add_argument("--json", action="store_true", help="Print a JSON object instead of a table.")

    log = _add_command(
        sub,
        "log",
        "Add an estimated meal to the YAZIO diary as a quick entry, then run 'grocy sync' (a sync failure "
        "prints what to run next and leaves the exit code at 0).",
    )
    log.add_argument("--date", dest="day", type=date.fromisoformat, help="Day of the meal, YYYY-MM-DD. Default: today.")
    log.add_argument("--meal", choices=list(MEAL_TIMES), default="dinner", help="Diary slot. Default: dinner.")
    log.add_argument("--name", required=True, help="Label shown in the diary. Required.")
    log.add_argument("--kcal", type=float, required=True, help="Estimated energy in kcal. Required.")
    log.add_argument("--protein", type=float, help="Estimated protein in grams. Optional.")
    log.add_argument("--carb", type=float, help="Estimated carbohydrates in grams. Optional.")
    log.add_argument("--fat", type=float, help="Estimated fat in grams. Optional.")

    diary = _add_command(sub, "diary", "Write a meal plan to the YAZIO diary, or delete entries. Subcommands: write, delete.")
    diary_sub = diary.add_subparsers(
        dest="diary_command", required=True, metavar="<subcommand>", help="Run 'pt diary <subcommand> --help' for its options."
    )
    write = _add_command(
        diary_sub,
        "write",
        "Write a day's plan of food-database products and recipes, all entries or none. Every entry is "
        "checked first (meal slot, date not in the past, grams or portions above 0, product or recipe id "
        "known to YAZIO, slot still empty); if a write fails halfway, the entries already written are deleted. "
        "After a successful write it runs 'grocy sync' (up to today, so a plan for a later day waits for its "
        "day); a sync failure prints what to run next and leaves the exit code of the write as it is.",
    )
    write.add_argument(
        "plan",
        type=read_plan_file,
        metavar="PLAN",
        help=f"JSON file with 'date' (YYYY-MM-DD) and 'entries': each with 'meal' ({', '.join(MEAL_TIMES)}), "
        "'product' or 'recipe' (YAZIO id, as in the diary), and 'grams' or 'portions'. Products take grams; "
        "recipes logged with the cooked-weight method take cooked grams; recipes with real portions take portions.",
    )
    write.add_argument("--allow-filled", action="store_true", help="Also add to meal slots that already have entries that day.")
    write.add_argument("--json", action="store_true", help="Print JSON instead of a table; the sync report goes to stderr.")
    delete = _add_command(diary_sub, "delete", "Delete diary entries by id, e.g. the ones 'diary write' printed.")
    delete.add_argument("entry_ids", nargs="+", metavar="ID", help="One or more entry ids.")

    yazio = _add_command(sub, "yazio", "Read-only lookups in the YAZIO food database. Subcommands: search.")
    yazio_sub = yazio.add_subparsers(
        dest="yazio_command", required=True, metavar="<subcommand>", help="Run 'pt yazio search --help' for its options."
    )
    yazio_search = _add_command(
        yazio_sub,
        "search",
        "Find YAZIO products by name, best match first (up to 50): name, brand, product_id, language, "
        "verified, base_unit, then kcal, protein, carbs and fat per 100 g (per 100 ml when base_unit is ml). "
        "Results can mix languages (with YAZIO_SEARCH_COUNTRIES=IT, 'zucchine' returns German products too): pick the Italian one. "
        "Needs YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES in .env. A blank query exits with code 2.",
        example_key="yazio search",
    )
    yazio_search.add_argument("query", type=search_query, metavar="QUERY", help="Words to search, e.g. a food name.")
    yazio_search.add_argument("--json", action="store_true", help="Print JSON instead of a table.")

    measure = _add_command(sub, "measure", "Body circumferences (tape measure), stored locally. Subcommands: add, list.")
    measure_sub = measure.add_subparsers(
        dest="measure_command", required=True, metavar="<subcommand>", help="Run 'pt measure <subcommand> --help' for its options."
    )

    add = _add_command(measure_sub, "add", f"Record readings in cm. Sites: {', '.join(SITES)}.")
    add.add_argument("readings", nargs="+", metavar="SITE=CM", help="One or more readings, e.g. waist=90 hips=100.")
    add.add_argument("--date", dest="day", type=date.fromisoformat, help="Day of the readings, YYYY-MM-DD. Default: today.")

    show = _add_command(measure_sub, "list", "Show recorded readings, oldest first.")
    show.add_argument("--from", dest="start", type=date.fromisoformat, help="First day, YYYY-MM-DD. Default: no lower bound.")
    show.add_argument("--to", dest="end", type=date.fromisoformat, help="Last day, YYYY-MM-DD. Default: no upper bound.")
    show.add_argument("--json", action="store_true", help="Print JSON instead of a table.")

    catalog = _add_command(
        sub, "catalog", "Local copy of the EasyCoop (Coop Alleanza 3.0) food catalogue. Subcommands: sync, reparse, search."
    )
    catalog_sub = catalog.add_subparsers(
        dest="catalog_command", required=True, metavar="<subcommand>", help="Run 'pt catalog <subcommand> --help' for its options."
    )
    sync = _add_command(
        catalog_sub,
        "sync",
        "Download the whole in-scope catalogue and replace the local copy (about 10 minutes). "
        "If any category comes back incomplete, nothing is replaced.",
    )
    sync.add_argument(
        "--prices-only",
        action="store_true",
        help="Refresh only prices, promo prices and promo dates of the stored products (about 90 s); "
        "attributes and nutrition stay as the last full sync left them. Run it before a cost-optimised "
        "shopping plan. Needs a full sync first.",
    )
    _add_command(
        catalog_sub,
        "reparse",
        "Re-read the stored raw nutrition labels into per-100 g values, without the network. "
        "Run it after a fix to the nutrition parser instead of a full sync.",
    )
    search = _add_command(
        catalog_sub,
        "search",
        "Find products in the local copy, no network. Sorting uses the regular price; a promo price is "
        "shown in its own columns only until its last day. Out-of-stock products are hidden by default.",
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

    research = _add_command(
        sub, "research", "Sports nutrition research on PubMed, the Nutritionist's feed. Subcommands: new."
    )
    research_sub = research.add_subparsers(
        dest="research_command", required=True, metavar="<subcommand>", help="Run 'pt research new --help' for its options."
    )
    new = _add_command(
        research_sub,
        "new",
        "List the meta-analyses, systematic reviews, guidelines and position stands that entered PubMed "
        "in a date range, found by six fixed queries, one per research area (protein, carbs-cycling, "
        "frequent-foods, supplements, fibre, micronutrients). One line per article: PMID, publication date, "
        "journal, areas; then its title. No abstracts.",
    )
    new.add_argument(
        "--since",
        type=date.fromisoformat,
        required=True,
        help="First day, YYYY-MM-DD: articles that entered PubMed on or after it. Required.",
    )
    new.add_argument("--until", type=date.fromisoformat, help="Last day, YYYY-MM-DD, included. Default: today.")
    new.add_argument("--json", action="store_true", help="Print JSON instead of text.")

    grocy = _add_command(
        sub,
        "grocy",
        "The household pantry on the Grocy instance set in .env. Subcommands: setup, list, product, stock, sync, import, recipe.",
    )
    grocy_sub = grocy.add_subparsers(
        dest="grocy_command", required=True, metavar="<subcommand>", help="Run 'pt grocy <subcommand> --help' for its options."
    )
    _add_command(
        grocy_sub,
        "setup",
        "Prepare the instance for the pantry: create the unit 'g' and the product userfields yazio (text), "
        "yazio_id (text) and always_home (checkbox, 'Sempre in casa'). Creates only what is missing; "
        "locations are not created, add them in Grocy.",
    )
    grocy_list = _add_command(
        grocy_sub,
        "list",
        "Every pantry product, by name: id, always_home, grams in stock, nearest best_before_date, yazio, "
        "yazio_id, location, created_on (local day of its creation in Grocy); --json adds the description, "
        "HTML once edited in the Grocy UI, and the barcodes (EANs). An always_home product shows no grams; any "
        "other product out of stock shows 0.",
        example_key="grocy list",
    )
    grocy_list.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    product = _add_command(grocy_sub, "product", "Create, change or delete pantry products. Subcommands: add, update, delete.")
    product_sub = product.add_subparsers(
        dest="product_command", required=True, metavar="<subcommand>", help="Run 'pt grocy product <subcommand> --help' for its options."
    )
    product_add = _add_command(
        product_sub,
        "add",
        "Create a product in grams (stock and purchase unit 'g'), with no quantity. Checked first: the name "
        "is not empty and no product has it (case ignored), the location exists, --yazio and --yazio-id come "
        "together. Invalid input writes nothing and exits with code 2. With --ean (YAZIO is called: run it "
        "outside the sandbox): a product with that barcode is printed and nothing changes; else a product "
        "with the yazio_id of the YAZIO product carrying the EAN gets the barcode; else a product is created "
        "with the barcode, mapped to that YAZIO product, or named after the EasyCoop catalogue product with "
        "the EAN when YAZIO has none. An EAN in neither writes nothing and exits with code 2.",
        example_key="grocy product add",
    )
    product_add.add_argument(
        "name", nargs="?", metavar="NAME",
        help="Product name, unique in Grocy. Optional with --ean: the YAZIO name, else the catalogue name.",
    )
    product_add.add_argument("--location", required=True, help="Name of an existing Grocy location. Required.")
    product_add.add_argument(
        "--ean", help="Barcode digits on the package; the YAZIO mapping comes from it, so not with --yazio or --yazio-id."
    )
    _add_product_fields(product_add)
    product_add.add_argument(
        "--always-home", action="store_true", help="Always at home (always rebought, or shared): no quantity is kept."
    )
    product_update = _add_command(
        product_sub,
        "update",
        "Change only the fields passed; the others keep their value. Checked first: the id exists, a new "
        "name is not empty nor another product's, the location exists, the product ends up with both "
        "yazio and yazio_id or neither. Invalid input writes nothing and exits with code 2.",
        example_key="grocy product update",
    )
    product_update.add_argument("product_id", type=int, metavar="ID", help="Grocy product id, as 'grocy list' shows it.")
    product_update.add_argument("--name", help="New name.")
    product_update.add_argument("--location", help="Name of an existing Grocy location.")
    _add_product_fields(product_update, clearable=True)
    product_update.add_argument(
        "--always-home",
        action=argparse.BooleanOptionalAction,
        help="Mark as always at home, or with --no-always-home as a product with a counted quantity.",
    )
    product_delete = _add_command(
        product_sub, "delete", "Delete a product. An unknown id deletes nothing and exits with code 2.", example_key="grocy product delete"
    )
    product_delete.add_argument("product_id", type=int, metavar="ID", help="Grocy product id, as 'grocy list' shows it.")

    stock = _add_command(grocy_sub, "stock", "Change the grams in stock of a product. Subcommands: add, set.")
    stock_sub = stock.add_subparsers(
        dest="stock_command", required=True, metavar="<subcommand>", help="Run 'pt grocy stock <subcommand> --help' for its options."
    )
    stock_add = _add_command(
        stock_sub,
        "add",
        "Add a purchase, in grams. Checked first: grams above 0, the id exists, the product is not always at "
        "home. Invalid input writes nothing and exits with code 2.",
        example_key="grocy stock add",
    )
    _add_stock_arguments(stock_add, "Grams bought, above 0.", "Printed date of the purchase")
    stock_set = _add_command(
        stock_sub,
        "set",
        "Set the grams counted at home after a check; 0 empties the product. The diary entries of the "
        "product that 'grocy sync' would count (same window, GROCY_SYNC_LOOKBACK_DAYS days ago to today, and "
        "same rule) are recorded as already counted, so the sync does not take them off again: the count "
        "already left them out, days without a sync included. Checked first: grams 0 or above, the id "
        "exists, the product is not always at home. Invalid input writes nothing and exits with code 2.",
        example_key="grocy stock set",
    )
    _add_stock_arguments(stock_set, "Grams counted, 0 or above.", "Printed date of any grams the count adds")

    grocy_sync = _add_command(
        grocy_sub,
        "sync",
        "Take off the Grocy stock what the YAZIO diary logged, from GROCY_SYNC_LOOKBACK_DAYS days ago (default "
        "7) to today, never later days. Counted: product entries (not recipes nor quick entries) whose food_id "
        "is the yazio_id of a product not always at home, of a day not before the product was created in "
        "Grocy, not taken off before (grocy_consumed). One line per entry: day, product, grams, grams left. "
        "When Grocy holds fewer grams it takes off what is there and prints the missing grams: recount it.",
        example_key="grocy sync",
    )
    grocy_sync.add_argument(
        "--dry-run", action="store_true", help="Print the same lines without writing to Grocy or to grocy_consumed."
    )
    grocy_import = _add_command(
        grocy_sub,
        "import",
        "One-off migration of the pantry of plan_inputs.yaml to Grocy, one product per entry, in grams. An "
        "entry without a stock block becomes always_home with no quantity. An entry with one gets the grams "
        "its count has left (packages x package_g minus the diary grams of its yazio_id from counted to "
        "today), best_before = use_by or never expires, and the diary entries taken off go to grocy_consumed "
        "so the sync does not take them off again; at 0 g or less it is not imported. A product with the "
        "same name already in Grocy is skipped, so running it again duplicates nothing; one left with no "
        "grams by a run stopped halfway gets them. An invalid file or a missing location writes nothing and "
        "exits with code 2.",
        example_key="grocy import",
    )
    grocy_import.add_argument("--location", required=True, help="Name of the existing Grocy location of every product. Required.")
    grocy_import.add_argument(
        "--dry-run", action="store_true", help="Print the same lines without writing to Grocy or to grocy_consumed."
    )
    recipe = _add_command(
        grocy_sub, "recipe", "Store approved Recipes as Grocy recipes, a record only, or list them. Subcommands: add, list."
    )
    recipe_sub = recipe.add_subparsers(
        dest="recipe_command", required=True, metavar="<subcommand>", help="Run 'pt grocy recipe <subcommand> --help' for its options."
    )
    recipe_add = _add_command(
        recipe_sub,
        "add",
        "Store an approved Recipe as a Grocy recipe: the record, then one row per ingredient in grams (unit "
        "'g'); an ingredient of a product always at home is not checked against the stock. The description "
        "holds the date, the steps, the values per portion, the source and the warning not to use 'Consuma' "
        "(consume) on it, since 'grocy sync' already takes the diary grams off. Checked first: the name is not "
        "empty and no Grocy recipe has it (case ignored), base_servings is 1 or more, the date is a day, at "
        "least one step and one ingredient, every product_id exists, grams above 0. Invalid input writes "
        "nothing and exits with code 2. If an ingredient row fails, the recipe is deleted again.",
        example_key="grocy recipe add",
    )
    recipe_add.add_argument(
        "recipe",
        type=read_recipe_file,
        metavar="RECIPE",
        help="JSON file, kept in the session scratchpad, never in the repo: 'name', 'base_servings' (portions, "
        "whole number), 'date' (YYYY-MM-DD), 'source_url' (text or null), 'steps' (list of texts), "
        "'per_serving' ('kcal', 'protein_g', 'carbs_g', 'fat_g'), 'ingredients' (list of 'product_id', the "
        "Grocy id of 'grocy list', and 'grams' for all the portions).",
    )
    recipe_list = _add_command(
        recipe_sub,
        "list",
        "Every Grocy recipe, by name: id, name, portions, ingredients with grams and product, description.",
        example_key="grocy recipe list",
    )
    recipe_list.add_argument("--json", action="store_true", help="Print JSON instead of text.")

    return parser


def _add_stock_arguments(cmd: argparse.ArgumentParser, grams_help: str, date_help: str) -> None:
    cmd.add_argument("product_id", type=int, metavar="ID", help="Grocy product id, as 'grocy list' shows it.")
    cmd.add_argument("grams", type=float, metavar="GRAMS", help=grams_help)
    cmd.add_argument(
        "--best-before", type=date.fromisoformat, help=f"{date_help}, YYYY-MM-DD. Default: never expires ({NEVER_EXPIRES})."
    )


def _add_product_fields(cmd: argparse.ArgumentParser, clearable: bool = False) -> None:
    clear = ' An empty value ("") clears it.' if clearable else ""
    cmd.add_argument("--yazio", help=f"The product as the YAZIO diary shows it, 'Name (Brand)'.{clear}")
    cmd.add_argument("--yazio-id", help=f"YAZIO product id, the 'food_id' of 'meals --json'.{clear}")
    cmd.add_argument("--note", help=f"Free text stored as the product description.{clear}")


def _add_command(
    sub: argparse._SubParsersAction, name: str, help_text: str, example_key: str | None = None
) -> argparse.ArgumentParser:
    # example_key tells apart subcommands that share a name, e.g. 'measure list' and 'grocy list'.
    example = EXAMPLES.get(example_key or name)
    return sub.add_parser(
        name,
        help=help_text,
        description=help_text,
        epilog=f"example:\n  {example}" if example else None,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def _add_range_options(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "--from",
        dest="start",
        type=date.fromisoformat,
        help=f"First day, YYYY-MM-DD. Default: the last {DEFAULT_DAYS} days up to --to.",
    )
    cmd.add_argument("--to", dest="end", type=date.fromisoformat, help="Last day, YYYY-MM-DD. Default: today.")


def read_plan_file(path: str) -> dict[str, object]:
    """Load a ``diary write`` plan file; used as an argparse ``type``, so errors exit with code 2.

    @param path: Path of the JSON file.
    @return: The parsed top-level object.
    @throws argparse.ArgumentTypeError: Unreadable file, invalid JSON, or not a JSON object.
    """
    return _read_json_object(path, "'date' and 'entries'")


def read_recipe_file(path: str) -> dict[str, object]:
    """Load a ``grocy recipe add`` file; used as an argparse ``type``, so errors exit with code 2.

    @param path: Path of the JSON file.
    @return: The parsed top-level object.
    @throws argparse.ArgumentTypeError: Unreadable file, invalid JSON, or not a JSON object.
    """
    return _read_json_object(path, "'name', 'ingredients' and the other recipe fields")


def _read_json_object(path: str, fields: str) -> dict[str, object]:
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
    cells = [[_cell(getattr(r, n)) for n in names] for r in rows]
    widths = [max(len(n), *(len(c[i]) for c in cells)) for i, n in enumerate(names)]
    line = lambda values: "  ".join(v.ljust(w) for v, w in zip(values, widths))  # noqa: E731
    return "\n".join([line(names), line(["-" * w for w in widths]), *(line(c) for c in cells)])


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
            f"{s.started_at.astimezone(tz):%Y-%m-%d %H:%M}  {s.name}  {_cell(s.duration_min)} min  "
            f"{_cell(s.kcal)} kcal  volume {s.volume_kg:.0f} kg"
        )
        for e in s.exercises:
            sets = ", ".join(_format_set(w) for w in e.sets) or "-"
            out.append(f"    {e.name} [{e.equipment}]: {sets}")
    return "\n".join(out)


def render_papers(papers: Sequence[Paper]) -> str:
    """Format feed articles as a line of PMID, date, journal and areas, then the indented title.

    @param papers: ``Paper`` instances, in the order to print.
    @return: Text; empty when there are no articles.
    """
    out: list[str] = []
    for p in papers:
        out.append(f"{p.pmid}  {p.published}  {p.journal}  [{', '.join(p.areas)}]")
        out.append(f"    {p.title}")
    return "\n".join(out)


def render_meals(entries: Sequence[MealEntry]) -> str:
    """Format food entries as a subtotal line per day and meal plus one line per food.

    Subtotals add up the rounded values shown below them, so the lines always sum.

    @param entries: ``MealEntry`` instances, already ordered by day and meal.
    @return: Text, or a placeholder line when there are no entries.
    """
    if not entries:
        return "(no data)"
    out: list[str] = []
    for (day, meal), group in groupby(entries, key=lambda e: (e.day, e.meal)):
        items = list(group)
        total = lambda attr: sum(getattr(e, attr) for e in items)  # noqa: E731
        out.append(f"{day} {meal}  {_macros(total('kcal'), total('protein_g'), total('carb_g'), total('fat_g'))}")
        for e in items:
            amount = "" if e.amount is None else f" {e.amount:g} {e.unit or ''}".rstrip()
            out.append(f"    {e.name}{amount}: {_macros(e.kcal, e.protein_g, e.carb_g, e.fat_g)}")
    return "\n".join(out)


def _macros(kcal: int, protein_g: int, carb_g: int, fat_g: int) -> str:
    return f"{kcal} kcal  P {protein_g}  C {carb_g}  F {fat_g}"


def _format_set(w: WorkSet) -> str:
    if w.reps is not None and w.weight_kg is not None:
        return f"{w.reps}x{w.weight_kg:g}kg"
    if w.reps is not None:
        return f"{w.reps} reps"
    if w.duration_s is not None:
        return f"{w.duration_s}s"
    return "?"


def _cell(value: object) -> str:
    return "-" if value is None else str(value)


def _to_json(rows: Sequence[object]) -> str:
    return _dump_json([asdict(r) if is_dataclass(r) and not isinstance(r, type) else r for r in rows])


def _dump_json(data: object) -> str:
    return json.dumps(data, default=str, indent=2)


def _run_garmin(command: str, start: date, end: date) -> Sequence[Any]:
    settings = load_garmin_settings()
    client = GarminClient(settings)
    client.login(prompt_mfa=lambda: input("Garmin MFA code: "))
    if command == "login":
        print(f"Logged in. Tokens saved to {settings.tokenstore}")
        return []
    service = GarminService(client)
    handlers: dict[str, Callable[[date, date], Sequence[Any]]] = {
        "summary": service.daily_summaries,
        "weight": service.weigh_ins,
        "sleep": service.sleep_nights,
        "activities": service.activities,
    }
    return handlers[command](start, end)


def _run_technogym(start: date, end: date) -> list[WorkoutSession]:
    client = TechnogymClient(load_technogym_settings())
    client.login()
    return TechnogymService(client).workout_sessions(start, end)


def _run_hevy(start: date, end: date) -> list[WorkoutSession]:
    client = HevyClient(load_hevy_settings())
    return HevyService(client).workout_sessions(start, end)


def _pubmed_service() -> PubMedService:
    return PubMedService(PubMedClient(load_pubmed_settings()))


def _grocy_service() -> GrocyService:
    return GrocyService(GrocyClient(load_grocy_settings()))


def _catalogue_service() -> CatalogueService:
    settings = load_easycoop_settings()
    repository = CatalogueRepository(load_database_path())
    return CatalogueService(EasyCoopClient(settings), repository, settings.page_size, settings.prices_page_size)


def _grocy_ean_service() -> EanProductService:
    # Settings first: a missing one exits 2 before any Grocy call or YAZIO login.
    search_settings = load_yazio_search_settings()
    # YAZIO is logged in to only when the EAN is not among the Grocy barcodes.
    return EanProductService(_grocy_service(), _catalogue_service(), _yazio_service, search_settings)


def _grocy_stock_service(diary: Callable[[], DiaryReader] | None = None) -> GrocyStockService:
    settings = load_grocy_settings()
    client = GrocyClient(settings)
    # The diary is built only by a recount or a sync, so a purchase needs no YAZIO login.
    return GrocyStockService(
        client,
        GrocyService(client),
        ConsumedRepository(load_database_path()),
        diary or _yazio_service,
        settings.sync_lookback_days,
    )


def _grocy_importer() -> PantryImporter:
    client = GrocyClient(load_grocy_settings())
    # The diary is read, logging in to YAZIO, only when an entry with a stock is imported.
    return PantryImporter(client, GrocyService(client), ConsumedRepository(load_database_path()), _yazio_service)


def _yazio_service() -> YazioService:
    client = YazioClient(load_yazio_settings())
    client.login()
    return YazioService(client)


def _run_yazio(command: str, start: date, end: date) -> Sequence[Any]:
    service = _yazio_service()
    handlers: dict[str, Callable[[date, date], Sequence[Any]]] = {
        "intake": service.daily_intake,
        "meals": service.meal_entries,
    }
    return handlers[command](start, end)


def run_goals(args: argparse.Namespace, service: YazioService) -> int:
    """Handle ``goals``: print the day's kcal and macro goals as a one-row table or a JSON object.

    @param args: Parsed CLI arguments for the ``goals`` command.
    @param service: YAZIO service with a logged-in client.
    @return: Process exit code.
    """
    goals = service.daily_goals(args.day or date.today())
    print(_dump_json(asdict(goals)) if args.json else render_table([goals]))
    return 0


def run_yazio_search(args: argparse.Namespace, service: YazioService, settings: YazioSearchSettings) -> int:
    """Handle ``yazio search``: print the products matching a name as a table or JSON.

    @param args: Parsed CLI arguments for the ``yazio search`` command.
    @param service: YAZIO service with a logged-in client.
    @param settings: ``sex``, ``countries`` and ``locales`` sent with the query.
    @return: Process exit code 0; a blank query never gets here (``search_query`` rejects it).
    @throws YazioError: The search failed; ``main`` maps it to exit code 3 or 5.
    """
    candidates = service.search_products(args.query, settings)
    print(_to_json(candidates) if args.json else render_table(candidates))
    return 0


def run_log(args: argparse.Namespace, service: YazioService) -> int:
    """Handle ``log``: write one quick entry and print its id.

    @param args: Parsed CLI arguments for the ``log`` command.
    @param service: YAZIO service with a logged-in client.
    @return: Process exit code.
    """
    day = args.day or date.today()
    entry_id = service.log_quick_entry(day, args.meal, args.name, args.kcal, args.protein, args.carb, args.fat)
    print(f"Logged '{args.name}' ({args.kcal:g} kcal) on {day} as {args.meal}. Entry id: {entry_id}")
    return 0


def run_diary(args: argparse.Namespace, service: YazioService, today: date) -> int:
    """Handle ``diary write`` and ``diary delete``.

    @param args: Parsed CLI arguments for the ``diary`` command.
    @param service: YAZIO service with a logged-in client.
    @param today: Reference day; plans for earlier days are rejected.
    @return: Process exit code: 0 on success, 2 on an invalid plan (nothing written) or an
        invalid entry id (nothing deleted), 5 if a write failed (the entries still in the
        diary, if any, are printed).
    @throws YazioError: A read or a deletion failed; ``main`` maps it to exit code 5.
    """
    if args.diary_command == "delete":
        try:
            service.delete_entries(args.entry_ids)
        except InvalidEntryIdsError as exc:
            print(f"Nothing deleted, {exc}", file=sys.stderr)
            return 2
        # YAZIO answers 204 to unknown ids too, so a typo in an id goes unnoticed.
        print(f"Deleted {len(args.entry_ids)} entries (YAZIO does not report ids that were not in the diary).")
        return 0
    try:
        written = service.write_plan(args.plan, today, allow_filled=args.allow_filled)
    except InvalidPlanError as exc:
        print(f"Nothing written, {exc}", file=sys.stderr)
        return 2
    except PlanWriteError as exc:
        print(f"Plan not written: {exc}", file=sys.stderr)
        if exc.leftover_ids:
            print(f"Delete them by hand: {PROG} diary delete {' '.join(exc.leftover_ids)}", file=sys.stderr)
        return 5
    if args.json:
        print(_to_json(written))
    else:
        print(render_table(written))
        print(f"Wrote {len(written)} entries for {args.plan['date']}.")
    return 0


def sync_grocy_after_diary_write(diary: YazioService, today: date, out: TextIO | None = None) -> None:
    """Run ``grocy sync`` after a diary write that succeeded, reporting a failure instead of raising it.

    The diary is already written, so no sync failure changes the exit code of the write.

    @param diary: YAZIO service that wrote the diary; the sync reads the diary through it, without a second login.
    @param today: Last diary day the sync reads: entries of a plan for a later day wait for their day.
    @param out: Stream of the sync report; ``None`` is stdout.
    """
    try:
        consumptions = _grocy_stock_service(lambda: diary).sync(today)
    except SyncRecordError as exc:
        # Running the sync again would take the entry off twice: the message names the recount to make instead.
        print(f"Diary written, Grocy sync stopped: {exc}", file=sys.stderr)
        return
    except (ConfigError, GrocyError, YazioError, requests.RequestException, sqlite3.Error) as exc:
        print(f"Diary written, but the Grocy sync failed: {exc}. Run '{PROG} grocy sync' to take it off the pantry.", file=sys.stderr)
        return
    print(render_sync(consumptions, dry_run=False), file=out)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI.

    @param argv: Arguments without the program name; ``None`` reads ``sys.argv``.
    @return: Process exit code.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    product_add = args.command == "grocy" and args.grocy_command == "product" and args.product_command == "add"
    if product_add:
        _check_product_add(parser, args)
    if args.command == "measure":
        return run_measure(args, MeasurementRepository(load_database_path()))
    if args.command == "catalog":
        try:
            service = _catalogue_service()
        except ConfigError as exc:
            print(f"Configuration error: {exc}", file=sys.stderr)
            return 2
        return run_catalog(args, service)
    if args.command == "research":
        return run_research(args, _pubmed_service(), date.today())
    start, end = resolve_range(getattr(args, "start", None), getattr(args, "end", None), date.today())
    try:
        if args.command == "log":
            yazio = _yazio_service()
            code = run_log(args, yazio)
            if code == 0:
                sync_grocy_after_diary_write(yazio, date.today())
            return code
        if args.command == "diary":
            yazio = _yazio_service()
            code = run_diary(args, yazio, date.today())
            if code == 0 and args.diary_command == "write":
                # JSON on stdout must stay parseable: the sync report goes to stderr then.
                sync_grocy_after_diary_write(yazio, date.today(), sys.stderr if args.json else None)
            return code
        if args.command == "goals":
            return run_goals(args, _yazio_service())
        if args.command == "yazio" and args.yazio_command == "search":
            # Settings first: a missing one exits 2 before the login round-trip.
            search_settings = load_yazio_search_settings()
            return run_yazio_search(args, _yazio_service(), search_settings)
        if args.command == "grocy" and args.grocy_command == "stock":
            return run_grocy_stock(args, _grocy_stock_service(), date.today())
        if args.command == "grocy" and args.grocy_command == "sync":
            return run_grocy_sync(args, _grocy_stock_service(), date.today())
        if args.command == "grocy" and args.grocy_command == "import":
            return run_grocy_import(args, _grocy_importer(), date.today())
        if product_add and args.ean is not None:
            return run_grocy_ean(args, _grocy_ean_service())
        if args.command == "grocy":
            return run_grocy(args, _grocy_service())
        if args.command in WORKOUT_COMMANDS:
            sessions = _run_hevy(start, end) if args.source == "hevy" else _run_technogym(start, end)
            print(_to_json(sessions) if args.json else render_workouts(sessions))
            return 0
        if args.command in YAZIO_COMMANDS:
            rows = _run_yazio(args.command, start, end)
        else:
            rows = _run_garmin(args.command, start, end)
            if args.command == "login":
                return 0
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

    if args.json:
        print(_to_json(rows))
    elif args.command == "meals":
        print(render_meals(rows))
    else:
        print(render_table(rows))
    return 0


def run_grocy(args: argparse.Namespace, service: GrocyService) -> int:
    """Handle ``grocy setup``, ``grocy list``, ``grocy product add/update/delete`` and ``grocy recipe add/list``.

    @param args: Parsed CLI arguments for the ``grocy`` command.
    @param service: Grocy service.
    @return: Process exit code: 0 on success, 2 on invalid product or recipe input (nothing changed).
    @throws GrocyError: A Grocy call failed; ``main`` maps it to exit code 3 (key rejected) or 5.
    """
    if args.grocy_command == "setup":
        print(render_setup(service.setup()))
    elif args.grocy_command == "list":
        products = service.list_products()
        print(_to_json(products) if args.json else render_table(products, skip=PRODUCT_TABLE_SKIP))
    elif args.grocy_command == "recipe" and args.recipe_command == "list":
        recipes = service.list_recipes()
        print(_to_json(recipes) if args.json else render_recipes(recipes))
    elif args.grocy_command == "recipe":
        try:
            recipe_id = service.add_recipe(args.recipe)
        except InvalidInputError as exc:
            print(f"Nothing written, {exc}", file=sys.stderr)
            return 2
        print(f"Created Grocy recipe {recipe_id} '{str(args.recipe['name']).strip()}'.")
    else:
        try:
            print(_run_grocy_product(args, service))
        except InvalidInputError as exc:
            print(f"Nothing changed, {exc}", file=sys.stderr)
            return 2
    return 0


def _check_product_add(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Reject the ``grocy product add`` argument combinations argparse cannot express; exits with code 2."""
    if args.ean is None and args.name is None:
        parser.error("grocy product add needs NAME or --ean")
    if args.ean is not None and (args.yazio is not None or args.yazio_id is not None):
        parser.error("--ean looks up the YAZIO product itself: leave out --yazio and --yazio-id")


def run_grocy_ean(args: argparse.Namespace, service: EanProductService) -> int:
    """Handle ``grocy product add --ean``: find or create the product with that barcode and print it.

    @param args: Parsed CLI arguments for ``grocy product add`` with ``--ean``.
    @param service: The EAN path over Grocy, YAZIO and the catalogue.
    @return: Process exit code: 0 on success, 2 on invalid input or an EAN in neither YAZIO nor
        the catalogue, 5 if the catalogue copy cannot be read (nothing changed in either case).
    @throws GrocyError: A Grocy call failed; ``main`` maps it to exit code 3 (key rejected) or 5.
    @throws YazioError: The YAZIO search failed; ``main`` maps it to exit code 3 or 5.
    """
    try:
        result = service.find_or_add_product(args.ean, args.location, args.name, args.always_home, args.note)
    except InvalidInputError as exc:
        print(f"Nothing changed, {exc}", file=sys.stderr)
        return 2
    except sqlite3.Error as exc:
        # The catalogue is read only when YAZIO has no product with the EAN, before any write.
        print(f"Nothing changed, the EasyCoop catalogue copy could not be read: {exc}", file=sys.stderr)
        return 5
    print(render_ean_product(result, args.ean.strip()))
    return 0


def render_ean_product(result: EanProduct, ean: str) -> str:
    """Describe what ``grocy product add --ean`` did, then the product as a ``grocy list`` row.

    @param result: Outcome of ``EanProductService.find_or_add_product``.
    @param ean: The barcode looked up.
    @return: Text for the terminal.
    """
    product = result.product
    label = f"product {product.id} '{product.name}'"
    if result.outcome == EanOutcome.EXISTING:
        message = f"Product {product.id} '{product.name}' already has barcode {ean}: nothing changed."
    elif result.outcome == EanOutcome.BARCODE_ADDED:
        message = f"Product {product.id} '{product.name}' already has the YAZIO product of barcode {ean}: added the barcode."
    elif product.yazio_id:
        message = f"Created {label} with barcode {ean}, mapped to YAZIO '{product.yazio}'."
    else:
        # Rule 5 of "Pantry": until it has a yazio_id, the sync cannot take its grams off.
        message = (
            f"Created {label} with barcode {ean}, not found in YAZIO: map it with "
            f"'{PROG} grocy product update {product.id} --yazio ... --yazio-id ...' once it is in the diary."
        )
    return "\n".join([message, render_table([product], skip=PRODUCT_TABLE_SKIP)])


def render_recipes(recipes: Sequence[GrocyRecipe]) -> str:
    """Describe each Grocy recipe: a heading, one line per ingredient, then the description.

    @param recipes: Recipes as ``GrocyService.list_recipes`` returns them.
    @return: One block per recipe, separated by a blank line.
    """
    if not recipes:
        return "No Grocy recipes."
    blocks: list[str] = []
    for recipe in recipes:
        servings = "serving" if recipe.base_servings == 1 else "servings"
        lines = [f"{recipe.id}  {recipe.name}  ({recipe.base_servings:g} {servings})"]
        width = max((len(f"{line.grams:g}") for line in recipe.ingredients), default=0)
        lines += [
            f"    {line.grams:>{width}g} g  {line.product or 'deleted product'} (product {line.product_id})"
            for line in recipe.ingredients
        ]
        lines += [f"  {text}" for text in (recipe.description or "").splitlines()]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _run_grocy_product(args: argparse.Namespace, service: GrocyService) -> str:
    if args.product_command == "add":
        new = NewProduct(
            name=args.name, location=args.location, yazio=args.yazio, yazio_id=args.yazio_id,
            always_home=args.always_home, note=args.note,
        )
        return f"Created product {service.add_product(new)} '{args.name.strip()}'."
    if args.product_command == "update":
        changes = ProductChanges(
            name=args.name, location=args.location, yazio=args.yazio, yazio_id=args.yazio_id,
            always_home=args.always_home, note=args.note,
        )
        service.update_product(args.product_id, changes)
        return f"Updated product {args.product_id}."
    return f"Deleted product {args.product_id} '{service.delete_product(args.product_id)}'."


def run_grocy_stock(args: argparse.Namespace, service: GrocyStockService, today: date) -> int:
    """Handle ``grocy stock add`` and ``grocy stock set``.

    @param args: Parsed CLI arguments for the ``grocy stock`` command.
    @param service: Grocy stock service.
    @param today: Day of a recount; ``stock set`` records the diary entries up to that day.
    @return: Process exit code: 0 on success, 2 on invalid input (nothing changed), 5 if
        Grocy was changed but the diary entries could not be recorded (the command to run
        again is printed).
    @throws GrocyError: A Grocy call failed; ``main`` maps it to exit code 3 (key rejected) or 5.
    @throws YazioError: The diary could not be read; ``main`` maps it to exit code 3 or 5.
    """
    try:
        if args.stock_command == "add":
            print(render_stock_added(service.add_stock(args.product_id, args.grams, args.best_before), args.grams))
        else:
            print(render_stock_set(service.set_stock(args.product_id, args.grams, today, args.best_before), today))
    except InvalidProductError as exc:
        print(f"Nothing changed, {exc}", file=sys.stderr)
        return 2
    except StockRecordError as exc:
        print(f"Recount only half done: {exc}", file=sys.stderr)
        return 5
    return 0


def run_grocy_sync(args: argparse.Namespace, service: GrocyStockService, today: date) -> int:
    """Handle ``grocy sync [--dry-run]``.

    @param args: Parsed CLI arguments for the ``grocy sync`` command.
    @param service: Grocy stock service.
    @param today: Last diary day the sync reads.
    @return: Process exit code: 0 on success, 5 if an entry was taken off in Grocy but
        could not be recorded (the recount to make is printed).
    @throws GrocyError: A Grocy call failed; ``main`` maps it to exit code 3 (key rejected) or 5.
    @throws YazioError: The diary could not be read; ``main`` maps it to exit code 3 or 5.
    """
    try:
        consumptions = service.sync(today, dry_run=args.dry_run)
    except SyncRecordError as exc:
        print(f"Sync stopped: {exc}", file=sys.stderr)
        return 5
    print(render_sync(consumptions, args.dry_run))
    return 0


def run_grocy_import(args: argparse.Namespace, importer: PantryImporter, today: date) -> int:
    """Handle ``grocy import [--dry-run] --location LOC`` from ``PLAN_INPUTS_PATH``.

    @param args: Parsed CLI arguments for the ``grocy import`` command.
    @param importer: Pantry importer.
    @param today: Last diary day taken off the counted grams.
    @return: Process exit code: 0 on success, 2 on an invalid file or a missing location or
        gram unit (nothing written), 5 if a product got its grams but its diary entries could
        not be recorded (the recount to run is printed) or ``grocy_consumed`` could not be read.
    @throws GrocyError: A Grocy call failed; ``main`` maps it to exit code 3 (key rejected) or 5.
    @throws YazioError: The diary could not be read; ``main`` maps it to exit code 3 or 5.
    """
    try:
        imported = importer.import_pantry(read_pantry(PLAN_INPUTS_PATH), args.location, today, dry_run=args.dry_run)
    except (InvalidPlanInputsError, InvalidProductError) as exc:
        print(f"Nothing imported, {exc}", file=sys.stderr)
        return 2
    except ImportRecordError as exc:
        print(f"Import stopped: {exc}", file=sys.stderr)
        return 5
    except sqlite3.Error as exc:
        # Only the read of grocy_consumed can raise it here, before any write: a failed
        # record comes as ImportRecordError.
        print(f"Nothing imported, grocy_consumed could not be read: {exc}", file=sys.stderr)
        return 5
    print(render_import(imported, args.location, args.dry_run))
    return 0


def render_import(imported: Sequence[ImportedEntry], location: str, dry_run: bool) -> str:
    """Describe what ``grocy import`` did with each pantry entry, or would do in a dry run.

    @param imported: Outcome of ``PantryImporter.import_pantry``.
    @param location: Grocy location of the products.
    @param dry_run: Whether nothing was written.
    @return: A header, one line per entry in file order, and a count per outcome.
    """
    header = f"Dry run, nothing written. The import would do, location '{location}':" if dry_run else f"Imported to Grocy, location '{location}':"
    lines = [header, *(_import_line(entry) for entry in imported)]
    counts = {outcome: sum(entry.outcome == outcome for entry in imported) for outcome in ImportOutcome}
    lines.append(
        f"{len(imported)} pantry entries: {counts[ImportOutcome.CREATED]} created, {counts[ImportOutcome.STOCKED]} stocked, "
        f"{counts[ImportOutcome.EXISTING]} already in Grocy, {counts[ImportOutcome.EMPTY]} not imported (no grams left)."
    )
    return "\n".join(lines)


def _import_line(entry: ImportedEntry) -> str:
    product = f"product {entry.product_id} '{entry.name}'" if entry.product_id is not None else f"'{entry.name}'"
    if entry.outcome == ImportOutcome.EXISTING:
        detail = "already in Grocy, skipped"
    elif entry.outcome == ImportOutcome.EMPTY:
        detail = f"{entry.grams:g} g left, not imported"
    elif entry.always_home:
        detail = "always at home"
    else:
        best_before = f"best before {entry.best_before}" if entry.best_before else "never expires"
        noun = "entry" if entry.recorded == 1 else "entries"
        detail = f"{entry.grams:g} g, {best_before}, {entry.recorded} diary {noun} recorded as counted"
    return f"{entry.outcome.value:<9} {product}: {detail}"


def render_sync(consumptions: Sequence[Consumption], dry_run: bool) -> str:
    """Describe what ``grocy sync`` took off the stock, or would take off in a dry run.

    @param consumptions: Outcome of ``GrocyStockService.sync``.
    @param dry_run: Whether nothing was written.
    @return: A header, then one line per consumption with day, product, grams and grams
        left, plus the missing grams when the stock ran short.
    """
    prefix = "Dry run, nothing written. " if dry_run else ""
    if not consumptions:
        return f"{prefix}Nothing to take off: no new diary entry of a counted pantry product."
    lines = [f"{prefix}The sync would take off:" if dry_run else "Taken off Grocy:"]
    for c in consumptions:
        line = f"{c.day}  product {c.product_id} '{c.name}': {c.grams:g} g, {c.left:g} g left"
        if c.missing > 0:
            line += f"; only {c.taken:g} g in Grocy, {c.missing:g} g missing: recount it"
        lines.append(line)
    return "\n".join(lines)


def render_stock_added(change: StockChange, grams: float) -> str:
    """Describe a purchase added with ``grocy stock add``.

    @param change: Outcome of ``GrocyStockService.add_stock``.
    @param grams: Grams added.
    @return: One line with the grams added and those now in stock.
    """
    return f"Added {grams:g} g to product {change.product_id} '{change.name}': {change.grams:g} g in stock."


def render_stock_set(change: StockChange, day: date) -> str:
    """Describe a recount made with ``grocy stock set``.

    @param change: Outcome of ``GrocyStockService.set_stock``.
    @param day: Day of the recount, the last diary day recorded.
    @return: One line with the grams set, one with the diary entries recorded.
    """
    entries = "entry" if change.marked == 1 else "entries"
    return (
        f"Product {change.product_id} '{change.name}' set to {change.grams:g} g.\n"
        f"{change.marked} diary {entries} up to {day} recorded as already counted."
    )


def render_setup(result: SetupResult) -> str:
    """Describe what ``grocy setup`` created and what was already on the instance.

    @param result: Outcome of ``GrocyService.setup``.
    @return: One line for the created objects, one for those already present (omitted when none).
    """
    lines = [f"Created: {', '.join(result.created)}" if result.created else "Nothing to create: the instance is already set up."]
    if result.existing:
        lines.append(f"Already present: {', '.join(result.existing)}")
    return "\n".join(lines)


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
    print(_to_json(rows) if args.json else render_table(rows))
    return 0


def run_research(args: argparse.Namespace, service: PubMedService, today: date) -> int:
    """Handle ``research new``: list the feed articles of the range as text or JSON.

    @param args: Parsed CLI arguments for the ``research`` command.
    @param service: PubMed service.
    @param today: Default last day of the range.
    @return: Process exit code: 0 on success, 2 if ``--since`` is after the last day,
        5 on a PubMed or network failure.
    """
    since, until = args.since, args.until or today
    if since > until:
        print(f"--since ({since}) is after the last day ({until}).", file=sys.stderr)
        return 2
    try:
        papers = service.new_papers(since, until)
    except (PubMedError, requests.RequestException) as exc:
        print(f"Remote service error: {exc}", file=sys.stderr)
        return 5
    if args.json:
        print(_to_json(papers))
        return 0
    if papers:
        print(render_papers(papers))
    print(f"{len(papers)} articles entered PubMed from {since} to {until}.")
    return 0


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
    return _dump_json({
        "synced_at": None if result.synced_at is None else result.synced_at.isoformat(),
        "prices_synced_at": None if result.prices_synced_at is None else result.prices_synced_at.isoformat(),
        "excluded_without_nutrition": result.excluded_without_nutrition,
        "products": [asdict(row) for row in result.rows],
    })


def _describe_failures(coverage: NutritionCoverage) -> str:
    return f"{coverage.parse_failures} parse failures (kcal or protein missing)"


if __name__ == "__main__":
    sys.exit(main())
