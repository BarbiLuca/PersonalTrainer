"""Thin client over the Technogym app backend (mywellness.com).

There is no public API for end users. These are the endpoints the Technogym
web app itself calls, discovered by inspecting its traffic. They may change
without notice. One method per endpoint; responses are returned raw.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

import requests

from personal_trainer.config import TechnogymSettings

LOGIN_URL = "https://core.mywellness.com/v2/enduser/authentication/login"
SERVICES_URL = "https://services.mywellness.com"
APP_HEADERS = {
    "X-MWAPPS-APPID": "EC1D38D7-D359-48D0-A60C-D8C0B8FB9DF9",
    "X-MWAPPS-CLIENT": "enduserweb",
}
REQUEST_TIMEOUT_S = 30
MAX_HISTORY_PAGES = 50

HttpFactory = Callable[[], requests.Session]


class TechnogymError(RuntimeError):
    """Base class for Technogym client failures."""


class TechnogymAuthError(TechnogymError):
    """Login rejected, or an endpoint called before ``login``."""


class TechnogymApiError(TechnogymError):
    """The API answered with an ``errors`` list."""


class TechnogymClient:
    """Authenticated session against the mywellness backend."""

    def __init__(self, settings: TechnogymSettings, http_factory: HttpFactory = requests.Session) -> None:
        """
        @param settings: Login credentials.
        @param http_factory: Builds the HTTP session; injected so tests avoid the network.
        """
        self._settings = settings
        self._http = http_factory()
        self._http.headers.update(APP_HEADERS)
        self._user_id: str | None = None
        self._facility: str | None = None

    def login(self) -> None:
        """Authenticate and keep the bearer token for later calls.

        The token expires after a few minutes, so every process logs in again.

        @throws TechnogymAuthError: Wrong credentials or unexpected response.
        @throws requests.RequestException: Network failure.
        """
        payload = {
            "username": self._settings.login,
            "password": self._settings.password,
            "keepMeLoggedIn": True,
        }
        body = self._post_json(LOGIN_URL, payload)
        token = body.get("token")
        user_id = (body.get("userContext") or {}).get("id")
        facilities = body.get("facilities") or []
        if not token or not user_id or not facilities:
            raise TechnogymAuthError("Login failed: response lacks token, user id or facility")
        self._http.headers["Authorization"] = f"Bearer {token}"
        self._user_id = str(user_id)
        self._facility = str(facilities[0]["url"])

    def get_activity_history(self, start: date, end: date) -> list[dict[str, Any]]:
        """Every activity between two dates, inclusive, following the pager.

        Items mix gym sessions (``type == "WorkoutSession"``) and activities
        imported from third parties such as Garmin (``type == "Activity"``).

        @param start: First day.
        @param end: Last day.
        @return: Raw items, newest first, all pages merged.
        @throws TechnogymAuthError: If called before ``login``.
        @throws TechnogymApiError: If the API reports an error.
        """
        first_day, last_day = int(start.strftime("%Y%m%d")), int(end.strftime("%Y%m%d"))
        window = {"fromDate": str(first_day), "toDate": str(last_day)}
        items: list[dict[str, Any]] = []
        seen_pagers: set[str] = set()
        pager: str | None = None
        for _ in range(MAX_HISTORY_PAGES):
            payload = {**window, "pager": pager} if pager else dict(window)
            data = self._post_json(self._user_url("ActivityHistory"), payload).get("data") or {}
            page = data.get("items") or []
            # The API honours the date window only on the first page and keeps
            # paging into older history, so the range is enforced here.
            items.extend(i for i in page if first_day <= int(i.get("partitionDate") or 0) <= last_day)
            pager = data.get("pager")
            reached_start = any(int(i.get("partitionDate") or 0) < first_day for i in page)
            if not page or not pager or pager in seen_pagers or reached_start:
                break
            seen_pagers.add(pager)
        return items

    def get_workout_session(self, id_cr: int) -> dict[str, Any]:
        """Full detail of one gym session: exercises, sets, reps, loads.

        @param id_cr: The session's ``idCr`` from the activity history.
        @return: Raw ``data`` object of ``GetPerformedWorkoutSessionByIdCr``.
        @throws TechnogymAuthError: If called before ``login``.
        @throws TechnogymApiError: If the API reports an error.
        """
        url = self._user_url("GetPerformedWorkoutSessionByIdCr")
        response = self._http.get(url, params={"IdCr": id_cr}, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response).get("data") or {}

    def _user_url(self, action: str) -> str:
        if self._user_id is None or self._facility is None:
            raise TechnogymAuthError("TechnogymClient.login() must be called first")
        return f"{SERVICES_URL}/{self._facility}/Training/User/{self._user_id}/{action}"

    def _post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._http.post(url, json=payload, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    @staticmethod
    def _unwrap(response: requests.Response) -> dict[str, Any]:
        response.raise_for_status()
        body = response.json()
        errors = body.get("errors")
        if errors:
            details = "; ".join(str(e.get("details") or e.get("message") or e) for e in errors)
            if any(e.get("type") == "Security" for e in errors):
                raise TechnogymAuthError(details)
            raise TechnogymApiError(details)
        return body
