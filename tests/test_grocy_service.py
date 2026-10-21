from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from personal_trainer.grocy.client import GrocyApiError, GrocyError
from personal_trainer.grocy.models import GrocyRecipe, NewProduct, PantryProduct, ProductChanges, RecipeLine, SetupResult
from personal_trainer.grocy.service import GrocyService, InvalidProductError, InvalidRecipeError, RecipeWriteError

# The instance as found on 2026-10-15: two Italian units, no userfields.
STOCK_UNITS = [{"id": 2, "name": "Pezzo"}, {"id": 3, "name": "Pacco"}]

GRAM_UNIT = {"name": "g", "name_plural": "g"}
YAZIO = {"entity": "products", "name": "yazio", "caption": "YAZIO", "type": "text-single-line"}
YAZIO_ID = {"entity": "products", "name": "yazio_id", "caption": "ID YAZIO", "type": "text-single-line"}
ALWAYS_HOME = {"entity": "products", "name": "always_home", "caption": "Sempre in casa", "type": "checkbox"}


class FakeClient:
    """In-memory Grocy: objects by entity, product userfields by id, and the ``/stock`` rows.

    ``get_objects("products")`` embeds each product's userfields, as the real instance does.
    Opening and consuming follow the real instance (checked on 2026-10-20): an opening moves
    the due date of the opened grams to ``today`` plus the product's days after opening,
    unless the printed date is nearer, and a consumption takes off the opened grams first.
    Every write is recorded in ``writes``; ``fail_on`` makes the named method raise, on every
    entity or, as ``method:entity``, on one.
    """

    def __init__(self, objects, userfields=None, stock=None, fail_on=(), timezone="UTC"):
        self.objects = {entity: [dict(row) for row in rows] for entity, rows in objects.items()}
        self.timezone = timezone
        self.userfields = {pid: dict(values) for pid, values in (userfields or {}).items()}
        self.stock = [dict(row) for row in stock or []]
        self.fail_on = set(fail_on)
        self.created = []
        self.writes = []
        self.today = OPENING_DAY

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
        # /stock gives the nearest due date of all the entries.
        row = next(row for row in self.stock if row["product_id"] == product_id)
        dates = [day for day in (row.get("best_before_date"), payload.get("best_before_date")) if day]
        row["best_before_date"] = min(dates) if dates else None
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

    def open_stock(self, product_id, payload):
        self._record("open_stock", product_id, payload)
        row = next((row for row in self.stock if row["product_id"] == product_id), None)
        closed = row["amount"] - row.get("amount_opened", 0) if row else 0
        if payload["amount"] > closed:
            raise GrocyApiError("Grocy API error (HTTP 400): Amount to be opened cannot be > current unopened stock amount")
        printed = row.get("best_before_date") or "2999-12-31"
        days = self._find("products", product_id).get("default_best_before_days_after_open") or 0
        due = min(printed, (self.today + timedelta(days=days)).isoformat()) if days else printed
        row["amount_opened"] = row.get("amount_opened", 0) + payload["amount"]
        entries = self.objects.setdefault("stock", [])
        entries.append({
            "id": len(entries) + 1, "product_id": product_id, "amount": payload["amount"], "best_before_date": due, "open": 1,
            "opened_date": self.today.isoformat(),
        })
        return [{"product_id": product_id, "amount": payload["amount"], "transaction_type": "product-opened"}]

    def _amount(self, product_id):
        return next((row["amount"] for row in self.stock if row["product_id"] == product_id), 0)

    def _set_amount(self, product_id, amount):
        # Grocy takes a consumption, or an inventory below the stock, off the opened grams first.
        row = next((row for row in self.stock if row["product_id"] == product_id), {})
        taken = max(row.get("amount", 0) - amount, 0)
        opened = max(row.get("amount_opened", 0) - taken, 0)
        taken_opened = row.get("amount_opened", 0) - opened
        for entry in self.objects.get("stock", []):
            if entry["product_id"] == product_id and entry["open"] and taken_opened > 0:
                from_entry = min(entry["amount"], taken_opened)
                entry["amount"] -= from_entry
                taken_opened -= from_entry
        self.objects["stock"] = [entry for entry in self.objects.get("stock", []) if entry["amount"] > 0]
        # /stock lists only the products in stock.
        self.stock = [row for row in self.stock if row["product_id"] != product_id]
        if amount:
            self.stock.append({"product_id": product_id, "amount": amount, "amount_opened": opened, "best_before_date": row.get("best_before_date")})

    def _record(self, method, *args):
        # "create_object:recipes_pos" fails only the writes of that entity.
        if method in self.fail_on or f"{method}:{args[0]}" in self.fail_on:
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
OPENING_DAY = date(2026, 10, 15)  # the fake Grocy's today, when it opens a package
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
        PantryProduct(9, "Piselli", False, 0, None, None, None, "Dispensa", CREATED_ON, None, opened_grams=0),
        PantryProduct(
            7, "Sciroppo Zero", False, 683, date(2027, 3, 1), "Sciroppo Zero (Prozis)", "a1", "Dispensa", CREATED_ON, None, opened_grams=0
        ),
        # Always at home: no grams and no date, whatever Grocy holds.
        PantryProduct(8, "Skyr", True, None, None, "Skyr (Milbona)", "b2", "Fridge", CREATED_ON, "plain", opened_grams=0),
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


