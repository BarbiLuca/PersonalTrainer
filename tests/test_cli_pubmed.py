import json
from datetime import date

import pytest

from personal_trainer.cli import build_parser
from personal_trainer.cli import pubmed as pubmed_cli


class FakePubMedService:
    def __init__(self, papers=(), error=None):
        from personal_trainer.pubmed.models import Paper

        self.papers = list(papers) or [
            Paper("42765482", "2026 Sep 21", "J Int Soc Sports Nutr", ("supplements",), "Creatine and resistance training."),
            Paper(
                "42744290",
                "2026 Sep 15",
                "Int J Sport Nutr Exerc Metab",
                ("carbs-cycling", "supplements"),
                "UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
            ),
        ]
        self.error = error
        self.calls = []

    def new_papers(self, since, until):
        self.calls.append((since, until))
        if self.error:
            raise self.error
        return self.papers


def test_parser_reads_research_new_with_since_required():
    args = build_parser().parse_args(["research", "new", "--since", "2026-09-01", "--json"])
    assert (args.command, args.research_command, args.since, args.until, args.json) == (
        "research",
        "new",
        date(2026, 9, 1),
        None,
        True,
    )
    with pytest.raises(SystemExit):
        build_parser().parse_args(["research", "new"])


def test_run_research_prints_one_header_line_and_the_title_per_article(capsys):
    from personal_trainer.cli.pubmed import run_research

    service = FakePubMedService()
    args = build_parser().parse_args(["research", "new", "--since", "2026-09-01", "--until", "2026-09-30"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 0
    assert service.calls == [(date(2026, 9, 1), date(2026, 9, 30))]
    assert capsys.readouterr().out.splitlines() == [
        "42765482  2026 Sep 21  J Int Soc Sports Nutr  [supplements]",
        "    Creatine and resistance training.",
        "42744290  2026 Sep 15  Int J Sport Nutr Exerc Metab  [carbs-cycling, supplements]",
        "    UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
        "2 articles entered PubMed from 2026-09-01 to 2026-09-30.",
    ]


def test_run_research_until_defaults_to_today_and_json_lists_the_fields(capsys):
    import json

    from personal_trainer.cli.pubmed import run_research

    service = FakePubMedService()
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-01", "--json"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 0
    assert service.calls == [(date(2026, 10, 1), date(2026, 10, 12))]
    assert json.loads(capsys.readouterr().out)[1] == {
        "pmid": "42744290",
        "published": "2026 Sep 15",
        "journal": "Int J Sport Nutr Exerc Metab",
        "areas": ["carbs-cycling", "supplements"],
        "title": "UCI Sports Nutrition Project: Position Statement on Nutrition for Cycling.",
    }


def test_run_research_without_articles_says_so(capsys):
    from personal_trainer.cli.pubmed import run_research

    service = FakePubMedService()
    service.papers = []
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-01", "--until", "2026-10-02"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 0
    assert capsys.readouterr().out.splitlines() == ["0 articles entered PubMed from 2026-10-01 to 2026-10-02."]


def test_run_research_rejects_since_after_until_with_exit_code_2(capsys):
    from personal_trainer.cli.pubmed import run_research

    service = FakePubMedService()
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-05", "--until", "2026-10-01"])

    assert run_research(args, service, today=date(2026, 10, 12)) == 2
    assert service.calls == []
    assert "2026-10-05" in capsys.readouterr().err


@pytest.mark.parametrize("error_name", ["api", "too_many", "network"])
def test_run_research_maps_remote_failures_to_exit_code_5(error_name, capsys):
    import requests

    from personal_trainer.cli.pubmed import run_research
    from personal_trainer.pubmed.client import PubMedApiError, PubMedError

    error = {
        "api": PubMedApiError("PubMed API error on esearch.fcgi (HTTP 502)"),
        "too_many": PubMedError("Area supplements matches 12000 articles"),
        "network": requests.ConnectionError("no route"),
    }[error_name]
    args = build_parser().parse_args(["research", "new", "--since", "2026-10-01"])

    assert run_research(args, FakePubMedService(error=error), today=date(2026, 10, 12)) == 5
    assert str(error) in capsys.readouterr().err


def test_main_routes_research_to_the_pubmed_service(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    service = FakePubMedService()
    monkeypatch.setattr(pubmed_cli, "_pubmed_service", lambda: service)

    assert cli_module.main(["research", "new", "--since", "2026-09-01", "--until", "2026-09-30"]) == 0
    assert service.calls == [(date(2026, 9, 1), date(2026, 9, 30))]
