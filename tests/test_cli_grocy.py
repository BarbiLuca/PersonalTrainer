import json
from dataclasses import replace
from datetime import date, timedelta

import pytest

from personal_trainer.cli import grocy as grocy_cli
from personal_trainer.cli import yazio as yazio_cli
from personal_trainer.grocy.models import PantryProduct


class FakeGrocyService:
    """Records the product and recipe calls; ``error`` is raised by every method."""

    def __init__(self, result=None, error=None, products=(), recipes=()):
        self._result, self._error = result, error
        self._products = list(products)
        self._recipes = list(recipes)
        self.calls = []

    def setup(self):
        if self._error:
            raise self._error
        return self._result

    def list_products(self):
        return self._call("list", None) or self._products

    def add_product(self, product):
        return self._call("add", product) or 10

    def update_product(self, product_id, changes):
        self._call("update", product_id, changes)

    def delete_product(self, product_id):
        return self._call("delete", product_id) or "Skyr"

    def add_recipe(self, recipe):
        return self._call("add_recipe", recipe) or 2

    def list_recipes(self):
        return self._call("list_recipes") or self._recipes

    def _call(self, *call):
        self.calls.append(call)
        if self._error:
            raise self._error
        return None


def test_main_grocy_setup_lists_what_it_created_and_what_existed(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.models import SetupResult

    result = SetupResult(created=["userfield always_home"], existing=["unit g", "userfield yazio", "userfield yazio_id"])
    monkeypatch.setattr(grocy_cli, "_grocy_service", lambda: FakeGrocyService(result))
    assert cli_module.main(["grocy", "setup"]) == 0
    out = capsys.readouterr().out
    assert "Created: userfield always_home" in out
    assert "Already present: unit g, userfield yazio, userfield yazio_id" in out


def test_main_grocy_setup_says_nothing_was_created_on_a_configured_instance(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.models import SetupResult

    result = SetupResult(created=[], existing=["unit g", "userfield yazio"])
    monkeypatch.setattr(grocy_cli, "_grocy_service", lambda: FakeGrocyService(result))
    assert cli_module.main(["grocy", "setup"]) == 0
    assert "Nothing to create" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("error", "code", "message"),
    [
        ("config", 2, "Configuration error"),
        ("auth", 3, "Authentication failed"),
        ("api", 5, "Remote service error"),
    ],
)
def test_main_grocy_maps_errors_to_exit_codes(monkeypatch, capsys, error, code, message):
    import personal_trainer.cli as cli_module
    from personal_trainer.config import ConfigError
    from personal_trainer.grocy.client import GrocyApiError, GrocyAuthError

    errors = {
        "config": ConfigError("GROCY_URL and GROCY_API_KEY must be set in .env"),
        "auth": GrocyAuthError("Grocy rejected the API key (HTTP 401)"),
        "api": GrocyApiError("Grocy API error (HTTP 400): bad"),
    }

    def factory():
        if error == "config":
            raise errors[error]
        return FakeGrocyService(error=errors[error])

    monkeypatch.setattr(grocy_cli, "_grocy_service", factory)
    assert cli_module.main(["grocy", "setup"]) == code
    assert message in capsys.readouterr().err


def grocy_products():
    return [
        PantryProduct(
            7, "Sciroppo Zero", False, 683, date(2027, 3, 1), "Sciroppo Zero (Prozis)", "a1", "Dispensa", date(2026, 10, 13),
            "<p>355 g a bottiglia</p>", ("8001120722416",), opened_grams=328, opened_best_before_date=date(2026, 10, 22),
            opened_on=date(2026, 10, 18),
        ),
        PantryProduct(8, "Skyr", True, None, None, "Skyr (Milbona)", "b2", "Fridge", date(2026, 10, 13), None),
    ]


def run_grocy_cli(monkeypatch, argv, service):
    import personal_trainer.cli as cli_module

    monkeypatch.setattr(grocy_cli, "_grocy_service", lambda: service)
    return cli_module.main(argv)


def test_main_grocy_list_prints_one_row_per_product_without_the_description(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list"], FakeGrocyService(products=grocy_products())) == 0
    header, _, syrup, skyr = capsys.readouterr().out.splitlines()
    assert header.split() == [
        "id", "name", "always_home", "grams", "best_before_date", "yazio", "yazio_id", "location", "created_on",
        "opened_grams", "opened_best_before_date",
    ]
    assert syrup.split() == [
        "7", "Sciroppo", "Zero", "False", "683", "2027-03-01", "Sciroppo", "Zero", "(Prozis)", "a1", "Dispensa", "2026-10-13",
        "328", "2026-10-22",
    ]
    assert skyr.split() == ["8", "Skyr", "True", "-", "-", "Skyr", "(Milbona)", "b2", "Fridge", "2026-10-13", "0", "-"]


def test_main_grocy_list_json_has_the_table_fields_the_description_and_the_barcodes(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list", "--json"], FakeGrocyService(products=grocy_products())) == 0
    assert json.loads(capsys.readouterr().out) == [
        {
            "id": 7,
            "name": "Sciroppo Zero",
            "always_home": False,
            "grams": 683,
            "best_before_date": "2027-03-01",
            "yazio": "Sciroppo Zero (Prozis)",
            "yazio_id": "a1",
            "location": "Dispensa",
            "created_on": "2026-10-13",
            "description": "<p>355 g a bottiglia</p>",
            "barcodes": ["8001120722416"],
            "opened_grams": 328,
            "opened_best_before_date": "2026-10-22",
            "opened_on": "2026-10-18",
        },
        {
            "id": 8,
            "name": "Skyr",
            "always_home": True,
            "grams": None,
            "best_before_date": None,
            "yazio": "Skyr (Milbona)",
            "yazio_id": "b2",
            "location": "Fridge",
            "created_on": "2026-10-13",
            "description": None,
            "barcodes": [],
            "opened_grams": 0,
            "opened_best_before_date": None,
            "opened_on": None,
        },
    ]


def test_main_grocy_list_at_home_leaves_out_products_with_no_grams(monkeypatch, capsys):
    finished = PantryProduct(9, "Noci Pecan", False, 0, None, None, None, "Dispensa", date(2026, 10, 13), None)
    service = FakeGrocyService(products=[*grocy_products(), finished])
    assert run_grocy_cli(monkeypatch, ["grocy", "list", "--at-home", "--json"], service) == 0
    assert [product["id"] for product in json.loads(capsys.readouterr().out)] == [7, 8]


def test_main_grocy_list_search_reads_the_html_description(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list", "--search", "a bottiglia"], FakeGrocyService(products=grocy_products())) == 0
    _, _, *rows = capsys.readouterr().out.splitlines()
    assert [row.split()[0] for row in rows] == ["7"]


def test_main_grocy_list_id_prints_that_product(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list", "--id", "8", "--json"], FakeGrocyService(products=grocy_products())) == 0
    assert [product["name"] for product in json.loads(capsys.readouterr().out)] == ["Skyr"]


def test_main_grocy_list_unknown_id_exits_2_and_prints_no_product(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list", "--id", "99"], FakeGrocyService(products=grocy_products())) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no pantry product with id 99" in captured.err


def test_main_grocy_list_search_without_matches_prints_an_empty_table(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "list", "--search", "tonno"], FakeGrocyService(products=grocy_products())) == 0
    assert capsys.readouterr().out.strip() == "(no data)"


def test_main_grocy_product_add_passes_every_flag_and_prints_the_new_id(monkeypatch, capsys):
    from personal_trainer.grocy.models import NewProduct

    service = FakeGrocyService()
    argv = ["grocy", "product", "add", "Olio EVO", "--location", "Dispensa", "--yazio", "Olio (Coop)",
            "--yazio-id", "o1", "--always-home", "--note", "(P2, report 2026-10-12)"]
    assert run_grocy_cli(monkeypatch, argv, service) == 0
    assert service.calls == [
        ("add", NewProduct("Olio EVO", "Dispensa", "Olio (Coop)", "o1", True, "(P2, report 2026-10-12)"))
    ]
    assert "Created product 10 'Olio EVO'" in capsys.readouterr().out


def test_main_grocy_product_add_defaults_to_a_counted_product_without_mapping(monkeypatch):
    from personal_trainer.grocy.models import NewProduct

    service = FakeGrocyService()
    assert run_grocy_cli(monkeypatch, ["grocy", "product", "add", "Ceci", "--location", "Dispensa"], service) == 0
    assert service.calls == [("add", NewProduct("Ceci", "Dispensa"))]


def test_main_grocy_product_update_passes_only_the_given_fields(monkeypatch, capsys):
    from personal_trainer.grocy.models import ProductChanges

    service = FakeGrocyService()
    argv = ["grocy", "product", "update", "8", "--note", "", "--no-always-home"]
    assert run_grocy_cli(monkeypatch, argv, service) == 0
    assert service.calls == [("update", 8, ProductChanges(note="", always_home=False))]
    assert "Updated product 8" in capsys.readouterr().out


def test_main_grocy_product_delete_prints_the_deleted_name(monkeypatch, capsys):
    service = FakeGrocyService()
    assert run_grocy_cli(monkeypatch, ["grocy", "product", "delete", "8"], service) == 0
    assert service.calls == [("delete", 8)]
    assert "Deleted product 8 'Skyr'" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "product", "add", "Ceci", "--location", "Cantina"],
        ["grocy", "product", "update", "99", "--note", "x"],
        ["grocy", "product", "delete", "99"],
    ],
)
def test_main_grocy_product_invalid_input_exits_2_with_the_problems(monkeypatch, capsys, argv):
    from personal_trainer.grocy.service import InvalidProductError

    error = InvalidProductError(["location 'Cantina' not found in Grocy; existing: Dispensa"])
    assert run_grocy_cli(monkeypatch, argv, FakeGrocyService(error=error)) == 2
    err = capsys.readouterr().err
    assert "Nothing changed" in err
    assert "location 'Cantina' not found" in err


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "product", "add", "Ceci"],
        ["grocy", "product", "delete", "skyr"],
        ["grocy", "product", "update", "eight", "--note", "x"],
    ],
)
def test_main_grocy_product_malformed_arguments_exit_2_before_calling_grocy(monkeypatch, argv):
    service = FakeGrocyService()
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_cli(monkeypatch, argv, service)
    assert exit_info.value.code == 2
    assert service.calls == []