CHICKPEAS_EAN = "8001120722416"


def barcode(row_id, product_id, code):
    # Shape of a product_barcodes row on the real instance (2026-10-18): Grocy fills qu_id itself.
    return {"id": row_id, "product_id": product_id, "barcode": code, "qu_id": 4, "amount": None, "note": None}


def test_list_products_gives_each_product_its_barcodes():
    client = pantry()
    client.objects["product_barcodes"] = [barcode(1, 9, CHICKPEAS_EAN), barcode(2, 7, "8000000000001"), barcode(3, 9, "8000000000002")]
    barcodes = {p.name: p.barcodes for p in GrocyService(client).list_products()}
    assert barcodes == {"Piselli": (CHICKPEAS_EAN, "8000000000002"), "Sciroppo Zero": ("8000000000001",), "Skyr": ()}


def stock_entry(row_id, product_id, amount, best_before, opened_date=None):
    # Shape of a /objects/stock row on the real instance (2026-10-20), fields the pantry ignores left out.
    return {
        "id": row_id, "product_id": product_id, "amount": amount, "best_before_date": best_before,
        "open": int(opened_date is not None), "opened_date": opened_date,
    }


def test_list_products_gives_the_opened_grams_and_their_nearest_date():
    client = pantry(
        userfields={**MAPPED, 9: {"yazio": None, "yazio_id": None, "always_home": "0"}},
        stock=[
            # /stock gives the nearest date of every entry, opened or not.
            {"product_id": 7, "amount": 683, "amount_opened": 328, "best_before_date": "2026-10-21"},
            {"product_id": 8, "amount": 400, "amount_opened": 400, "best_before_date": "2026-10-20"},
            {"product_id": 9, "amount": 400, "amount_opened": 0, "best_before_date": "2027-05-31"},
        ],
    )
    client.objects["stock"] = [
        stock_entry(1, 7, 200, "2026-10-24", opened_date="2026-10-14"),
        stock_entry(2, 7, 128, "2026-10-22", opened_date="2026-10-12"),
        stock_entry(3, 7, 355, "2026-10-21"),
        stock_entry(4, 8, 400, "2026-10-20", opened_date="2026-10-15"),
        stock_entry(5, 9, 400, "2027-05-31"),
    ]
    products = GrocyService(client).list_products()
    opened = {p.name: (p.grams, p.opened_grams, p.opened_best_before_date, p.opened_on) for p in products}
    assert opened == {
        "Sciroppo Zero": (683, 328, date(2026, 10, 22), date(2026, 10, 12)),
        "Piselli": (400, 0, None, None),
        # Always at home: no closed stock counted, but its open package is.
        "Skyr": (None, 400, date(2026, 10, 20), date(2026, 10, 15)),
    }


