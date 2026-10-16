"""Business-level access to the Grocy household pantry."""

from __future__ import annotations

from datetime import date, datetime, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from personal_trainer.grocy.client import GrocyApiError, GrocyClient, GrocyError
from personal_trainer.grocy.models import NewProduct, PantryProduct, ProductChanges, SetupResult, UserfieldSpec

# Every pantry quantity is in grams: products use this unit for stock and purchase.
GRAM_UNIT = "g"
PRODUCTS = "products"
LOCATIONS = "locations"
QUANTITY_UNITS = "quantity_units"
USERFIELDS = "userfields"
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


class InvalidProductError(ValueError):
    """A product command failed validation before any write; ``problems`` lists every failed check."""

    def __init__(self, problems: list[str]) -> None:
        """
        @param problems: One line per failed check.
        """
        super().__init__("invalid input:\n" + "\n".join(f"  {p}" for p in problems))
        self.problems = problems


class ProductWriteError(GrocyError):
    """A product was created but its userfields could not be written, and deleting it failed too."""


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
        """Create a pantry product in grams, with its userfields and its note as description; no quantity.

        @param product: The product to create.
        @return: Id of the created product.
        @throws InvalidProductError: If a check fails; nothing is written.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read or a write; a product created before
            its userfields failed is deleted again.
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
        try:
            self._client.set_userfields(PRODUCTS, product_id, userfields)
        except GrocyError as exc:
            # A product without its userfields would be wrongly counted as not always
            # at home and never matched to the diary: take it back out.
            try:
                self._client.delete_object(PRODUCTS, product_id)
            except GrocyError as cleanup_exc:
                raise ProductWriteError(
                    f"{exc}; product {product_id} was created without its userfields and could not be "
                    f"deleted ({cleanup_exc}): delete it with 'pt grocy product delete {product_id}'"
                ) from exc
            raise
        return product_id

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

    def list_products(self) -> list[PantryProduct]:
        """Every product of the pantry with its userfields, grams in stock, nearest due date,
        location and local creation day.

        @return: Products sorted by name, case ignored.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If Grocy refuses a read, or names no time zone this machine knows.
        """
        locations = {int(location["id"]): location["name"] for location in self._client.get_objects(LOCATIONS)}
        stock = {int(row["product_id"]): row for row in self._client.get_stock()}
        instance_zone = self._instance_zone()
        products = [
            self._to_pantry_product(row, stock.get(int(row["id"])), locations, self._created_on(row, instance_zone))
            for row in self._client.get_objects(PRODUCTS)
        ]
        return sorted(products, key=lambda product: product.name.casefold())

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
    def _checked_name(name: str, products: list[dict[str, Any]], problems: list[str], own_id: int | None = None) -> str:
        """The name stripped; adds a problem if it is empty or another product already has it.

        Names compare ignoring case: Grocy only rejects an identical name, but two
        products differing in case are the same food entered twice.
        """
        name = name.strip()
        if not name:
            problems.append("the name is empty")
            return name
        for row in products:
            if row["name"].casefold() == name.casefold() and int(row["id"]) != own_id:
                problems.append(f"a product named '{row['name']}' already exists (id {row['id']})")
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

    @staticmethod
    def _to_pantry_product(
        row: dict[str, Any], stock: dict[str, Any] | None, locations: dict[int, str], created_on: date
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
        )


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


def _number(value: Any) -> float:
    """Grocy amounts as a whole number when they have no fraction, so 683.0 g reads 683."""
    amount = float(value)
    return int(amount) if amount.is_integer() else amount
