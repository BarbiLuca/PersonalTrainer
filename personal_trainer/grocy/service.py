"""Business-level access to the Grocy household pantry."""

from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from typing import Any, Iterable, Mapping, TypeGuard
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from personal_trainer.grocy.client import GrocyApiError, GrocyClient, GrocyError
from personal_trainer.grocy.models import (
    GrocyRecipe,
    NewProduct,
    NewRecipe,
    PantryProduct,
    ProductChanges,
    RecipeIngredient,
    RecipeLine,
    ServingValues,
    SetupResult,
    UserfieldSpec,
)

# Every pantry quantity is in grams: products use this unit for stock and purchase.
GRAM_UNIT = "g"
PRODUCTS = "products"
LOCATIONS = "locations"
QUANTITY_UNITS = "quantity_units"
USERFIELDS = "userfields"
RECIPES = "recipes"
RECIPES_POS = "recipes_pos"
PRODUCT_BARCODES = "product_barcodes"
# Product field: days the product keeps once opened; Grocy's default 0 keeps the printed date.
DAYS_AFTER_OPEN = "default_best_before_days_after_open"
# One row per stock entry (a purchase, or the part of it opened), with its ``open`` flag.
STOCK_ENTRIES = "stock"
# Grocy also stores meal plan days as recipes; the ones people write are of this type.
NORMAL_RECIPE = "normal"
# A Grocy recipe is a record only: "Consuma" (consume) would take off the stock grams
# that ``grocy sync`` already takes off through the diary.
NO_CONSUME_WARNING = (
    "ATTENZIONE: non usare 'Consuma' su questa ricetta: le quantità le scala già la sincronizzazione con YAZIO, "
    "si sottrarrebbero due volte. Registra il pasto in YAZIO come sempre."
)
SERVING_KEYS = ("kcal", "protein_g", "carbs_g", "fat_g")
USERFIELD_TEXT = "text-single-line"
USERFIELD_CHECKBOX = "checkbox"
# Userfield names of the products.
YAZIO = "yazio"
YAZIO_ID = "yazio_id"
ALWAYS_HOME = "always_home"
PRODUCT_USERFIELDS = (
    # The product as the YAZIO diary shows it, "Name (Brand)".
    UserfieldSpec(YAZIO, "YAZIO", USERFIELD_TEXT),
    # The YAZIO product id, which ``grocy sync`` matches against diary entries.
    UserfieldSpec(YAZIO_ID, "ID YAZIO", USERFIELD_TEXT),
    # Always at home (always rebought, or shared with the household): no quantity is kept.
    UserfieldSpec(ALWAYS_HOME, "Sempre in casa", USERFIELD_CHECKBOX),
)
# How Grocy stores a ticked checkbox userfield; unticked is "0", never set is null.
CHECKED = "1"
UNCHECKED = "0"


# An HTML tag of a description edited in the Grocy UI (Summernote editor).
_HTML_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class PantryFilter:
    """Which products ``grocy list`` keeps; every criterion left empty keeps all products."""

    at_home: bool = False  # only always_home products and those with grams above 0
    search: str | None = None  # text in the name or the description, case ignored
    product_id: int | None = None

    def apply(self, products: Iterable[PantryProduct]) -> list[PantryProduct]:
        """The products meeting every criterion, in their order.

        @param products: Pantry products, as ``GrocyService.list_products`` returns them.
        @return: The products kept.
        """
        return [product for product in products if self._matches(product)]

    def _matches(self, product: PantryProduct) -> bool:
        if self.product_id is not None and product.id != self.product_id:
            return False
        if self.at_home and not (product.always_home or (product.grams or 0) > 0):
            return False
        if self.search is not None:
            needle = self.search.casefold()
            if not any(needle in text.casefold() for text in (product.name, *_description_texts(product.description))):
                return False
        return True


def _description_texts(description: str | None) -> tuple[str, ...]:
    """A description as stored and as read: text edited in the Grocy UI comes back as HTML
    (``Colazione&nbsp;<b>fissa</b>``), so a search also tries it without tags and entities."""
    if description is None:
        return ()
    return description, html.unescape(_HTML_TAG.sub("", description)).replace("\xa0", " ")


