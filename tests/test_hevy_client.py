import json as jsonlib
from datetime import date, datetime, timezone

import pytest

from personal_trainer.config import HevySettings
from personal_trainer.hevy.client import (
    BASE_URL,
    HevyApiError,
    HevyAuthError,
    HevyClient,
)

SETTINGS = HevySettings(api_key="key-123")


class FakeResponse:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def json(self):
        return self._body

    @property
    def text(self):
        return jsonlib.dumps(self._body)


class FakeNonJsonResponse:
    """Simulates an upstream error page (e.g. a gateway timeout) with no JSON body."""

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

    def put(self, url, json=None, timeout=None):
        self.calls.append(("PUT", url, json))
        return self.script("PUT", url, json)


def make_client(script):
    http = FakeHttp(script)
    return HevyClient(SETTINGS, http_factory=lambda: http), http


def test_constructor_sets_api_key_header_immediately():
    _, http = make_client(lambda *a: FakeResponse({}))
    assert http.headers["api-key"] == "key-123"


def test_get_user_info_returns_json():
    client, http = make_client(lambda method, url, body: FakeResponse({"data": {"id": "u1"}}))
    assert client.get_user_info() == {"data": {"id": "u1"}}
    assert http.calls[0] == ("GET", f"{BASE_URL}/v1/user/info", None)


def test_401_raises_auth_error():
    client, _ = make_client(lambda *a: FakeResponse({"error": "bad key"}, status=401))
    with pytest.raises(HevyAuthError):
        client.get_user_info()


def test_other_error_status_raises_api_error_with_status_code():
    client, _ = make_client(lambda *a: FakeResponse({"error": "Pro required"}, status=403))
    with pytest.raises(HevyApiError, match="403"):
        client.get_workouts()


def test_api_error_uses_response_text_so_a_non_json_error_body_does_not_mask_the_status():
    client, _ = make_client(lambda *a: FakeNonJsonResponse("<html>Bad gateway</html>", 502))
    with pytest.raises(HevyApiError, match="502"):
        client.get_user_info()


def test_get_workouts_passes_page_and_page_size():
    client, http = make_client(lambda method, url, params: FakeResponse({"page": 1, "page_count": 1, "workouts": []}))
    client.get_workouts(page=2, page_size=5)
    assert http.calls[0] == ("GET", f"{BASE_URL}/v1/workouts", {"page": 2, "pageSize": 5})


def test_get_workouts_rejects_page_size_over_ten():
    client, _ = make_client(lambda *a: FakeResponse({}))
    with pytest.raises(ValueError):
        client.get_workouts(page_size=11)


def test_get_workout_count_returns_int():
    client, http = make_client(lambda method, url, params: FakeResponse({"workout_count": 42}))
    assert client.get_workout_count() == 42
    assert http.calls[0] == ("GET", f"{BASE_URL}/v1/workouts/count", None)


def test_get_workout_events_passes_iso_since():
    client, http = make_client(lambda method, url, params: FakeResponse({"page": 1, "page_count": 1, "events": []}))
    since = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)
    client.get_workout_events(since, page=1, page_size=5)
    assert http.calls[0] == ("GET", f"{BASE_URL}/v1/workouts/events", {"page": 1, "pageSize": 5, "since": "2026-09-01T12:00:00+00:00"})


def test_get_routines_passes_page_and_page_size():
    client, http = make_client(lambda method, url, params: FakeResponse({"page": 1, "page_count": 1, "routines": []}))
    client.get_routines(page=3, page_size=10)
    assert http.calls[0] == ("GET", f"{BASE_URL}/v1/routines", {"page": 3, "pageSize": 10})


def test_get_routine_uses_id_in_path():
    client, http = make_client(lambda method, url, params: FakeResponse({"id": "r1"}))
    assert client.get_routine("r1") == {"id": "r1"}
    assert http.calls[0] == ("GET", f"{BASE_URL}/v1/routines/r1", None)


def test_create_routine_posts_payload_as_is():
    payload = {"routine": {"title": "Push"}}
    client, http = make_client(lambda method, url, body: FakeResponse({"id": "r1", **body}))
    result = client.create_routine(payload)
    assert http.calls[0] == ("POST", f"{BASE_URL}/v1/routines", payload)
    assert result["id"] == "r1"


def test_update_routine_puts_payload_at_id_path():
    payload = {"routine": {"title": "Push v2"}}
    client, http = make_client(lambda method, url, body: FakeResponse({"id": "r1"}))
    client.update_routine("r1", payload)
    assert http.calls[0] == ("PUT", f"{BASE_URL}/v1/routines/r1", payload)


def test_get_exercise_templates_passes_page_and_page_size():
    client, http = make_client(lambda method, url, params: FakeResponse({"page": 1, "page_count": 1, "exercise_templates": []}))
    client.get_exercise_templates(page=1, page_size=100)
    assert http.calls[0] == ("GET", f"{BASE_URL}/v1/exercise_templates", {"page": 1, "pageSize": 100})


def test_get_exercise_templates_rejects_page_size_over_hundred():
    client, _ = make_client(lambda *a: FakeResponse({}))
    with pytest.raises(ValueError):
        client.get_exercise_templates(page_size=101)


def test_create_exercise_template_posts_payload_as_is():
    payload = {"exercise_template": {"title": "Custom curl", "exercise_type": "weight_reps"}}
    client, http = make_client(lambda method, url, body: FakeResponse({"id": "t1"}))
    result = client.create_exercise_template(payload)
    assert http.calls[0] == ("POST", f"{BASE_URL}/v1/exercise_templates", payload)
    assert result == {"id": "t1"}


def test_update_workout_puts_payload_at_id_path():
    payload = {"workout": {"title": "Seduta A"}}
    client, http = make_client(lambda method, url, body: FakeResponse({"id": "w1"}))
    client.update_workout("w1", payload)
    assert http.calls[0] == ("PUT", f"{BASE_URL}/v1/workouts/w1", payload)
