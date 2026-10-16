from datetime import date
from zoneinfo import ZoneInfo

import pytest

from personal_trainer.grocy.client import GrocyApiError, GrocyError
from personal_trainer.grocy.models import NewProduct, PantryProduct, ProductChanges, SetupResult
from personal_trainer.grocy.service import GrocyService, InvalidProductError

# The instance as found on 2026-10-15: two Italian units, no userfields.
STOCK_UNITS = [{"id": 2, "name": "Pezzo"}, {"id": 3, "name": "Pacco"}]

GRAM_UNIT = {"name": "g", "name_plural": "g"}
YAZIO = {"entity": "products", "name": "yazio", "caption": "YAZIO", "type": "text-single-line"}
YAZIO_ID = {"entity": "products", "name": "yazio_id", "caption": "ID YAZIO", "type": "text-single-line"}
ALWAYS_HOME = {"entity": "products", "name": "always_home", "caption": "Sempre in casa", "type": "checkbox"}


class FakeClient:
    """In-memory Grocy: objects by entity, product userfields by id, and the ``/stock`` rows.

    ``get_objects("products")`` embeds each product's userfields, as the real instance does.
    Every write is recorded in ``writes``; ``fail_on`` makes the named method raise.
    """

    def __init__(self, objects, userfields=None, stock=None, fail_on=(), timezone="UTC"):
        self.objects = {entity: [dict(row) for row in rows] for entity, rows in objects.items()}
        self.timezone = timezone
        self.userfields = {pid: dict(values) for pid, values in (userfields or {}).items()}
        self.stock = list(stock or [])
        self.fail_on = set(fail_on)
        self.created = []
        self.writes = []

    def get_objects(self, entity):
        rows = [dict(row) for row in self.objects.get(entity, [])]
        if entity == "products":
            for row in rows:
                row["userfields"] = self.userfields.get(row["id"])
        return rows

    def get_stock(self):
        return list(self.stock)

    def get_system_time(self):
        return {"timezone": self.timezone}

    def create_object(self, entity, payload):
        self._record("create_object", entity, payload)
        self.created.append((entity, payload))
        rows = self.objects.setdefault(entity, [])
        new_id = max((row.get("id", 0) for row in rows), default=0) + 1
        # Grocy stamps every new row with its creation time, in the instance's zone.
        rows.append({"id": new_id, "row_created_timestamp": CREATED_TODAY, **payload})
        # The real instance returns the id as a string.
        return {"created_object_id": str(new_id)}

    def update_object(self, entity, object_id, payload):
        self._record("update_object", entity, object_id, payload)
        self._find(entity, object_id).update(payload)

    def delete_object(self, entity, object_id):
        self._record("delete_object", entity, object_id)
        self.objects[entity].remove(self._find(entity, object_id))
        self.userfields.pop(object_id, None)

    def set_userfields(self, entity, object_id, values):
        self._record("set_userfields", entity, object_id, values)
        self.userfields.setdefault(object_id, {}).update(values)

    def add_stock(self, product_id, payload):
        self._record("add_stock", product_id, payload)
        self._set_amount(product_id, self._amount(product_id) + payload["amount"])
        return [{"product_id": product_id, "amount": payload["amount"]}]

    def inventory_stock(self, product_id, payload):
        self._record("inventory_stock", product_id, payload)
        self._set_amount(product_id, payload["new_amount"])
        return [{"product_id": product_id}]

    def consume_stock(self, product_id, payload):
        self._record("consume_stock", product_id, payload)
        amount = self._amount(product_id)
        if payload["amount"] > amount:
            raise GrocyApiError("Grocy API error (HTTP 400): Amount to be consumed cannot be > current stock amount")
        self._set_amount(product_id, amount - payload["amount"])
        return [{"product_id": product_id, "amount": -payload["amount"]}]

    def _amount(self, product_id):
        return next((row["amount"] for row in self.stock if row["product_id"] == product_id), 0)

    def _set_amount(self, product_id, amount):
        # /stock lists only the products in stock.
        self.stock = [row for row in self.stock if row["product_id"] != product_id]
        if amount:
            self.stock.append({"product_id": product_id, "amount": amount, "best_before_date": None})

    def _record(self, method, *args):
        if method in self.fail_on:
            raise GrocyApiError(f"Grocy API error (HTTP 500): {method} failed")
        self.writes.append((method, *args))

    def _find(self, entity, object_id):
        for row in self.objects.get(entity, []):
            if row["id"] == object_id:
                return row
        raise GrocyApiError("Grocy API error (HTTP 400): Object not found")


def created_payloads(client):
    """The created objects, keeping only the fields the setup is specified to set."""
    keys = {"quantity_units": GRAM_UNIT.keys(), "userfields": YAZIO.keys()}
    return [(entity, {k: payload[k] for k in keys[entity]}) for entity, payload in client.created]


