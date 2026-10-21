import json
from datetime import date

import pytest

from personal_trainer.cli import build_parser


def test_parser_reads_catalog_sync():
    args = build_parser().parse_args(["catalog", "sync"])
    assert (args.command, args.catalog_command) == ("catalog", "sync")


def test_parser_reads_catalog_sync_prices_only_and_defaults_to_the_full_sync():
    assert build_parser().parse_args(["catalog", "sync", "--prices-only"]).prices_only is True
    assert build_parser().parse_args(["catalog", "sync"]).prices_only is False


def test_parser_reads_catalog_reparse():
    args = build_parser().parse_args(["catalog", "reparse"])
    assert (args.command, args.catalog_command) == ("catalog", "reparse")


class FakeCatalogueService:
    def __init__(self, error=None):
        self.error = error

    def sync(self, on_category=None):
        from datetime import datetime, timezone

        from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES
        from personal_trainer.easycoop.service import NutritionCoverage, SyncReport

        if self.error:
            raise self.error
        on_category(CATALOGUE_CATEGORIES[0], 623)
        return SyncReport(
            products=7950,
            listings=9565,
            synced_at=datetime(2026, 9, 26, 10, 30, tzinfo=timezone.utc),
            nutrition=NutritionCoverage(with_label=5800, parse_failures=120),
            attributes_missing=85,
        )

    def sync_prices(self, on_category=None):
        from datetime import datetime, timezone

        from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES
        from personal_trainer.easycoop.service import PriceSyncReport

        if self.error:
            raise self.error
        on_category(CATALOGUE_CATEGORIES[6], 3423)
        return PriceSyncReport(
            updated=7900, not_listed=50, not_stored=12, synced_at=datetime(2026, 10, 9, 10, 15, tzinfo=timezone.utc)
        )

    def reparse_nutrition(self):
        from personal_trainer.easycoop.service import NutritionCoverage

        return NutritionCoverage(with_label=5800, parse_failures=120)


def test_run_catalog_sync_prints_progress_and_report(capsys):
    from personal_trainer.cli.catalog import run_catalog

    assert run_catalog(build_parser().parse_args(["catalog", "sync"]), FakeCatalogueService()) == 0
    captured = capsys.readouterr()
    assert "Frutta e Verdura: 623 products" in captured.err
    assert "Catalogue synced: 7950 products read (9565 listings)" in captured.out
    assert "85 without attributes (the shop's server fails on them)" in captured.out
    assert "5800 with a nutrition label, 120 parse failures (kcal or protein missing)" in captured.out


def test_run_catalog_reparse_prints_the_nutrition_coverage(capsys):
    from personal_trainer.cli.catalog import run_catalog

    assert run_catalog(build_parser().parse_args(["catalog", "reparse"]), FakeCatalogueService()) == 0
    out = capsys.readouterr().out
    assert "5800 products with a nutrition label, 120 parse failures (kcal or protein missing)" in out


def test_run_catalog_sync_reports_an_incomplete_sync_and_keeps_the_old_copy(capsys):
    from personal_trainer.cli.catalog import run_catalog
    from personal_trainer.easycoop.service import CatalogueIncompleteError

    service = FakeCatalogueService(CatalogueIncompleteError("Dispensa: read 3375 of 3376 products declared by the API"))
    assert run_catalog(build_parser().parse_args(["catalog", "sync"]), service) == 5
    err = capsys.readouterr().err
    assert "Dispensa: read 3375 of 3376" in err
    assert "previous copy is unchanged" in err


def test_run_catalog_sync_prices_only_prints_progress_and_report(capsys):
    from personal_trainer.cli.catalog import run_catalog

    assert run_catalog(build_parser().parse_args(["catalog", "sync", "--prices-only"]), FakeCatalogueService()) == 0
    captured = capsys.readouterr()
    assert "Dispensa: 3423 products" in captured.err
    assert "Prices refreshed: 7900 products updated" in captured.out
    assert "50 no longer listed by the shop (old prices kept)" in captured.out
    assert "12 new on the shop (added by the next full sync)" in captured.out
    assert "at 2026-10-09 10:15." in captured.out


