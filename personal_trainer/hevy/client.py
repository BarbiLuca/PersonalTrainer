"""Thin client over the Hevy API (https://api.hevyapp.com).

Official, documented (OpenAPI) API, unlike Technogym and YAZIO. One method
per endpoint; responses are returned raw. Authentication is a static API key
sent on every request, so there is no ``login()`` step: the key is set on
the session as soon as the client is built.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

import requests

from personal_trainer.config import HevySettings

BASE_URL = "https://api.hevyapp.com"
REQUEST_TIMEOUT_S = 30
MAX_WORKOUTS_PAGE_SIZE = 10
MAX_TEMPLATES_PAGE_SIZE = 100

HttpFactory = Callable[[], requests.Session]


class HevyError(RuntimeError):
    """Base class for Hevy client failures."""


class HevyAuthError(HevyError):
    """The API key was rejected (HTTP 401)."""


class HevyApiError(HevyError):
    """The API answered with any other error status."""


class HevyClient:
    """Session against the Hevy API, authenticated with a static API key."""

    def __init__(self, settings: HevySettings, http_factory: HttpFactory = requests.Session) -> None:
        """
        @param settings: Hevy API key.
        @param http_factory: Builds the HTTP session; injected so tests avoid the network.
        """
        self._http = http_factory()
        self._http.headers.update({"api-key": settings.api_key, "Accept": "application/json"})

    def get_user_info(self) -> dict[str, Any]:
        """The authenticated account's id, name and profile url.

        @return: Raw ``{"data": {"id", "name", "url"}}``.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        return self._get("/v1/user/info")

    def get_workouts(self, page: int = 1, page_size: int = MAX_WORKOUTS_PAGE_SIZE) -> dict[str, Any]:
        """One page of logged workouts, newest first.

        @param page: 1-based page number.
        @param page_size: Items per page, at most 10.
        @return: Raw ``{"page", "page_count", "workouts": [...]}``.
        @throws ValueError: If ``page_size`` exceeds the API's limit of 10.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        if page_size > MAX_WORKOUTS_PAGE_SIZE:
            raise ValueError(f"page_size must be at most {MAX_WORKOUTS_PAGE_SIZE}")
        return self._get("/v1/workouts", {"page": page, "pageSize": page_size})

    def get_workout_count(self) -> int:
        """Total number of logged workouts.

        @return: The count.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        return self._get("/v1/workouts/count")["workout_count"]

    def update_workout(self, workout_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Replace an existing logged workout.

        @param workout_id: The workout's id.
        @param payload: Body shaped as ``{"workout": {...}}``, as required by the API.
        @return: Raw updated workout.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        return self._put(f"/v1/workouts/{workout_id}", payload)

    def get_workout_events(
        self, since: datetime, page: int = 1, page_size: int = MAX_WORKOUTS_PAGE_SIZE
    ) -> dict[str, Any]:
        """Workout updates and deletions since a point in time, one page.

        @param since: Only events at or after this moment.
        @param page: 1-based page number.
        @param page_size: Items per page, at most 10.
        @return: Raw ``{"page", "page_count", "events": [...]}``.
        @throws ValueError: If ``page_size`` exceeds the API's limit of 10.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        if page_size > MAX_WORKOUTS_PAGE_SIZE:
            raise ValueError(f"page_size must be at most {MAX_WORKOUTS_PAGE_SIZE}")
        return self._get("/v1/workouts/events", {"page": page, "pageSize": page_size, "since": since.isoformat()})

    def get_routines(self, page: int = 1, page_size: int = MAX_WORKOUTS_PAGE_SIZE) -> dict[str, Any]:
        """One page of saved routines.

        @param page: 1-based page number.
        @param page_size: Items per page, at most 10.
        @return: Raw ``{"page", "page_count", "routines": [...]}``.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        return self._get("/v1/routines", {"page": page, "pageSize": page_size})

    def get_routine(self, routine_id: str) -> dict[str, Any]:
        """One routine by id.

        @param routine_id: The routine's id.
        @return: Raw routine object.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error, including a missing routine.
        """
        return self._get(f"/v1/routines/{routine_id}")

    def create_routine(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create a routine.

        @param payload: Body shaped as ``{"routine": {...}}``, as required by the API.
        @return: Raw created routine.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        return self._post("/v1/routines", payload)

    def update_routine(self, routine_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Replace an existing routine.

        @param routine_id: The routine's id.
        @param payload: Body shaped as ``{"routine": {...}}``, as required by the API.
        @return: Raw updated routine.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        return self._put(f"/v1/routines/{routine_id}", payload)

    def get_exercise_templates(self, page: int = 1, page_size: int = MAX_TEMPLATES_PAGE_SIZE) -> dict[str, Any]:
        """One page of the exercise catalogue (built-in and custom).

        @param page: 1-based page number.
        @param page_size: Items per page, at most 100.
        @return: Raw ``{"page", "page_count", "exercise_templates": [...]}``.
        @throws ValueError: If ``page_size`` exceeds the API's limit of 100.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        if page_size > MAX_TEMPLATES_PAGE_SIZE:
            raise ValueError(f"page_size must be at most {MAX_TEMPLATES_PAGE_SIZE}")
        return self._get("/v1/exercise_templates", {"page": page, "pageSize": page_size})

    def create_exercise_template(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create a custom exercise template.

        @param payload: Body shaped as ``{"exercise_template": {...}}``, as required by the API.
        @return: Raw created template.
        @throws HevyAuthError: If the API key is rejected.
        @throws HevyApiError: If the API reports any other error.
        """
        return self._post("/v1/exercise_templates", payload)

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        response = self._http.get(f"{BASE_URL}{path}", params=params, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        response = self._http.post(f"{BASE_URL}{path}", json=payload, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    def _put(self, path: str, payload: dict[str, Any]) -> Any:
        response = self._http.put(f"{BASE_URL}{path}", json=payload, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    @staticmethod
    def _unwrap(response: requests.Response) -> Any:
        if response.status_code == 401:
            raise HevyAuthError("Hevy rejected the API key (HTTP 401)")
        if response.status_code >= 400:
            # Read the raw body, not .json(): an upstream error page (e.g. a
            # gateway timeout) is not JSON, and decoding it here would raise
            # and hide the status code that matters most for diagnosis.
            raise HevyApiError(f"Hevy API error (HTTP {response.status_code}): {response.text[:200]}")
        return response.json()