class FakeEanService:
    """Records ``find_or_add_product`` calls and answers with ``result``, or raises ``error``."""

    def __init__(self, result=None, error=None):
        self._result, self._error = result, error
        self.calls = []

    def find_or_add_product(self, ean, location, name=None, always_home=False, note=None):
        self.calls.append((ean, location, name, always_home, note))
        if self._error:
            raise self._error
        return self._result


def run_ean_cli(monkeypatch, argv, service):
    import personal_trainer.cli as cli_module

    monkeypatch.setattr(grocy_cli, "_grocy_ean_service", lambda: service)
    monkeypatch.setattr(grocy_cli, "_grocy_service", lambda: pytest.fail("the EAN path must not use the plain Grocy service"))
    return cli_module.main(argv)


def chickpeas(yazio="ceci (Coop)", yazio_id="c9119336"):
    from personal_trainer.grocy.models import PantryProduct

    return PantryProduct(12, "ceci", False, 0, None, yazio, yazio_id, "Dispensa", date(2026, 10, 18), None, ("8001120722416",), 0)


def test_main_grocy_product_add_ean_without_a_name_prints_the_created_product(monkeypatch, capsys):
    from personal_trainer.grocy.models import EanOutcome, EanProduct

    service = FakeEanService(EanProduct(EanOutcome.CREATED, chickpeas()))
    argv = ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"]
    assert run_ean_cli(monkeypatch, argv, service) == 0
    assert service.calls == [("8001120722416", "Dispensa", None, False, None)]
    message, header, _, row = capsys.readouterr().out.splitlines()
    assert message == "Created product 12 'ceci' with barcode 8001120722416, mapped to YAZIO 'ceci (Coop)'."
    assert header.split()[:2] == ["id", "name"]
    assert row.split() == ["12", "ceci", "False", "0", "-", "ceci", "(Coop)", "c9119336", "Dispensa", "2026-10-18", "0", "-"]