def test_list_products_gives_no_opened_grams_to_a_product_out_of_stock():
    client = pantry(userfields={9: {"yazio": None, "yazio_id": None, "always_home": "0"}})
    piselli = next(p for p in GrocyService(client).list_products() if p.id == 9)
    assert (piselli.grams, piselli.opened_grams, piselli.opened_best_before_date) == (0, 0, None)


def test_find_product_by_barcode_gives_the_product_or_none():
    client = pantry()
    client.objects["product_barcodes"] = [barcode(1, 9, CHICKPEAS_EAN)]
    service = GrocyService(client)
    assert service.find_product_by_barcode(f" {CHICKPEAS_EAN} ").id == 9
    assert service.find_product_by_barcode("8000000000001") is None
    assert client.writes == []


def test_find_product_by_barcode_ignores_a_barcode_of_a_deleted_product():
    client = pantry()
    client.objects["product_barcodes"] = [barcode(1, 99, CHICKPEAS_EAN)]
    assert GrocyService(client).find_product_by_barcode(CHICKPEAS_EAN) is None


def test_add_barcode_adds_it_to_the_product():
    client = pantry()
    GrocyService(client).add_barcode(9, f" {CHICKPEAS_EAN} ")
    assert client.writes == [("create_object", "product_barcodes", {"product_id": 9, "barcode": CHICKPEAS_EAN})]
    assert GrocyService(client).find_product_by_barcode(CHICKPEAS_EAN).name == "Piselli"


@pytest.mark.parametrize(
    "product_id, code, problem",
    [(99, CHICKPEAS_EAN, "no product with id 99"), (9, "  ", "the barcode is empty")],
)
def test_add_barcode_rejects_invalid_input_without_writing(product_id, code, problem):
    client = pantry()
    with pytest.raises(InvalidProductError) as error:
        GrocyService(client).add_barcode(product_id, code)
    assert error.value.problems == [problem]
    assert client.writes == []


def test_add_product_with_a_barcode_writes_it_after_the_userfields():
    client = pantry()
    GrocyService(client).add_product(NewProduct(name="Ceci", location="Dispensa", barcode=CHICKPEAS_EAN))
    assert client.writes[1:] == [
        ("set_userfields", "products", 10, {"always_home": "0"}),
        ("create_object", "product_barcodes", {"product_id": 10, "barcode": CHICKPEAS_EAN}),
    ]


def test_add_product_deletes_the_new_product_when_its_barcode_cannot_be_written():
    client = pantry(fail_on={"create_object:product_barcodes"})
    with pytest.raises(GrocyError, match="create_object failed"):
        GrocyService(client).add_product(NewProduct(name="Ceci", location="Dispensa", barcode=CHICKPEAS_EAN))
    assert [row["name"] for row in client.objects["products"]] == ["Sciroppo Zero", "Skyr", "Piselli"]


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
        7, "Sciroppo Zero", False, 0, None, "Sciroppo Zero (Prozis)", "a1", "Dispensa", CREATED_ON, "(P4, report 2026-10-12)",
        opened_grams=0,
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


# A Recipe as the Chef writes it in RECIPE.json: peas counted in grams, skyr always at home.
RECIPE = {
    "name": "Piselli allo skyr",
    "base_servings": 2,
    "date": "2026-10-18",
    "source_url": "https://example.com/piselli-skyr",
    "steps": ["Scalda i piselli in padella per 5 minuti.", "Togli dal fuoco e unisci lo skyr."],
    "per_serving": {"kcal": 210, "protein_g": 18.5, "carbs_g": 20, "fat_g": 3},
    "ingredients": [{"product_id": 9, "grams": 280}, {"product_id": 8, "grams": 150.5}],
}
RECIPE_DESCRIPTION = (
    "Ricetta del 2026-10-18, per 2 porzioni.\n"
    "Passaggi: 1. Scalda i piselli in padella per 5 minuti. 2. Togli dal fuoco e unisci lo skyr.\n"
    "Per porzione: 210 kcal, 18.5 g proteine, 20 g carboidrati, 3 g grassi.\n"
    "Fonte: https://example.com/piselli-skyr\n"
    "ATTENZIONE: non usare 'Consuma' su questa ricetta: le quantità le scala già la sincronizzazione "
    "con YAZIO, si sottrarrebbero due volte. Registra il pasto in YAZIO come sempre."
)


