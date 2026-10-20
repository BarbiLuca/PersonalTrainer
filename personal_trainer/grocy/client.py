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

    def update_object(self, entity: str, object_id: int, payload: dict[str, Any]) -> None:
        """Change fields of one object (``PUT /objects/{entity}/{objectId}``); fields left out keep their value.

        @param entity: An editable entity Grocy exposes, e.g. ``products``.
        @param object_id: Id of the object.
        @param payload: Only the fields to change.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error, e.g. an unknown id.
        """
        self._put(f"/objects/{entity}/{object_id}", payload)

    def delete_object(self, entity: str, object_id: int) -> None:
        """Delete one object (``DELETE /objects/{entity}/{objectId}``).

        @param entity: A deletable entity Grocy exposes, e.g. ``products``.
        @param object_id: Id of the object.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error, e.g. an unknown id.
        """
        self._delete(f"/objects/{entity}/{object_id}")

    def set_userfields(self, entity: str, object_id: int, values: dict[str, Any]) -> None:
        """Set userfield values of one object (``PUT /userfields/{entity}/{objectId}``).

        Userfields left out keep their value. Grocy does not check that the object
        exists: values sent for an unknown id are stored anyway.

        @param entity: The entity the userfields belong to, e.g. ``products``.
        @param object_id: Id of the object.
        @param values: Userfield name to value; a checkbox takes ``"1"`` or ``"0"``.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error.
        """
        self._put(f"/userfields/{entity}/{object_id}", values)

    def get_stock(self) -> list[dict[str, Any]]:
        """Every product currently in stock, with its amount and nearest due date (``GET /stock``).

        Products with no stock are absent from the response.

        @return: Raw stock rows (``product_id``, ``amount``, ``best_before_date``, ...).
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error or answers with a body that is not JSON.
        """
        return self._get("/stock")

    def add_stock(self, product_id: int, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Add an amount of a product to its stock (``POST /stock/products/{productId}/add``).

        @param product_id: Id of the product.
        @param payload: ``amount`` in the product's stock unit, ``best_before_date`` (Grocy
            uses today when it is left out), ``transaction_type``.
        @return: Raw stock log rows created by the addition.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error, e.g. an unknown product.
        """
        return self._post(f"/stock/products/{product_id}/add", payload)

    def inventory_stock(self, product_id: int, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Bring a product's stock to a new amount, adding or consuming the difference
        (``POST /stock/products/{productId}/inventory``).

        @param product_id: Id of the product.
        @param payload: ``new_amount`` in the product's stock unit; ``best_before_date``
            applies only to an amount added.
        @return: Raw stock log rows created by the inventory.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error, e.g. an unknown product.
        """
        return self._post(f"/stock/products/{product_id}/inventory", payload)

    def consume_stock(self, product_id: int, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Take an amount of a product off its stock, nearest due date first
        (``POST /stock/products/{productId}/consume``).

        @param product_id: Id of the product.
        @param payload: ``amount`` in the product's stock unit, ``transaction_type``, ``spoiled``.
        @return: Raw stock log rows created by the consumption.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error, e.g. an unknown product
            or an amount above the one in stock (HTTP 400).
        """
        return self._post(f"/stock/products/{product_id}/consume", payload)

    def open_stock(self, product_id: int, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Mark an amount of a product's closed stock as opened (``POST /stock/products/{productId}/open``).

        Grocy brings the due date of the opened amount to today plus the product's
        ``default_best_before_days_after_open``, unless the printed date is nearer; a
        consumption then takes off the opened entries first.

        @param product_id: Id of the product.
        @param payload: ``amount`` in the product's stock unit.
        @return: Raw stock log rows created by the opening.
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error, e.g. an unknown product
            or an amount above the closed one in stock (HTTP 400).
        """
        return self._post(f"/stock/products/{product_id}/open", payload)

    def get_system_time(self) -> dict[str, Any]:
        """The instance's clock and time zone (``GET /system/time``).

        @return: Raw ``timezone`` (zone name the instance stores its timestamps in),
            ``time_local``, ``time_utc``, ``offset`` (seconds), ...
        @throws GrocyAuthError: If the API key is rejected.
        @throws GrocyApiError: If the API reports any other error or answers with a body that is not JSON.
        """
        return self._get("/system/time")

    def _get(self, path: str) -> Any:
        response = self._http.get(f"{self._base_url}{path}", timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        response = self._http.post(f"{self._base_url}{path}", json=payload, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    def _put(self, path: str, payload: dict[str, Any]) -> Any:
        response = self._http.put(f"{self._base_url}{path}", json=payload, timeout=REQUEST_TIMEOUT_S)
        return self._unwrap(response)

    def _delete(self, path: str) -> Any:
        response = self._http.delete(f"{self._base_url}{path}", timeout=REQUEST_TIMEOUT_S)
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
        if response.status_code == 204:
            # Edits and deletions succeed with an empty body.
            return None
        try:
            return response.json()
        except ValueError as exc:
            # A GROCY_URL that points at the web front end instead of the
            # instance root answers 200 with an HTML page.
            raise GrocyApiError(
                f"Grocy answered HTTP {response.status_code} with a body that is not JSON "
                f"(check GROCY_URL): {response.text[:200]}"
            ) from exc