def test_setup_on_an_empty_instance_creates_gram_unit_and_three_product_userfields():
    client = FakeClient({"quantity_units": STOCK_UNITS, "userfields": []})
    result = GrocyService(client).setup()
    assert created_payloads(client) == [
        ("quantity_units", GRAM_UNIT),
        ("userfields", YAZIO),
        ("userfields", YAZIO_ID),
        ("userfields", ALWAYS_HOME),
    ]
    assert result == SetupResult(
        created=["unit g", "userfield yazio", "userfield yazio_id", "userfield always_home"], existing=[]
    )


def test_setup_on_a_configured_instance_creates_nothing():
    client = FakeClient(
        {
            "quantity_units": [*STOCK_UNITS, {"id": 4, **GRAM_UNIT}],
            "userfields": [{"id": 1, **YAZIO}, {"id": 2, **YAZIO_ID}, {"id": 3, **ALWAYS_HOME}],
        }
    )
    result = GrocyService(client).setup()
    assert client.created == []
    assert result == SetupResult(
        created=[], existing=["unit g", "userfield yazio", "userfield yazio_id", "userfield always_home"]
    )


def test_setup_on_a_partial_instance_creates_only_what_is_missing():
    # A "yazio_id" on another entity is not the products userfield.
    client = FakeClient(
        {
            "quantity_units": [*STOCK_UNITS, {"id": 4, **GRAM_UNIT}],
            "userfields": [{"id": 1, **YAZIO}, {"id": 2, **YAZIO_ID, "entity": "locations"}],
        }
    )
    result = GrocyService(client).setup()
    assert created_payloads(client) == [("userfields", YAZIO_ID), ("userfields", ALWAYS_HOME)]
    assert result == SetupResult(
        created=["userfield yazio_id", "userfield always_home"], existing=["unit g", "userfield yazio"]
    )


# A configured instance: the gram unit and two locations, as Luca would set it up.
UNITS = [*STOCK_UNITS, {"id": 4, **GRAM_UNIT}]
LOCATIONS = [{"id": 2, "name": "Fridge"}, {"id": 5, "name": "Dispensa"}]
# Products are created in the morning of 2026-10-13, UTC, the zone of the real instance.
CREATED = "2026-10-13 08:00:00"
CREATED_ON = date(2026, 10, 13)
CREATED_TODAY = "2026-10-15 08:00:00"
SYRUP = {"id": 7, "name": "Sciroppo Zero", "description": None, "location_id": 5, "qu_id_stock": 4, "row_created_timestamp": CREATED}
SKYR = {"id": 8, "name": "Skyr", "description": "plain", "location_id": 2, "qu_id_stock": 4, "row_created_timestamp": CREATED}
PAIR_PROBLEM = "yazio and yazio_id go together: give both or neither"
PEAS = {"id": 9, "name": "Piselli", "description": None, "location_id": 5, "qu_id_stock": 4, "row_created_timestamp": CREATED}
ROME = ZoneInfo("Europe/Rome")


def pantry(products=(SYRUP, SKYR, PEAS), userfields=None, stock=None, fail_on=(), timezone="UTC"):
    return FakeClient(
        {"quantity_units": UNITS, "locations": LOCATIONS, "products": list(products)},
        userfields=userfields,
        stock=stock,
        fail_on=fail_on,
        timezone=timezone,
    )


def test_list_products_reads_userfields_grams_nearest_date_and_location():
    client = pantry(
        userfields={
            7: {"yazio": "Sciroppo Zero (Prozis)", "yazio_id": "a1", "always_home": "0"},
            8: {"yazio": "Skyr (Milbona)", "yazio_id": "b2", "always_home": "1"},
            # Created in the Grocy UI: userfields never set.
            9: {"yazio": None, "yazio_id": None, "always_home": None},
        },
        stock=[
            {"product_id": 7, "amount": 683, "best_before_date": "2027-03-01"},
            {"product_id": 8, "amount": 400, "best_before_date": "2026-10-20"},
        ],
    )
    assert GrocyService(client).list_products() == [
        # Out of stock: listed with 0 g and no date.
        PantryProduct(9, "Piselli", False, 0, None, None, None, "Dispensa", CREATED_ON, None),
        PantryProduct(7, "Sciroppo Zero", False, 683, date(2027, 3, 1), "Sciroppo Zero (Prozis)", "a1", "Dispensa", CREATED_ON, None),
        # Always at home: no grams and no date, whatever Grocy holds.
        PantryProduct(8, "Skyr", True, None, None, "Skyr (Milbona)", "b2", "Fridge", CREATED_ON, "plain"),
    ]


