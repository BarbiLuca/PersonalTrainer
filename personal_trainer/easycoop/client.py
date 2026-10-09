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

# Prices and promo dates only, for the price-only sync. Asking for no
# custom_attributesV2 keeps pages light and avoids the shop's attribute errors.
# The top-level special_from_date matches the attribute of the same name (both
# midnight of the first day, checked 2026-10-09) and is set even for products
# whose attributes fail.
CATEGORY_PRICES_QUERY = """
query CategoryPrices($uid: String!, $pageSize: Int!, $currentPage: Int!) {
  products(filter: {category_uid: {eq: $uid}}, pageSize: $pageSize, currentPage: $currentPage) {
    total_count
    items {
      sku
      special_price
      special_from_date
      special_to_date
      price_range { minimum_price { regular_price { value } final_price { value } } }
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

        For some products the shop's server fails on ``custom_attributesV2``
        ("Internal server error"). The page still comes back whole: those products
        have ``custom_attributesV2: null`` and the rest are complete, so such errors
        are tolerated and the page returned. Callers spot the failed products by the
        ``null``, not by the error list, which names only the first of them.

        @param category_uid: Category ``uid`` (base64 of the numeric id, e.g. ``MTkyMDI=``).
        @param page: 1-based page number.
        @param page_size: Items per page, 1-500.
        @return: Raw ``products`` object: ``{"total_count", "items": [...]}``.
        @throws ValueError: If ``page_size`` is outside 1-500 (above 500 the API silently returns nothing).
        @throws EasyCoopApiError: On an HTTP error, a GraphQL error anywhere but a product's
            ``custom_attributesV2``, or a body without ``products``.
        @throws requests.RequestException: Network failure.
        """
        context = f"category {category_uid} page {page}"
        data, errors = self._query(CATEGORY_PRODUCTS_QUERY, _page_variables(category_uid, page, page_size), context)
        if errors and not _is_page_with_failed_attributes(errors, data):
            raise EasyCoopApiError(f"EasyCoop GraphQL error on {context}: {_describe_errors(errors)}")
        return _products(data, context)

    def get_category_prices(self, category_uid: str, page: int, page_size: int) -> dict[str, Any]:
        """One page of the products of a category with only their sku, prices and promo dates.

        No attributes are requested, so any GraphQL error is unexpected and raised.

        @param category_uid: Category ``uid`` (base64 of the numeric id, e.g. ``MTkyMDI=``).
        @param page: 1-based page number.
        @param page_size: Items per page, 1-500.
        @return: Raw ``products`` object: ``{"total_count", "items": [...]}``.
        @throws ValueError: If ``page_size`` is outside 1-500 (above 500 the API silently returns nothing).
        @throws EasyCoopApiError: On an HTTP error, any GraphQL error, or a body without ``products``.
        @throws requests.RequestException: Network failure.
        """
        context = f"prices of category {category_uid} page {page}"
        data, errors = self._query(CATEGORY_PRICES_QUERY, _page_variables(category_uid, page, page_size), context)
        if errors:
            raise EasyCoopApiError(f"EasyCoop GraphQL error on {context}: {_describe_errors(errors)}")
        return _products(data, context)

    def _query(
        self, query: str, variables: dict[str, Any], context: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Send one GraphQL GET and return its ``data`` and ``errors``, both empty when absent.

        GraphQL errors are returned, not raised: whether a response with errors
        is still usable depends on the query.
        """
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
        return body.get("data") or {}, body.get("errors") or []


def _page_variables(category_uid: str, page: int, page_size: int) -> dict[str, Any]:
    """GraphQL variables of one category page; fails fast on a page size the API would silently empty."""
    if not 1 <= page_size <= EasyCoopSettings.MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {EasyCoopSettings.MAX_PAGE_SIZE}, got {page_size}")
    return {"uid": category_uid, "pageSize": page_size, "currentPage": page}


def _products(data: dict[str, Any], context: str) -> dict[str, Any]:
    products = data.get("products")
    if not isinstance(products, dict):
        raise EasyCoopApiError(f"EasyCoop returned no products for {context}")
    return products


def _is_page_with_failed_attributes(errors: list[dict[str, Any]], data: dict[str, Any]) -> bool:
    # Only the exact shape seen on the live API is tolerated: a page whose items are
    # all present, and every error at products.items.<index>.custom_attributesV2.
    # Any other error may mean missing products and must stop the sync.
    products = data.get("products")
    return (
        isinstance(products, dict)
        and all(isinstance(item, dict) for item in products.get("items") or [])
        and all(_is_attributes_path(error.get("path")) for error in errors)
    )


def _is_attributes_path(path: Any) -> bool:
    return (
        isinstance(path, list)
        and len(path) == 4
        and path[:2] == ["products", "items"]
        and type(path[2]) is int
        and path[3] == "custom_attributesV2"
    )


def _describe_errors(errors: list[dict[str, Any]]) -> str:
    # The path (e.g. products.items.22.custom_attributesV2) tells which item
    # of the page broke, which is what a later retry needs.
    parts = []
    for error in errors:
        message = error.get("message") or "unknown error"
        path = ".".join(str(p) for p in error.get("path") or [])
        parts.append(f"{message} at {path}" if path else message)
    return "; ".join(parts)