def cookbook(recipes=(), recipe_rows=(), fail_on=()):
    """The pantry of the product tests, skyr always at home, with the given Grocy recipes."""
    client = pantry(userfields={8: {"always_home": "1"}, 9: {"always_home": "0"}}, fail_on=fail_on)
    client.objects["recipes"] = [dict(row) for row in recipes]
    client.objects["recipes_pos"] = [dict(row) for row in recipe_rows]
    return client


def test_add_recipe_writes_the_record_and_one_gram_row_per_ingredient():
    client = cookbook()
    assert GrocyService(client).add_recipe(RECIPE) == 1
    assert client.writes == [
        (
            "create_object",
            "recipes",
            {"name": "Piselli allo skyr", "description": RECIPE_DESCRIPTION, "base_servings": 2, "desired_servings": 2},
        ),
        # A product always at home keeps no stock: Grocy must not flag it as missing.
        ("create_object", "recipes_pos", {"recipe_id": 1, "product_id": 9, "amount": 280, "qu_id": 4, "not_check_stock_fulfillment": 0}),
        ("create_object", "recipes_pos", {"recipe_id": 1, "product_id": 8, "amount": 150.5, "qu_id": 4, "not_check_stock_fulfillment": 1}),
    ]
    assert "non usare 'Consuma'" in client.objects["recipes"][0]["description"]


KONJAC_RECIPE = {"id": 1, "name": "Noodles di konjac con pollo, piselli e ceci", "description": "x", "base_servings": 1, "type": "normal"}


@pytest.mark.parametrize(
    "changes, problem",
    [
        ({"ingredients": [{"product_id": 99, "grams": 100}]}, "ingredient 1: no product with id 99"),
        ({"name": "  "}, "the name is empty"),
        (
            {"name": "noodles di konjac con pollo, piselli e ceci"},
            "a recipe named 'Noodles di konjac con pollo, piselli e ceci' already exists (id 1)",
        ),
        ({"ingredients": []}, "the recipe has no ingredients"),
        ({"ingredients": [{"product_id": 9, "grams": 0}]}, "ingredient 1: grams must be a number above 0, not 0"),
        ({"base_servings": 0}, "base_servings must be a whole number of 1 or more, not 0"),
        ({"base_servings": True}, "base_servings must be a whole number of 1 or more, not True"),
        ({"date": "18/10/2026"}, "date must be a day YYYY-MM-DD, not '18/10/2026'"),
        ({"steps": []}, "steps must be a list of one or more non-empty texts"),
        ({"source_url": ""}, "source_url must be a non-empty text or null"),
        ({"per_serving": {"kcal": 210, "protein_g": 18}}, "per_serving needs carbs_g, fat_g as numbers of 0 or more"),
        # json.load reads NaN and Infinity as floats, which pass any comparison with 0 they should fail.
        (
            {"per_serving": {**RECIPE["per_serving"], "kcal": float("nan")}},
            "per_serving needs kcal as numbers of 0 or more",
        ),
        ({"ingredients": [{"product_id": 9, "grams": float("inf")}]}, "ingredient 1: grams must be a number above 0, not inf"),
    ],
)
def test_add_recipe_rejects_invalid_input_without_writing(changes, problem):
    client = cookbook(recipes=[KONJAC_RECIPE])
    with pytest.raises(InvalidRecipeError) as error:
        GrocyService(client).add_recipe({**RECIPE, **changes})
    assert error.value.problems == [problem]
    assert client.writes == []


def test_add_recipe_reports_every_problem_at_once():
    client = cookbook()
    recipe = {**RECIPE, "name": "", "ingredients": [{"product_id": 99, "grams": -5}]}
    with pytest.raises(InvalidRecipeError) as error:
        GrocyService(client).add_recipe(recipe)
    assert error.value.problems == [
        "the name is empty",
        "ingredient 1: no product with id 99",
        "ingredient 1: grams must be a number above 0, not -5",
    ]