class InvalidInputError(ValueError):
    """A pantry command failed validation before any write; ``problems`` lists every failed check."""

    def __init__(self, problems: list[str]) -> None:
        """
        @param problems: One line per failed check.
        """
        super().__init__("invalid input:\n" + "\n".join(f"  {p}" for p in problems))
        self.problems = problems


class InvalidProductError(InvalidInputError):
    """A product command failed validation before any write."""


class InvalidRecipeError(InvalidInputError):
    """A recipe file failed validation before any write."""


class ProductWriteError(GrocyError):
    """A product was created but its userfields or barcode could not be written, and deleting it failed too."""


class RecipeWriteError(GrocyError):
    """A Grocy recipe was created but an ingredient row could not be written, and deleting it failed too."""


class GrocyService:
    """Pantry operations on top of the raw Grocy client."""

    def __init__(self, client: GrocyClient, local_zone: tzinfo | None = None) -> None:
        """
        @param client: Grocy client.
        @param local_zone: Zone of the diary days, in which creation days are given;
            ``None`` means the system's local zone.
        """
        self._client = client
        self._local_zone = local_zone

    def setup(self) -> SetupResult:
        """Create the gram unit and the product userfields the pantry needs, skipping those already there.

        An object counts as present by name: the unit named ``g``, a userfield of
        ``products`` with the same name. Running it again creates nothing.

        @return: Labels of what was created and of what already existed.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a creation.
        """
        created: list[str] = []
        existing: list[str] = []

        unit_names = {unit["name"] for unit in self._client.get_objects(QUANTITY_UNITS)}
        label = f"unit {GRAM_UNIT}"
        if GRAM_UNIT in unit_names:
            existing.append(label)
        else:
            self._client.create_object(QUANTITY_UNITS, {"name": GRAM_UNIT, "name_plural": GRAM_UNIT})
            created.append(label)

        field_names = {
            field["name"] for field in self._client.get_objects(USERFIELDS) if field["entity"] == PRODUCTS
        }
        for spec in PRODUCT_USERFIELDS:
            label = f"userfield {spec.name}"
            if spec.name in field_names:
                existing.append(label)
                continue
            self._client.create_object(
                USERFIELDS,
                {
                    "entity": PRODUCTS,
                    "name": spec.name,
                    "caption": spec.caption,
                    "type": spec.type,
                    "show_as_column_in_tables": 1,
                },
            )
            created.append(label)

        return SetupResult(created=created, existing=existing)

    def add_product(self, product: NewProduct) -> int:
        """Create a pantry product in grams, with its userfields, its note as description and its
        barcode, if any; no quantity.

        @param product: The product to create.
        @return: Id of the created product.
        @throws InvalidProductError: If a check fails; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a write; a product created before
            its userfields or its barcode failed is deleted again.
        @throws ProductWriteError: If that deletion fails too; the message names the command to run.
        """
        problems: list[str] = []
        name = self._checked_name(product.name, self._client.get_objects(PRODUCTS), problems)
        location_id = self._location_id(product.location, problems)
        yazio, yazio_id = _clean(product.yazio), _clean(product.yazio_id)
        _check_yazio_pair(yazio, yazio_id, problems)
        unit_id = self._gram_unit_id(problems)
        if problems:
            raise InvalidProductError(problems)

        payload: dict[str, Any] = {"name": name, "location_id": location_id, "qu_id_stock": unit_id, "qu_id_purchase": unit_id}
        note = _clean(product.note)
        if note:
            payload["description"] = note
        product_id = int(self._client.create_object(PRODUCTS, payload)["created_object_id"])
        userfields: dict[str, Any] = {ALWAYS_HOME: _checkbox(product.always_home)}
        if yazio:
            userfields = {YAZIO: yazio, YAZIO_ID: yazio_id, **userfields}
        barcode = _clean(product.barcode)
        try:
            self._client.set_userfields(PRODUCTS, product_id, userfields)
            if barcode:
                self._create_barcode(product_id, barcode)
        except GrocyError as exc:
            # A product without its userfields would be wrongly counted as not always
            # at home and never matched to the diary, and one without its barcode would
            # be created again by the next 'product add --ean': take it back out.
            try:
                self._client.delete_object(PRODUCTS, product_id)
            except GrocyError as cleanup_exc:
                raise ProductWriteError(
                    f"{exc}; product {product_id} was created without its userfields or barcode and could not be "
                    f"deleted ({cleanup_exc}): delete it with 'pt grocy product delete {product_id}'"
                ) from exc
            raise
        return product_id

    def add_barcode(self, product_id: int, barcode: str) -> None:
        """Add a barcode (EAN) to a product's barcodes.

        @param product_id: Id of the product.
        @param barcode: The barcode; surrounding spaces are ignored.
        @throws InvalidProductError: If no product has this id or the barcode is blank; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses the read or the write.
        """
        code = _clean(barcode)
        if not code:
            raise InvalidProductError(["the barcode is empty"])
        _find_product(self._client.get_objects(PRODUCTS), product_id)
        self._create_barcode(product_id, code)

    def find_product_by_barcode(self, barcode: str) -> PantryProduct | None:
        """The pantry product with this barcode among its barcodes.

        @param barcode: The barcode; surrounding spaces are ignored.
        @return: The product as ``list_products`` gives it, or ``None`` when no product has it.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read, or names no time zone this machine knows.
        """
        code = _clean(barcode)
        return next((product for product in self.list_products() if code in product.barcodes), None)

    def _create_barcode(self, product_id: int, barcode: str) -> None:
        # Grocy fills the barcode's unit (qu_id) with the product's own (checked 2026-10-18).
        self._client.create_object(PRODUCT_BARCODES, {"product_id": product_id, "barcode": barcode})

    def product_setup_problems(self, location: str) -> list[str]:
        """What keeps ``add_product`` from creating products at this location: a missing location or gram unit.

        @param location: Name of the Grocy location the products would go to.
        @return: One line per problem; empty when products can be created there.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read.
        """
        problems: list[str] = []
        self._location_id(location, problems)
        self._gram_unit_id(problems)
        return problems

    def update_product(self, product_id: int, changes: ProductChanges) -> None:
        """Change only the given fields of a product; the others keep their value.

        The yazio/yazio_id pair is checked on the product as it would be after the
        change, so a product created in the Grocy UI can get both at once, and one
        already mapped can get a new id alone.

        @param product_id: Id of the product.
        @param changes: Fields to change.
        @throws InvalidProductError: If a check fails; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a write. The product fields are
            written before the userfields, so a failure on the userfields leaves the first
            written.
        """
        products = self._client.get_objects(PRODUCTS)
        current = _find_product(products, product_id)
        if changes == ProductChanges():
            raise InvalidProductError(["nothing to change: pass at least one field"])

        problems: list[str] = []
        fields: dict[str, Any] = {}
        if changes.name is not None:
            fields["name"] = self._checked_name(changes.name, products, problems, own_id=product_id)
        if changes.location is not None:
            fields["location_id"] = self._location_id(changes.location, problems)
        if changes.note is not None:
            fields["description"] = _clean(changes.note)

        userfields: dict[str, Any] = {}
        if changes.yazio is not None:
            userfields[YAZIO] = _clean(changes.yazio)
        if changes.yazio_id is not None:
            userfields[YAZIO_ID] = _clean(changes.yazio_id)
        if userfields:
            stored = current.get("userfields") or {}
            after = {key: _clean(stored.get(key)) for key in (YAZIO, YAZIO_ID)} | userfields
            _check_yazio_pair(after[YAZIO], after[YAZIO_ID], problems)
        if changes.always_home is not None:
            userfields[ALWAYS_HOME] = _checkbox(changes.always_home)
        if problems:
            raise InvalidProductError(problems)

        if fields:
            self._client.update_object(PRODUCTS, product_id, fields)
        if userfields:
            self._client.set_userfields(PRODUCTS, product_id, userfields)

    def delete_product(self, product_id: int) -> str:
        """Delete a product; Grocy deletes its userfield values with it.

        @param product_id: Id of the product.
        @return: Name of the deleted product.
        @throws InvalidProductError: If no product has this id; nothing is deleted.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses the read or the deletion.
        """
        product = _find_product(self._client.get_objects(PRODUCTS), product_id)
        self._client.delete_object(PRODUCTS, product_id)
        return str(product["name"])

    def days_after_open(self, product_id: int) -> int:
        """The days a product keeps once opened, as stored on it (``default_best_before_days_after_open``).

        @param product_id: Id of the product.
        @return: The days; 0 when none are stored, Grocy's default.
        @throws InvalidProductError: If no product has this id.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses the read.
        """
        return int(_find_product(self._client.get_objects(PRODUCTS), product_id).get(DAYS_AFTER_OPEN) or 0)

    def set_days_after_open(self, product_id: int, days: int) -> None:
        """Store the days a product keeps once opened; Grocy applies them to every later opening.

        @param product_id: Id of the product.
        @param days: Days, 1 or more.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses the write, e.g. an unknown id.
        """
        self._client.update_object(PRODUCTS, product_id, {DAYS_AFTER_OPEN: days})

    def list_products(self) -> list[PantryProduct]:
        """Every product of the pantry with its userfields, grams in stock, nearest due date,
        location, local creation day and barcodes.

        @return: Products sorted by name, case ignored.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read, or names no time zone this machine knows.
        """
        locations = {int(location["id"]): location["name"] for location in self._client.get_objects(LOCATIONS)}
        stock = {int(row["product_id"]): row for row in self._client.get_stock()}
        barcodes: dict[int, list[str]] = {}
        for row in sorted(self._client.get_objects(PRODUCT_BARCODES), key=lambda row: int(row["id"])):
            barcodes.setdefault(int(row["product_id"]), []).append(str(row["barcode"]))
        opened = self._opened_entries()
        instance_zone = self._instance_zone()
        products = [
            self._to_pantry_product(
                row,
                stock.get(int(row["id"])),
                locations,
                self._created_on(row, instance_zone),
                tuple(barcodes.get(int(row["id"]), ())),
                opened.get(int(row["id"]), _OpenedEntries()),
            )
            for row in self._client.get_objects(PRODUCTS)
        ]
        return sorted(products, key=lambda product: product.name.casefold())

    def add_recipe(self, raw: Mapping[str, Any]) -> int:
        """Store an approved Recipe as a Grocy recipe: the record, then one gram row per ingredient.

        The description holds the day, the steps, the values per portion, the source and
        the warning not to use "Consuma" on it. An ingredient of a product always at home
        is not checked against the stock, which such a product does not keep.

        @param raw: The parsed ``RECIPE.json``: ``name``, ``base_servings``, ``date``,
            ``source_url``, ``steps``, ``per_serving``, ``ingredients``.
        @return: Id of the created Grocy recipe.
        @throws InvalidRecipeError: If a check fails; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a write; a recipe created before an
            ingredient row failed is deleted again, with the rows already written.
        @throws RecipeWriteError: If that deletion fails too; the message names the recipe to delete.
        """
        products = {int(row["id"]): row for row in self._client.get_objects(PRODUCTS)}
        problems: list[str] = []
        recipe = self._checked_recipe(raw, products, problems)
        unit_id = self._gram_unit_id(problems)
        if problems or recipe is None:
            raise InvalidRecipeError(problems)

        payload = {
            "name": recipe.name,
            "description": _recipe_description(recipe),
            "base_servings": recipe.base_servings,
            "desired_servings": recipe.base_servings,
        }
        recipe_id = int(self._client.create_object(RECIPES, payload)["created_object_id"])
        row_ids: list[int] = []
        try:
            for ingredient in recipe.ingredients:
                userfields = products[ingredient.product_id].get("userfields") or {}
                row = {
                    "recipe_id": recipe_id,
                    "product_id": ingredient.product_id,
                    "amount": ingredient.grams,
                    "qu_id": unit_id,
                    "not_check_stock_fulfillment": 1 if userfields.get(ALWAYS_HOME) == CHECKED else 0,
                }
                row_ids.append(int(self._client.create_object(RECIPES_POS, row)["created_object_id"]))
        except GrocyError as exc:
            # Half a recipe would be proposed again with ingredients missing: take it back out.
            self._delete_recipe(recipe_id, row_ids, exc)
            raise
        return recipe_id

    def list_recipes(self) -> list[GrocyRecipe]:
        """Every Grocy recipe with its ingredient rows and the names of their products.

        Meal plan days, which Grocy stores as recipes of another type, are left out.

        @return: Recipes sorted by name, case ignored; ingredients in the order they were written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read.
        """
        names = {int(row["id"]): str(row["name"]) for row in self._client.get_objects(PRODUCTS)}
        rows = self._client.get_objects(RECIPES_POS)
        recipes = [
            GrocyRecipe(
                id=int(recipe["id"]),
                name=recipe["name"],
                base_servings=_number(recipe["base_servings"]),
                ingredients=[
                    RecipeLine(int(row["product_id"]), names.get(int(row["product_id"])), _number(row["amount"]))
                    for row in sorted(rows, key=lambda row: int(row["id"]))
                    if int(row["recipe_id"]) == int(recipe["id"])
                ],
                description=recipe.get("description") or None,
            )
            for recipe in self._client.get_objects(RECIPES)
            if recipe.get("type", NORMAL_RECIPE) == NORMAL_RECIPE
        ]
        return sorted(recipes, key=lambda recipe: recipe.name.casefold())

    def _checked_recipe(
        self, raw: Mapping[str, Any], products: dict[int, dict[str, Any]], problems: list[str]
    ) -> NewRecipe | None:
        """The recipe file as a ``NewRecipe``; adds one problem per failed check to an empty
        ``problems``, ``None`` if any failed."""
        name = raw.get("name")
        if isinstance(name, str):
            name = self._checked_name(name, self._client.get_objects(RECIPES), problems, noun="recipe")
        else:
            problems.append("name must be text")
        base_servings = raw.get("base_servings")
        if not (_is_int(base_servings) and base_servings >= 1):
            problems.append(f"base_servings must be a whole number of 1 or more, not {base_servings!r}")
        day = _recipe_day(raw.get("date"), problems)
        source_url = raw.get("source_url")
        if source_url is not None and not (isinstance(source_url, str) and source_url.strip()):
            problems.append("source_url must be a non-empty text or null")
        steps = raw.get("steps")
        if not (isinstance(steps, list) and steps and all(isinstance(step, str) and step.strip() for step in steps)):
            problems.append("steps must be a list of one or more non-empty texts")
        per_serving = _serving_values(raw.get("per_serving"), problems)
        ingredients = _ingredients(raw.get("ingredients"), products, problems)
        # The isinstance checks only repeat failed checks above, for the type checker.
        if (
            problems
            or not isinstance(name, str)
            or not _is_int(base_servings)
            or day is None
            or not isinstance(steps, list)
            or per_serving is None
        ):
            return None
        return NewRecipe(
            name=name,
            base_servings=base_servings,
            day=day,
            source_url=source_url.strip() if source_url else None,
            steps=[step.strip() for step in steps],
            per_serving=per_serving,
            ingredients=ingredients,
        )

    def _delete_recipe(self, recipe_id: int, row_ids: list[int], cause: GrocyError) -> None:
        """Delete a recipe left half written, its rows first; raises ``RecipeWriteError`` if that fails."""
        # Grocy keeps the recipes_pos rows of a deleted recipe (checked on the real instance, 2026-10-18).
        try:
            for row_id in row_ids:
                self._client.delete_object(RECIPES_POS, row_id)
            self._client.delete_object(RECIPES, recipe_id)
        except GrocyError as cleanup_exc:
            raise RecipeWriteError(
                f"{cause}; recipe {recipe_id} was created without all its ingredients and could not be deleted "
                f"({cleanup_exc}): delete it in the Grocy UI (Recipes)"
            ) from cause

    def _instance_zone(self) -> ZoneInfo:
        """The zone Grocy stamps rows in.

        It is the zone its PHP runs in (UTC on the real instance), not the zone of the
        diary days: 22:30 UTC is already the next day in Italy.
        """
        name = self._client.get_system_time().get("timezone")
        try:
            return ZoneInfo(str(name))
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise GrocyApiError(f"Grocy reports a time zone this machine does not know: {name!r}") from exc

    def _created_on(self, row: dict[str, Any], instance_zone: ZoneInfo) -> date:
        """Local day of the product's ``row_created_timestamp``, which has no zone of its own."""
        created = datetime.fromisoformat(row["row_created_timestamp"]).replace(tzinfo=instance_zone)
        return created.astimezone(self._local_zone).date()

    @staticmethod
    def _checked_name(
        name: str, rows: list[dict[str, Any]], problems: list[str], own_id: int | None = None, noun: str = "product"
    ) -> str:
        """The name stripped; adds a problem if it is empty or another row already has it.

        Names compare ignoring case: Grocy only rejects an identical name, but two
        products differing in case are the same food entered twice.
        """
        name = name.strip()
        if not name:
            problems.append("the name is empty")
            return name
        for row in rows:
            if row["name"].casefold() == name.casefold() and int(row["id"]) != own_id:
                problems.append(f"a {noun} named '{row['name']}' already exists (id {row['id']})")
        return name

    def _location_id(self, name: str, problems: list[str]) -> int | None:
        """Id of the location with this name; adds a problem listing the existing ones if there is none.

        Grocy accepts any ``location_id``, even one of no location, so the check must happen here.
        """
        locations = {location["name"]: int(location["id"]) for location in self._client.get_objects(LOCATIONS)}
        if name in locations:
            return locations[name]
        problems.append(f"location '{name}' not found in Grocy; existing: {', '.join(sorted(locations)) or 'none'}")
        return None

    def _gram_unit_id(self, problems: list[str]) -> int | None:
        """Id of the unit ``g``; adds a problem pointing to ``grocy setup`` if there is none."""
        unit_id = next((unit["id"] for unit in self._client.get_objects(QUANTITY_UNITS) if unit["name"] == GRAM_UNIT), None)
        if unit_id is None:
            problems.append(f"unit '{GRAM_UNIT}' not found in Grocy: run 'pt grocy setup' first")
        return unit_id

    def _opened_entries(self) -> dict[int, _OpenedEntries]:
        """The nearest due date and the first opening day of the opened stock entries, by product id.

        ``/stock`` gives one due date per product, the nearest of all its entries, opened
        or closed, and no opening day: both are read from the entries themselves.
        """
        opened: dict[int, _OpenedEntries] = {}
        for entry in self._client.get_objects(STOCK_ENTRIES):
            if int(entry["open"]) != 1:
                continue
            product_id = int(entry["product_id"])
            before = opened.get(product_id, _OpenedEntries())
            opened[product_id] = _OpenedEntries(
                _earlier_day(before.best_before_date, entry.get("best_before_date")),
                _earlier_day(before.opened_on, entry.get("opened_date")),
            )
        return opened

    @staticmethod
    def _to_pantry_product(
        row: dict[str, Any],
        stock: dict[str, Any] | None,
        locations: dict[int, str],
        created_on: date,
        barcodes: tuple[str, ...],
        opened: _OpenedEntries,
    ) -> PantryProduct:
        # The userfields of a product never edited since its creation can be null.
        userfields = row.get("userfields") or {}
        always_home = userfields.get(ALWAYS_HOME) == CHECKED
        grams: float | None = None
        best_before_date: date | None = None
        if not always_home:
            # /stock lists only the products in stock: the others hold 0 g.
            grams = _number(stock["amount"]) if stock else 0
            best_before_date = date.fromisoformat(stock["best_before_date"]) if stock and stock.get("best_before_date") else None
        return PantryProduct(
            id=int(row["id"]),
            name=row["name"],
            always_home=always_home,
            grams=grams,
            best_before_date=best_before_date,
            yazio=userfields.get(YAZIO) or None,
            yazio_id=userfields.get(YAZIO_ID) or None,
            # Grocy requires a location, but a null one must not break every pantry read.
            location=locations.get(int(row["location_id"])) if row.get("location_id") is not None else None,
            created_on=created_on,
            description=row.get("description") or None,
            barcodes=barcodes,
            # An always_home product keeps no closed stock, but its open package is in Grocy.
            opened_grams=_number(stock.get("amount_opened") or 0) if stock else 0,
            opened_best_before_date=opened.best_before_date,
            opened_on=opened.opened_on,
        )


