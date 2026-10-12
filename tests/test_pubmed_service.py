from datetime import date

import pytest

from personal_trainer.pubmed.client import PubMedApiError, PubMedError
from personal_trainer.pubmed.models import Paper
from personal_trainer.pubmed.service import AREAS, REVIEW_FILTER, PubMedService

SINCE, UNTIL = date(2026, 9, 1), date(2026, 9, 30)


def area(key):
    return next(a for a in AREAS if a.key == key)


def summary(pmid, title="A title.", source="Nutrients", pubdate="2026 Sep 21", epubdate="2026 Sep 21"):
    return {
        "uid": pmid,
        "title": title,
        "source": source,
        "fulljournalname": source.lower(),
        "pubdate": pubdate,
        "epubdate": epubdate,
    }


class FakeClient:
    """Answers esearch with the PMIDs set for each area, and esummary from a pool of documents."""

    def __init__(self, ids_by_area=None, documents=None):
        self.ids_by_area = ids_by_area or {}
        self.documents = documents or {}
        self.searches = []
        self.summaries = []

    def esearch(self, term, mindate, maxdate):
        self.searches.append((term, mindate, maxdate))
        ids = next((ids for key, ids in self.ids_by_area.items() if area(key).query in term), [])
        return {"count": str(len(ids)), "retmax": str(len(ids)), "retstart": "0", "idlist": list(ids)}

    def esummary(self, pmids):
        self.summaries.append(list(pmids))
        return {"uids": list(pmids), **{p: self.documents[p] for p in pmids}}


def test_new_papers_merges_an_article_found_by_two_areas_into_one_row():
    client = FakeClient(
        ids_by_area={"carbs-cycling": ["42744290"], "supplements": ["42744290", "42765482"]},
        documents={
            "42744290": summary(
                "42744290",
                title="UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
                source="Int J Sport Nutr Exerc Metab",
                pubdate="2026 Sep 15",
                epubdate="2026 Sep 15",
            ),
            "42765482": summary(
                "42765482",
                title="Resistance training combined with creatine supplementation: a three-level meta-analysis.",
                source="J Int Soc Sports Nutr",
                pubdate="2026 Dec 31",
                epubdate="2026 Sep 21",
            ),
        },
    )

    papers = PubMedService(client).new_papers(SINCE, UNTIL)

    assert papers == [
        Paper(
            pmid="42765482",
            published="2026 Sep 21",
            journal="J Int Soc Sports Nutr",
            areas=("supplements",),
            title="Resistance training combined with creatine supplementation: a three-level meta-analysis.",
        ),
        Paper(
            pmid="42744290",
            published="2026 Sep 15",
            journal="Int J Sport Nutr Exerc Metab",
            areas=("carbs-cycling", "supplements"),
            title="UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
        ),
    ]
    assert [sorted(call) for call in client.summaries] == [["42744290", "42765482"]]


def test_new_papers_searches_all_six_areas_over_the_range_restricted_to_reviews():
    client = FakeClient()

    PubMedService(client).new_papers(SINCE, UNTIL)

    assert len(client.searches) == len(AREAS) == 6
    for (term, mindate, maxdate), searched_area in zip(client.searches, AREAS):
        assert searched_area.query in term
        assert REVIEW_FILTER in term
        assert (mindate, maxdate) == (SINCE, UNTIL)


def test_new_papers_rejects_a_range_that_ends_before_it_starts():
    client = FakeClient()

    with pytest.raises(ValueError):
        PubMedService(client).new_papers(UNTIL, SINCE)
    assert client.searches == []


def test_new_papers_without_matches_returns_nothing_and_skips_esummary():
    client = FakeClient()

    assert PubMedService(client).new_papers(SINCE, UNTIL) == []
    assert client.summaries == []


def test_new_papers_asks_esummary_at_most_two_hundred_ids_at_a_time():
    pmids = [str(42000000 + i) for i in range(250)]
    client = FakeClient(ids_by_area={"supplements": pmids}, documents={p: summary(p) for p in pmids})

    papers = PubMedService(client).new_papers(SINCE, UNTIL)

    assert len(papers) == 250
    assert [len(call) for call in client.summaries] == [200, 50]


def test_new_papers_fails_when_an_area_matches_more_than_one_search_returns():
    client = FakeClient()
    client.esearch = lambda term, mindate, maxdate: {"count": "12000", "retmax": "10000", "idlist": ["1"] * 10000}

    with pytest.raises(PubMedError, match="12000"):
        PubMedService(client).new_papers(SINCE, UNTIL)


@pytest.mark.parametrize(
    "result",
    [
        {"count": "1"},
        {"count": "many", "idlist": ["42744290"]},
        {"count": "1", "idlist": "42744290"},
        {"idlist": []},
        {"count": "1", "idlist": ["PMC123"]},
    ],
    ids=["no idlist", "count not a number", "idlist not a list", "no count", "pmid not a number"],
)
def test_new_papers_rejects_a_malformed_search_result(result):
    client = FakeClient()
    client.esearch = lambda term, mindate, maxdate: result

    with pytest.raises(PubMedApiError):
        PubMedService(client).new_papers(SINCE, UNTIL)


@pytest.mark.parametrize(
    "documents",
    [{}, {"42744290": {"uid": "42744290", "error": "cannot get document summary"}}],
    ids=["document missing", "document with error"],
)
def test_new_papers_rejects_a_pmid_without_a_usable_summary(documents):
    client = FakeClient(ids_by_area={"protein": ["42744290"]}, documents=documents)
    client.esummary = lambda pmids: {"uids": list(pmids), **documents}

    with pytest.raises(PubMedApiError, match="42744290"):
        PubMedService(client).new_papers(SINCE, UNTIL)


def test_new_papers_falls_back_to_the_issue_date_and_full_journal_name():
    document = {"uid": "41317035", "title": "Pulses.", "source": "", "fulljournalname": "Nutrition reviews",
                "pubdate": "2026 Sep 1", "epubdate": ""}
    client = FakeClient(ids_by_area={"fibre": ["41317035"]}, documents={"41317035": document})

    [paper] = PubMedService(client).new_papers(SINCE, UNTIL)

    assert (paper.published, paper.journal) == ("2026 Sep 1", "Nutrition reviews")
