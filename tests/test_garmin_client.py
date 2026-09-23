from datetime import date
from pathlib import Path

import pytest

from personal_trainer.config import GarminSettings
from personal_trainer.garmin.client import GarminClient, GarminClientError

SETTINGS = GarminSettings(email="me@example.com", password="pw", tokenstore=Path("/tok"))


class FakeGarmin:
    def __init__(self, **kwargs):
        self.init_kwargs = kwargs
        self.calls = []

    def login(self, tokenstore=None):
        self.calls.append(("login", tokenstore))
        return None, None

    def get_user_summary(self, cdate):
        self.calls.append(("get_user_summary", cdate))
        return {"totalSteps": 1}

    def get_weigh_ins(self, startdate, enddate):
        self.calls.append(("get_weigh_ins", startdate, enddate))
        return {}

    def get_sleep_data(self, cdate):
        self.calls.append(("get_sleep_data", cdate))
        return {}

    def get_activities_by_date(self, startdate, enddate=None, activitytype=None, sortorder=None):
        self.calls.append(("get_activities_by_date", startdate, enddate, sortorder))
        return []


def make_client():
    created = []

    def factory(**kwargs):
        api = FakeGarmin(**kwargs)
        created.append(api)
        return api

    return GarminClient(SETTINGS, api_factory=factory), created


def test_login_passes_credentials_and_tokenstore():
    client, created = make_client()
    client.login()
    api = created[0]
    assert api.init_kwargs["email"] == "me@example.com"
    assert api.init_kwargs["password"] == "pw"
    assert api.calls == [("login", "/tok")]


def test_endpoints_format_dates_as_iso():
    client, created = make_client()
    client.login()
    client.get_user_summary(date(2026, 9, 20))
    client.get_weigh_ins(date(2026, 9, 1), date(2026, 9, 20))
    client.get_sleep_data(date(2026, 9, 20))
    client.get_activities_by_date(date(2026, 9, 1), date(2026, 9, 20))
    assert created[0].calls[1:] == [
        ("get_user_summary", "2026-09-20"),
        ("get_weigh_ins", "2026-09-01", "2026-09-20"),
        ("get_sleep_data", "2026-09-20"),
        ("get_activities_by_date", "2026-09-01", "2026-09-20", "asc"),
    ]


def test_calling_endpoint_before_login_raises():
    client, _ = make_client()
    with pytest.raises(GarminClientError):
        client.get_user_summary(date(2026, 9, 20))
