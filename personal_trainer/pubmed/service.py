"""The Nutritionist's feed: review articles that entered PubMed in a date range, by area.

Six fixed queries, one per research area of the ``/nutrizionista`` skill (spec
in Linear LB-30). Each query is a topic part (the area) AND ``REVIEW_FILTER``
(the article types worth reading). The results are merged by PMID, so an article
found by two areas is one row listing both.

How the queries are written, and why:

- Topic words are matched in title and abstract (``[tiab]``, ``[ti]``), not
  through MeSH headings (``[mh]``) or publication types (``[pt]``) alone:
  NCBI assigns those weeks to months after an article enters PubMed, so a
  feed over the last month would miss most of it. The first draft built on
  MeSH found 7-12 articles in September 2026; the text-word version below
  finds 28-30.
- ``REVIEW_FILTER`` keeps meta-analyses, systematic reviews, guidelines and
  position stands/statements: by publication type when indexed, by title
  otherwise.
- Sport context (``SPORT_CONTEXT``) is required where the topic alone pulls in
  clinical papers (supplements, micronutrients).

Measured 2026-10-12 against the real API, union of the six areas, by Entrez date:
July 2026 26 articles, August 17, September 28. Per area in September:
protein 4, carbs-cycling 3, frequent-foods 1, supplements 20, fibre 4,
micronutrients 0. Frequent-foods and micronutrients are thin by nature; the
skill flags an area that brings nothing for three runs.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from personal_trainer.pubmed.client import MAX_SUMMARY_IDS, PubMedApiError, PubMedClient, PubMedError
from personal_trainer.pubmed.models import Area, Paper

REVIEW_FILTER = (
    "(meta-analysis[pt] OR systematic review[pt] OR guideline[pt] OR practice guideline[pt]"
    ' OR meta-analy*[ti] OR metaanaly*[ti] OR "systematic review"[ti] OR "umbrella review"[ti]'
    ' OR guideline*[ti] OR "position stand"[ti] OR "position statement"[ti] OR "consensus statement"[ti])'
)

# Words that place a paper among people who train, not patients.
SPORT_CONTEXT = (
    'exercis*[tiab] OR athlet*[tiab] OR sport*[tiab] OR "resistance training"[tiab] OR "strength training"[tiab]'
    ' OR endurance[tiab] OR "physically active"[tiab] OR "physical activity"[tiab] OR training[ti]'
)

AREAS = (
    Area(
        key="protein",
        description="Protein: amount and distribution over the day.",
        query=(
            '(protein[ti] OR proteins[ti] OR "amino acid*"[ti] OR leucine[ti] OR whey[ti] OR casein[ti])'
            f' AND ({SPORT_CONTEXT} OR "muscle protein synthesis"[tiab] OR "lean mass"[tiab]'
            ' OR "fat-free mass"[tiab] OR "body composition"[tiab])'
        ),
    ),
    Area(
        key="carbs-cycling",
        description="Carbohydrates around bike rides.",
        query=(
            '(carbohydrate*[tiab] OR glycogen[tiab] OR "sports drink*"[tiab] OR fueling[tiab] OR fuelling[tiab])'
            ' AND (cycling[tiab] OR cyclist*[tiab] OR endurance[tiab] OR "prolonged exercise"[tiab]'
            ' OR "aerobic exercise"[tiab])'
        ),
    ),
    Area(
        key="frequent-foods",
        description="Frequent foods and alternatives with the same role in the meal and a better profile.",
        query=(
            '(substitut*[ti] OR replac*[ti] OR swap*[ti] OR "food group*"[ti] OR dairy[ti] OR eggs[ti]'
            ' OR "red meat"[ti] OR legume*[ti] OR fish[ti] OR nuts[ti] OR "olive oil"[ti])'
            ' AND ("body composition"[tiab] OR "body weight"[tiab] OR adiposity[tiab] OR "fat mass"[tiab]'
            ' OR "waist circumference"[tiab] OR "lean mass"[tiab])'
        ),
    ),
    Area(
        key="supplements",
        description="Supplements, starting from the ones already taken.",
        query=(
            '(supplement*[ti] OR creatine[ti] OR caffeine[ti] OR "beta-alanine"[ti] OR nitrate[ti] OR beetroot[ti]'
            ' OR "omega-3"[ti] OR "fish oil"[ti] OR bicarbonate[ti] OR ergogenic[tiab])'
            f" AND ({SPORT_CONTEXT})"
        ),
    ),
    Area(
        key="fibre",
        description="Fibre and minimally processed foods.",
        query=(
            '("dietary fiber"[tiab] OR "dietary fibre"[tiab] OR fiber[ti] OR fibre[ti] OR "whole grain*"[ti]'
            ' OR wholegrain*[ti] OR "ultra-processed"[ti] OR ultraprocessed[ti] OR "minimally processed"[tiab]'
            ' OR "processed food*"[ti])'
            ' AND ("body weight"[tiab] OR adiposity[tiab] OR obesity[tiab] OR "body composition"[tiab]'
            ' OR satiety[tiab] OR appetite[tiab] OR "weight loss"[tiab])'
        ),
    ),
    Area(
        key="micronutrients",
        description="Micronutrients likely to be short, by food group.",
        query=(
            '(micronutrient*[ti] OR iron[ti] OR "vitamin D"[ti] OR magnesium[ti] OR zinc[ti] OR calcium[ti]'
            ' OR "vitamin B12"[ti] OR iodine[ti] OR selenium[ti] OR "vitamin K"[ti] OR potassium[ti])'
            f" AND ({SPORT_CONTEXT})"
        ),
    ),
)


class PubMedService:
    """Runs the six area queries and turns the merged PMIDs into ``Paper`` rows."""

    def __init__(self, client: PubMedClient) -> None:
        """
        @param client: PubMed client.
        """
        self._client = client

    def new_papers(self, since: date, until: date) -> list[Paper]:
        """Review articles that entered PubMed from ``since`` to ``until``, both included, newest first.

        @param since: First day of the range.
        @param until: Last day of the range.
        @return: One ``Paper`` per PMID, with every area that found it, in the order of ``AREAS``.
        @throws ValueError: If ``since`` is after ``until``.
        @throws PubMedApiError: If a response lacks the expected fields.
        @throws PubMedError: If an area matches more articles than one search returns.
        @throws requests.RequestException: Network failure.
        """
        if since > until:
            raise ValueError(f"since ({since}) is after until ({until})")
        areas_by_pmid: dict[str, list[str]] = {}
        for area in AREAS:
            for pmid in self._search(area, since, until):
                areas_by_pmid.setdefault(pmid, []).append(area.key)
        # A higher PMID entered PubMed later, so this puts the newest first.
        pmids = sorted(areas_by_pmid, key=int, reverse=True)
        documents: dict[str, Any] = {}
        for start in range(0, len(pmids), MAX_SUMMARY_IDS):
            documents.update(self._client.esummary(pmids[start : start + MAX_SUMMARY_IDS]))
        return [_to_paper(pmid, documents.get(pmid), areas_by_pmid[pmid]) for pmid in pmids]

    def _search(self, area: Area, since: date, until: date) -> list[str]:
        result = self._client.esearch(f"({area.query}) AND {REVIEW_FILTER}", since, until)
        pmids = result.get("idlist")
        try:
            count = int(result["count"])
        except (KeyError, TypeError, ValueError) as exc:
            raise PubMedApiError(f"PubMed esearch for area {area.key} has no numeric count: {result!r:.200}") from exc
        if not isinstance(pmids, list):
            raise PubMedApiError(f"PubMed esearch for area {area.key} has no idlist: {result!r:.200}")
        if count > len(pmids):
            raise PubMedError(
                f"Area {area.key} matches {count} articles, more than one search returns ({len(pmids)}): "
                "use a shorter date range"
            )
        pmids = [str(pmid) for pmid in pmids]
        # PMIDs are sorted as numbers later; anything else is a malformed answer.
        if not all(pmid.isdigit() for pmid in pmids):
            raise PubMedApiError(f"PubMed esearch for area {area.key} returned non-numeric ids: {pmids!r:.200}")
        return pmids


def _to_paper(pmid: str, document: Any, areas: list[str]) -> Paper:
    """Map one esummary document onto ``Paper``.

    @throws PubMedApiError: If the document is missing or carries an error.
    """
    if not isinstance(document, dict) or "error" in document:
        raise PubMedApiError(f"PubMed esummary has no usable summary for PMID {pmid}: {document!r:.200}")
    # The e-publication date comes first: for articles published online before
    # their print issue, pubdate is the issue's, possibly months ahead.
    return Paper(
        pmid=pmid,
        published=document.get("epubdate") or document.get("pubdate") or "",
        journal=document.get("source") or document.get("fulljournalname") or "",
        areas=tuple(areas),
        title=document.get("title") or "",
    )
