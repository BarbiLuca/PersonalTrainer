import json

import pytest

from personal_trainer.cli import build_parser
from personal_trainer.cli import yazio as yazio_cli
from personal_trainer.config import YazioSearchSettings
from personal_trainer.yazio.client import YazioNotFoundError
from personal_trainer.yazio.models import Ingredient, NutrientValues, ProductCandidate, ProductDetail, RecipeDetail, Serving
from tests.test_cli import _subparsers


SEARCH_SETTINGS = YazioSearchSettings(sex="male", countries="IT", locales="it_IT")



ZUCCHINE = ProductCandidate(
    name="Zucchine crude", brand=None, product_id="9d64035c-becf-11e6-920c-e0071b8a8723", language="it",
    verified=True, base_unit="g", kcal=17, protein_g=1.2, carb_g=3.1, fat_g=0.3, eans=("8001234567890", "8001234567891"),
)



class FakeProductSearchService:
    def __init__(self, candidates=(ZUCCHINE,)):
        self.candidates, self.calls = list(candidates), []

    def search_products(self, query, settings, with_eans=False):
        self.calls.append((query, settings, with_eans))
        return self.candidates



def test_yazio_search_help_shows_its_own_example():
    yazio = dict(_subparsers(build_parser()))["yazio"]
    search = dict(_subparsers(yazio))["search"]
    assert 'pt yazio search "zucchine"' in search.epilog



