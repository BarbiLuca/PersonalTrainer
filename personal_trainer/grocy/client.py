"""Thin client over the REST API of a self-hosted Grocy instance.

Official, documented API: the instance serves its OpenAPI specification at
``GET /api/openapi/specification``. One method per endpoint; responses are
returned raw. Authentication is a static API key sent on every request in the
``GROCY-API-KEY`` header, so there is no ``login()`` step.
"""

from __future__ import annotations

from typing import Any, Callable

import requests

from personal_trainer.config import GrocySettings

REQUEST_TIMEOUT_S = 30

HttpFactory = Callable[[], requests.Session]


class GrocyError(RuntimeError):
    """Base class for Grocy client failures."""


class GrocyAuthError(GrocyError):
    """The API key was rejected (HTTP 401)."""


class GrocyApiError(GrocyError):
    """The API answered with any other error status, or with a body that is not JSON."""


class GrocyClient:
    """Session against one Grocy instance, authenticated with a static API key."""

    def __init__(self, settings: GrocySettings, http_factory: HttpFactory = requests.Session) -> None:
        """
        @param settings: Instance URL and API key.
        @param http_factory: Builds the HTTP session; injected so tests avoid the network.
        """
        self._base_url = f"{settings.url}/api"
        self._http = http_factory()
        self._http.headers.update({"GROCY-API-KEY": settings.api_key, "Accept": "application/json"})

    def get_objects(self, entity: str) -> list[dict[str, Any]]:
        """Every object of an entity (``GET /objects/{entity}``).

        @param entity: An entity Grocy exposes, e.g. ``products``, ``quantity_units``, ``userfields``.
        @return: Raw objects.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error or answers with a body that is not JSON.
        """
        return self._get(f"/objects/{entity}")

    def create_object(self, entity: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Add one object of an entity (``POST /objects/{entity}``).

        @param entity: An editable entity Grocy exposes, e.g. ``quantity_units``, ``userfields``.
        @param payload: The object's fields, as the entity's OpenAPI schema names them.
        @return: Raw ``{"created_object_id": <id>}``.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error or answers with a body that is not JSON.
        """
        return self._post(f"/objects/{entity}", payload)

    def _get(self, path: str) -> Any:
        response = self._http.get(f"{self._base_url}{path}", timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        response = self._http.post(f"{self._base_url}{path}", json=payload, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    @staticmethod
    def _unwrap(response: requests.Response) -> Any:
        if response.status_code == 401:
            raise GrocyAuthError("Grocy rejected the API key (HTTP 401)")
        if response.status_code >= 400:
            # Read the raw body, not .json(): an upstream error page (e.g. a
            # gateway timeout) is not JSON, and decoding it here would raise
            # and hide the status code that matters most for diagnosis.
            raise GrocyApiError(f"Grocy API error (HTTP {response.status_code}): {response.text[:200]}")
        try:
            return response.json()
        except ValueError as exc:
            # A GROCY_URL that points at the web front end instead of the
            # instance root answers 200 with an HTML page.
            raise GrocyApiError(
                f"Grocy answered HTTP {response.status_code} with a body that is not JSON "
                f"(check GROCY_URL): {response.text[:200]}"
            ) from exc
