import json as jsonlib
from datetime import date

import pytest

from personal_trainer.config import PubMedSettings
from personal_trainer.pubmed.client import BASE_URL, PubMedApiError, PubMedClient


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
    """Scripted requests.Session: answers every GET with the next scripted response."""

    def __init__(self, responses):
        self.headers = {}
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self.responses.pop(0)


def make_client(*responses, api_key=None):
    http = FakeHttp(responses)
    sleeps = []
    client = PubMedClient(PubMedSettings(api_key=api_key), http_factory=lambda: http, sleep=sleeps.append)
    return client, http, sleeps


ESEARCH_BODY = {"esearchresult": {"count": "2", "retmax": "2", "retstart": "0", "idlist": ["42744290", "42797082"]}}


def test_esearch_sends_term_and_entry_date_range_and_returns_the_result_object():
    client, http, _ = make_client(FakeResponse(ESEARCH_BODY))

    result = client.esearch("creatine[ti]", date(2026, 9, 1), date(2026, 9, 30))

    assert result == ESEARCH_BODY["esearchresult"]
    url, params = http.calls[0]
    assert url == f"{BASE_URL}/esearch.fcgi"
    assert params == {
        "db": "pubmed",
        "term": "creatine[ti]",
        "datetype": "edat",
        "mindate": "2026/09/01",
        "maxdate": "2026/09/30",
        "retmax": 10000,
        "retmode": "json",
        "tool": "personal_trainer",
    }


def test_api_key_is_sent_only_when_set():
    with_key, http_with_key, _ = make_client(FakeResponse(ESEARCH_BODY), api_key="k-123")
    without_key, http_without_key, _ = make_client(FakeResponse(ESEARCH_BODY))

    with_key.esearch("x", date(2026, 9, 1), date(2026, 9, 30))
    without_key.esearch("x", date(2026, 9, 1), date(2026, 9, 30))

    assert http_with_key.calls[0][1]["api_key"] == "k-123"
    assert "api_key" not in http_without_key.calls[0][1]


def test_waits_a_third_of_a_second_between_requests_without_a_key():
    client, _, sleeps = make_client(FakeResponse(ESEARCH_BODY), FakeResponse(ESEARCH_BODY), FakeResponse(ESEARCH_BODY))

    for _ in range(3):
        client.esearch("x", date(2026, 9, 1), date(2026, 9, 30))

    # No wait before the first request; NCBI allows 3 requests per second without a key.
    assert sleeps == [pytest.approx(1 / 3, abs=0.01)] * 2


def test_waits_a_tenth_of_a_second_between_requests_with_a_key():
    client, _, sleeps = make_client(FakeResponse(ESEARCH_BODY), FakeResponse(ESEARCH_BODY), api_key="k-123")

    for _ in range(2):
        client.esearch("x", date(2026, 9, 1), date(2026, 9, 30))

    assert sleeps == [pytest.approx(0.1, abs=0.01)]


SUMMARY_BODY = {
    "header": {"type": "esummary", "version": "0.3"},
    "result": {
        "uids": ["42744290"],
        "42744290": {
            "uid": "42744290",
            "title": "UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
            "fulljournalname": "International journal of sport nutrition and exercise metabolism",
            "source": "Int J Sport Nutr Exerc Metab",
            "pubdate": "2026 Sep 15",
            "epubdate": "2026 Sep 15",
        },
    },
}


def test_esummary_sends_comma_separated_ids_and_returns_the_result_object():
    client, http, _ = make_client(FakeResponse(SUMMARY_BODY))

    result = client.esummary(["42744290", "42797082"])

    assert result == SUMMARY_BODY["result"]
    url, params = http.calls[0]
    assert url == f"{BASE_URL}/esummary.fcgi"
    assert params == {"db": "pubmed", "id": "42744290,42797082", "retmode": "json", "tool": "personal_trainer"}


@pytest.mark.parametrize("count", [0, 201])
def test_esummary_rejects_no_ids_or_more_than_two_hundred(count):
    client, http, _ = make_client()

    with pytest.raises(ValueError):
        client.esummary([str(42000000 + i) for i in range(count)])
    assert http.calls == []


def test_http_error_raises_api_error_with_status_and_body():
    # The real answer to an invalid key, measured 2026-10-12.
    client, _, _ = make_client(FakeResponse({"error": "API key invalid", "api-key": "bogus"}, status=400))

    with pytest.raises(PubMedApiError, match=r"400.*API key invalid"):
        client.esearch("x", date(2026, 9, 1), date(2026, 9, 30))


def test_http_error_with_a_non_json_body_still_reports_the_status():
    client, _, _ = make_client(FakeNonJsonResponse("<html>Bad gateway</html>", 502))

    with pytest.raises(PubMedApiError, match="502"):
        client.esummary(["42744290"])


def test_non_json_body_with_status_200_raises_api_error():
    client, _, _ = make_client(FakeNonJsonResponse("<html>maintenance</html>", 200))

    with pytest.raises(PubMedApiError, match="maintenance"):
        client.esearch("x", date(2026, 9, 1), date(2026, 9, 30))


def test_esearch_error_message_raises_api_error():
    # NCBI reports a bad query with HTTP 200 and an ERROR key.
    body = {"header": {}, "esearchresult": {"ERROR": "Empty term and query_key - nothing todo"}}
    client, _, _ = make_client(FakeResponse(body))

    with pytest.raises(PubMedApiError, match="nothing todo"):
        client.esearch("", date(2026, 9, 1), date(2026, 9, 30))


def test_esearch_body_without_result_raises_api_error():
    client, _, _ = make_client(FakeResponse({"header": {}}))

    with pytest.raises(PubMedApiError):
        client.esearch("x", date(2026, 9, 1), date(2026, 9, 30))


def test_esummary_error_message_raises_api_error():
    # NCBI reports a bad id with HTTP 200 and a top-level error.
    body = {"header": {}, "error": "Invalid uid abc at position= 0", "result": {"uids": []}}
    client, _, _ = make_client(FakeResponse(body))

    with pytest.raises(PubMedApiError, match="Invalid uid"):
        client.esummary(["abc"])


def test_esummary_body_without_result_raises_api_error():
    client, _, _ = make_client(FakeResponse(["not", "an", "object"]))

    with pytest.raises(PubMedApiError):
        client.esummary(["42744290"])