def test_main_grocy_product_add_ean_passes_the_name_and_the_options(monkeypatch):
    from personal_trainer.grocy.models import EanOutcome, EanProduct

    service = FakeEanService(EanProduct(EanOutcome.CREATED, chickpeas()))
    argv = ["grocy", "product", "add", "Ceci", "--ean", "8001120722416", "--location", "Dispensa", "--always-home", "--note", "x"]
    assert run_ean_cli(monkeypatch, argv, service) == 0
    assert service.calls == [("8001120722416", "Dispensa", "Ceci", True, "x")]


@pytest.mark.parametrize(
    "outcome, product, message",
    [
        ("created", chickpeas(None, None), "Created product 12 'ceci' with barcode 8001120722416, not found in YAZIO: "
         "map it with 'pt grocy product update 12 --yazio ... --yazio-id ...' once it is in the diary."),
        # The name is printed as Grocy stores it, capitals included.
        ("existing", replace(chickpeas(), name="Ceci Coop"), "Product 12 'Ceci Coop' already has barcode 8001120722416: nothing changed."),
        ("barcode_added", replace(chickpeas(), name="Ceci Coop"), "Product 12 'Ceci Coop' already has the YAZIO product of barcode "
         "8001120722416: added the barcode."),
    ],
)
def test_main_grocy_product_add_ean_says_what_it_did(monkeypatch, capsys, outcome, product, message):
    from personal_trainer.grocy.models import EanOutcome, EanProduct

    service = FakeEanService(EanProduct(EanOutcome(outcome), product))
    assert run_ean_cli(monkeypatch, ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"], service) == 0
    assert capsys.readouterr().out.splitlines()[0] == message


def test_main_grocy_product_add_ean_invalid_input_exits_2_with_the_problems(monkeypatch, capsys):
    from personal_trainer.grocy.service import InvalidProductError

    service = FakeEanService(error=InvalidProductError(["EAN 8009999999999 is neither in YAZIO nor in the EasyCoop catalogue"]))
    assert run_ean_cli(monkeypatch, ["grocy", "product", "add", "--ean", "8009999999999", "--location", "Dispensa"], service) == 2
    err = capsys.readouterr().err
    assert "Nothing changed" in err
    assert "neither in YAZIO nor in the EasyCoop catalogue" in err


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "product", "add", "--ean", "8001120722416"],
        ["grocy", "product", "add", "--location", "Dispensa"],
        ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa", "--yazio", "ceci (Coop)"],
        ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa", "--yazio-id", "c9119336"],
    ],
)
def test_main_grocy_product_add_malformed_ean_arguments_exit_2_before_calling_any_service(monkeypatch, argv):
    service = FakeEanService()
    with pytest.raises(SystemExit) as exit_info:
        run_ean_cli(monkeypatch, argv, service)
    assert exit_info.value.code == 2
    assert service.calls == []


