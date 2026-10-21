"""PubMed commands: ``research new``, the Nutritionist's feed."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from typing import Sequence

import requests

from personal_trainer.cli.common import add_command, to_json
from personal_trainer.config import load_pubmed_settings
from personal_trainer.pubmed.client import PubMedClient, PubMedError
from personal_trainer.pubmed.models import Paper
from personal_trainer.pubmed.service import PubMedService


def add_commands(sub: argparse._SubParsersAction) -> None:
    """Register ``research``.

    @param sub: Subparsers of the root parser.
    """
    research = add_command(sub, "research", "Sports nutrition research on PubMed, the Nutritionist's feed. Subcommands: new.")
    research.set_defaults(handler=_handle_research)
    research_sub = research.add_subparsers(
        dest="research_command", required=True, metavar="<subcommand>", help="Run 'pt research new --help' for its options."
    )
    new = add_command(
        research_sub,
        "new",
        "List the meta-analyses, systematic reviews, guidelines and position stands that entered PubMed "
        "in a date range, found by six fixed queries, one per research area (protein, carbs-cycling, "
        "frequent-foods, supplements, fibre, micronutrients). One line per article: PMID, publication date, "
        "journal, areas; then its title. No abstracts.",
        "pt research new --since 2026-09-12\n  pt research new --since 2026-09-01 --until 2026-09-30 --json",
    )
    new.add_argument(
        "--since",
        type=date.fromisoformat,
        required=True,
        help="First day, YYYY-MM-DD: articles that entered PubMed on or after it. Required.",
    )
    new.add_argument("--until", type=date.fromisoformat, help="Last day, YYYY-MM-DD, included. Default: today.")
    new.add_argument("--json", action="store_true", help="Print JSON instead of text.")


def _pubmed_service() -> PubMedService:
    return PubMedService(PubMedClient(load_pubmed_settings()))


def _handle_research(args: argparse.Namespace) -> int:
    return run_research(args, _pubmed_service(), date.today())


def run_research(args: argparse.Namespace, service: PubMedService, today: date) -> int:
    """Handle ``research new``: list the feed articles of the range as text or JSON.

    @param args: Parsed CLI arguments for the ``research`` command.
    @param service: PubMed service.
    @param today: Default last day of the range.
    @return: Process exit code: 0 on success, 2 if ``--since`` is after the last day,
        5 on a PubMed or network failure.
    """
    since, until = args.since, args.until or today
    if since > until:
        print(f"--since ({since}) is after the last day ({until}).", file=sys.stderr)
        return 2
    try:
        papers = service.new_papers(since, until)
    except (PubMedError, requests.RequestException) as exc:
        print(f"Remote service error: {exc}", file=sys.stderr)
        return 5
    if args.json:
        print(to_json(papers))
        return 0
    if papers:
        print(render_papers(papers))
    print(f"{len(papers)} articles entered PubMed from {since} to {until}.")
    return 0


def render_papers(papers: Sequence[Paper]) -> str:
    """Format feed articles as a line of PMID, date, journal and areas, then the indented title.

    @param papers: ``Paper`` instances, in the order to print.
    @return: Text; empty when there are no articles.
    """
    out: list[str] = []
    for p in papers:
        out.append(f"{p.pmid}  {p.published}  {p.journal}  [{', '.join(p.areas)}]")
        out.append(f"    {p.title}")
    return "\n".join(out)
