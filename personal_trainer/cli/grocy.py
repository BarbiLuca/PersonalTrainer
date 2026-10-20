"""Grocy pantry commands: ``grocy setup|list|product|stock|sync|import|recipe``, and the sync after a diary write."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import date
from typing import Callable, Sequence, TextIO

import requests

from personal_trainer.cli import catalog, yazio
from personal_trainer.cli.common import (
    PROG,
    UsageError,
    add_command,
    positive_int,
    read_json_object,
    remote_errors_to_exit_codes,
    render_table,
    to_json,
)
from personal_trainer.config import ConfigError, load_database_path, load_grocy_settings, load_yazio_search_settings
from personal_trainer.grocy.client import GrocyClient, GrocyError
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
    OpenedPackage,
    ProductChanges,
    SetupResult,
    StockChange,
)
from personal_trainer.grocy.repository import ConsumedRepository
from personal_trainer.grocy.service import GrocyService, InvalidInputError, InvalidProductError, PantryFilter
from personal_trainer.grocy.stock import NEVER_EXPIRES, DiaryReader, GrocyStockService, StockRecordError, SyncRecordError
from personal_trainer.plan_inputs import PLAN_INPUTS_PATH, InvalidPlanInputsError, read_pantry
from personal_trainer.yazio.client import YazioError
from personal_trainer.yazio.service import YazioService

# Pantry product fields left out of table rows (a description can be a paragraph of HTML,
# barcodes are a list, the table is wide enough without opened_on): --json holds them.
PRODUCT_TABLE_SKIP = ("description", "barcodes", "opened_on")


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``grocy``.

    @param sub: Subparsers of the root parser.
    """
    grocy = add_command(
        sub,
        "grocy",
        "The household pantry on the Grocy instance set in .env. Subcommands: setup, list, product, stock, sync, import, recipe.",
    )
    grocy_sub = grocy.add_subparsers(
        dest="grocy_command", required=True, metavar="<subcommand>", help="Run 'pt grocy <subcommand> --help' for its options."
    )
    pantry_handler = remote_errors_to_exit_codes(_handle_pantry)
    setup = add_command(
        grocy_sub,
        "setup",
        "Prepare the instance for the pantry: create the unit 'g' and the product userfields yazio (text), "
        "yazio_id (text) and always_home (checkbox, 'Sempre in casa'). Creates only what is missing; "
        "locations are not created, add them in Grocy.",
        "pt grocy setup",
    )
    setup.set_defaults(handler=pantry_handler)
    grocy_list = add_command(
        grocy_sub,
        "list",
        "Every pantry product, by name: id, always_home, grams in stock, nearest best_before_date, yazio, "
        "yazio_id, location, created_on (local day of its creation in Grocy), opened_grams (the part of grams "
        "in an opened package, 'grocy stock open') and opened_best_before_date (their nearest due date); --json "
        "adds the description, HTML once edited in the Grocy UI, the barcodes (EANs) and opened_on (first day "
        "of the opened grams). An always_home product shows no grams, only those of its open package; any "
        "other product out of stock shows 0. The filters combine: a product must "
        "meet all of them.",
        'pt grocy list --at-home --search "skyr"\n  pt grocy list --id 21 --json',
    )
    grocy_list.add_argument(
        "--at-home", action="store_true", help="Keep only always_home products and those with grams above 0."
    )
    grocy_list.add_argument(
        "--search",
        metavar="TEXT",
        help="Keep the products with TEXT in the name or the description, case ignored. A description edited "
        "in the Grocy UI is HTML: TEXT matches it as stored and without its tags and entities (&nbsp;, &amp;).",
    )
    grocy_list.add_argument(
        "--id",
        dest="product_id",
        type=int,
        metavar="N",
        help="Keep one product, by Grocy id. An id the pantry lacks exits with code 2 and prints no product.",
    )
    grocy_list.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    grocy_list.set_defaults(handler=pantry_handler)
    product = add_command(grocy_sub, "product", "Create, change or delete pantry products. Subcommands: add, update, delete.")
    product_sub = product.add_subparsers(
        dest="product_command", required=True, metavar="<subcommand>", help="Run 'pt grocy product <subcommand> --help' for its options."
    )
    product_add = add_command(
        product_sub,
        "add",
        "Create a product in grams (stock and purchase unit 'g'), with no quantity. Checked first: the name "
        "is not empty and no product has it (case ignored), the location exists, --yazio and --yazio-id come "
        "together. Invalid input writes nothing and exits with code 2. With --ean (YAZIO is called: run it "
        "outside the sandbox): a product with that barcode is printed and nothing changes; else a product "
        "with the yazio_id of the YAZIO product carrying the EAN gets the barcode; else a product is created "
        "with the barcode, mapped to that YAZIO product, or named after the EasyCoop catalogue product with "
        "the EAN when YAZIO has none. An EAN in neither writes nothing and exits with code 2.",
        'pt grocy product add "Skyr" --location Fridge --yazio "Skyr (Milbona)" --yazio-id <YAZIO product id> '
        "--always-home\n  pt grocy product add --ean 8001120722416 --location Dispensa",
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
    product_add.set_defaults(handler=remote_errors_to_exit_codes(_handle_product_add))
    product_update = add_command(
        product_sub,
        "update",
        "Change only the fields passed; the others keep their value. Checked first: the id exists, a new "
        "name is not empty nor another product's, the location exists, the product ends up with both "
        "yazio and yazio_id or neither. Invalid input writes nothing and exits with code 2.",
        'pt grocy product update 7 --location Dispensa --note "(P2, report 2026-10-12)"',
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
    product_update.set_defaults(handler=pantry_handler)
    product_delete = add_command(
        product_sub, "delete", "Delete a product. An unknown id deletes nothing and exits with code 2.", "pt grocy product delete 7"
    )
    product_delete.add_argument("product_id", type=int, metavar="ID", help="Grocy product id, as 'grocy list' shows it.")
    product_delete.set_defaults(handler=pantry_handler)

    stock = add_command(grocy_sub, "stock", "Change the grams in stock of a product. Subcommands: add, set, open.")
    stock.set_defaults(handler=remote_errors_to_exit_codes(_handle_stock))
    stock_sub = stock.add_subparsers(
        dest="stock_command", required=True, metavar="<subcommand>", help="Run 'pt grocy stock <subcommand> --help' for its options."
    )
    stock_add = add_command(
        stock_sub,
        "add",
        "Add a purchase, in grams. Checked first: grams above 0, the id exists, the product is not always at "
        "home. Invalid input writes nothing and exits with code 2.",
        "pt grocy stock add 7 355 --best-before 2027-03-01",
    )
    _add_stock_arguments(stock_add, "Grams bought, above 0.", "Printed date of the purchase")
    stock_set = add_command(
        stock_sub,
        "set",
        "Set the grams counted at home after a check; 0 empties the product. The diary entries of the "
        "product that 'grocy sync' would count (same window, GROCY_SYNC_LOOKBACK_DAYS days ago to today, and "
        "same rule) are recorded as already counted, so the sync does not take them off again: the count "
        "already left them out, days without a sync included. An always_home product is counted only while "
        "it has an open package ('stock open'), and only that package: 0 closes it. Checked first: grams 0 or "
        "above, the id exists, an always_home product has an open package of at least those grams. Invalid "
        "input writes nothing and exits with code 2.",
        "pt grocy stock set 7 319",
    )
    _add_stock_arguments(stock_set, "Grams counted, 0 or above.", "Printed date of any grams the count adds")
    stock_open = add_command(
        stock_sub,
        "open",
        "Mark grams of a product as an opened package. Grocy moves their due date to today plus the days the "
        "product keeps once opened, unless the printed date is nearer, and every later consumption ('grocy "
        "sync' included) takes off the opened grams first; 'grocy list' shows them as opened_grams and "
        "opened_best_before_date. --days-after-open is stored on the product, so the next package of it opens "
        "without it. A product that keeps a quantity opens grams of its closed stock. An always_home product "
        "keeps no closed stock: the package enters Grocy here, with --best-before, and 'grocy sync' takes off "
        "it the diary entries from the opening day on, until it is finished. Checked first: grams above 0 "
        "(and not above the closed grams of a product that keeps a quantity), the id exists, days given or "
        "already stored. Invalid input writes nothing and exits with code 2.",
        "pt grocy stock open 21 400 --days-after-open 2",
    )
    stock_open.add_argument("product_id", type=int, metavar="ID", help="Grocy product id, as 'grocy list' shows it.")
    stock_open.add_argument("grams", type=float, metavar="GRAMS", help="Grams opened, above 0.")
    stock_open.add_argument(
        "--days-after-open",
        type=positive_int,
        metavar="N",
        help="Days the label gives once opened, 1 or more. Default: the days stored on the product.",
    )
    stock_open.add_argument(
        "--best-before",
        type=date.fromisoformat,
        help="Printed date of the package of an always_home product, YYYY-MM-DD; a product that keeps a quantity "
        f"got it with 'stock add'. Default: never expires ({NEVER_EXPIRES}).",
    )

    grocy_sync = add_command(
        grocy_sub,
        "sync",
        "Take off the Grocy stock what the YAZIO diary logged, from GROCY_SYNC_LOOKBACK_DAYS days ago (default "
        "7) to today, never later days. Counted: product entries (not recipes nor quick entries) whose food_id "
        "is the yazio_id of a product not always at home, of a day not before the product was created in "
        "Grocy, not taken off before (grocy_consumed); and those of an always_home product with an open "
        "package ('stock open'), from its opening day on. One line per entry: day, product, grams, grams left. "
        "When Grocy holds fewer grams it takes off what is there and prints the missing grams: recount it "
        "(for an always_home open package: it is finished).",
        "pt grocy sync --dry-run\n  pt grocy sync",
    )
    grocy_sync.add_argument(
        "--dry-run", action="store_true", help="Print the same lines without writing to Grocy or to grocy_consumed."
    )
    grocy_sync.set_defaults(handler=remote_errors_to_exit_codes(_handle_sync))
    grocy_import = add_command(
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
        "pt grocy import --dry-run --location Dispensa\n  pt grocy import --location Dispensa",
    )
    grocy_import.add_argument("--location", required=True, help="Name of the existing Grocy location of every product. Required.")
    grocy_import.add_argument(
        "--dry-run", action="store_true", help="Print the same lines without writing to Grocy or to grocy_consumed."
    )
    grocy_import.set_defaults(handler=remote_errors_to_exit_codes(_handle_import))
    recipe = add_command(
        grocy_sub, "recipe", "Store approved Recipes as Grocy recipes, a record only, or list them. Subcommands: add, list."
    )
    recipe.set_defaults(handler=pantry_handler)
    recipe_sub = recipe.add_subparsers(
        dest="recipe_command", required=True, metavar="<subcommand>", help="Run 'pt grocy recipe <subcommand> --help' for its options."
    )
    recipe_add = add_command(
        recipe_sub,
        "add",
        "Store an approved Recipe as a Grocy recipe: the record, then one row per ingredient in grams (unit "
        "'g'); an ingredient of a product always at home is not checked against the stock. The description "
        "holds the date, the steps, the values per portion, the source and the warning not to use 'Consuma' "
        "(consume) on it, since 'grocy sync' already takes the diary grams off. Checked first: the name is not "
        "empty and no Grocy recipe has it (case ignored), base_servings is 1 or more, the date is a day, at "
        "least one step and one ingredient, every product_id exists, grams above 0. Invalid input writes "
        "nothing and exits with code 2. If an ingredient row fails, the recipe is deleted again.",
        "pt grocy recipe add recipe.json\n"
        '  with recipe.json: {"name": "Piselli allo skyr", "base_servings": 2, "date": "2026-10-18",\n'
        '    "source_url": null, "steps": ["Scalda i piselli.", "Unisci lo skyr."],\n'
        '    "per_serving": {"kcal": 210, "protein_g": 18.5, "carbs_g": 20, "fat_g": 3},\n'
        '    "ingredients": [{"product_id": 9, "grams": 280}, {"product_id": 8, "grams": 150}]}',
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
    recipe_list = add_command(
        recipe_sub,
        "list",
        "Every Grocy recipe, by name: id, name, portions, ingredients with grams and product, description.",
        "pt grocy recipe list --json",
    )
    recipe_list.add_argument("--json", action="store_true", help="Print JSON instead of text.")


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


def read_recipe_file(path: str) -> dict[str, object]:
    """Load a ``grocy recipe add`` file; used as an argparse ``type``, so errors exit with code 2.

    @param path: Path of the JSON file.
    @return: The parsed top-level object.
    @throws argparse.ArgumentTypeError: Unreadable file, invalid JSON, or not a JSON object.
    """
    return read_json_object(path, "'name', 'ingredients' and the other recipe fields")


def _grocy_service() -> GrocyService:
    return GrocyService(GrocyClient(load_grocy_settings()))


def _grocy_ean_service() -> EanProductService:
    # Settings first: a missing one exits 2 before any Grocy call or YAZIO login.
    search_settings = load_yazio_search_settings()
    # YAZIO is logged in to only when the EAN is not among the Grocy barcodes.
    return EanProductService(_grocy_service(), catalog._catalogue_service(), yazio._yazio_service, search_settings)


def _grocy_stock_service(diary: Callable[[], DiaryReader] | None = None) -> GrocyStockService:
    settings = load_grocy_settings()
    client = GrocyClient(settings)
    # The diary is built only by a recount or a sync, so a purchase needs no YAZIO login.
    return GrocyStockService(
        client,
        GrocyService(client),
        ConsumedRepository(load_database_path()),
        diary or yazio._yazio_service,
        settings.sync_lookback_days,
    )


def _grocy_importer() -> PantryImporter:
    client = GrocyClient(load_grocy_settings())
    # The diary is read, logging in to YAZIO, only when an entry with a stock is imported.
    return PantryImporter(client, GrocyService(client), ConsumedRepository(load_database_path()), yazio._yazio_service)


def _handle_pantry(args: argparse.Namespace) -> int:
    return run_grocy(args, _grocy_service())


def _handle_product_add(args: argparse.Namespace) -> int:
    _check_product_add(args)
    if args.ean is not None:
        return run_grocy_ean(args, _grocy_ean_service())
    return run_grocy(args, _grocy_service())


def _handle_stock(args: argparse.Namespace) -> int:
    return run_grocy_stock(args, _grocy_stock_service(), date.today())


def _handle_sync(args: argparse.Namespace) -> int:
    return run_grocy_sync(args, _grocy_stock_service(), date.today())


def _handle_import(args: argparse.Namespace) -> int:
    return run_grocy_import(args, _grocy_importer(), date.today())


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


def run_grocy(args: argparse.Namespace, service: GrocyService) -> int:
    """Handle ``grocy setup``, ``grocy list``, ``grocy product add/update/delete`` and ``grocy recipe add/list``.

    @param args: Parsed CLI arguments for the ``grocy`` command.
    @param service: Grocy service.
    @return: Process exit code: 0 on success, 2 on invalid product or recipe input (nothing changed) or on a
        ``grocy list --id`` the pantry lacks.
    @throws GrocyError: A Grocy call failed; ``main`` maps it to exit code 3 (key rejected) or 5.
    """
    if args.grocy_command == "setup":
        print(render_setup(service.setup()))
    elif args.grocy_command == "list":
        products = service.list_products()
        if args.product_id is not None and not PantryFilter(product_id=args.product_id).apply(products):
            print(f"no pantry product with id {args.product_id}", file=sys.stderr)
            return 2
        products = PantryFilter(args.at_home, args.search, args.product_id).apply(products)
        print(to_json(products) if args.json else render_table(products, skip=PRODUCT_TABLE_SKIP))
    elif args.grocy_command == "recipe" and args.recipe_command == "list":
        recipes = service.list_recipes()
        print(to_json(recipes) if args.json else render_recipes(recipes))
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


def _check_product_add(args: argparse.Namespace) -> None:
    """Reject the ``grocy product add`` argument combinations argparse cannot express.

    @throws UsageError: NAME and --ean both missing, or --ean with --yazio or --yazio-id; ``main`` exits with code 2.
    """
    if args.ean is None and args.name is None:
        raise UsageError("grocy product add needs NAME or --ean")
    if args.ean is not None and (args.yazio is not None or args.yazio_id is not None):
        raise UsageError("--ean looks up the YAZIO product itself: leave out --yazio and --yazio-id")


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
    """Handle ``grocy stock add``, ``grocy stock set`` and ``grocy stock open``.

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
        elif args.stock_command == "open":
            print(render_stock_opened(service.open_stock(args.product_id, args.grams, args.days_after_open, args.best_before)))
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
        left, plus the missing grams when the stock ran short (for the open package of an
        always_home product, that it is finished).
    """
    prefix = "Dry run, nothing written. " if dry_run else ""
    if not consumptions:
        return f"{prefix}Nothing to take off: no new diary entry of a counted pantry product."
    lines = [f"{prefix}The sync would take off:" if dry_run else "Taken off Grocy:"]
    for c in consumptions:
        line = f"{c.day}  product {c.product_id} '{c.name}': {c.grams:g} g, {c.left:g} g left"
        if c.missing > 0 and c.open_package:
            line += f"; open package finished, the other {c.missing:g} g came from the next one"
        elif c.missing > 0:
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


def render_stock_opened(opened: OpenedPackage) -> str:
    """Describe an opening made with ``grocy stock open``.

    @param opened: Outcome of ``GrocyStockService.open_stock``.
    @return: One line with the grams opened, the days once opened, and every opened gram with their nearest due date.
    """
    due = opened.opened_best_before_date.isoformat() if opened.opened_best_before_date else "no date"
    return (
        f"Opened {opened.grams:g} g of product {opened.product_id} '{opened.name}', {opened.days_after_open} days "
        f"once opened: {opened.opened_grams:g} g open, due {due}."
    )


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