def test_main_grocy_product_add_ean_exits_5_when_the_catalogue_copy_cannot_be_read(monkeypatch, capsys):
    import sqlite3

    service = FakeEanService(error=sqlite3.OperationalError("database is locked"))
    assert run_ean_cli(monkeypatch, ["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"], service) == 5
    assert "Nothing changed, the EasyCoop catalogue copy could not be read: database is locked" in capsys.readouterr().err


def test_main_grocy_product_add_ean_exits_2_on_missing_search_settings_before_grocy_or_yazio(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.config import ConfigError

    def missing_settings():
        raise ConfigError("YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES must be set in .env")

    calls = []
    monkeypatch.setattr(grocy_cli, "load_yazio_search_settings", missing_settings)
    monkeypatch.setattr(grocy_cli, "_grocy_service", lambda: calls.append("grocy"))
    monkeypatch.setattr(yazio_cli, "_yazio_service", lambda: calls.append("yazio"))
    assert cli_module.main(["grocy", "product", "add", "--ean", "8001120722416", "--location", "Dispensa"]) == 2
    assert calls == []
    assert "YAZIO_SEARCH_SEX" in capsys.readouterr().err


RECIPE_FILE = {
    "name": "Piselli allo skyr",
    "base_servings": 2,
    "date": "2026-10-18",
    "source_url": None,
    "steps": ["Scalda i piselli.", "Unisci lo skyr."],
    "per_serving": {"kcal": 210, "protein_g": 18.5, "carbs_g": 20, "fat_g": 3},
    "ingredients": [{"product_id": 9, "grams": 280}, {"product_id": 8, "grams": 150.5}],
}


def test_main_grocy_recipe_add_passes_the_file_and_prints_the_new_id(monkeypatch, capsys, tmp_path):
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps(RECIPE_FILE), encoding="utf-8")
    service = FakeGrocyService()
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "add", str(path)], service) == 0
    assert service.calls == [("add_recipe", RECIPE_FILE)]
    assert capsys.readouterr().out.strip() == "Created Grocy recipe 2 'Piselli allo skyr'."


def test_main_grocy_recipe_add_invalid_recipe_exits_2_with_the_problems(monkeypatch, capsys, tmp_path):
    from personal_trainer.grocy.service import InvalidRecipeError

    path = tmp_path / "recipe.json"
    path.write_text(json.dumps({**RECIPE_FILE, "ingredients": []}), encoding="utf-8")
    service = FakeGrocyService(error=InvalidRecipeError(["the recipe has no ingredients"]))
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "add", str(path)], service) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Nothing written, invalid input:\n  the recipe has no ingredients" in captured.err


