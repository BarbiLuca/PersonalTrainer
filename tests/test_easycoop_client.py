import json as jsonlib

import pytest

from personal_trainer.config import EasyCoopSettings
from personal_trainer.easycoop.client import EasyCoopApiError, EasyCoopClient

SETTINGS = EasyCoopSettings(base_url="https://shop.test", store="c_901", page_size=100, prices_page_size=500, request_delay_s=0.5)
PRODUCTS = {"total_count": 1, "items": [{"sku": "7896162"}]}


class FakeResponse:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def json(self):
        if isinstance(self._body, str):
            raise ValueError("Expecting value: line 1 column 1 (char 0)")
        return self._body

    @property
    def text(self):
        return self._body if isinstance(self._body, str) else jsonlib.dumps(self._body)


class FakeHttp:
    """Scripted requests.Session: returns the queued responses in order and records every GET."""

    def __init__(self, *responses):
        self.headers = {}
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self.responses.pop(0)


def make_client(*responses, sleeps=None):
    http = FakeHttp(*responses)
    sleep = (sleeps.append if sleeps is not None else lambda s: None)
    return EasyCoopClient(SETTINGS, http_factory=lambda: http, sleep=sleep), http


def test_get_category_products_sends_store_header_and_graphql_variables():
    client, http = make_client(FakeResponse({"data": {"products": PRODUCTS}}))

    assert client.get_category_products("MTkyMDI=", page=2, page_size=100) == PRODUCTS

    assert http.headers["Store"] == "c_901"
    assert http.headers["Accept"] == "application/json"
    assert "Mozilla" in http.headers["User-Agent"]
    url, params = http.calls[0]
    assert url == "https://shop.test/graphql"
    assert "products(" in params["query"] and "custom_attributesV2" in params["query"]
    # Promo dates come from the top-level fields, as in the price-only query.
    assert "special_from_date" in params["query"] and "special_to_date" in params["query"]
    assert jsonlib.loads(params["variables"]) == {"uid": "MTkyMDI=", "pageSize": 100, "currentPage": 2}


def test_get_category_products_waits_the_configured_delay_between_requests_only():
    sleeps = []
    ok = FakeResponse({"data": {"products": PRODUCTS}})
    client, _ = make_client(ok, ok, ok, sleeps=sleeps)

    for page in (1, 2, 3):
        client.get_category_products("MTkyMDI=", page=page, page_size=100)

    assert sleeps == [0.5, 0.5]


def test_get_category_products_raises_on_graphql_errors_in_a_200_body_with_the_failing_path():
    body = {
        "errors": [{"message": "Internal server error", "path": ["products", "items", 22, "custom_attributesV2"]}],
        "data": {"products": None},
    }
    client, _ = make_client(FakeResponse(body))

    with pytest.raises(EasyCoopApiError, match=r"on category MTkyMDI= page 1: Internal server error at products\.items\.22\.custom_attributesV2"):
        client.get_category_products("MTkyMDI=", page=1, page_size=100)


def test_get_category_products_raises_on_http_error_status_without_decoding_the_body():
    client, _ = make_client(FakeResponse("<html>Bad gateway</html>", status=502))

    with pytest.raises(EasyCoopApiError, match="HTTP 502"):
        client.get_category_products("MTkyMDI=", page=1, page_size=100)


def test_get_category_products_raises_when_the_body_has_no_products():
    client, _ = make_client(FakeResponse({"data": {}}))

    with pytest.raises(EasyCoopApiError, match="no products"):
        client.get_category_products("MTkyMDI=", page=1, page_size=100)


@pytest.mark.parametrize("page_size", [0, 501])
def test_get_category_products_rejects_page_size_the_api_would_silently_empty(page_size):
    client, http = make_client()

    with pytest.raises(ValueError, match="page_size"):
        client.get_category_products("MTkyMDI=", page=1, page_size=page_size)
    assert http.calls == []


def attribute_error(index):
    return {"message": "Internal server error", "path": ["products", "items", index, "custom_attributesV2"]}


def test_get_category_products_returns_the_page_when_only_some_products_fail_on_their_attributes():
    # Real behaviour (2026-09-26): the page comes back whole, the failing products with
    # custom_attributesV2 null, and `errors` lists only the first of them.
    products = {
        "total_count": 3,
        "items": [
            {"sku": "7654715", "custom_attributesV2": {"items": []}},
            {"sku": "4430218", "custom_attributesV2": None},
            {"sku": "3692350", "custom_attributesV2": None},
        ],
    }
    client, _ = make_client(FakeResponse({"errors": [attribute_error(1)], "data": {"products": products}}))

    assert client.get_category_products("MTkxNTc=", page=1, page_size=100) == products


@pytest.mark.parametrize(
    "error",
    [
        {"message": "Internal server error", "path": ["products", "items", 4, "price_range"]},
        {"message": "Internal server error", "path": ["products", "items", "4", "custom_attributesV2"]},
        {"message": "Internal server error", "path": ["products", "items", 4, "custom_attributesV2", "items"]},
        {"message": "Internal server error"},
    ],
)
def test_get_category_products_raises_on_errors_outside_product_attributes_even_with_data(error):
    products = {"total_count": 1, "items": [{"sku": "7654715", "custom_attributesV2": None}]}
    client, _ = make_client(FakeResponse({"errors": [attribute_error(0), error], "data": {"products": products}}))

    with pytest.raises(EasyCoopApiError, match="Internal server error"):
        client.get_category_products("MTkxNTc=", page=1, page_size=100)


def test_get_category_products_raises_when_a_tolerated_error_comes_with_a_null_product():
    products = {"total_count": 2, "items": [{"sku": "7654715", "custom_attributesV2": None}, None]}
    client, _ = make_client(FakeResponse({"errors": [attribute_error(0)], "data": {"products": products}}))

    with pytest.raises(EasyCoopApiError, match="Internal server error"):
        client.get_category_products("MTkxNTc=", page=1, page_size=100)


def test_get_category_prices_asks_only_for_prices_and_promo_dates_without_attributes():
    client, http = make_client(FakeResponse({"data": {"products": PRODUCTS}}))

    assert client.get_category_prices("MTkyMDI=", page=3, page_size=500) == PRODUCTS

    _, params = http.calls[0]
    for field in ("sku", "special_price", "special_from_date", "special_to_date", "regular_price", "final_price"):
        assert field in params["query"]
    assert "custom_attributesV2" not in params["query"]
    assert jsonlib.loads(params["variables"]) == {"uid": "MTkyMDI=", "pageSize": 500, "currentPage": 3}


def test_get_category_prices_raises_on_any_graphql_error_even_with_data():
    # Without attributes in the query, no error is a known, harmless one.
    body = {"errors": [attribute_error(0)], "data": {"products": PRODUCTS}}
    client, _ = make_client(FakeResponse(body))

    with pytest.raises(EasyCoopApiError, match=r"prices of category MTkyMDI= page 1: Internal server error"):
        client.get_category_prices("MTkyMDI=", page=1, page_size=500)


def test_get_category_prices_raises_when_the_body_has_no_products():
    client, _ = make_client(FakeResponse({"data": {}}))

    with pytest.raises(EasyCoopApiError, match="no products"):
        client.get_category_prices("MTkyMDI=", page=1, page_size=500)


@pytest.mark.parametrize("page_size", [0, 501])
def test_get_category_prices_rejects_page_size_the_api_would_silently_empty(page_size):
    client, http = make_client()

    with pytest.raises(ValueError, match="page_size"):
        client.get_category_prices("MTkyMDI=", page=1, page_size=page_size)
    assert http.calls == []
