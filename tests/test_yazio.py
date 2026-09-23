from datetime import date

import pytest

from personal_trainer.config import YazioSettings
from personal_trainer.yazio.client import BASE_URL, YazioAuthError, YazioClient
from personal_trainer.yazio.models import DailyIntake
from personal_trainer.yazio.service import YazioService

SETTINGS = YazioSettings(login="me@example.com", password="pw")


class FakeResponse:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, script):
        self.headers, self.script, self.calls = {}, script, []

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url, data))
        return self.script(url, data)

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        return self.script(url, params)


def make_client(script):
    http = FakeHttp(script)
    return YazioClient(SETTINGS, http_factory=lambda: http), http


def test_login_uses_password_grant_and_sets_bearer():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "tok"}))
    client.login()
    assert http.headers["Authorization"] == "Bearer tok"
    posted = http.calls[0][2]
    assert (posted["grant_type"], posted["username"], posted["password"]) == ("password", "me@example.com", "pw")


def test_login_rejected_raises_auth_error():
    client, _ = make_client(lambda url, body: FakeResponse({"error": "invalid_grant"}, status=400))
    with pytest.raises(YazioAuthError):
        client.login()


def test_endpoint_before_login_raises():
    client, _ = make_client(lambda url, body: FakeResponse([]))
    with pytest.raises(YazioAuthError):
        client.get_nutrients_daily(date(2026, 9, 1), date(2026, 9, 2))


def test_nutrients_daily_passes_iso_range():
    def script(url, body):
        return FakeResponse({"access_token": "t"} if url.endswith("/oauth/token") else [])

    client, http = make_client(script)
    client.login()
    client.get_nutrients_daily(date(2026, 9, 1), date(2026, 9, 7))
    assert http.calls[1] == ("GET", f"{BASE_URL}/user/consumed-items/nutrients-daily", {"start": "2026-09-01", "end": "2026-09-07"})


class FakeClient:
    def __init__(self, rows):
        self.rows = rows

    def get_nutrients_daily(self, start, end):
        return self.rows


def test_service_parses_rounds_and_sorts():
    rows = [
        {"date": "2026-09-15", "energy": 1802.4, "carb": 150.2, "protein": 170.6, "fat": 40.1, "energy_goal": 1750},
        {"date": "2026-09-14", "energy": 1702.67, "carb": 167.262, "protein": 193.0904, "fat": 22.438, "energy_goal": 1750},
    ]
    result = YazioService(FakeClient(rows)).daily_intake(date(2026, 9, 14), date(2026, 9, 15))
    assert result == [
        DailyIntake(date(2026, 9, 14), 1703, 193, 167, 22, 1750),
        DailyIntake(date(2026, 9, 15), 1802, 171, 150, 40, 1750),
    ]


def test_service_rejects_inverted_range():
    with pytest.raises(ValueError):
        YazioService(FakeClient([])).daily_intake(date(2026, 9, 2), date(2026, 9, 1))


def test_add_simple_product_posts_quick_entry_shape():
    def script(url, body):
        return FakeResponse({"access_token": "t"} if url.endswith("/oauth/token") else {})

    client, http = make_client(script)
    http.request = lambda method, url, json=None, timeout=None: (http.calls.append((method, url, json)), FakeResponse({}))[1]
    client.login()
    from datetime import datetime

    entry_id = client.add_simple_product(datetime(2026, 9, 5, 20, 0), "dinner", "Cena stimata", {"energy.energy": 900, "nutrient.protein": 60})
    method, url, payload = http.calls[-1]
    assert (method, url) == ("POST", f"{BASE_URL}/user/consumed-items")
    assert payload["products"] == [] and payload["recipe_portions"] == []
    entry = payload["simple_products"][0]
    assert entry["id"] == entry_id and len(entry_id) == 36
    assert (entry["date"], entry["daytime"], entry["type"], entry["name"]) == ("2026-09-05 20:00:00", "dinner", "simple_product", "Cena stimata")
    assert entry["nutrients"] == {"energy.energy": 900, "nutrient.protein": 60}
    assert entry["is_ai_generated"] is False


def test_delete_consumed_items_sends_id_list():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.request = lambda method, url, json=None, timeout=None: (http.calls.append((method, url, json)), FakeResponse({}))[1]
    client.login()
    client.delete_consumed_items(["abc"])
    assert http.calls[-1] == ("DELETE", f"{BASE_URL}/user/consumed-items", ["abc"])


class RecordingClient:
    def __init__(self):
        self.entries = []

    def add_simple_product(self, moment, daytime, name, nutrients):
        self.entries.append((moment, daytime, name, nutrients))
        return "id-1"


def test_log_quick_entry_maps_meal_time_and_optional_macros():
    from datetime import datetime

    client = RecordingClient()
    entry_id = YazioService(client).log_quick_entry(date(2026, 9, 5), "dinner", "Cena stimata", 900, protein_g=60)
    assert entry_id == "id-1"
    assert client.entries == [(datetime(2026, 9, 5, 20, 0), "dinner", "Cena stimata", {"energy.energy": 900, "nutrient.protein": 60})]


def test_log_quick_entry_rejects_bad_meal_or_kcal():
    service = YazioService(RecordingClient())
    with pytest.raises(ValueError):
        service.log_quick_entry(date(2026, 9, 5), "brunch", "x", 500)
    with pytest.raises(ValueError):
        service.log_quick_entry(date(2026, 9, 5), "dinner", "x", 0)


def test_get_goals_passes_iso_date():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.get = lambda url, params=None, timeout=None: (http.calls.append((url, params)), FakeResponse({"energy.energy": 2000.0}))[1]
    client.login()
    assert client.get_goals(date(2026, 9, 22)) == {"energy.energy": 2000.0}
    assert http.calls[-1] == (f"{BASE_URL}/user/goals", {"date": "2026-09-22"})


def test_update_goals_patches_given_keys_only():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.request = lambda method, url, json=None, timeout=None: (http.calls.append((method, url, json)), FakeResponse({}))[1]
    client.login()
    client.update_goals(date(2026, 9, 22), {"energy.energy": 1900})
    assert http.calls[-1] == ("PATCH", f"{BASE_URL}/user/goals", {"date": "2026-09-22", "goals": {"energy.energy": 1900}})


def test_update_goals_rejects_empty_or_unknown_keys():
    client, _ = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    client.login()
    with pytest.raises(ValueError):
        client.update_goals(date(2026, 9, 22), {})
    with pytest.raises(ValueError):
        client.update_goals(date(2026, 9, 22), {"calories": 1900})