@pytest.mark.parametrize(
    ("content", "message"),
    [(None, "cannot read"), ("{not json", "is not valid JSON"), ("[1, 2]", "must be a JSON object")],
)
def test_main_grocy_recipe_add_unreadable_file_exits_2_before_calling_grocy(monkeypatch, capsys, tmp_path, content, message):
    path = tmp_path / "recipe.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    service = FakeGrocyService()
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_cli(monkeypatch, ["grocy", "recipe", "add", str(path)], service)
    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err
    assert service.calls == []


def grocy_recipes():
    from personal_trainer.grocy.models import GrocyRecipe, RecipeLine

    return [
        GrocyRecipe(
            1,
            "Noodles di konjac",
            1,
            [RecipeLine(36, "Noodles di konjac Prozis", 400), RecipeLine(26, "Olio EVO", 3), RecipeLine(42, None, 1.5)],
            "Ricetta del 2026-10-17, per 1 porzione.\nATTENZIONE: non usare 'Consuma' su questa ricetta.",
        ),
        GrocyRecipe(2, "Piselli allo skyr", 2, [RecipeLine(9, "Piselli", 280)], None),
    ]


def test_main_grocy_recipe_list_prints_each_recipe_with_its_ingredients_and_description(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "list"], FakeGrocyService(recipes=grocy_recipes())) == 0
    assert capsys.readouterr().out == (
        "1  Noodles di konjac  (1 serving)\n"
        "    400 g  Noodles di konjac Prozis (product 36)\n"
        "      3 g  Olio EVO (product 26)\n"
        "    1.5 g  deleted product (product 42)\n"
        "  Ricetta del 2026-10-17, per 1 porzione.\n"
        "  ATTENZIONE: non usare 'Consuma' su questa ricetta.\n"
        "\n"
        "2  Piselli allo skyr  (2 servings)\n"
        "    280 g  Piselli (product 9)\n"
    )


def test_main_grocy_recipe_list_json_has_the_same_fields(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "list", "--json"], FakeGrocyService(recipes=grocy_recipes())) == 0
    assert json.loads(capsys.readouterr().out)[1] == {
        "id": 2,
        "name": "Piselli allo skyr",
        "base_servings": 2,
        "ingredients": [{"product_id": 9, "product": "Piselli", "grams": 280}],
        "description": None,
    }


def test_main_grocy_recipe_list_says_when_there_are_none(monkeypatch, capsys):
    assert run_grocy_cli(monkeypatch, ["grocy", "recipe", "list"], FakeGrocyService()) == 0
    assert capsys.readouterr().out.strip() == "No Grocy recipes."


def run_grocy_stock_cli(monkeypatch, tmp_path, argv, diary_entries=()):
    """Run ``grocy stock`` on the real stock service over the in-memory Grocy of the service tests."""
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.repository import ConsumedRepository
    from personal_trainer.grocy.service import GrocyService
    from personal_trainer.grocy.stock import GrocyStockService
    from tests.test_grocy_service import MAPPED, pantry
    from tests.test_grocy_stock import FakeDiary, SYRUP_STOCK

    client = pantry(userfields=MAPPED, stock=SYRUP_STOCK)
    consumed = ConsumedRepository(tmp_path / "personal_trainer.db")
    service = GrocyStockService(client, GrocyService(client), consumed, lambda: FakeDiary(diary_entries), 7)
    monkeypatch.setattr(grocy_cli, "_grocy_stock_service", lambda: service)
    return cli_module.main(argv), client, consumed


def test_main_grocy_stock_add_prints_the_grams_now_in_stock(monkeypatch, capsys, tmp_path):
    argv = ["grocy", "stock", "add", "7", "355", "--best-before", "2027-04-30"]
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes == [
        ("add_stock", 7, {"amount": 355, "best_before_date": "2027-04-30", "transaction_type": "purchase"})
    ]
    assert "Added 355 g to product 7 'Sciroppo Zero': 683 g in stock." in capsys.readouterr().out


def test_main_grocy_stock_set_prints_the_grams_and_the_entries_recorded(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    # Yesterday's breakfast was never synced: the count left it out too.
    entries = [meal("e-0", date.today() - timedelta(days=1), "a1", 9), meal("e-1", date.today(), "a1", 9)]
    code, client, consumed = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "stock", "set", "7", "319"], entries)
    assert code == 0
    assert client.writes == [("inventory_stock", 7, {"new_amount": 319, "best_before_date": "2999-12-31"})]
    assert consumed.entry_ids() == {"e-0", "e-1"}
    out = capsys.readouterr().out
    assert "Product 7 'Sciroppo Zero' set to 319 g." in out
    assert f"2 diary entries up to {date.today()} recorded as already counted" in out