def test_run_catalog_sync_prices_only_reports_an_incomplete_sync_and_keeps_the_old_prices(capsys):
    from personal_trainer.cli.catalog import run_catalog
    from personal_trainer.easycoop.service import CatalogueIncompleteError

    service = FakeCatalogueService(CatalogueIncompleteError("Dispensa: read 3422 of 3423 products declared by the API"))
    assert run_catalog(build_parser().parse_args(["catalog", "sync", "--prices-only"]), service) == 5
    err = capsys.readouterr().err
    assert "Price sync aborted, the previous prices are unchanged. Dispensa: read 3422 of 3423" in err


def test_run_catalog_sync_prices_only_asks_for_a_full_sync_first(capsys):
    from personal_trainer.cli.catalog import run_catalog
    from personal_trainer.easycoop.service import CatalogueNotSyncedError

    service = FakeCatalogueService(CatalogueNotSyncedError("The local catalogue is empty: run 'catalog sync' first."))
    assert run_catalog(build_parser().parse_args(["catalog", "sync", "--prices-only"]), service) == 1
    assert "run 'catalog sync' first" in capsys.readouterr().err


def test_parser_reads_catalog_search_filters_and_sort():
    args = build_parser().parse_args([
        "catalog", "search", "yogurt greco", "--category", "Latte, Latticini, Uova",
        "--min-protein", "10", "--max-fat", "3", "--max-sugars", "5", "--sort", "protein-per-euro",
        "--include-out-of-stock", "--json",
    ])
    assert (args.catalog_command, args.text, args.category, args.sort, args.include_out_of_stock, args.json) == (
        "search", "yogurt greco", "Latte, Latticini, Uova", "protein-per-euro", True, True
    )
    assert (args.min_protein_g, args.max_fat_g, args.max_sugars_g, args.max_kcal) == (10, 3, 5, None)


class FakeSearchService:
    def __init__(self, synced=True):
        self.synced = synced
        self.queries = []

    def search(self, query):
        from datetime import datetime, timezone

        from personal_trainer.easycoop.service import SearchResult, SearchRow

        self.queries.append(query)
        rows = [SearchRow(
            sku="7207113", name="Zymil Yogurt Alla Greca Zero Grassi 150 G", brand="Parmalat (ZYMIL)", price=1.29,
            price_per_unit=8.6,
            unit="KG", promo_price=0.99, promo_price_per_unit=6.6, promo_to=date(2026, 10, 7), kcal=57.0,
            protein_g=10.0, carbs_g=4.0, sugars_g=4.0, fat_g=0.0, saturated_fat_g=0.0, fibre_g=0.0, salt_g=0.1,
            protein_per_euro=11.6, stock_status="IN_STOCK",
        ), SearchRow(
            sku="7896162", name="Yogurt Greco Magro 0% Grassi Bianco 150 G", brand="Coop (FIOR FIORE)", price=1.53,
            price_per_unit=10.2, unit="KG", promo_price=None, promo_price_per_unit=None, promo_to=None, kcal=55.0,
            protein_g=10.0, carbs_g=3.5, sugars_g=3.5, fat_g=0.0, saturated_fat_g=0.0, fibre_g=None, salt_g=0.1,
            protein_per_euro=9.8, stock_status="IN_STOCK",
        )]
        synced_at = datetime(2026, 9, 25, 21, 0, tzinfo=timezone.utc) if self.synced else None
        prices_synced_at = datetime(2026, 10, 9, 10, 15, tzinfo=timezone.utc) if self.synced else None
        excluded = 12 if query.minimums or query.maximums else None
        return SearchResult(
            rows=rows if self.synced else [],
            excluded_without_nutrition=excluded,
            synced_at=synced_at,
            prices_synced_at=prices_synced_at,
        )


def _search(argv, service):
    from personal_trainer.cli.catalog import run_catalog

    return run_catalog(build_parser().parse_args(["catalog", "search", *argv]), service)


def test_run_catalog_search_builds_the_query_from_the_options(capsys):
    from personal_trainer.easycoop.models import CATALOGUE_CATEGORIES

    service = FakeSearchService()
    assert _search(["greco", "--category", "latte, latticini, uova", "--min-protein", "10", "--max-fat", "3"], service) == 0

    [query] = service.queries
    assert query.text == "greco"
    assert query.category == next(c for c in CATALOGUE_CATEGORIES if c.name == "Latte, Latticini, Uova")
    assert (dict(query.minimums), dict(query.maximums)) == ({"protein_g": 10}, {"fat_g": 3})
    assert (query.sort, query.include_out_of_stock) == ("price", False)


