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

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        return self.script("GET", url, params)

    def post(self, url, json=None, timeout=None):
        self.calls.append(("POST", url, json))
        return self.script("POST", url, json)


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