def test_main_grocy_stock_open_stores_the_days_and_prints_the_opened_grams_and_their_date(monkeypatch, capsys, tmp_path):
    argv = ["grocy", "stock", "open", "7", "328", "--days-after-open", "30"]
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes == [
        ("update_object", "products", 7, {"default_best_before_days_after_open": 30}),
        ("open_stock", 7, {"amount": 328}),
    ]
    assert capsys.readouterr().out.strip() == (
        "Opened 328 g of product 7 'Sciroppo Zero', 30 days once opened: 328 g open, due 2026-11-14."
    )


def test_main_grocy_stock_open_of_an_always_home_product_passes_the_printed_date(monkeypatch, capsys, tmp_path):
    # Skyr is always at home: its package enters Grocy at the opening, with the printed date.
    argv = ["grocy", "stock", "open", "8", "400", "--days-after-open", "2", "--best-before", "2026-10-16"]
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes[1:] == [
        ("add_stock", 8, {"amount": 400, "best_before_date": "2026-10-16", "transaction_type": "purchase"}),
        ("open_stock", 8, {"amount": 400}),
    ]
    assert capsys.readouterr().out.strip() == "Opened 400 g of product 8 'Skyr', 2 days once opened: 400 g open, due 2026-10-16."


def test_render_sync_says_a_finished_open_package_needs_no_recount():
    from personal_trainer.grocy.models import Consumption

    finished = Consumption(date(2026, 10, 15), "e-2", 8, "Skyr", grams=150, taken=100, left=0, open_package=True)
    assert grocy_cli.render_sync([finished], dry_run=False).splitlines()[1] == (
        "2026-10-15  product 8 'Skyr': 150 g, 0 g left; open package finished, the other 50 g came from the next one"
    )


def test_main_grocy_stock_open_without_days_exits_2_and_asks_for_them(monkeypatch, capsys, tmp_path):
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "stock", "open", "7", "328"])
    assert code == 2
    assert client.writes == []
    assert "pass --days-after-open N, the days the label gives" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv, problem",
    [
        (["grocy", "stock", "open", "7", "400", "--days-after-open", "2"], "has 328 g closed in Grocy"),
        (["grocy", "stock", "add", "7", "-5"], "grams must be above 0, got -5"),
        (["grocy", "stock", "set", "7", "-5"], "grams must be 0 or above, got -5"),
        (["grocy", "stock", "add", "99", "100"], "no product with id 99"),
        (["grocy", "stock", "set", "99", "100"], "no product with id 99"),
    ],
)
def test_main_grocy_stock_invalid_input_exits_2_without_writing(monkeypatch, capsys, tmp_path, argv, problem):
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 2
    assert client.writes == []
    err = capsys.readouterr().err
    assert "Nothing changed" in err
    assert problem in err


@pytest.mark.parametrize(
    "argv",
    [
        ["grocy", "stock", "add", "7", "100", "--best-before", "2027-02-30"],
        ["grocy", "stock", "set", "7", "100", "--best-before", "31/12/2027"],
        ["grocy", "stock", "add", "7", "tanti"],
        ["grocy", "stock", "set", "sciroppo", "100"],
        ["grocy", "stock", "open", "7", "100", "--days-after-open", "0"],
        ["grocy", "stock", "open", "8", "100", "--best-before", "16/10/2026"],
    ],
)
def test_main_grocy_stock_malformed_arguments_exit_2_before_calling_grocy(monkeypatch, tmp_path, argv):
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert exit_info.value.code == 2


def test_main_grocy_stock_set_names_the_rerun_command_when_recording_fails(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.stock import StockRecordError

    class FailingStock:
        def set_stock(self, product_id, grams, today, best_before=None):
            raise StockRecordError("could not be recorded: run 'pt grocy stock set 7 319' again")

    monkeypatch.setattr(grocy_cli, "_grocy_stock_service", lambda: FailingStock())
    assert cli_module.main(["grocy", "stock", "set", "7", "319"]) == 5
    assert "pt grocy stock set 7 319" in capsys.readouterr().err


def test_main_grocy_sync_prints_one_line_per_consumption(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    entries = [meal("e-1", date.today(), "a1", 9)]
    code, client, consumed = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "sync"], entries)
    assert code == 0
    assert client.writes == [("consume_stock", 7, {"amount": 9, "transaction_type": "consume", "spoiled": False})]
    assert consumed.entry_ids() == {"e-1"}
    assert capsys.readouterr().out.splitlines() == [
        "Taken off Grocy:",
        f"{date.today()}  product 7 'Sciroppo Zero': 9 g, 319 g left",
    ]


