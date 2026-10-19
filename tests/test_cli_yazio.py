import json

import pytest

from personal_trainer.cli import build_parser
from personal_trainer.cli import yazio as yazio_cli
from personal_trainer.config import YazioSearchSettings
from personal_trainer.yazio.models import ProductCandidate
from tests.test_cli import _subparsers


SEARCH_SETTINGS = YazioSearchSettings(sex="male", countries="IT", locales="it_IT")



ZUCCHINE = ProductCandidate(
    name="Zucchine crude", brand=None, product_id="9d64035c-becf-11e6-920c-e0071b8a8723", language="it",
    verified=True, base_unit="g", kcal=17, protein_g=1.2, carb_g=3.1, fat_g=0.3,
)



class FakeProductSearchService:
    def __init__(self, candidates=(ZUCCHINE,)):
        self.candidates, self.calls = list(candidates), []

    def search_products(self, query, settings):
        self.calls.append((query, settings))
        return self.candidates



def test_yazio_search_help_shows_its_own_example():
    yazio = dict(_subparsers(build_parser()))["yazio"]
    search = dict(_subparsers(yazio))["search"]
    assert 'pt yazio search "zucchine"' in search.epilog



def test_run_yazio_search_prints_one_row_per_candidate(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    service = FakeProductSearchService()
    assert run_yazio_search(build_parser().parse_args(["yazio", "search", "zucchine"]), service, SEARCH_SETTINGS) == 0
    assert service.calls == [("zucchine", SEARCH_SETTINGS)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == [
        "name", "brand", "product_id", "language", "verified", "base_unit", "kcal", "protein_g", "carb_g", "fat_g",
    ]
    assert lines[2].split() == [
        "Zucchine", "crude", "-", "9d64035c-becf-11e6-920c-e0071b8a8723", "it", "True", "g", "17", "1.2", "3.1", "0.3",
    ]



def test_run_yazio_search_prints_json(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    args = build_parser().parse_args(["yazio", "search", "zucchine", "--json"])
    assert run_yazio_search(args, FakeProductSearchService(), SEARCH_SETTINGS) == 0
    assert json.loads(capsys.readouterr().out) == [{
        "name": "Zucchine crude", "brand": None, "product_id": "9d64035c-becf-11e6-920c-e0071b8a8723", "language": "it",
        "verified": True, "base_unit": "g", "kcal": 17, "protein_g": 1.2, "carb_g": 3.1, "fat_g": 0.3,
    }]



def test_run_yazio_search_prints_no_data_when_nothing_matches(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    args = build_parser().parse_args(["yazio", "search", "xyzzy"])
    assert run_yazio_search(args, FakeProductSearchService(candidates=[]), SEARCH_SETTINGS) == 0
    assert capsys.readouterr().out.strip() == "(no data)"



def test_main_exits_2_on_a_blank_query_without_logging_in(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    logins = []
    monkeypatch.setattr(yazio_cli, "load_yazio_search_settings", lambda: SEARCH_SETTINGS)
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: logins.append(1))
    with pytest.raises(SystemExit) as exit_info:
        cli_module.main(["yazio", "search", "  "])
    assert exit_info.value.code == 2
    assert logins == []
    assert "query is empty" in capsys.readouterr().err



def test_main_routes_yazio_search_with_the_search_settings(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    service = FakeProductSearchService()
    monkeypatch.setattr(yazio_cli, "load_yazio_search_settings", lambda: SEARCH_SETTINGS)
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: service)
    assert cli_module.main(["yazio", "search", "zucchine"]) == 0
    assert service.calls == [("zucchine", SEARCH_SETTINGS)]



def test_main_exits_2_on_missing_search_settings_without_logging_in(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.config import ConfigError

    def missing_settings():
        raise ConfigError("YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES must be set in .env")

    logins = []
    monkeypatch.setattr(yazio_cli, "load_yazio_search_settings", missing_settings)
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: logins.append(1))
    assert cli_module.main(["yazio", "search", "zucchine"]) == 2
    assert logins == []
    assert "YAZIO_SEARCH_SEX" in capsys.readouterr().err