def test_list_products_gives_the_description_as_grocy_stores_it():
    # Edited in the Grocy UI (Summernote): HTML, returned untouched.
    html = {**SYRUP, "description": "<p>355 g a bottiglia (P4, report 2026-10-12)</p>"}
    blank = {**PEAS, "description": ""}
    descriptions = {p.name: p.description for p in GrocyService(pantry(products=[html, SKYR, blank])).list_products()}
    assert descriptions == {
        "Sciroppo Zero": "<p>355 g a bottiglia (P4, report 2026-10-12)</p>",
        "Skyr": "plain",
        "Piselli": None,
    }


@pytest.mark.parametrize(
    "instance_zone, created_on",
    [
        # 22:30 UTC is already 00:30 of the next day in Italy, where the diary days are.
        ("UTC", date(2026, 10, 16)),
        ("Europe/Rome", date(2026, 10, 15)),
    ],
)
def test_list_products_gives_the_creation_day_in_the_local_zone(instance_zone, created_on):
    late = {**PEAS, "row_created_timestamp": "2026-10-15 22:30:00"}
    client = pantry(products=[late], timezone=instance_zone)
    [product] = GrocyService(client, local_zone=ROME).list_products()
    assert product.created_on == created_on


@pytest.mark.parametrize("instance_zone", ["Mars/Olympus", None])
def test_list_products_with_an_unknown_instance_zone_raises_api_error(instance_zone):
    with pytest.raises(GrocyApiError, match="time zone"):
        GrocyService(pantry(timezone=instance_zone)).list_products()


def test_add_product_creates_it_in_grams_at_the_named_location_with_userfields_and_note():
    client = pantry()
    new_id = GrocyService(client).add_product(
        NewProduct(name="Ceci", location="Dispensa", yazio="Ceci (Coop)", yazio_id="c3", note="(P2, report 2026-10-12)")
    )
    assert new_id == 10
    assert client.writes == [
        (
            "create_object",
            "products",
            {"name": "Ceci", "location_id": 5, "qu_id_stock": 4, "qu_id_purchase": 4, "description": "(P2, report 2026-10-12)"},
        ),
        ("set_userfields", "products", 10, {"yazio": "Ceci (Coop)", "yazio_id": "c3", "always_home": "0"}),
    ]
    assert client.stock == []


def test_add_product_always_at_home_without_yazio_fields():
    client = pantry()
    GrocyService(client).add_product(NewProduct(name="Olio EVO", location="Dispensa", always_home=True))
    product = next(p for p in GrocyService(client).list_products() if p.name == "Olio EVO")
    assert product == PantryProduct(10, "Olio EVO", True, None, None, None, None, "Dispensa", date(2026, 10, 15), None)


@pytest.mark.parametrize(
    "product, problem",
    [
        (NewProduct(name="Ceci", location="Cantina"), "location 'Cantina' not found in Grocy; existing: Dispensa, Fridge"),
        # Grocy itself accepts a name that differs only in case: the check must not.
        (NewProduct(name="  skyr ", location="Fridge"), "a product named 'Skyr' already exists (id 8)"),
        (NewProduct(name="   ", location="Fridge"), "the name is empty"),
        (NewProduct(name="Ceci", location="Dispensa", yazio="Ceci (Coop)"), PAIR_PROBLEM),
        (NewProduct(name="Ceci", location="Dispensa", yazio_id="c3"), PAIR_PROBLEM),
    ],
)
def test_add_product_rejects_invalid_input_without_writing(product, problem):
    client = pantry()
    with pytest.raises(InvalidProductError) as error:
        GrocyService(client).add_product(product)
    assert error.value.problems == [problem]
    assert client.writes == []


def test_add_product_reports_every_problem_at_once():
    client = pantry()
    with pytest.raises(InvalidProductError) as error:
        GrocyService(client).add_product(NewProduct(name="", location="Cantina", yazio_id="c3"))
    assert len(error.value.problems) == 3


def test_add_product_before_setup_asks_to_run_it():
    client = FakeClient({"quantity_units": STOCK_UNITS, "locations": LOCATIONS, "products": []})
    with pytest.raises(InvalidProductError) as error:
        GrocyService(client).add_product(NewProduct(name="Ceci", location="Dispensa"))
    assert error.value.problems == ["unit 'g' not found in Grocy: run 'pt grocy setup' first"]
    assert client.writes == []


def test_add_product_strips_the_name_and_drops_blank_optional_fields():
    client = pantry()
    GrocyService(client).add_product(NewProduct(name=" Ceci ", location="Dispensa", yazio=" ", yazio_id="", note=" "))
    assert client.writes == [
        ("create_object", "products", {"name": "Ceci", "location_id": 5, "qu_id_stock": 4, "qu_id_purchase": 4}),
        ("set_userfields", "products", 10, {"always_home": "0"}),
    ]