def test_main_grocy_sync_flags_the_grams_missing_from_grocy(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    entries = [meal("e-1", date.today(), "a1", 300), meal("e-2", date.today(), "a1", 40, meal_slot="snack")]
    code, _, _ = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "sync"], entries)
    assert code == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        f"{date.today()}  product 7 'Sciroppo Zero': 300 g, 28 g left",
        f"{date.today()}  product 7 'Sciroppo Zero': 40 g, 0 g left; only 28 g in Grocy, 12 g missing: recount it",
    ]


def test_main_grocy_sync_dry_run_writes_nothing_and_says_so(monkeypatch, capsys, tmp_path):
    from tests.test_grocy_stock import meal

    entries = [meal("e-1", date.today(), "a1", 9)]
    code, client, consumed = run_grocy_stock_cli(monkeypatch, tmp_path, ["grocy", "sync", "--dry-run"], entries)
    assert code == 0
    assert client.writes == []
    assert consumed.entry_ids() == set()
    assert capsys.readouterr().out.splitlines() == [
        "Dry run, nothing written. The sync would take off:",
        f"{date.today()}  product 7 'Sciroppo Zero': 9 g, 319 g left",
    ]


@pytest.mark.parametrize(
    "argv, message",
    [
        (["grocy", "sync"], "Nothing to take off: no new diary entry of a counted pantry product."),
        (["grocy", "sync", "--dry-run"], "Dry run, nothing written. Nothing to take off: no new diary entry of a counted pantry product."),
    ],
)
def test_main_grocy_sync_says_when_there_is_nothing_to_take_off(monkeypatch, capsys, tmp_path, argv, message):
    code, client, _ = run_grocy_stock_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes == []
    assert capsys.readouterr().out.strip() == message


def test_main_grocy_sync_exits_5_naming_the_recount_when_an_entry_cannot_be_recorded(monkeypatch, capsys):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.stock import SyncRecordError

    class FailingSync:
        def sync(self, today, dry_run=False):
            raise SyncRecordError("the next sync will take them off again: 'pt grocy stock set 7 <grams at home>'")

    monkeypatch.setattr(grocy_cli, "_grocy_stock_service", lambda: FailingSync())
    assert cli_module.main(["grocy", "sync"]) == 5
    assert "pt grocy stock set 7" in capsys.readouterr().err


GROCY_IMPORT_PANTRY = """
pantry:
  - name: Olio EVO
    yazio: "OLIO EVO (Olio)"
    yazio_id: o1
  - name: Sciroppo Zero Prozis
    yazio: "Zero Choco Caramel Syrup (Prozis)"
    yazio_id: s1
    stock:
      packages: 2
      package_g: 355
      counted: 2026-10-13
      use_by: 2027-03-01
  - name: Piselli
    yazio: "Piselli (Bonduelle)"
    yazio_id: p1
    stock:
      packages: 1
      package_g: 140
      counted: 2026-10-13
  - name: skyr
"""


def run_grocy_import_cli(monkeypatch, tmp_path, argv, pantry_text=GROCY_IMPORT_PANTRY):
    """Run ``grocy import`` on the real importer over the in-memory Grocy of the service tests,
    a plan_inputs.yaml in ``tmp_path`` and the 13-15 October breakfasts of today's diary."""
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.importer import PantryImporter
    from personal_trainer.grocy.repository import ConsumedRepository
    from personal_trainer.grocy.service import GrocyService
    from tests.test_grocy_service import SKYR, pantry
    from tests.test_grocy_stock import FakeDiary, meal

    today = date.today()
    entries = [meal(f"e-{n}", today - timedelta(days=n), "s1", 9) for n in range(3)]
    entries.append(meal("e-p", today, "p1", 140))
    path = tmp_path / "plan_inputs.yaml"
    path.write_text(pantry_text.replace("2026-10-13", (today - timedelta(days=2)).isoformat()), encoding="utf-8")
    client = pantry(products=[SKYR], userfields={8: {"always_home": "1"}})
    consumed = ConsumedRepository(tmp_path / "personal_trainer.db")
    importer = PantryImporter(client, GrocyService(client), consumed, lambda: FakeDiary(entries))
    monkeypatch.setattr(grocy_cli, "_grocy_importer", lambda: importer)
    monkeypatch.setattr(grocy_cli, "PLAN_INPUTS_PATH", path)
    return cli_module.main(argv), client, consumed


