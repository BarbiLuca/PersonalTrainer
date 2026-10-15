from personal_trainer.grocy.models import SetupResult
from personal_trainer.grocy.service import GrocyService

# The instance as found on 2026-10-15: two Italian units, no userfields.
STOCK_UNITS = [{"id": 2, "name": "Pezzo"}, {"id": 3, "name": "Pacco"}]

GRAM_UNIT = {"name": "g", "name_plural": "g"}
YAZIO = {"entity": "products", "name": "yazio", "caption": "YAZIO", "type": "text-single-line"}
YAZIO_ID = {"entity": "products", "name": "yazio_id", "caption": "ID YAZIO", "type": "text-single-line"}
ALWAYS_HOME = {"entity": "products", "name": "always_home", "caption": "Sempre in casa", "type": "checkbox"}


class FakeClient:
    """In-memory Grocy objects: ``get_objects`` reads them, ``create_object`` records and stores."""

    def __init__(self, objects):
        self.objects = {entity: list(rows) for entity, rows in objects.items()}
        self.created = []

    def get_objects(self, entity):
        return list(self.objects.get(entity, []))

    def create_object(self, entity, payload):
        self.created.append((entity, payload))
        self.objects.setdefault(entity, []).append(payload)
        return {"created_object_id": len(self.created)}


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