@dataclass(frozen=True)
class _OpenedEntries:
    """What the opened stock entries of one product say beyond ``/stock``."""

    best_before_date: date | None = None  # nearest due date among them
    opened_on: date | None = None  # first day one of them was opened


def _earlier_day(day: date | None, iso_day: str | None) -> date | None:
    """The earlier of a day and a day as Grocy writes it (``YYYY-MM-DD``), either of them possibly missing."""
    if not iso_day:
        return day
    other = date.fromisoformat(iso_day)
    return other if day is None else min(day, other)


def _find_product(products: list[dict[str, Any]], product_id: int) -> dict[str, Any]:
    """The product with this id, checked here because Grocy answers an unknown id with a generic HTTP 400."""
    for row in products:
        if int(row["id"]) == product_id:
            return row
    raise InvalidProductError([f"no product with id {product_id}"])


def _checkbox(ticked: bool) -> str:
    return CHECKED if ticked else UNCHECKED


def _clean(text: str | None) -> str | None:
    """Text stripped of surrounding spaces; blank text counts as not given."""
    return (text or "").strip() or None


def _check_yazio_pair(yazio: str | None, yazio_id: str | None, problems: list[str]) -> None:
    # A product is matched to the diary by yazio_id, and yazio names it for a reader:
    # one without the other is half a mapping.
    if bool(yazio) != bool(yazio_id):
        problems.append("yazio and yazio_id go together: give both or neither")


