import pytest

from personal_trainer.config import TechnogymSettings
from personal_trainer.technogym.client import (
    LOGIN_URL,
    TechnogymApiError,
    TechnogymAuthError,
    TechnogymClient,
)
from datetime import date

SETTINGS = TechnogymSettings(login="me@example.com", password="pw")
LOGIN_OK = {"token": "tok", "userContext": {"id": "user-1"}, "facilities": [{"url": "gym"}]}


class FakeResponse:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._body


class FakeHttp:
    """Scripted requests.Session: answers by (method, url suffix)."""

    def __init__(self, script):
        self.headers = {}
        self.script = script
        self.calls = []

    def post(self, url, json=None, timeout=None):
        self.calls.append(("POST", url, json))
        return self.script(url, json)

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        return self.script(url, params)


def make_client(script):
    http = FakeHttp(script)
    return TechnogymClient(SETTINGS, http_factory=lambda: http), http


def test_login_stores_bearer_token_and_ids():
    client, http = make_client(lambda url, body: FakeResponse(LOGIN_OK))
    client.login()
    assert http.headers["Authorization"] == "Bearer tok"
    assert http.calls[0] == ("POST", LOGIN_URL, {"username": "me@example.com", "password": "pw", "keepMeLoggedIn": True})
    assert client._user_url("X") == "https://services.mywellness.com/gym/Training/User/user-1/X"


def test_login_raises_on_security_error():
    client, _ = make_client(lambda url, body: FakeResponse({"errors": [{"type": "Security", "details": "WrongCredentials"}]}))
    with pytest.raises(TechnogymAuthError, match="WrongCredentials"):
        client.login()


def test_endpoint_before_login_raises():
    client, _ = make_client(lambda url, body: FakeResponse(LOGIN_OK))
    with pytest.raises(TechnogymAuthError):
        client.get_activity_history(date(2026, 9, 1), date(2026, 9, 2))


def history_client(pages):
    def script(url, body):
        if url == LOGIN_URL:
            return FakeResponse(LOGIN_OK)
        items, pager = pages[body.get("pager")]
        return FakeResponse({"data": {"items": [{"id": i, "partitionDate": d} for i, d in items], "pager": pager}})

    client, http = make_client(script)
    client.login()
    return client, http


def test_activity_history_follows_pager_until_repeated():
    pages = {None: ([("a", 20260920), ("b", 20260915)], "p1"), "p1": ([("c", 20260905)], "p2"), "p2": ([], "p2")}
    client, http = history_client(pages)
    items = client.get_activity_history(date(2026, 9, 1), date(2026, 9, 21))
    assert [i["id"] for i in items] == ["a", "b", "c"]
    assert http.calls[1][2] == {"fromDate": "20260901", "toDate": "20260921"}
    assert http.calls[2][2]["pager"] == "p1"


def test_activity_history_stops_and_filters_when_paging_past_start():
    pages = {None: ([("a", 20260920), ("old", 20260830)], "p1"), "p1": ([("older", 20260801)], "p2")}
    client, http = history_client(pages)
    items = client.get_activity_history(date(2026, 9, 1), date(2026, 9, 21))
    assert [i["id"] for i in items] == ["a"]
    assert len(http.calls) == 2  # login + first page only


def test_workout_session_uses_idcr_query_and_unwraps_data():
    def script(url, body):
        if url == LOGIN_URL:
            return FakeResponse(LOGIN_OK)
        assert body == {"IdCr": 90}
        return FakeResponse({"data": {"idCr": 90}})

    client, _ = make_client(script)
    client.login()
    assert client.get_workout_session(90) == {"idCr": 90}


def test_api_error_is_raised():
    def script(url, body):
        if url == LOGIN_URL:
            return FakeResponse(LOGIN_OK)
        return FakeResponse({"errors": [{"type": "Validation", "message": "bad"}]})

    client, _ = make_client(script)
    client.login()
    with pytest.raises(TechnogymApiError, match="bad"):
        client.get_workout_session(1)
