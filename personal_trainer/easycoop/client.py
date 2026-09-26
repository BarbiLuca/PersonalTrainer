"""Thin client over the EasyCoop GraphQL API (Magento storefront of Coop Alleanza 3.0).

Public and unauthenticated, but not documented for third parties: the schema
may change without notice. One public method per GraphQL query; responses are
returned raw. Queries go out as HTTP GET with GraphQL variables, so category
ids are never spliced into the query text.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

import requests

from personal_trainer.config import EasyCoopSettings

GRAPHQL_PATH = "/graphql"
REQUEST_TIMEOUT_S = 60
# The API answers plain clients too, but a browser User-Agent keeps us in line
# with the traffic the shop expects.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0 Safari/537.36"
)

CATEGORY_PRODUCTS_QUERY = """
query CategoryProducts($uid: String!, $pageSize: Int!, $currentPage: Int!) {
  products(filter: {category_uid: {eq: $uid}}, pageSize: $pageSize, currentPage: $currentPage) {
    total_count
    page_info { total_pages }
    items {
      sku
      name
      stock_status
      special_price
      special_to_date
      price_range { minimum_price { regular_price { value } final_price { value } } }
      custom_attributesV2 {
        items {
          code
          ... on AttributeValue { value }
          ... on AttributeSelectedOptions { selected_options { label } }
        }
      }
    }
  }
}
"""

HttpFactory = Callable[[], requests.Session]
Sleep = Callable[[float], None]


class EasyCoopError(RuntimeError):
    """Base class for EasyCoop catalogue failures."""


class EasyCoopApiError(EasyCoopError):
    """The API answered with an HTTP error, a GraphQL ``errors`` list or an unexpected body."""


class EasyCoopClient:
    """Paced session against the EasyCoop GraphQL endpoint."""

    def __init__(
        self, settings: EasyCoopSettings, http_factory: HttpFactory = requests.Session, sleep: Sleep = time.sleep
    ) -> None:
        """
        @param settings: Base URL, store code and delay between requests.
        @param http_factory: Builds the HTTP session; injected so tests avoid the network.
        @param sleep: Waits between requests; injected so tests do not wait.
        """
        self._settings = settings
        self._sleep = sleep
        self._http = http_factory()
        self._http.headers.update({"Store": settings.store, "Accept": "application/json", "User-Agent": USER_AGENT})
        self._has_requested = False

    def get_category_products(self, category_uid: str, page: int, page_size: int) -> dict[str, Any]:
        """One page of the products of a category, with prices, stock and all custom attributes.

        @param category_uid: Category ``uid`` (base64 of the numeric id, e.g. ``MTkyMDI=``).
        @param page: 1-based page number.
        @param page_size: Items per page, 1-500.
        @return: Raw ``products`` object: ``{"total_count", "page_info", "items": [...]}``.
        @throws ValueError: If ``page_size`` is outside 1-500 (above 500 the API silently returns nothing).
        @throws EasyCoopApiError: On an HTTP error, a GraphQL error (e.g. "Internal server error"
            on ``custom_attributesV2`` for some products) or a body without ``products``.
        @throws requests.RequestException: Network failure.
        """
        if not 1 <= page_size <= EasyCoopSettings.MAX_PAGE_SIZE:
            raise ValueError(f"page_size must be between 1 and {EasyCoopSettings.MAX_PAGE_SIZE}, got {page_size}")
        variables = {"uid": category_uid, "pageSize": page_size, "currentPage": page}
        data = self._query(CATEGORY_PRODUCTS_QUERY, variables, context=f"category {category_uid} page {page}")
        products = data.get("products")
        if not isinstance(products, dict):
            raise EasyCoopApiError(f"EasyCoop returned no products for category {category_uid} page {page}")
        return products

    def _query(self, query: str, variables: dict[str, Any], context: str) -> dict[str, Any]:
        if self._has_requested:
            self._sleep(self._settings.request_delay_s)
        self._has_requested = True
        response = self._http.get(
            f"{self._settings.base_url}{GRAPHQL_PATH}",
            params={"query": query, "variables": json.dumps(variables)},
            timeout=REQUEST_TIMEOUT_S,
        )
        if response.status_code >= 400:
            # Read the raw body, not .json(): an upstream error page is not
            # JSON, and decoding it would hide the status code.
            raise EasyCoopApiError(f"EasyCoop API error on {context} (HTTP {response.status_code}): {response.text[:200]}")
        try:
            body = response.json()
        except ValueError as exc:
            raise EasyCoopApiError(f"EasyCoop returned a non-JSON body on {context}: {response.text[:200]}") from exc
        errors = body.get("errors")
        if errors:
            raise EasyCoopApiError(f"EasyCoop GraphQL error on {context}: {_describe_errors(errors)}")
        return body.get("data") or {}


def _describe_errors(errors: list[dict[str, Any]]) -> str:
    # The path (e.g. products.items.22.custom_attributesV2) tells which item
    # of the page broke, which is what a later retry needs.
    parts = []
    for error in errors:
        message = error.get("message") or "unknown error"
        path = ".".join(str(p) for p in error.get("path") or [])
        parts.append(f"{message} at {path}" if path else message)
    return "; ".join(parts)