def _is_int(value: Any) -> TypeGuard[int]:
    # JSON true is a Python int too, and must not pass as 1 portion.
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> TypeGuard[float]:
    # json.load reads NaN and Infinity, which pass the comparisons with 0 they should fail.
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _recipe_day(value: Any, problems: list[str]) -> date | None:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    problems.append(f"date must be a day YYYY-MM-DD, not {value!r}")
    return None


def _serving_values(value: Any, problems: list[str]) -> ServingValues | None:
    if not isinstance(value, dict):
        problems.append(f"per_serving must be an object with {', '.join(SERVING_KEYS)}")
        return None
    bad = [key for key in SERVING_KEYS if not _is_number(value.get(key)) or value[key] < 0]
    if bad:
        problems.append(f"per_serving needs {', '.join(bad)} as numbers of 0 or more")
        return None
    return ServingValues(**{key: value[key] for key in SERVING_KEYS})


def _ingredients(value: Any, products: dict[int, dict[str, Any]], problems: list[str]) -> list[RecipeIngredient]:
    if not isinstance(value, list) or not value:
        problems.append("the recipe has no ingredients")
        return []
    ingredients: list[RecipeIngredient] = []
    for number, raw in enumerate(value, start=1):
        product_id = raw.get("product_id") if isinstance(raw, dict) else None
        grams = raw.get("grams") if isinstance(raw, dict) else None
        if not _is_int(product_id):
            problems.append(f"ingredient {number}: product_id must be a Grocy product id, not {product_id!r}")
        elif product_id not in products:
            problems.append(f"ingredient {number}: no product with id {product_id}")
        if not (_is_number(grams) and grams > 0):
            problems.append(f"ingredient {number}: grams must be a number above 0, not {grams!r}")
        elif _is_int(product_id) and product_id in products:
            ingredients.append(RecipeIngredient(product_id, grams))
    return ingredients


def _recipe_description(recipe: NewRecipe) -> str:
    """The description of a Grocy recipe, in Italian like the Grocy UI, one part per line."""
    servings = "porzione" if recipe.base_servings == 1 else "porzioni"
    values = recipe.per_serving
    parts = [
        f"Ricetta del {recipe.day.isoformat()}, per {recipe.base_servings} {servings}.",
        "Passaggi: " + " ".join(f"{number}. {step}" for number, step in enumerate(recipe.steps, start=1)),
        f"Per porzione: {values.kcal:g} kcal, {values.protein_g:g} g proteine, {values.carbs_g:g} g carboidrati, "
        f"{values.fat_g:g} g grassi.",
    ]
    if recipe.source_url:
        parts.append(f"Fonte: {recipe.source_url}")
    parts.append(NO_CONSUME_WARNING)
    return "\n".join(parts)


def _number(value: Any) -> float:
    """Grocy amounts as a whole number when they have no fraction, so 683.0 g reads 683."""
    amount = float(value)
    return int(amount) if amount.is_integer() else amount