def test_run_yazio_search_prints_one_row_per_candidate(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    service = FakeProductSearchService()
    assert run_yazio_search(build_parser().parse_args(["yazio", "search", "zucchine"]), service, SEARCH_SETTINGS) == 0
    assert service.calls == [("zucchine", SEARCH_SETTINGS, True)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == [
        "name", "brand", "product_id", "language", "verified", "base_unit", "kcal", "protein_g", "carb_g", "fat_g", "eans",
    ]
    assert lines[2].split() == [
        "Zucchine", "crude", "-", "9d64035c-becf-11e6-920c-e0071b8a8723", "it", "True", "g", "17", "1.2", "3.1", "0.3",
        "8001234567890,", "8001234567891",
    ]



def test_run_yazio_search_prints_json(capsys):
    from personal_trainer.cli.yazio import run_yazio_search

    args = build_parser().parse_args(["yazio", "search", "zucchine", "--json"])
    assert run_yazio_search(args, FakeProductSearchService(), SEARCH_SETTINGS) == 0
    assert json.loads(capsys.readouterr().out) == [{
        "name": "Zucchine crude", "brand": None, "product_id": "9d64035c-becf-11e6-920c-e0071b8a8723", "language": "it",
        "verified": True, "base_unit": "g", "kcal": 17, "protein_g": 1.2, "carb_g": 3.1, "fat_g": 0.3,
        "eans": ["8001234567890", "8001234567891"],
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
    assert service.calls == [("zucchine", SEARCH_SETTINGS, True)]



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



ALMONDS_ID = "c08be6af-6eef-4b37-8fe7-cd1bdff0d8cd"
ALMONDS = ProductDetail(
    name="mandorle tostate salate coop", brand="Coop", product_id=ALMONDS_ID, eans=("8001120712981",), base_unit="g",
    verified=False, kcal=623, protein_g=21.0, carb_g=10.0, fat_g=53.0, fibre_g=11.0, sugars_g=4.9,
    saturated_fat_g=4.1, salt_g=1.2, servings=(Serving("portion", 100.0),),
)
CHICKEN_ID = "a33799e2-becf-11e6-b7cb-e0071b8a8723"
CHICKEN = ProductDetail(
    name="Petto di pollo crudo", brand="Pollo", product_id=CHICKEN_ID, eans=(), base_unit="g", verified=True,
    kcal=100, protein_g=23.3, carb_g=0.0, fat_g=0.8, fibre_g=0.0, sugars_g=None, saturated_fat_g=None, salt_g=0.3, servings=(),
)
BATATE_ID = "03c0cfea-ad48-4a8e-bb60-c6922bf418bc"
BATATE = RecipeDetail(
    recipe_id=BATATE_ID, name="Torta di batate", portion_count=102, grams_per_portion=10, cooked_g=1020,
    per_portion=NutrientValues(11, 0.7, 2.4, 0.1, 0.2, 0.6, 0.0, 0.0),
    per_100g_cooked=NutrientValues(114, 6.8, 24.2, 0.7, 2.1, 6.2, 0.1, 0.2),
    ingredients=(
        Ingredient("UVA sultanina", "Coop gli spesotti", 50.0, "g", "363fa050-f9c4-44ea-9e46-c83331eeaf2c"),
        Ingredient("Patate dolci", "Patate americane", 490.0, "g", "976235bb-d3a6-4aaf-bfbd-2ec6217b41fd"),
    ),
)
HUMMUS_ID = "6ce8e174-e3f4-4321-91cf-5ba4410ba3bc"
HUMMUS = RecipeDetail(
    recipe_id=HUMMUS_ID, name="Humus di ceci", portion_count=4, grams_per_portion=None, cooked_g=None,
    per_portion=NutrientValues(182, 7.9, 15.0, 10.0, None, None, None, None), per_100g_cooked=None,
    ingredients=(Ingredient("Ceci", None, 400.0, "g", "a3e6f7f2-becf-11e6-9b72-e0071b8a8723"),),
)


class FakeFoodService:
    def __init__(self, products=(ALMONDS, CHICKEN), recipes=(BATATE, HUMMUS)):
        self.products = {p.product_id: p for p in products}
        self.recipes = {r.recipe_id: r for r in recipes}

    def product(self, product_id):
        if product_id not in self.products:
            raise YazioNotFoundError(f"YAZIO has nothing at /products/{product_id}")
        return self.products[product_id]

    def recipe(self, recipe_id):
        if recipe_id not in self.recipes:
            raise YazioNotFoundError(f"YAZIO has nothing at /recipes/{recipe_id}")
        return self.recipes[recipe_id]


def _run(command, service, capsys):
    args = build_parser().parse_args(["yazio", *command])
    code = getattr(yazio_cli, f"run_yazio_{command[0]}")(args, service)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_yazio_product_prints_one_row_per_id_with_eans_and_servings(capsys):
    code, out, _ = _run(["product", ALMONDS_ID, CHICKEN_ID], FakeFoodService(), capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines[0].split() == [
        "name", "brand", "product_id", "eans", "base_unit", "verified", "kcal", "protein_g", "carb_g", "fat_g",
        "fibre_g", "sugars_g", "saturated_fat_g", "salt_g", "servings",
    ]
    assert lines[2].split() == [
        "mandorle", "tostate", "salate", "coop", "Coop", ALMONDS_ID, "8001120712981", "g", "False",
        "623", "21.0", "10.0", "53.0", "11.0", "4.9", "4.1", "1.2", "portion", "100",
    ]
    assert lines[3].split() == [
        "Petto", "di", "pollo", "crudo", "Pollo", CHICKEN_ID, "-", "g", "True", "100", "23.3", "0.0", "0.8", "0.0", "-", "-", "0.3", "-",
    ]


def test_yazio_product_prints_json(capsys):
    code, out, _ = _run(["product", ALMONDS_ID, "--json"], FakeFoodService(), capsys)
    assert code == 0
    assert json.loads(out) == [{
        "name": "mandorle tostate salate coop", "brand": "Coop", "product_id": ALMONDS_ID, "eans": ["8001120712981"],
        "base_unit": "g", "verified": False, "kcal": 623, "protein_g": 21.0, "carb_g": 10.0, "fat_g": 53.0,
        "fibre_g": 11.0, "sugars_g": 4.9, "saturated_fat_g": 4.1, "salt_g": 1.2,
        "servings": [{"serving": "portion", "amount": 100.0}],
    }]


def test_yazio_product_exits_2_naming_every_unknown_id_and_prints_nothing(capsys):
    unknown = "0a6e5d1c-0000-4000-8000-000000000009"
    code, out, err = _run(["product", ALMONDS_ID, unknown, BATATE_ID], FakeFoodService(), capsys)
    assert code == 2
    assert out == ""
    assert f"product {unknown} not found in YAZIO" in err
    # A recipe id given to 'product' is the usual mistake: the message points to 'recipe'.
    assert f"product {BATATE_ID} not found in YAZIO" in err and "pt yazio recipe" in err


def test_yazio_recipe_in_cooked_grams_prints_values_per_portion_and_per_100_g_cooked(capsys):
    code, out, _ = _run(["recipe", BATATE_ID], FakeFoodService(), capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == f"Torta di batate ({BATATE_ID})"
    assert lines[1] == "102 portions, 1 portion = 10 g cooked (1020 g cooked in all): plan it in cooked grams."
    values = lines[lines.index("") + 1:]
    assert values[0].split() == ["per", "kcal", "protein_g", "carb_g", "fat_g", "fibre_g", "sugars_g", "saturated_fat_g", "salt_g"]
    assert values[2].split() == ["portion", "11", "0.7", "2.4", "0.1", "0.2", "0.6", "0.0", "0.0"]
    assert values[3].split() == ["100", "g", "cooked", "114", "6.8", "24.2", "0.7", "2.1", "6.2", "0.1", "0.2"]
    ingredients = out.split("Ingredients:\n")[1].splitlines()
    assert ingredients[0].split() == ["name", "brand", "amount", "base_unit", "product_id"]
    assert ingredients[2].split() == ["UVA", "sultanina", "Coop", "gli", "spesotti", "50.0", "g", "363fa050-f9c4-44ea-9e46-c83331eeaf2c"]


def test_yazio_recipe_with_real_portions_has_no_cooked_grams(capsys):
    code, out, _ = _run(["recipe", HUMMUS_ID], FakeFoodService(), capsys)
    assert code == 0
    assert out.splitlines()[1] == "4 portions, real portions (not in cooked grams): plan it in portions."
    assert "100 g cooked" not in out


def test_yazio_recipe_prints_json(capsys):
    code, out, _ = _run(["recipe", HUMMUS_ID, "--json"], FakeFoodService(), capsys)
    assert code == 0
    assert json.loads(out) == {
        "recipe_id": HUMMUS_ID, "name": "Humus di ceci", "portion_count": 4, "grams_per_portion": None, "cooked_g": None,
        "per_portion": {
            "kcal": 182, "protein_g": 7.9, "carb_g": 15.0, "fat_g": 10.0,
            "fibre_g": None, "sugars_g": None, "saturated_fat_g": None, "salt_g": None,
        },
        "per_100g_cooked": None,
        "ingredients": [{"name": "Ceci", "brand": None, "amount": 400.0, "base_unit": "g", "product_id": "a3e6f7f2-becf-11e6-9b72-e0071b8a8723"}],
    }


def test_yazio_recipe_exits_2_on_an_unknown_id_pointing_to_product(capsys):
    code, out, err = _run(["recipe", ALMONDS_ID], FakeFoodService(), capsys)
    assert (code, out) == (2, "")
    assert f"recipe {ALMONDS_ID} not found in YAZIO" in err and "pt yazio product" in err


@pytest.mark.parametrize("command", [["product", ALMONDS_ID, "not-an-id"], ["recipe", f"{BATATE_ID} {HUMMUS_ID}"]])
def test_main_exits_2_on_a_malformed_id_without_logging_in(monkeypatch, capsys, command):
    import personal_trainer.cli as cli_module

    logins = []
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: logins.append(1))
    with pytest.raises(SystemExit) as exit_info:
        cli_module.main(["yazio", *command])
    assert exit_info.value.code == 2
    assert logins == []
    assert "is not a YAZIO id" in capsys.readouterr().err


def test_main_routes_yazio_product_and_recipe_without_search_settings(monkeypatch, capsys):
    import personal_trainer.cli as cli_module

    def no_search_settings():
        raise AssertionError("product and recipe need no search settings")

    monkeypatch.setattr(yazio_cli, "load_yazio_search_settings", no_search_settings)
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: FakeFoodService())
    assert cli_module.main(["yazio", "product", ALMONDS_ID]) == 0
    assert cli_module.main(["yazio", "recipe", BATATE_ID]) == 0