def test_add_product_deletes_the_new_product_when_its_userfields_cannot_be_written():
    client = pantry(fail_on={"set_userfields"})
    with pytest.raises(GrocyError, match="set_userfields failed"):
        GrocyService(client).add_product(NewProduct(name="Ceci", location="Dispensa"))
    assert [row["name"] for row in client.objects["products"]] == ["Sciroppo Zero", "Skyr", "Piselli"]


def test_add_product_names_the_delete_command_when_the_cleanup_fails_too():
    client = pantry(fail_on={"set_userfields", "delete_object"})
    with pytest.raises(GrocyError, match="pt grocy product delete 10"):
        GrocyService(client).add_product(NewProduct(name="Ceci", location="Dispensa"))


MAPPED = {
    7: {"yazio": "Sciroppo Zero (Prozis)", "yazio_id": "a1", "always_home": "0"},
    8: {"yazio": "Skyr (Milbona)", "yazio_id": "b2", "always_home": "1"},
}


def test_update_product_changes_only_the_fields_passed():
    client = pantry(userfields=MAPPED)
    GrocyService(client).update_product(7, ProductChanges(note="(P4, report 2026-10-12)"))
    assert client.writes == [("update_object", "products", 7, {"description": "(P4, report 2026-10-12)"})]
    syrup = next(p for p in GrocyService(client).list_products() if p.id == 7)
    assert syrup == PantryProduct(
        7, "Sciroppo Zero", False, 0, None, "Sciroppo Zero (Prozis)", "a1", "Dispensa", CREATED_ON, "(P4, report 2026-10-12)"
    )


def test_update_product_writes_userfields_without_touching_the_product_fields():
    client = pantry(userfields=MAPPED)
    GrocyService(client).update_product(8, ProductChanges(yazio_id="b9", always_home=False))
    assert client.writes == [("set_userfields", "products", 8, {"yazio_id": "b9", "always_home": "0"})]


def test_update_product_renames_moves_and_clears_the_yazio_mapping():
    client = pantry(userfields=MAPPED)
    GrocyService(client).update_product(
        7, ProductChanges(name=" Sciroppo Caramello ", location="Fridge", yazio="", yazio_id="", note="")
    )
    assert client.writes == [
        ("update_object", "products", 7, {"name": "Sciroppo Caramello", "location_id": 2, "description": None}),
        ("set_userfields", "products", 7, {"yazio": None, "yazio_id": None}),
    ]


def test_update_product_may_change_the_case_of_its_own_name():
    client = pantry(userfields=MAPPED)
    GrocyService(client).update_product(8, ProductChanges(name="SKYR"))
    assert client.writes == [("update_object", "products", 8, {"name": "SKYR"})]


def test_update_product_gives_an_id_to_a_product_created_in_the_grocy_ui():
    # Piselli has no userfields yet: both halves of the mapping arrive together.
    client = pantry(userfields=MAPPED)
    GrocyService(client).update_product(9, ProductChanges(yazio="Piselli (Coop)", yazio_id="p9"))
    assert client.writes == [("set_userfields", "products", 9, {"yazio": "Piselli (Coop)", "yazio_id": "p9"})]


@pytest.mark.parametrize(
    "product_id, changes, problem",
    [
        (99, ProductChanges(note="x"), "no product with id 99"),
        (7, ProductChanges(name="skyr"), "a product named 'Skyr' already exists (id 8)"),
        (7, ProductChanges(name=" "), "the name is empty"),
        (7, ProductChanges(location="Cantina"), "location 'Cantina' not found in Grocy; existing: Dispensa, Fridge"),
        # The result would be an id with no name: the pair is checked on the product after the change.
        (9, ProductChanges(yazio_id="p9"), PAIR_PROBLEM),
        (7, ProductChanges(yazio=""), PAIR_PROBLEM),
        (7, ProductChanges(), "nothing to change: pass at least one field"),
    ],
)
def test_update_product_rejects_invalid_input_without_writing(product_id, changes, problem):
    client = pantry(userfields=MAPPED)
    with pytest.raises(InvalidProductError) as error:
        GrocyService(client).update_product(product_id, changes)
    assert error.value.problems == [problem]
    assert client.writes == []


def test_delete_product_removes_it_and_returns_its_name():
    client = pantry(userfields=MAPPED)
    assert GrocyService(client).delete_product(8) == "Skyr"
    assert client.writes == [("delete_object", "products", 8)]
    assert [p.name for p in GrocyService(client).list_products()] == ["Piselli", "Sciroppo Zero"]


def test_delete_product_rejects_an_unknown_id_without_writing():
    client = pantry()
    with pytest.raises(InvalidProductError) as error:
        GrocyService(client).delete_product(99)
    assert error.value.problems == ["no product with id 99"]
    assert client.writes == []
