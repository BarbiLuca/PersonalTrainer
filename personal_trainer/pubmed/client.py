"""Thin client over NCBI E-utilities for PubMed (https://eutils.ncbi.nlm.nih.gov).

Official, documented API (https://www.ncbi.nlm.nih.gov/books/NBK25499/). One
method per endpoint used, ``esearch`` and ``esummary``; responses are returned
raw (their top-level result object). Every request names this tool, as NCBI
asks, and carries the optional API key. NCBI blocks clients above 3 requests
per second without a key (10 with one), so the client waits between requests.
"""

from __future__ import annotations

import time
from datetime import date
from typing import Any, Callable, Sequence

import requests

from personal_trainer.config import PubMedSettings

BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
TOOL = "personal_trainer"
REQUEST_TIMEOUT_S = 30
# Entrez date: the day the record entered PubMed. Each article has exactly one,
# so consecutive date windows neither miss nor repeat articles.
ENTREZ_DATE = "edat"
# The most ids esearch returns in one call.
MAX_RETMAX = 10000
# The most ids sent to esummary in one GET: NCBI advises POST above about 200,
# because the ids travel in the URL.
MAX_SUMMARY_IDS = 200
# Waits between requests for NCBI's limits of 3 requests per second without a
# key and 10 with one, rounded up: the limit is enforced per second, and a
# burst over it gets the requests refused.
DELAY_WITHOUT_KEY_S = 0.34
DELAY_WITH_KEY_S = 0.11

HttpFactory = Callable[[], requests.Session]
Sleep = Callable[[float], None]


class PubMedError(RuntimeError):
    """Base class for PubMed client failures."""


class PubMedApiError(PubMedError):
    """The API answered with an HTTP error, an error message or an unexpected body."""


class PubMedClient:
    """Paced session against NCBI E-utilities, database ``pubmed``."""

    def __init__(
        self, settings: PubMedSettings, http_factory: HttpFactory = requests.Session, sleep: Sleep = time.sleep
    ) -> None:
        """
        @param settings: Optional NCBI API key.
        @param http_factory: Builds the HTTP session; injected so tests avoid the network.
        @param sleep: Waits between requests; injected so tests do not wait.
        """
        self._settings = settings
        self._sleep = sleep
        self._http = http_factory()
        self._http.headers.update({"Accept": "application/json"})
        self._delay_s = DELAY_WITH_KEY_S if settings.api_key else DELAY_WITHOUT_KEY_S
        self._has_requested = False

    def esearch(self, term: str, mindate: date, maxdate: date, datetype: str = ENTREZ_DATE) -> dict[str, Any]:
        """PMIDs of the articles matching a query within a date range.

        @param term: Entrez query text, e.g. ``creatine[ti] AND meta-analysis[pt]``.
        @param mindate: First day of the range, included.
        @param maxdate: Last day of the range, included.
        @param datetype: Entrez date field the range applies to; default the Entrez date.
        @return: Raw ``esearchresult``: ``{"count", "retmax", "retstart", "idlist": [...]}``, with up to
            ``MAX_RETMAX`` ids.
        @throws PubMedApiError: On an HTTP error, an error message or a body without ``esearchresult``.
        @throws requests.RequestException: Network failure.
        """
        params = {
            "db": "pubmed",
            "term": term,
            "datetype": datetype,
            "mindate": f"{mindate:%Y/%m/%d}",
            "maxdate": f"{maxdate:%Y/%m/%d}",
            "retmax": MAX_RETMAX,
        }
        result = self._get("esearch.fcgi", params).get("esearchresult")
        if not isinstance(result, dict):
            raise PubMedApiError("PubMed esearch returned no esearchresult")
        if "ERROR" in result:
            raise PubMedApiError(f"PubMed esearch error: {result['ERROR']}")
        return result

    def esummary(self, pmids: Sequence[str]) -> dict[str, Any]:
        """Title, journal and dates of the given articles.

        @param pmids: 1 to ``MAX_SUMMARY_IDS`` PubMed ids.
        @return: Raw ``result``: ``{"uids": [...], "<pmid>": {"title", "fulljournalname", "source",
            "pubdate", "epubdate", ...}, ...}``.
        @throws ValueError: If ``pmids`` is empty or longer than ``MAX_SUMMARY_IDS``.
        @throws PubMedApiError: On an HTTP error, an error message or a body without ``result``.
        @throws requests.RequestException: Network failure.
        """
        if not 1 <= len(pmids) <= MAX_SUMMARY_IDS:
            raise ValueError(f"esummary takes 1 to {MAX_SUMMARY_IDS} ids, got {len(pmids)}")
        body = self._get("esummary.fcgi", {"db": "pubmed", "id": ",".join(pmids)})
        if "error" in body:
            raise PubMedApiError(f"PubMed esummary error: {body['error']}")
        result = body.get("result")
        if not isinstance(result, dict):
            raise PubMedApiError("PubMed esummary returned no result")
        return result

    def _get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        """Send one GET and return its JSON object.

        @throws PubMedApiError: On an HTTP error or a body that is not a JSON object.
        """
        if self._has_requested:
            self._sleep(self._delay_s)
        self._has_requested = True
        params = {**params, "retmode": "json", "tool": TOOL}
        if self._settings.api_key:
            params["api_key"] = self._settings.api_key
        response = self._http.get(f"{BASE_URL}/{endpoint}", params=params, timeout=REQUEST_TIMEOUT_S)
        if response.status_code >= 400:
            # Read the raw body, not .json(): an upstream error page is not
            # JSON, and decoding it would hide the status code.
            raise PubMedApiError(f"PubMed API error on {endpoint} (HTTP {response.status_code}): {response.text[:200]}")
        try:
            body = response.json()
        except ValueError as exc:
            raise PubMedApiError(f"PubMed returned a non-JSON body on {endpoint}: {response.text[:200]}") from exc
        if not isinstance(body, dict):
            raise PubMedApiError(f"PubMed returned an unexpected body on {endpoint}: {response.text[:200]}")
        return body