def test_run_catalog_search_prints_the_sync_date_the_table_and_the_excluded_count(capsys):
    assert _search(["--min-protein", "10"], FakeSearchService()) == 0

    out = capsys.readouterr().out
    assert "Catalogue of the last full sync, 2026-09-25 21:00; prices as of 2026-10-09 10:15." in out
    assert "Zymil Yogurt Alla Greca Zero Grassi 150 G" in out
    assert "2026-10-07" in out
    assert "2 products found; 12 excluded because a filtered nutrient value is missing." in out


def test_run_catalog_search_without_nutrient_filters_does_not_mention_exclusions(capsys):
    assert _search([], FakeSearchService()) == 0

    out = capsys.readouterr().out
    assert "2 products found." in out
    assert "excluded" not in out


def test_run_catalog_search_prints_json_with_the_sync_date_and_the_excluded_count(capsys):
    import json

    assert _search(["--max-kcal", "100", "--json"], FakeSearchService()) == 0

    data = json.loads(capsys.readouterr().out)
    assert data["synced_at"] == "2026-09-25T21:00:00+00:00"
    assert data["prices_synced_at"] == "2026-10-09T10:15:00+00:00"
    assert data["excluded_without_nutrition"] == 12
    assert data["products"][0]["sku"] == "7207113"
    assert data["products"][0]["promo_to"] == "2026-10-07"


def test_run_catalog_search_rejects_an_unknown_category(capsys):
    service = FakeSearchService()
    assert _search(["--category", "Enoteca e birreria"], service) == 2

    err = capsys.readouterr().err
    assert "Unknown category 'Enoteca e birreria'" in err
    assert "Sport & Proteico" in err
    assert service.queries == []


def test_run_catalog_search_asks_for_a_sync_when_the_catalogue_is_empty(capsys):
    assert _search([], FakeSearchService(synced=False)) == 1

    assert "catalog sync" in capsys.readouterr().err


def _table(out):
    """Header and rows of the table in a search printout, each split on runs of 2+ spaces."""
    import re

    lines = out.splitlines()
    start = 1  # the first line dates the catalogue
    table = [line for line in lines[start:-1] if not set(line) <= {"-", " "}]
    return [re.split(r"\s{2,}", line.strip()) for line in table]


def test_run_catalog_search_prints_a_compact_table_by_default(capsys):
    assert _search(["yogurt greco"], FakeSearchService()) == 0

    header, zymil, coop = _table(capsys.readouterr().out)
    assert header == ["sku", "name", "brand", "price", "per_unit", "promo", "stock", "kcal", "protein_g", "carbs_g", "fat_g"]
    assert zymil == [
        "7207113", "Zymil Yogurt Alla Greca Zero Grassi 150 G", "Parmalat (ZYMIL)", "1.29", "8.6/KG",
        "0.99 to 2026-10-07", "IN_STOCK", "57.0", "10.0", "4.0", "0.0",
    ]
    assert coop[3:6] == ["1.53", "10.2/KG", "-"]


def test_run_catalog_search_wide_prints_every_field_of_the_rows(capsys):
    assert _search(["--wide"], FakeSearchService()) == 0

    header = _table(capsys.readouterr().out)[0]
    assert header[:4] == ["sku", "name", "brand", "price"]
    assert {"promo_price_per_unit", "sugars_g", "saturated_fat_g", "fibre_g", "salt_g", "protein_per_euro"} <= set(header)


def test_run_catalog_search_limit_keeps_the_first_rows_and_says_how_many_were_found(capsys):
    assert _search(["--limit", "1"], FakeSearchService()) == 0

    out = capsys.readouterr().out
    assert [row[0] for row in _table(out)[1:]] == ["7207113"]
    assert "2 products found, first 1 shown." in out


def test_run_catalog_search_limit_applies_to_json_too(capsys):
    assert _search(["--limit", "1", "--json"], FakeSearchService()) == 0

    assert [row["sku"] for row in json.loads(capsys.readouterr().out)["products"]] == ["7207113"]


def test_run_catalog_search_json_rows_carry_the_brand(capsys):
    assert _search(["--json"], FakeSearchService()) == 0

    assert json.loads(capsys.readouterr().out)["products"][1]["brand"] == "Coop (FIOR FIORE)"


def test_run_catalog_search_passes_the_ingredient_and_manufacturer_filters(capsys):
    service = FakeSearchService()
    assert _search(["--ingredient", "olio di palma", "--manufacturer", "coop"], service) == 0

    [query] = service.queries
    assert (query.ingredient, query.manufacturer) == ("olio di palma", "coop")


