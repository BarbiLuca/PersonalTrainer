"""Business-level access to the Grocy household pantry."""

from __future__ import annotations

from personal_trainer.grocy.client import GrocyClient
from personal_trainer.grocy.models import SetupResult, UserfieldSpec

# Every pantry quantity is in grams: products use this unit for stock and purchase.
GRAM_UNIT = "g"
PRODUCTS = "products"
QUANTITY_UNITS = "quantity_units"
USERFIELDS = "userfields"
USERFIELD_TEXT = "text-single-line"
USERFIELD_CHECKBOX = "checkbox"
PRODUCT_USERFIELDS = (
    # The product as the YAZIO diary shows it, "Name (Brand)".
    UserfieldSpec("yazio", "YAZIO", USERFIELD_TEXT),
    # The YAZIO product id, which ``grocy sync`` matches against diary entries.
    UserfieldSpec("yazio_id", "ID YAZIO", USERFIELD_TEXT),
    # Always at home (always rebought, or shared with the household): no quantity is kept.
    UserfieldSpec("always_home", "Sempre in casa", USERFIELD_CHECKBOX),
)


class GrocyService:
    """Pantry operations on top of the raw Grocy client."""

    def __init__(self, client: GrocyClient) -> None:
        """
        @param client: Grocy client.
        """
        self._client = client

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