def test_main_grocy_import_prints_one_line_per_entry_and_a_count(monkeypatch, capsys, tmp_path):
    code, client, consumed = run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--location", "Dispensa"])
    assert code == 0
    assert [write[0] for write in client.writes].count("add_stock") == 1
    assert consumed.entry_ids() == {"e-0", "e-1", "e-2"}
    assert capsys.readouterr().out.splitlines() == [
        "Imported to Grocy, location 'Dispensa':",
        "created   product 9 'Olio EVO': always at home",
        "created   product 10 'Sciroppo Zero Prozis': 683 g, best before 2027-03-01, 3 diary entries recorded as counted",
        "empty     'Piselli': 0 g left, not imported",
        "existing  product 8 'skyr': already in Grocy, skipped",
        "4 pantry entries: 2 created, 0 stocked, 1 already in Grocy, 1 not imported (no grams left).",
    ]


def test_main_grocy_import_dry_run_writes_nothing_and_says_so(monkeypatch, capsys, tmp_path):
    argv = ["grocy", "import", "--dry-run", "--location", "Dispensa"]
    code, client, consumed = run_grocy_import_cli(monkeypatch, tmp_path, argv)
    assert code == 0
    assert client.writes == []
    assert consumed.entry_ids() == set()
    assert capsys.readouterr().out.splitlines()[:3] == [
        "Dry run, nothing written. The import would do, location 'Dispensa':",
        "created   'Olio EVO': always at home",
        "created   'Sciroppo Zero Prozis': 683 g, best before 2027-03-01, 3 diary entries recorded as counted",
    ]


def test_main_grocy_import_with_an_unknown_location_exits_2_without_writing(monkeypatch, capsys, tmp_path):
    code, client, _ = run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--location", "Cantina"])
    assert code == 2
    assert client.writes == []
    err = capsys.readouterr().err
    assert "Nothing imported" in err
    assert "location 'Cantina' not found in Grocy; existing: Dispensa, Fridge" in err


def test_main_grocy_import_with_an_invalid_pantry_exits_2_without_writing(monkeypatch, capsys, tmp_path):
    text = "pantry:\n  - name: Ceci\n    yazio: Ceci (Coop)\n"
    code, client, _ = run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--location", "Dispensa"], text)
    assert code == 2
    assert client.writes == []
    err = capsys.readouterr().err
    assert "Nothing imported" in err
    assert "pantry entry 1 'Ceci': yazio and yazio_id go together" in err


def test_main_grocy_import_requires_a_location(monkeypatch, tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        run_grocy_import_cli(monkeypatch, tmp_path, ["grocy", "import", "--dry-run"])
    assert exit_info.value.code == 2


def test_main_grocy_import_exits_5_naming_the_recount_when_the_entries_cannot_be_recorded(monkeypatch, capsys, tmp_path):
    import personal_trainer.cli as cli_module
    from personal_trainer.grocy.importer import ImportRecordError

    class FailingImporter:
        def import_pantry(self, entries, location, today, dry_run=False):
            raise ImportRecordError("could not be recorded: run 'pt grocy stock set 10 683', then the import again")

    path = tmp_path / "plan_inputs.yaml"
    path.write_text(GROCY_IMPORT_PANTRY, encoding="utf-8")
    monkeypatch.setattr(grocy_cli, "_grocy_importer", lambda: FailingImporter())
    monkeypatch.setattr(grocy_cli, "PLAN_INPUTS_PATH", path)
    assert cli_module.main(["grocy", "import", "--location", "Dispensa"]) == 5
    assert "pt grocy stock set 10 683" in capsys.readouterr().err


def test_main_grocy_import_exits_5_when_grocy_consumed_cannot_be_read(monkeypatch, capsys, tmp_path):
    import sqlite3

    import personal_trainer.cli as cli_module

    class UnreadableImporter:
        def import_pantry(self, entries, location, today, dry_run=False):
            raise sqlite3.DatabaseError("file is not a database")

    path = tmp_path / "plan_inputs.yaml"
    path.write_text(GROCY_IMPORT_PANTRY, encoding="utf-8")
    monkeypatch.setattr(grocy_cli, "_grocy_importer", lambda: UnreadableImporter())
    monkeypatch.setattr(grocy_cli, "PLAN_INPUTS_PATH", path)
    assert cli_module.main(["grocy", "import", "--dry-run", "--location", "Dispensa"]) == 5
    assert "Nothing imported, grocy_consumed could not be read: file is not a database" in capsys.readouterr().err