def test_parser_rejects_a_limit_below_one():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["catalog", "search", "--limit", "0"])


class FakeShowService:
    """The local catalogue holds ZYMIL (promo until 2026-10-07) and an out-of-stock skyr; today is 2026-10-01."""

    def __init__(self, synced=True):
        from datetime import datetime, timezone

        from tests.test_easycoop_repository import product

        self.zymil = product()
        self.skyr = product(sku="1000052", name="Skyr Bianco 450 G", ean="8000000000002", stock_status="OUT_OF_STOCK",
                            special_price=None, special_from=None, special_to=None)
        self.products = [self.zymil, self.skyr] if synced else []
        self.times = (
            (datetime(2026, 9, 25, 21, 0, tzinfo=timezone.utc), datetime(2026, 10, 9, 10, 15, tzinfo=timezone.utc))
            if synced else (None, None)
        )

    def find_by_skus(self, skus):
        return sorted((p for p in self.products if p.sku in set(skus)), key=lambda p: p.sku)

    def find_by_ean(self, ean):
        return [p for p in self.products if p.ean == ean]

    def promo_running(self, product):
        return product.promo_runs_on(date(2026, 10, 1))

    def sync_times(self):
        return self.times


def _show(argv, service):
    from personal_trainer.cli.catalog import run_catalog

    return run_catalog(build_parser().parse_args(["catalog", "show", *argv]), service)


def test_run_catalog_show_prints_every_field_of_each_product(capsys):
    assert _show(["7207113", "1000052"], FakeShowService()) == 0

    out = capsys.readouterr().out
    first, zymil, skyr = out.split("\n\n")
    assert first == "Catalogue of the last full sync, 2026-09-25 21:00; prices as of 2026-10-09 10:15."
    fields = dict(line.split(None, 1) for line in zymil.splitlines())
    assert fields["sku"] == "7207113"
    assert fields["ean"] == "8000000000001"
    assert fields["manufacturer"] == "Parmalat"
    assert fields["variable_weight"] == "False"
    assert fields["ingredients"] == "Latte scremato"
    assert (fields["special_price"], fields["special_to"], fields["promo_running"]) == ("0.99", "2026-10-07", "True")
    assert (fields["kcal"], fields["protein_g"]) == ("-", "10.0")
    assert fields["categories"] == "Latte, Latticini, Uova; Sport & Proteico"
    assert "nutrition_raw" not in fields
    assert skyr.splitlines()[0].split() == ["sku", "1000052"]


def test_run_catalog_show_json_holds_the_whole_row_and_whether_the_promo_runs(capsys):
    assert _show(["1000052", "--json"], FakeShowService()) == 0

    data = json.loads(capsys.readouterr().out)
    assert (data["synced_at"], data["prices_synced_at"]) == ("2026-09-25T21:00:00+00:00", "2026-10-09T10:15:00+00:00")
    [skyr] = data["products"]
    assert (skyr["sku"], skyr["stock_status"], skyr["promo_running"]) == ("1000052", "OUT_OF_STOCK", False)
    assert skyr["nutrition_raw"] == '{"per 100 g":[{"Proteine":"10 g"}]}'
    assert skyr["nutrition"]["protein_g"] == 10.0
    assert skyr["categories"][0] == {"uid": "MTkyMDI=", "name": "Latte, Latticini, Uova"}


def test_run_catalog_show_finds_products_by_ean(capsys):
    assert _show(["--ean", "8000000000002", "--json"], FakeShowService()) == 0

    assert [p["sku"] for p in json.loads(capsys.readouterr().out)["products"]] == ["1000052"]


def test_run_catalog_show_exits_2_naming_every_sku_not_in_the_catalogue(capsys):
    assert _show(["7207113", "999", "998"], FakeShowService()) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "sku 999 not in the local catalogue" in captured.err
    assert "sku 998 not in the local catalogue" in captured.err


def test_run_catalog_show_exits_2_on_an_ean_no_product_has(capsys):
    assert _show(["--ean", "8000000000009"], FakeShowService()) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "EAN 8000000000009 not in the local catalogue" in captured.err


def test_run_catalog_show_asks_for_a_sync_when_the_catalogue_is_empty(capsys):
    assert _show(["7207113"], FakeShowService(synced=False)) == 1

    assert "catalog sync" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [[], ["7207113", "--ean", "8000000000001"]])
def test_parser_wants_either_skus_or_one_ean(argv):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["catalog", "show", *argv])
