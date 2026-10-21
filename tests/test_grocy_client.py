import json as jsonlib

import pytest

from personal_trainer.config import GrocySettings
from personal_trainer.grocy.client import GrocyApiError, GrocyAuthError, GrocyClient

SETTINGS = GrocySettings(url="https://grocy.example.test", api_key="key-123", sync_lookback_days=7)
API = "https://grocy.example.test/api"


class FakeResponse:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def json(self):
        return self._body

    @property
    def text(self):
        return jsonlib.dumps(self._body)


class FakeTextResponse:
    """A body that is not JSON: an HTML error page, a login page, or the empty body of a 204."""

    def __init__(self, text, status):
        self.text, self.status_code = text, status

    def json(self):
        raise ValueError("Expecting value: line 1 column 1 (char 0)")


class FakeHttp:
    """Scripted requests.Session: answers by (method, url, params/json)."""

    def __init__(self, script):
        self.headers = {}
        self.script = script
        self.calls = []

    def get(self, url, timeout=None):
        self.calls.append(("GET", url, None))
        return self.script("GET", url, None)

    def post(self, url, json=None, timeout=None):
        self.calls.append(("POST", url, json))
        return self.script("POST", url, json)

    def put(self, url, json=None, timeout=None):
        self.calls.append(("PUT", url, json))
        return self.script("PUT", url, json)

    def delete(self, url, timeout=None):
        self.calls.append(("DELETE", url, None))
        return self.script("DELETE", url, None)


def make_client(script):
    http = FakeHttp(script)
    return GrocyClient(SETTINGS, http_factory=lambda: http), http


def test_constructor_sets_api_key_header_immediately():
    _, http = make_client(lambda *a: FakeResponse([]))
    assert http.headers["GROCY-API-KEY"] == "key-123"


def test_get_objects_returns_raw_list_from_entity_path():
    units = [{"id": 2, "name": "Pezzo"}]
    client, http = make_client(lambda *a: FakeResponse(units))
    assert client.get_objects("quantity_units") == units
    assert http.calls == [("GET", f"{API}/objects/quantity_units", None)]


def test_create_object_posts_payload_and_returns_raw_body():
    payload = {"name": "g", "name_plural": "g"}
    client, http = make_client(lambda *a: FakeResponse({"created_object_id": 4}))
    assert client.create_object("quantity_units", payload) == {"created_object_id": 4}
    assert http.calls == [("POST", f"{API}/objects/quantity_units", payload)]


def test_get_stock_returns_raw_list():
    stock = [{"product_id": 7, "amount": 355, "best_before_date": "2027-03-01"}]
    client, http = make_client(lambda *a: FakeResponse(stock))
    assert client.get_stock() == stock
    assert http.calls == [("GET", f"{API}/stock", None)]


# Grocy answers 204 with an empty body to every edit and deletion.
NO_CONTENT = FakeTextResponse("", 204)


def test_update_object_puts_only_the_given_fields():
    client, http = make_client(lambda *a: NO_CONTENT)
    assert client.update_object("products", 7, {"description": "note"}) is None
    assert http.calls == [("PUT", f"{API}/objects/products/7", {"description": "note"})]


def test_delete_object_deletes_by_id():
    client, http = make_client(lambda *a: NO_CONTENT)
    assert client.delete_object("products", 7) is None
    assert http.calls == [("DELETE", f"{API}/objects/products/7", None)]


def test_set_userfields_puts_the_values_on_the_object():
    values = {"yazio": "Skyr (Milbona)", "always_home": "1"}
    client, http = make_client(lambda *a: NO_CONTENT)
    assert client.set_userfields("products", 7, values) is None
    assert http.calls == [("PUT", f"{API}/userfields/products/7", values)]


def test_401_raises_auth_error():
    client, _ = make_client(lambda *a: FakeResponse({"error_message": "Unauthorized"}, status=401))
    with pytest.raises(GrocyAuthError):
        client.get_objects("userfields")


def test_other_error_status_raises_api_error_with_status_and_message():
    client, _ = make_client(lambda *a: FakeResponse({"error_message": "Field name is invalid"}, status=400))
    with pytest.raises(GrocyApiError, match="400.*Field name is invalid"):
        client.create_object("userfields", {"name": "bad name"})


def test_non_json_error_body_does_not_mask_the_status():
    client, _ = make_client(lambda *a: FakeTextResponse("<html>Bad gateway</html>", 502))
    with pytest.raises(GrocyApiError, match="502"):
        client.get_objects("userfields")


def test_non_json_success_body_raises_api_error():
    # A wrong GROCY_URL can land on an HTML page that answers 200.
    client, _ = make_client(lambda *a: FakeTextResponse("<html>Login</html>", 200))
    with pytest.raises(GrocyApiError, match="not JSON"):
        client.get_objects("userfields")


# Both stock writes answer with the stock log rows they created.
STOCK_LOG = [{"id": 31, "product_id": 7, "amount": 355, "transaction_type": "purchase"}]


def test_add_stock_posts_the_payload_to_the_product_add_path():
    payload = {"amount": 355, "best_before_date": "2999-12-31", "transaction_type": "purchase"}
    client, http = make_client(lambda *a: FakeResponse(STOCK_LOG))
    assert client.add_stock(7, payload) == STOCK_LOG
    assert http.calls == [("POST", f"{API}/stock/products/7/add", payload)]


def test_inventory_stock_posts_the_new_amount_to_the_product_inventory_path():
    payload = {"new_amount": 0, "best_before_date": "2999-12-31"}
    client, http = make_client(lambda *a: FakeResponse(STOCK_LOG))
    assert client.inventory_stock(7, payload) == STOCK_LOG
    assert http.calls == [("POST", f"{API}/stock/products/7/inventory", payload)]


def test_consume_stock_posts_the_payload_to_the_product_consume_path():
    payload = {"amount": 9, "transaction_type": "consume", "spoiled": False}
    log = [{"id": 32, "product_id": 7, "amount": -9, "transaction_type": "consume"}]
    client, http = make_client(lambda *a: FakeResponse(log))
    assert client.consume_stock(7, payload) == log
    assert http.calls == [("POST", f"{API}/stock/products/7/consume", payload)]


def test_open_stock_posts_the_amount_to_the_product_open_path():
    payload = {"amount": 400}
    log = [{"id": 40, "product_id": 21, "amount": 400, "transaction_type": "product-opened"}]
    client, http = make_client(lambda *a: FakeResponse(log))
    assert client.open_stock(21, payload) == log
    assert http.calls == [("POST", f"{API}/stock/products/21/open", payload)]


def test_consume_stock_above_the_amount_in_stock_raises_api_error():
    error = {"error_message": "Amount to be consumed cannot be > current stock amount (if supplied, at the desired location)"}
    client, _ = make_client(lambda *a: FakeResponse(error, status=400))
    with pytest.raises(GrocyApiError, match="400.*cannot be > current stock amount"):
        client.consume_stock(7, {"amount": 900, "transaction_type": "consume", "spoiled": False})


def test_get_system_time_reads_the_instance_time_zone():
    # The instance as found on 2026-10-15: PHP runs in UTC.
    time = {"timezone": "UTC", "time_local": "2026-10-15 19:34:32", "offset": 0}
    client, http = make_client(lambda *a: FakeResponse(time))
    assert client.get_system_time() == time
    assert http.calls == [("GET", f"{API}/system/time", None)]
