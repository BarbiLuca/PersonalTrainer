"""YAZIO food database commands: ``yazio search|product|recipe``; the YAZIO login shared by the diary and pantry commands."""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict, fields

from personal_trainer.cli.common import (
    add_command,
    cell,
    dump_json,
    remote_errors_to_exit_codes,
    render_grid,
    render_table,
    to_json,
)
from personal_trainer.config import YazioSearchSettings, load_yazio_search_settings, load_yazio_settings
from personal_trainer.yazio.client import YazioClient, YazioNotFoundError
from personal_trainer.yazio.models import NutrientValues, ProductDetail, RecipeDetail
from personal_trainer.yazio.service import YazioService, invalid_id_problem, is_yazio_id


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``yazio``.

    @param sub: Subparsers of the root parser.
    """
    yazio = add_command(sub, "yazio", "Read-only lookups in the YAZIO food database. Subcommands: search, product, recipe.")
    yazio_sub = yazio.add_subparsers(
        dest="yazio_command",
        required=True,
        metavar="<subcommand>",
        help="Run 'pt yazio <subcommand> --help' for its options.",
    )
    yazio_search = add_command(
        yazio_sub,
        "search",
        "Find YAZIO products by name, best match first (up to 50): name, brand, product_id, language, "
        "verified, base_unit, then kcal, protein, carbs and fat per 100 g (per 100 ml when base_unit is ml), "
        "and the EANs ('-' when the product has none). The EANs take one more YAZIO call per result (about 2 s for 50). "
        "Results can mix languages (with YAZIO_SEARCH_COUNTRIES=IT, 'zucchine' returns German products too): pick the Italian one. "
        "Needs YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES in .env. A blank query exits with code 2.",
        'pt yazio search "zucchine"\n  pt yazio search "petto di pollo" --json',
    )
    yazio_search.add_argument("query", type=search_query, metavar="QUERY", help="Words to search, e.g. a food name.")
    yazio_search.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    yazio_search.set_defaults(handler=remote_errors_to_exit_codes(_handle_search))

    yazio_product = add_command(
        yazio_sub,
        "product",
        "Show YAZIO products by id, one row each: name, brand, product_id, EANs, base_unit, verified, then "
        "kcal, protein, carbs, fat, fibre, sugars, saturated fat and salt per 100 g (per 100 ml when base_unit "
        "is ml; '-' when YAZIO has no value, a real 0 stays 0), and the servings the app offers, in base units "
        "(e.g. 'portion 100'). Ids: food_id of 'pt meals --json' (kind product) or yazio_id of a Grocy product. "
        "A malformed id exits with code 2 before the login; an id YAZIO lacks (e.g. a recipe id) exits with code 2 "
        "and prints no product.",
        "pt yazio product c08be6af-6eef-4b37-8fe7-cd1bdff0d8cd\n"
        "  pt yazio product c08be6af-6eef-4b37-8fe7-cd1bdff0d8cd a33799e2-becf-11e6-b7cb-e0071b8a8723 --json",
    )
    yazio_product.add_argument("product_ids", nargs="+", type=yazio_id, metavar="ID", help="One or more product ids.")
    yazio_product.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    yazio_product.set_defaults(handler=remote_errors_to_exit_codes(_handle_product))

    yazio_recipe = add_command(
        yazio_sub,
        "recipe",
        "Show one YAZIO recipe: name, portion_count and the cooked grams one portion stands for (1 or 10 g under "
        "the cooked-weight method, see README; none for a recipe with real portions such as 'Humus di ceci'), "
        "kcal and nutrients per portion and, in cooked grams, per 100 g cooked; then the ingredients with brand, "
        "amount, base_unit and product_id. A recipe in cooked grams is planned in grams, one with real portions "
        "in portions. Id: food_id of 'pt meals --json' (kind recipe). A malformed id exits with code 2 before "
        "the login; an id YAZIO lacks (e.g. a product id) exits with code 2.",
        "pt yazio recipe 03c0cfea-ad48-4a8e-bb60-c6922bf418bc\n  pt yazio recipe 03c0cfea-ad48-4a8e-bb60-c6922bf418bc --json",
    )
    yazio_recipe.add_argument("recipe_id", type=yazio_id, metavar="ID", help="Recipe id.")
    yazio_recipe.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    yazio_recipe.set_defaults(handler=remote_errors_to_exit_codes(_handle_recipe))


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


def yazio_id(value: str) -> str:
    """Check a product or recipe id; used as an argparse ``type``, so a malformed one exits with code 2 before the login.

    @param value: The id as typed.
    @return: The id unchanged.
    @throws argparse.ArgumentTypeError: The id is not a UUID, the shape of every YAZIO id.
    """
    if not is_yazio_id(value):
        raise argparse.ArgumentTypeError(invalid_id_problem(value))
    return value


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
    candidates = service.search_products(args.query, settings, with_eans=True)
    print(to_json(candidates) if args.json else render_table(candidates))
    return 0


def _handle_product(args: argparse.Namespace) -> int:
    return run_yazio_product(args, _yazio_service())


def _handle_recipe(args: argparse.Namespace) -> int:
    return run_yazio_recipe(args, _yazio_service())


def run_yazio_product(args: argparse.Namespace, service: YazioService) -> int:
    """Handle ``yazio product``: print the products as a table or JSON, or name every id YAZIO lacks.

    @param args: Parsed CLI arguments for the ``yazio product`` command.
    @param service: YAZIO service with a logged-in client.
    @return: Process exit code: 0, or 2 when an id is not a YAZIO product (nothing printed on stdout).
    @throws YazioError: A read failed for another reason; ``main`` maps it to exit code 3 or 5.
    """
    products: list[ProductDetail] = []
    missing: list[str] = []
    for product_id in args.product_ids:
        try:
            products.append(service.product(product_id))
        except YazioNotFoundError:
            missing.append(product_id)
    if missing:
        for product_id in missing:
            print(f"product {product_id} not found in YAZIO (a recipe id? use 'pt yazio recipe')", file=sys.stderr)
        return 2
    print(to_json(products) if args.json else render_table(products))
    return 0


def run_yazio_recipe(args: argparse.Namespace, service: YazioService) -> int:
    """Handle ``yazio recipe``: print the recipe as text or JSON.

    @param args: Parsed CLI arguments for the ``yazio recipe`` command.
    @param service: YAZIO service with a logged-in client.
    @return: Process exit code: 0, or 2 when the id is not a YAZIO recipe.
    @throws YazioError: The read failed for another reason; ``main`` maps it to exit code 3 or 5.
    """
    try:
        recipe = service.recipe(args.recipe_id)
    except YazioNotFoundError:
        print(f"recipe {args.recipe_id} not found in YAZIO (a product id? use 'pt yazio product')", file=sys.stderr)
        return 2
    print(dump_json(asdict(recipe)) if args.json else render_recipe(recipe))
    return 0


def render_recipe(recipe: RecipeDetail) -> str:
    """Format a recipe: name and id, how it is planned, its values per portion (and per 100 g cooked), its ingredients.

    @param recipe: The recipe.
    @return: Text with a values table and an ingredients table.
    """
    if recipe.grams_per_portion is None:
        portions = f"{recipe.portion_count:g} portions, real portions (not in cooked grams): plan it in portions."
    else:
        portions = (
            f"{recipe.portion_count:g} portions, 1 portion = {recipe.grams_per_portion} g cooked "
            f"({recipe.cooked_g:g} g cooked in all): plan it in cooked grams."
        )
    values = [("portion", recipe.per_portion)]
    if recipe.per_100g_cooked is not None:
        values.append(("100 g cooked", recipe.per_100g_cooked))
    names = [f.name for f in fields(NutrientValues)]
    table = render_grid(["per", *names], [[per, *(cell(getattr(v, n)) for n in names)] for per, v in values])
    return "\n".join([f"{recipe.name} ({recipe.recipe_id})", portions, "", table, "", "Ingredients:", render_table(recipe.ingredients)])