def test_add_recipe_without_a_source_leaves_the_source_line_out():
    client = cookbook()
    GrocyService(client).add_recipe({**RECIPE, "source_url": None, "base_servings": 1})
    description = client.objects["recipes"][0]["description"]
    assert description.startswith("Ricetta del 2026-10-18, per 1 porzione.\n")
    assert "Fonte" not in description


def test_add_recipe_deletes_the_recipe_and_its_rows_when_an_ingredient_cannot_be_written():
    client = cookbook()
    client.fail_on = {"create_object:recipes_pos"}
    with pytest.raises(GrocyApiError, match="create_object failed"):
        GrocyService(client).add_recipe(RECIPE)
    assert client.writes == [("create_object", "recipes", client.created[0][1]), ("delete_object", "recipes", 1)]
    assert client.objects["recipes"] == []


def test_add_recipe_deletes_the_rows_already_written_before_the_failure():
    client = cookbook()
    service = GrocyService(client)
    create = client.create_object

    def fail_on_second_row(entity, payload):
        if entity == "recipes_pos" and payload["product_id"] == 8:
            raise GrocyApiError("Grocy API error (HTTP 500): create_object failed")
        return create(entity, payload)

    client.create_object = fail_on_second_row
    with pytest.raises(GrocyApiError):
        service.add_recipe(RECIPE)
    assert client.writes[-2:] == [("delete_object", "recipes_pos", 1), ("delete_object", "recipes", 1)]
    assert client.objects["recipes"] == client.objects["recipes_pos"] == []


def test_add_recipe_names_the_recipe_to_delete_when_the_cleanup_fails_too():
    client = cookbook(fail_on=("create_object:recipes_pos", "delete_object"))
    with pytest.raises(RecipeWriteError, match="recipe 1 was created without all its ingredients .* delete it in the Grocy UI"):
        GrocyService(client).add_recipe(RECIPE)


def test_list_recipes_gives_the_ingredients_with_grams_and_product_names():
    rows = [
        {"id": 2, "recipe_id": 1, "product_id": 8, "amount": 150.5, "qu_id": 4},
        {"id": 1, "recipe_id": 1, "product_id": 9, "amount": 280.0, "qu_id": 4},
        # Its product was deleted after the recipe was written.
        {"id": 3, "recipe_id": 1, "product_id": 42, "amount": 3, "qu_id": 4},
        {"id": 4, "recipe_id": 5, "product_id": 7, "amount": 20, "qu_id": 4},
    ]
    recipes = [
        KONJAC_RECIPE,
        {"id": 5, "name": "avena allo sciroppo", "description": "", "base_servings": 2, "type": "normal"},
        # Grocy keeps a meal plan day as a recipe of its own type.
        {"id": 6, "name": "2026-10-18", "description": None, "base_servings": 1, "type": "mealplan-day"},
    ]
    assert GrocyService(cookbook(recipes, rows)).list_recipes() == [
        GrocyRecipe(5, "avena allo sciroppo", 2, [RecipeLine(7, "Sciroppo Zero", 20)], None),
        GrocyRecipe(
            1,
            "Noodles di konjac con pollo, piselli e ceci",
            1,
            [RecipeLine(9, "Piselli", 280), RecipeLine(8, "Skyr", 150.5), RecipeLine(42, None, 3)],
            "x",
        ),
    ]


def test_list_recipes_reads_back_a_recipe_just_added():
    client = cookbook()
    recipe_id = GrocyService(client).add_recipe(RECIPE)
    assert GrocyService(client).list_recipes() == [
        GrocyRecipe(recipe_id, "Piselli allo skyr", 2, [RecipeLine(9, "Piselli", 280), RecipeLine(8, "Skyr", 150.5)], RECIPE_DESCRIPTION)
    ]


def test_list_recipes_keeps_a_fraction_of_servings():
    # Grocy stores base_servings as a decimal number: 1.5 set in the UI must not read 1.
    recipes = [{**KONJAC_RECIPE, "base_servings": 1.5}, {**KONJAC_RECIPE, "id": 2, "name": "Avena", "base_servings": 2.0}]
    assert [r.base_servings for r in GrocyService(cookbook(recipes)).list_recipes()] == [2, 1.5]
