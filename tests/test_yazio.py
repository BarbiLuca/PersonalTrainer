from datetime import date

import pytest

from personal_trainer.config import YazioSearchSettings, YazioSettings
from personal_trainer.yazio.client import BASE_URL, YazioAuthError, YazioClient, YazioNotFoundError
from personal_trainer.yazio.models import (
    DailyGoals,
    DailyIntake,
    Ingredient,
    NutrientValues,
    ProductCandidate,
    ProductDetail,
    Serving,
)
from personal_trainer.yazio.service import YazioService

SETTINGS = YazioSettings(login="me@example.com", password="pw")


class FakeResponse:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, script):
        self.headers, self.script, self.calls = {}, script, []

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url, data))
        return self.script(url, data)

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        return self.script(url, params)


def make_client(script):
    http = FakeHttp(script)
    return YazioClient(SETTINGS, http_factory=lambda: http), http


def test_login_uses_password_grant_and_sets_bearer():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "tok"}))
    client.login()
    assert http.headers["Authorization"] == "Bearer tok"
    posted = http.calls[0][2]
    assert (posted["grant_type"], posted["username"], posted["password"]) == ("password", "me@example.com", "pw")


def test_login_rejected_raises_auth_error():
    client, _ = make_client(lambda url, body: FakeResponse({"error": "invalid_grant"}, status=400))
    with pytest.raises(YazioAuthError):
        client.login()


def test_endpoint_before_login_raises():
    client, _ = make_client(lambda url, body: FakeResponse([]))
    with pytest.raises(YazioAuthError):
        client.get_nutrients_daily(date(2026, 9, 1), date(2026, 9, 2))


def test_nutrients_daily_passes_iso_range():
    def script(url, body):
        return FakeResponse({"access_token": "t"} if url.endswith("/oauth/token") else [])

    client, http = make_client(script)
    client.login()
    client.get_nutrients_daily(date(2026, 9, 1), date(2026, 9, 7))
    assert http.calls[1] == ("GET", f"{BASE_URL}/user/consumed-items/nutrients-daily", {"start": "2026-09-01", "end": "2026-09-07"})


class FakeClient:
    def __init__(self, rows):
        self.rows = rows

    def get_nutrients_daily(self, start, end):
        return self.rows


def test_service_parses_rounds_and_sorts():
    rows = [
        {"date": "2026-09-15", "energy": 2100.4, "carb": 220.2, "protein": 150.6, "fat": 70.1, "energy_goal": 2000},
        {"date": "2026-09-14", "energy": 1850.6, "carb": 180.4, "protein": 160.7, "fat": 50.2, "energy_goal": 2000},
    ]
    result = YazioService(FakeClient(rows)).daily_intake(date(2026, 9, 14), date(2026, 9, 15))
    assert result == [
        DailyIntake(date(2026, 9, 14), 1851, 161, 180, 50, 2000),
        DailyIntake(date(2026, 9, 15), 2100, 151, 220, 70, 2000),
    ]


def test_service_rejects_inverted_range():
    with pytest.raises(ValueError):
        YazioService(FakeClient([])).daily_intake(date(2026, 9, 2), date(2026, 9, 1))


def test_add_simple_product_posts_quick_entry_shape():
    def script(url, body):
        return FakeResponse({"access_token": "t"} if url.endswith("/oauth/token") else {})

    client, http = make_client(script)
    http.request = lambda method, url, json=None, timeout=None: (http.calls.append((method, url, json)), FakeResponse({}))[1]
    client.login()
    from datetime import datetime

    entry_id = client.add_simple_product(datetime(2026, 9, 5, 20, 0), "dinner", "Cena stimata", {"energy.energy": 900, "nutrient.protein": 60})
    method, url, payload = http.calls[-1]
    assert (method, url) == ("POST", f"{BASE_URL}/user/consumed-items")
    assert payload["products"] == [] and payload["recipe_portions"] == []
    entry = payload["simple_products"][0]
    assert entry["id"] == entry_id and len(entry_id) == 36
    assert (entry["date"], entry["daytime"], entry["type"], entry["name"]) == ("2026-09-05 20:00:00", "dinner", "simple_product", "Cena stimata")
    assert entry["nutrients"] == {"energy.energy": 900, "nutrient.protein": 60}
    assert entry["is_ai_generated"] is False


def posting_client():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.request = lambda method, url, json=None, timeout=None: (http.calls.append((method, url, json)), FakeResponse({}))[1]
    client.login()
    return client, http


def test_add_product_posts_amount_in_base_unit():
    from datetime import datetime

    client, http = posting_client()
    entry_id = client.add_product(datetime(2026, 9, 25, 13, 0), "lunch", "rice", 80)
    method, url, payload = http.calls[-1]
    assert (method, url) == ("POST", f"{BASE_URL}/user/consumed-items")
    assert payload["recipe_portions"] == [] and payload["simple_products"] == []
    assert payload["products"] == [{
        "id": entry_id, "date": "2026-09-25 13:00:00", "daytime": "lunch", "type": "product",
        "product_id": "rice", "amount": 80, "serving": None, "serving_quantity": None,
    }]


def test_add_product_keeps_serving_when_given():
    from datetime import datetime

    client, http = posting_client()
    client.add_product(datetime(2026, 9, 25, 9, 0), "breakfast", "omega", 2, serving="each", serving_quantity=2)
    entry = http.calls[-1][2]["products"][0]
    assert (entry["serving"], entry["serving_quantity"]) == ("each", 2)


def test_add_product_rejects_serving_without_quantity():
    from datetime import datetime

    client, _ = posting_client()
    with pytest.raises(ValueError):
        client.add_product(datetime(2026, 9, 25, 9, 0), "breakfast", "omega", 2, serving="each")


def test_add_recipe_portion_posts_portion_count():
    from datetime import datetime

    client, http = posting_client()
    entry_id = client.add_recipe_portion(datetime(2026, 9, 25, 17, 0), "snack", "cake", 10)
    payload = http.calls[-1][2]
    assert payload["products"] == [] and payload["simple_products"] == []
    assert payload["recipe_portions"] == [{
        "id": entry_id, "date": "2026-09-25 17:00:00", "daytime": "snack", "type": "recipe_portion",
        "recipe_id": "cake", "portion_count": 10,
    }]


def test_delete_consumed_items_sends_id_list():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.request = lambda method, url, json=None, timeout=None: (http.calls.append((method, url, json)), FakeResponse({}))[1]
    client.login()
    client.delete_consumed_items(["abc"])
    assert http.calls[-1] == ("DELETE", f"{BASE_URL}/user/consumed-items", ["abc"])


class RecordingClient:
    def __init__(self):
        self.entries = []

    def add_simple_product(self, moment, daytime, name, nutrients):
        self.entries.append((moment, daytime, name, nutrients))
        return "id-1"


def test_log_quick_entry_maps_meal_time_and_optional_macros():
    from datetime import datetime

    client = RecordingClient()
    entry_id = YazioService(client).log_quick_entry(date(2026, 9, 5), "dinner", "Cena stimata", 900, protein_g=60)
    assert entry_id == "id-1"
    assert client.entries == [(datetime(2026, 9, 5, 20, 0), "dinner", "Cena stimata", {"energy.energy": 900, "nutrient.protein": 60})]


def test_log_quick_entry_rejects_bad_meal_or_kcal():
    service = YazioService(RecordingClient())
    with pytest.raises(ValueError):
        service.log_quick_entry(date(2026, 9, 5), "brunch", "x", 500)
    with pytest.raises(ValueError):
        service.log_quick_entry(date(2026, 9, 5), "dinner", "x", 0)


def test_get_goals_passes_iso_date():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.get = lambda url, params=None, timeout=None: (http.calls.append((url, params)), FakeResponse({"energy.energy": 2000.0}))[1]
    client.login()
    assert client.get_goals(date(2026, 9, 22)) == {"energy.energy": 2000.0}
    assert http.calls[-1] == (f"{BASE_URL}/user/goals", {"date": "2026-09-22"})


def test_update_goals_patches_given_keys_only():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.request = lambda method, url, json=None, timeout=None: (http.calls.append((method, url, json)), FakeResponse({}))[1]
    client.login()
    client.update_goals(date(2026, 9, 22), {"energy.energy": 1900})
    assert http.calls[-1] == ("PATCH", f"{BASE_URL}/user/goals", {"date": "2026-09-22", "goals": {"energy.energy": 1900}})


def test_update_goals_rejects_empty_or_unknown_keys():
    client, _ = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    client.login()
    with pytest.raises(ValueError):
        client.update_goals(date(2026, 9, 22), {})
    with pytest.raises(ValueError):
        client.update_goals(date(2026, 9, 22), {"calories": 1900})


class GoalsClient:
    def __init__(self, goals):
        self.goals, self.days, self.updates = goals, [], []

    def get_goals(self, day):
        self.days.append(day)
        return self.goals

    def update_goals(self, day, goals):
        self.updates.append((day, goals))


def test_set_goals_writes_only_kcal_and_the_three_macros_from_the_day():
    client = GoalsClient({})
    YazioService(client).set_goals(DailyGoals(date(2026, 10, 27), kcal=1968, protein_g=161, carb_g=215, fat_g=66))
    # Exactly these four keys: weight, steps and water stay as they are in the app.
    assert client.updates == [(
        date(2026, 10, 27),
        {"energy.energy": 1968, "nutrient.protein": 161, "nutrient.carb": 215, "nutrient.fat": 66},
    )]


def test_set_goals_rejects_a_goal_without_value_and_writes_nothing():
    client = GoalsClient({})
    with pytest.raises(ValueError, match="nutrient.fat"):
        YazioService(client).set_goals(DailyGoals(date(2026, 10, 27), 1968, 161, 215, None))
    assert client.updates == []


def test_daily_goals_reads_the_day_and_the_four_yazio_keys():
    client = GoalsClient({
        "energy.energy": 1850.0, "nutrient.protein": 170.4, "nutrient.carb": 165.6, "nutrient.fat": 55.0,
        "bodyvalue.weight": 85.0, "activity.step": 10000, "water": 2000,
    })
    goals = YazioService(client).daily_goals(date(2026, 10, 9))
    assert client.days == [date(2026, 10, 9)]
    assert goals == DailyGoals(date(2026, 10, 9), 1850, 170, 166, 55)


def test_daily_goals_leaves_a_missing_goal_empty():
    goals = YazioService(GoalsClient({"energy.energy": 1850.0})).daily_goals(date(2026, 10, 9))
    assert goals == DailyGoals(date(2026, 10, 9), 1850, None, None, None)


def logged_in_client():
    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    http.get = lambda url, params=None, timeout=None: (http.calls.append((url, params)), FakeResponse({}))[1]
    client.login()
    return client, http


def test_get_consumed_items_passes_iso_date():
    client, http = logged_in_client()
    client.get_consumed_items(date(2026, 9, 23))
    assert http.calls[-1] == (f"{BASE_URL}/user/consumed-items", {"date": "2026-09-23"})


def test_get_product_and_recipe_use_id_in_path():
    client, http = logged_in_client()
    client.get_product("p-1")
    assert http.calls[-1] == (f"{BASE_URL}/products/p-1", {})
    client.get_recipe("r-1")
    assert http.calls[-1] == (f"{BASE_URL}/recipes/r-1", {})


def test_search_products_passes_query_sex_countries_and_locales():
    client, http = logged_in_client()
    client.search_products("zucchine", "male", "IT", "it_IT")
    assert http.calls[-1] == (
        f"{BASE_URL}/products/search",
        {"query": "zucchine", "sex": "male", "countries": "IT", "locales": "it_IT"},
    )


def test_search_products_leaves_out_locales_when_not_given():
    client, http = logged_in_client()
    client.search_products("zucchine", "female", "IT")
    assert http.calls[-1] == (f"{BASE_URL}/products/search", {"query": "zucchine", "sex": "female", "countries": "IT"})


SEARCH_SETTINGS = YazioSearchSettings(sex="male", countries="IT", locales="it_IT")
# Shape of the live API rows on 2026-10-18: nutrients per base unit, ``producer`` may be null.
# RAW_ZUCCHINE is a real row; RAW_SKYR_DRINK is made up, to cover a branded product in ml.
RAW_ZUCCHINE = {
    "score": 94.5, "name": "Zucchine crude", "product_id": "9d64035c-becf-11e6-920c-e0071b8a8723",
    "serving": "whole.regular", "serving_quantity": 1, "amount": 260, "base_unit": "g", "producer": None,
    "is_verified": True, "countries": [], "language": "it",
    "nutrients": {"energy.energy": 0.17, "nutrient.carb": 0.0311, "nutrient.fat": 0.0032, "nutrient.protein": 0.0121},
}
RAW_SKYR_DRINK = {
    "score": 60.2, "name": "Skyr Drink Vanille", "product_id": "0b6c1f7e-3d1a-4e8b-9c2f-5a7d8e9f0a1b",
    "serving": "bottle", "serving_quantity": 1, "amount": 350, "base_unit": "ml", "producer": "Arla",
    "is_verified": False, "countries": [], "language": "de",
    "nutrients": {"energy.energy": 0.62, "nutrient.carb": 0.081, "nutrient.fat": 0.002, "nutrient.protein": 0.068},
}


class SearchClient:
    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def search_products(self, query, sex, countries, locales=None):
        self.calls.append((query, sex, countries, locales))
        return self.rows


def test_search_products_maps_candidates_per_100_base_units_in_yazio_order():
    client = SearchClient([RAW_ZUCCHINE, RAW_SKYR_DRINK])
    candidates = YazioService(client).search_products(" zucchine ", SEARCH_SETTINGS)
    assert client.calls == [("zucchine", "male", "IT", "it_IT")]
    assert candidates == [
        ProductCandidate(
            name="Zucchine crude", brand=None, product_id="9d64035c-becf-11e6-920c-e0071b8a8723", language="it",
            verified=True, base_unit="g", kcal=17, protein_g=1.2, carb_g=3.1, fat_g=0.3,
        ),
        ProductCandidate(
            name="Skyr Drink Vanille", brand="Arla", product_id="0b6c1f7e-3d1a-4e8b-9c2f-5a7d8e9f0a1b", language="de",
            verified=False, base_unit="ml", kcal=62, protein_g=6.8, carb_g=8.1, fat_g=0.2,
        ),
    ]


def test_search_products_returns_an_empty_list_when_nothing_matches():
    assert YazioService(SearchClient([])).search_products("xyzzy", SEARCH_SETTINGS) == []


@pytest.mark.parametrize("query", ["", "   "])
def test_search_products_rejects_a_blank_query_without_calling_yazio(query):
    client = SearchClient([RAW_ZUCCHINE])
    with pytest.raises(ValueError, match="query"):
        YazioService(client).search_products(query, SEARCH_SETTINGS)
    assert client.calls == []


CHICKPEAS_EAN = "8001120722416"
# The live search for that EAN on 2026-10-17 returned one row, "ceci" by Coop; its detail
# carries the EAN in ``eans``.
RAW_CHICKPEAS = {
    "score": 100.0, "name": "ceci", "product_id": "c9119336-c651-42ef-8b01-1ca31e103341", "base_unit": "g",
    "producer": "Coop", "is_verified": False, "countries": ["IT"], "language": "it",
    "nutrients": {"energy.energy": 1.19, "nutrient.carb": 0.161, "nutrient.fat": 0.021, "nutrient.protein": 0.068},
}


class EanSearchClient(SearchClient):
    """A search that also serves product details, with the ``eans`` given per product id."""

    def __init__(self, rows, eans):
        super().__init__(rows)
        self.eans, self.details = eans, []

    def get_product(self, product_id):
        self.details.append(product_id)
        if product_id not in self.eans:
            raise YazioNotFoundError(f"product {product_id} not found (HTTP 404)")
        return {"name": "detail", "eans": self.eans[product_id]}


def test_find_product_by_ean_accepts_a_result_whose_detail_has_the_ean():
    client = EanSearchClient([RAW_CHICKPEAS], {RAW_CHICKPEAS["product_id"]: [CHICKPEAS_EAN]})
    found = YazioService(client).find_product_by_ean(CHICKPEAS_EAN, SEARCH_SETTINGS)
    assert client.calls == [(CHICKPEAS_EAN, "male", "IT", "it_IT")]
    assert (found.name, found.brand, found.product_id) == ("ceci", "Coop", "c9119336-c651-42ef-8b01-1ca31e103341")


def test_find_product_by_ean_skips_results_without_the_ean_and_takes_the_first_with_it():
    # The live search for 8024241002618 returned two products, both with that EAN: YAZIO order wins.
    other = {**RAW_ZUCCHINE, "product_id": "other"}
    second = {**RAW_CHICKPEAS, "product_id": "second"}
    eans = {"other": ["8000000000001"], RAW_CHICKPEAS["product_id"]: [CHICKPEAS_EAN], "second": [CHICKPEAS_EAN]}
    client = EanSearchClient([other, RAW_CHICKPEAS, second], eans)
    found = YazioService(client).find_product_by_ean(CHICKPEAS_EAN, SEARCH_SETTINGS)
    assert found.product_id == RAW_CHICKPEAS["product_id"]
    assert client.details == ["other", RAW_CHICKPEAS["product_id"]]


@pytest.mark.parametrize("eans", [["8000000000001"], [], None])
def test_find_product_by_ean_is_none_when_no_result_has_the_ean(eans):
    client = EanSearchClient([RAW_CHICKPEAS], {RAW_CHICKPEAS["product_id"]: eans})
    assert YazioService(client).find_product_by_ean(CHICKPEAS_EAN, SEARCH_SETTINGS) is None


def test_find_product_by_ean_skips_a_result_whose_detail_is_gone():
    gone = {**RAW_CHICKPEAS, "product_id": "gone"}
    client = EanSearchClient([gone, RAW_CHICKPEAS], {RAW_CHICKPEAS["product_id"]: [CHICKPEAS_EAN]})
    assert YazioService(client).find_product_by_ean(CHICKPEAS_EAN, SEARCH_SETTINGS).product_id == RAW_CHICKPEAS["product_id"]


def test_find_product_by_ean_is_none_when_the_search_finds_nothing():
    assert YazioService(EanSearchClient([], {})).find_product_by_ean(CHICKPEAS_EAN, SEARCH_SETTINGS) is None


# Shapes as returned by the live API on 2026-09-23: product nutrients are per base
# unit (gram), recipe nutrients per portion, quick entries carry absolute values.
CHICKEN = {"name": "Petto di pollo crudo", "base_unit": "g", "nutrients": {"energy.energy": 1.0, "nutrient.protein": 0.233, "nutrient.fat": 0.008, "nutrient.carb": 0.0}}
PECAN = {"name": "Noci pecan", "base_unit": "g", "nutrients": {"energy.energy": 7.3, "nutrient.protein": 0.1, "nutrient.fat": 0.72, "nutrient.carb": 0.04}}
CAKE = {
    "name": "Torta di mele",
    "portion_count": 121,
    "nutrients": {"energy.energy": 14.0, "nutrient.protein": 0.8, "nutrient.carb": 3.0, "nutrient.fat": 0.1},
    "servings": [{"name": n, "amount": a, "base_unit": "g"} for n, a in (("Farina", 300.0), ("Mele", 600.0), ("Uova", 250.0), ("Zucchero", 150.0), ("Latte", 50.0))],
}


class DiaryClient:
    def __init__(self, diaries):
        self.diaries, self.product_calls = diaries, []

    def get_consumed_items(self, day):
        return self.diaries.get(day, {"products": [], "recipe_portions": [], "simple_products": []})

    def get_product(self, product_id):
        self.product_calls.append(product_id)
        return {"chicken": CHICKEN, "pecan": PECAN}[product_id]

    def get_recipe(self, recipe_id):
        return CAKE


def product(product_id, daytime, amount, logged_at="2026-09-23 07:00:00"):
    return {"id": f"e-{product_id}-{amount}", "date": logged_at, "daytime": daytime, "type": "product", "product_id": product_id, "amount": amount}


def test_meal_entries_scales_products_recipes_and_quick_entries():
    from personal_trainer.yazio.models import MealEntry

    diary = {
        "products": [product("chicken", "dinner", 450)],
        "recipe_portions": [{"id": "e-r", "date": "2026-09-23 06:55:48", "daytime": "breakfast", "type": "recipe_portion", "recipe_id": "cake", "portion_count": 14.7}],
        "simple_products": [{"id": "e-s", "date": "2026-09-23 13:00:00", "daytime": "lunch", "type": "simple_product", "name": "Pasto non registrato (stima)", "nutrients": {"energy.energy": 650, "nutrient.protein": 60}}],
    }
    day = date(2026, 9, 23)
    result = YazioService(DiaryClient({day: diary})).meal_entries(day, day)
    # The cake is a recipe shown in grams like a product: only kind tells them apart.
    assert result == [
        MealEntry(day, "breakfast", "Torta di mele", 147, "g", 206, 12, 44, 1, None, None, None, None, "e-r", "cake", "recipe"),
        MealEntry(day, "lunch", "Pasto non registrato (stima)", None, None, 650, 60, 0, 0, None, None, None, None, "e-s", None, "quick"),
        MealEntry(day, "dinner", "Petto di pollo crudo", 450, "g", 450, 105, 0, 4, None, None, None, None, "e-chicken-450", "chicken", "product"),
    ]


def detail(entry):
    return (entry.fibre_g, entry.sugars_g, entry.saturated_fat_g, entry.salt_g)


def test_meal_entries_scales_product_detail_nutrients_and_leaves_missing_ones_null():
    # No fibre key: YAZIO has no value for it, unlike the sugar it reports as a real zero.
    salmon = {"name": "Salmone affumicato", "base_unit": "g", "nutrients": {"energy.energy": 1.8, "nutrient.sugar": 0.0, "nutrient.saturated": 0.0024, "nutrient.salt": 0.0312}}
    client = DiaryClient({})
    client.get_product = lambda product_id: salmon
    day = date(2026, 10, 5)
    client.diaries[day] = {"products": [product("salmon", "dinner", 45)], "recipe_portions": [], "simple_products": []}
    [entry] = YazioService(client).meal_entries(day, day)
    assert detail(entry) == (None, 0.0, 0.1, 1.4)


def test_meal_entries_scales_recipe_detail_nutrients_per_portion_eaten():
    cake = {**CAKE, "nutrients": {**CAKE["nutrients"], "nutrient.dietaryfiber": 0.12, "nutrient.sugar": 1.04, "nutrient.saturated": 0.03, "nutrient.salt": 0.006}}
    day = date(2026, 9, 24)
    [entry] = YazioService(RecipeClient(recipe_diary("cake", 14.7), cake)).meal_entries(day, day)
    assert detail(entry) == (1.8, 15.3, 0.4, 0.1)


def test_meal_entries_leaves_detail_nutrients_null_for_quick_entries():
    quick = {"id": "e-s", "date": "2026-10-05 13:00:00", "daytime": "lunch", "type": "simple_product", "name": "Pasto non registrato (stima)", "nutrients": {"energy.energy": 650, "nutrient.dietaryfiber": 8, "nutrient.salt": 3}}
    day = date(2026, 10, 5)
    [entry] = YazioService(DiaryClient({day: {"products": [], "recipe_portions": [], "simple_products": [quick]}})).meal_entries(day, day)
    assert detail(entry) == (None, None, None, None)


def test_meal_entries_orders_by_meal_slot_not_logging_time_and_fetches_each_product_once():
    # Dinner logged at 07:00 in the morning must still come after the snack.
    diary = {
        "products": [product("chicken", "dinner", 100, "2026-09-23 07:00:00"), product("pecan", "snack", 30, "2026-09-23 16:00:00"), product("pecan", "breakfast", 20, "2026-09-23 18:00:00")],
        "recipe_portions": [],
        "simple_products": [],
    }
    day = date(2026, 9, 23)
    client = DiaryClient({day: diary})
    result = YazioService(client).meal_entries(day, day)
    assert [(e.meal, e.amount) for e in result] == [("breakfast", 20), ("snack", 30), ("dinner", 100)]
    assert sorted(client.product_calls) == ["chicken", "pecan"]


def test_meal_entries_covers_every_day_and_rejects_inverted_range():
    client = DiaryClient({date(2026, 9, 22): {"products": [product("chicken", "lunch", 100)], "recipe_portions": [], "simple_products": []}})
    result = YazioService(client).meal_entries(date(2026, 9, 21), date(2026, 9, 23))
    assert [e.day for e in result] == [date(2026, 9, 22)]
    with pytest.raises(ValueError):
        YazioService(client).meal_entries(date(2026, 9, 2), date(2026, 9, 1))


def test_grams_per_portion_follows_the_cooked_weight_method():
    from personal_trainer.yazio.service import grams_per_portion

    assert grams_per_portion(1350, 121) == 10  # cake, 1210 g cooked, logged as a tenth
    assert grams_per_portion(100, 80) == 1  # small dish, 80 g cooked
    assert grams_per_portion(500, 110) == 10  # pasta that gains water, 1100 g cooked
    assert grams_per_portion(1350, 4) is None  # real portions, e.g. a public recipe
    assert grams_per_portion(0, 10) is None


def recipe_diary(recipe_id, eaten):
    return {"products": [], "simple_products": [], "recipe_portions": [{"id": "e", "date": "2026-09-24 07:00:00", "daytime": "lunch", "type": "recipe_portion", "recipe_id": recipe_id, "portion_count": eaten}]}


class RecipeClient(DiaryClient):
    def __init__(self, diary, recipe):
        super().__init__({date(2026, 9, 24): diary})
        self.recipe = recipe

    def get_recipe(self, recipe_id):
        return self.recipe


def test_meal_entries_keeps_portions_when_the_recipe_is_not_in_grams():
    recipe = {"name": "Lasagne", "portion_count": 4, "nutrients": {"energy.energy": 600}, "servings": [{"amount": 1200.0, "base_unit": "g"}]}
    day = date(2026, 9, 24)
    [entry] = YazioService(RecipeClient(recipe_diary("r", 1), recipe)).meal_entries(day, day)
    assert (entry.amount, entry.unit, entry.kcal) == (1, "portion", 600)


def test_meal_entries_keeps_portions_when_an_ingredient_is_not_weighed():
    recipe = {"name": "Frittata", "portion_count": 300, "nutrients": {"energy.energy": 1.5}, "servings": [{"amount": 250.0, "base_unit": "g"}, {"amount": 2.0, "base_unit": "piece"}]}
    day = date(2026, 9, 24)
    [entry] = YazioService(RecipeClient(recipe_diary("r", 120), recipe)).meal_entries(day, day)
    assert (entry.amount, entry.unit) == (120, "portion")


OATS = "0a6e5d1c-0000-4000-8000-000000000001"
SKYR = "0a6e5d1c-0000-4000-8000-000000000002"
PLAN_PRODUCTS = {OATS: {"name": "Fiocchi d'avena"}, SKYR: {"name": "Skyr"}}
# Recipes under the cooked-weight method: the portion count is the cooked weight in grams
# (porridge, 380 g cooked from 200 g raw) or a tenth of it (cake, 1210 g cooked from
# 1350 g raw); the hummus keeps real portions (4 servings from 400 g).
PORRIDGE = "58d4693d-2fb6-4f89-b9e2-24a682e0935f"
POTATO_CAKE = "37f83ad9-8246-4881-8aa5-d9c65a448a8d"
HUMMUS = "6ce8e174-e3f4-4321-91cf-5ba4410ba3bc"
PLAN_RECIPES = {
    PORRIDGE: {"name": "Porridge", "portion_count": 380, "servings": [{"amount": 80.0, "base_unit": "g"}, {"amount": 120.0, "base_unit": "ml"}]},
    POTATO_CAKE: {"name": "Torta di patate e banane", "portion_count": 121, "servings": [{"amount": 900.0, "base_unit": "g"}, {"amount": 450.0, "base_unit": "g"}]},
    HUMMUS: {"name": "Humus di ceci", "portion_count": 4, "servings": [{"amount": 400.0, "base_unit": "g"}]},
}
EMPTY_DIARY: dict[str, list[dict[str, object]]] = {"products": [], "recipe_portions": [], "simple_products": []}
TODAY = date(2026, 10, 7)


class PlanClient:
    """Fake client that records diary writes; the ``fail_on``-th write (product or recipe) raises."""

    def __init__(self, diary=None, fail_on=None, fail_delete=False):
        self.diary, self.fail_on, self.fail_delete = diary or EMPTY_DIARY, fail_on, fail_delete
        self.added, self.deleted, self.add_calls = [], [], 0

    def get_consumed_items(self, day):
        return self.diary

    def get_product(self, product_id):
        from personal_trainer.yazio.client import YazioNotFoundError

        if product_id not in PLAN_PRODUCTS:
            raise YazioNotFoundError(f"/products/{product_id} not found")
        return PLAN_PRODUCTS[product_id]

    def get_recipe(self, recipe_id):
        from personal_trainer.yazio.client import YazioNotFoundError

        if recipe_id not in PLAN_RECIPES:
            raise YazioNotFoundError(f"/recipes/{recipe_id} not found")
        return PLAN_RECIPES[recipe_id]

    def add_product(self, moment, daytime, product_id, amount):
        return self._add((moment, daytime, product_id, amount))

    def add_recipe_portion(self, moment, daytime, recipe_id, portion_count):
        return self._add((moment, daytime, recipe_id, portion_count, "portions"))

    def _add(self, call):
        from personal_trainer.yazio.client import YazioWriteError

        self.add_calls += 1
        if self.add_calls == self.fail_on:
            raise YazioWriteError("HTTP 500", f"entry-{self.add_calls}")
        self.added.append(call)
        return f"entry-{self.add_calls}"

    def delete_consumed_items(self, entry_ids):
        from personal_trainer.yazio.client import YazioError

        if self.fail_delete:
            raise YazioError("HTTP 503")
        self.deleted.append(list(entry_ids))


def plan(*entries, day="2026-10-08"):
    return {"date": day, "entries": list(entries)}


def test_write_plan_logs_one_product_per_entry_at_the_slot_time():
    from datetime import datetime

    from personal_trainer.yazio.models import WrittenEntry

    client = PlanClient()
    written = YazioService(client).write_plan(
        plan({"meal": "breakfast", "product": OATS, "grams": 60}, {"meal": "snack", "product": SKYR, "grams": 150}), TODAY
    )
    assert client.added == [
        (datetime(2026, 10, 8, 8, 0), "breakfast", OATS, 60),
        (datetime(2026, 10, 8, 16, 30), "snack", SKYR, 150),
    ]
    assert written == [
        WrittenEntry("breakfast", "Fiocchi d'avena", 60, None, "entry-1"),
        WrittenEntry("snack", "Skyr", 150, None, "entry-2"),
    ]


def test_write_plan_turns_cooked_grams_into_portions_of_a_one_gram_recipe():
    from datetime import datetime

    from personal_trainer.yazio.models import WrittenEntry

    client = PlanClient()
    written = YazioService(client).write_plan(plan({"meal": "breakfast", "recipe": PORRIDGE, "grams": 250}), TODAY)
    assert client.added == [(datetime(2026, 10, 8, 8, 0), "breakfast", PORRIDGE, 250, "portions")]
    assert written == [WrittenEntry("breakfast", "Porridge", 250, 250, "entry-1")]


def test_write_plan_turns_cooked_grams_into_tenths_of_a_ten_gram_recipe():
    client = PlanClient()
    written = YazioService(client).write_plan(plan({"meal": "snack", "recipe": POTATO_CAKE, "grams": 120}), TODAY)
    assert [call[2:] for call in client.added] == [(POTATO_CAKE, 12, "portions")]
    assert [(w.name, w.grams, w.portions) for w in written] == [("Torta di patate e banane", 120, 12)]


def test_write_plan_writes_a_recipe_given_in_portions_as_is():
    client = PlanClient()
    written = YazioService(client).write_plan(plan({"meal": "lunch", "recipe": HUMMUS, "portions": 1.5}), TODAY)
    assert [call[2:] for call in client.added] == [(HUMMUS, 1.5, "portions")]
    assert [(w.name, w.grams, w.portions) for w in written] == [("Humus di ceci", None, 1.5)]


@pytest.mark.parametrize(
    "bad_plan, message",
    [
        (plan({"meal": "brunch", "product": OATS, "grams": 60}), "unknown meal 'brunch'"),
        (plan({"meal": "lunch", "product": OATS, "grams": 60}, day="2026-10-06"), "2026-10-06 is before today"),
        (plan({"meal": "lunch", "product": OATS, "grams": 60}, day="08/10/2026"), "not an ISO date"),
        (plan({"meal": "lunch", "product": OATS, "grams": 0}), "grams must be a number above 0"),
        (plan({"meal": "lunch", "product": OATS, "grams": "60"}), "grams must be a number above 0"),
        (plan({"meal": "lunch", "product": OATS}), "needs grams or portions"),
        (plan({"meal": "lunch", "grams": 60}), "needs product or recipe"),
        (plan({"meal": "lunch", "product": "pasta", "grams": 60}), "'pasta' is not a YAZIO id"),
        (plan({"meal": "lunch", "product": "0a6e5d1c-0000-4000-8000-0000000000ff", "grams": 60}), "not found in YAZIO"),
        (plan({"meal": "lunch", "recipe": HUMMUS, "grams": 100}), "recipe 'Humus di ceci' is not logged in cooked grams"),
        (plan({"meal": "lunch", "recipe": "0a6e5d1c-0000-4000-8000-0000000000ff", "grams": 100}), "recipe 0a6e5d1c-0000-4000-8000-0000000000ff not found in YAZIO"),
        (plan({"meal": "lunch", "recipe": "torta", "grams": 100}), "'torta' is not a YAZIO id"),
        (plan({"meal": "lunch", "product": OATS, "recipe": PORRIDGE, "grams": 60}), "give product or recipe, not both"),
        (plan({"meal": "lunch", "recipe": PORRIDGE, "grams": 250, "portions": 250}), "give grams or portions, not both"),
        (plan({"meal": "lunch", "recipe": HUMMUS, "portions": 0}), "portions must be a number above 0"),
        (plan({"meal": "lunch", "product": OATS, "portions": 2}), "a product takes grams, not portions"),
        (plan(), "no entries"),
        ({"entries": [{"meal": "lunch", "product": OATS, "grams": 60}]}, "not an ISO date"),
    ],
)
def test_write_plan_rejects_an_invalid_plan_without_writing(bad_plan, message):
    from personal_trainer.yazio.service import InvalidPlanError

    client = PlanClient()
    with pytest.raises(InvalidPlanError) as raised:
        YazioService(client).write_plan(bad_plan, TODAY)
    assert message in str(raised.value)
    assert client.added == [] and client.deleted == []


def test_write_plan_lists_every_invalid_entry_at_once():
    from personal_trainer.yazio.service import InvalidPlanError

    client = PlanClient()
    with pytest.raises(InvalidPlanError) as raised:
        YazioService(client).write_plan(
            plan(
                {"meal": "brunch", "product": OATS, "grams": 60},
                {"meal": "lunch", "product": SKYR, "grams": 150},
                {"meal": "dinner", "product": OATS, "grams": -5},
            ),
            TODAY,
        )
    assert raised.value.problems == ["entry 1: unknown meal 'brunch'; expected one of breakfast, lunch, dinner, snack",
                                     "entry 3: grams must be a number above 0, got -5"]
    assert client.added == []


FILLED_DIARY = {
    "products": [product("apple", "snack", 186)],
    "recipe_portions": [{"id": "e-r", "date": "2026-10-07 07:00:00", "daytime": "breakfast", "type": "recipe_portion", "recipe_id": "cake", "portion_count": 120}],
    "simple_products": [],
}


def test_write_plan_refuses_slots_that_already_have_entries():
    from personal_trainer.yazio.service import InvalidPlanError

    client = PlanClient(diary=FILLED_DIARY)
    with pytest.raises(InvalidPlanError) as raised:
        YazioService(client).write_plan(
            plan(
                {"meal": "breakfast", "product": OATS, "grams": 60},
                {"meal": "lunch", "product": OATS, "grams": 80},
                {"meal": "snack", "product": SKYR, "grams": 150},
            ),
            TODAY,
        )
    assert raised.value.problems == [
        "entry 1: breakfast of 2026-10-08 already has entries; pass --allow-filled to add to it",
        "entry 3: snack of 2026-10-08 already has entries; pass --allow-filled to add to it",
    ]
    assert client.added == []


def test_write_plan_adds_to_filled_slots_when_allowed():
    client = PlanClient(diary=FILLED_DIARY)
    written = YazioService(client).write_plan(plan({"meal": "snack", "product": SKYR, "grams": 150}), TODAY, allow_filled=True)
    assert [(w.meal, w.entry_id) for w in written] == [("snack", "entry-1")]


SEVEN_ENTRIES = plan(*({"meal": meal, "product": OATS, "grams": 10 + n} for n, meal in enumerate(["breakfast", "breakfast", "lunch", "lunch", "snack", "dinner", "dinner"])))


def test_write_plan_deletes_the_written_entries_when_a_write_fails():
    from personal_trainer.yazio.service import PlanWriteError

    client = PlanClient(fail_on=7)
    with pytest.raises(PlanWriteError) as raised:
        YazioService(client).write_plan(SEVEN_ENTRIES, TODAY)
    assert len(client.added) == 6
    # entry-7 is the failed one: YAZIO may have saved it before the error (e.g. a timeout).
    assert client.deleted == [["entry-1", "entry-2", "entry-3", "entry-4", "entry-5", "entry-6", "entry-7"]]
    assert raised.value.leftover_ids == []
    assert "entry 7" in str(raised.value) and "HTTP 500" in str(raised.value)


def test_write_plan_reports_the_leftover_ids_when_the_rollback_fails_too():
    from personal_trainer.yazio.service import PlanWriteError

    client = PlanClient(fail_on=3, fail_delete=True)
    with pytest.raises(PlanWriteError) as raised:
        YazioService(client).write_plan(SEVEN_ENTRIES, TODAY)
    assert raised.value.leftover_ids == ["entry-1", "entry-2", "entry-3"]
    assert "HTTP 503" in str(raised.value)


def test_write_plan_deletes_products_and_recipes_written_before_a_failed_write():
    from personal_trainer.yazio.service import PlanWriteError

    client = PlanClient(fail_on=4)
    mixed = plan(
        {"meal": "breakfast", "recipe": PORRIDGE, "grams": 250},
        {"meal": "lunch", "product": OATS, "grams": 80},
        {"meal": "lunch", "recipe": HUMMUS, "portions": 1},
        {"meal": "snack", "recipe": POTATO_CAKE, "grams": 120},
    )
    with pytest.raises(PlanWriteError) as raised:
        YazioService(client).write_plan(mixed, TODAY)
    assert client.deleted == [["entry-1", "entry-2", "entry-3", "entry-4"]]
    assert raised.value.leftover_ids == [] and "entry 4 (Torta di patate e banane)" in str(raised.value)


def test_write_plan_failing_on_the_first_entry_deletes_only_that_entry():
    from personal_trainer.yazio.service import PlanWriteError

    client = PlanClient(fail_on=1)
    with pytest.raises(PlanWriteError) as raised:
        YazioService(client).write_plan(SEVEN_ENTRIES, TODAY)
    assert client.deleted == [["entry-1"]] and raised.value.leftover_ids == []


ENTRY_A = "8992e768-4bb7-4edb-9947-169c0594d0b8"
ENTRY_B = "990e574f-3a8a-4d84-9b57-88260522653e"


def test_delete_entries_removes_every_given_id_in_one_call():
    client = PlanClient()
    YazioService(client).delete_entries([ENTRY_A, ENTRY_B])
    assert client.deleted == [[ENTRY_A, ENTRY_B]]


def test_delete_entries_rejects_ids_that_are_not_uuids_without_calling_yazio():
    from personal_trainer.yazio.service import InvalidEntryIdsError

    client = PlanClient()
    with pytest.raises(InvalidEntryIdsError) as raised:
        YazioService(client).delete_entries([ENTRY_A, "entry-1", "abc"])
    assert client.deleted == []
    assert raised.value.problems == ["'entry-1' is not a YAZIO id", "'abc' is not a YAZIO id"]


def test_delete_entries_hints_at_several_ids_passed_as_one_argument():
    from personal_trainer.yazio.service import InvalidEntryIdsError

    client = PlanClient()
    with pytest.raises(InvalidEntryIdsError) as raised:
        YazioService(client).delete_entries([f"{ENTRY_A} {ENTRY_B}"])
    assert client.deleted == []
    assert "several ids in one argument?" in raised.value.problems[0]


def test_delete_entries_rejects_an_empty_list():
    client = PlanClient()
    with pytest.raises(ValueError):
        YazioService(client).delete_entries([])
    assert client.deleted == []


@pytest.mark.parametrize("meal, grams", [(["lunch"], 60), ("lunch", float("nan")), ("lunch", True)])
def test_write_plan_rejects_odd_json_values(meal, grams):
    from personal_trainer.yazio.service import InvalidPlanError

    with pytest.raises(InvalidPlanError):
        YazioService(PlanClient()).write_plan(plan({"meal": meal, "product": OATS, "grams": grams}), TODAY)


class HttpErrorResponse:
    def __init__(self, status):
        self.status_code = status

    def raise_for_status(self):
        import requests

        raise requests.HTTPError(f"HTTP {self.status_code}")


def test_get_product_maps_404_to_not_found():
    from personal_trainer.yazio.client import YazioNotFoundError

    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    client.login()
    http.get = lambda url, params=None, timeout=None: HttpErrorResponse(404)
    with pytest.raises(YazioNotFoundError):
        client.get_product(OATS)


def test_client_wraps_http_failures_in_yazio_error():
    from personal_trainer.yazio.client import YazioError, YazioNotFoundError

    client, http = make_client(lambda url, body: FakeResponse({"access_token": "t"}))
    client.login()
    http.get = lambda url, params=None, timeout=None: HttpErrorResponse(500)
    http.request = lambda method, url, json=None, timeout=None: HttpErrorResponse(503)
    with pytest.raises(YazioError) as raised:
        client.get_product(OATS)
    assert not isinstance(raised.value, YazioNotFoundError)
    with pytest.raises(YazioError):
        client.delete_consumed_items(["entry-1"])


def test_failed_post_reports_the_id_it_tried_to_write():
    from datetime import datetime

    from personal_trainer.yazio.client import YazioWriteError

    client, http = posting_client()
    sent = []
    http.request = lambda method, url, json=None, timeout=None: (sent.append(json), HttpErrorResponse(504))[1]
    with pytest.raises(YazioWriteError) as raised:
        client.add_product(datetime(2026, 10, 8, 13, 0), "lunch", OATS, 80)
    assert raised.value.entry_id == sent[0]["products"][0]["id"]


def usual_entry(day, meal, food_id, amount, unit, kcal, protein, carb, fat, kind="product", name=None):
    from personal_trainer.yazio.models import MealEntry

    return MealEntry(date(2026, 10, day), meal, name or food_id, amount, unit, kcal, protein, carb, fat, None, None, None, None, f"e-{day}-{food_id}", food_id, kind)


USUAL_DIARY = [
    usual_entry(1, "breakfast", "r-torta", 1, "portion", 300, 10, 40, 11, kind="recipe", name="Torta di mele"),
    usual_entry(1, "lunch", "p-pollo", 200, "g", 220, 46, 0, 3, name="Petto di pollo"),
    usual_entry(2, "snack", "s-creatina", 6, "g", 24, 6, 0, 0, name="Creatina"),
    usual_entry(2, "dinner", "p-pollo", 450, "g", 495, 104, 0, 6, name="Petto di pollo"),
    usual_entry(2, "dinner", None, None, None, 650, 60, 0, 0, kind="quick", name="Pasto non registrato (stima)"),
    usual_entry(3, "breakfast", "p-latte", 250, "ml", 115, 8, 12, 4, name="Latte"),
    usual_entry(3, "lunch", "p-pollo", 150, "g", 165, 35, 0, 2, name="Petto di pollo"),
]


def test_usual_foods_leave_out_quick_entries_and_supplements_and_take_values_from_the_largest_entry():
    from personal_trainer.yazio.models import UsualFood
    from personal_trainer.yazio.service import usual_foods

    foods = usual_foods(USUAL_DIARY, excluded_food_ids={"s-creatina"})
    # Period kcal 1969, quick entry and creatine included; chicken per 100 g from the 450 g entry.
    assert foods == [
        UsualFood("Petto di pollo", "product", 3, 200, "g", "100 g", 110.0, 23.1, 0.0, 1.3, ("lunch", "dinner"), date(2026, 10, 3), 44.7, "p-pollo"),
        UsualFood("Torta di mele", "recipe", 1, 1, "portion", "1 portion", 300.0, 10.0, 40.0, 11.0, ("breakfast",), date(2026, 10, 1), 15.2, "r-torta"),
        UsualFood("Latte", "product", 1, 250, "ml", "100 ml", 46.0, 3.2, 4.8, 1.6, ("breakfast",), date(2026, 10, 3), 5.8, "p-latte"),
    ]


def test_usual_foods_of_an_empty_diary_is_empty():
    from personal_trainer.yazio.service import usual_foods

    assert usual_foods([], excluded_food_ids=frozenset()) == []


def test_service_usual_foods_reads_the_diary_of_the_range():
    day = date(2026, 9, 23)
    client = DiaryClient({day: {"products": [product("chicken", "dinner", 450), product("pecan", "snack", 30)], "recipe_portions": [], "simple_products": []}})
    foods = YazioService(client).usual_foods(day, day, excluded_food_ids={"pecan"})
    assert [(f.food_id, f.times, f.typical_amount, f.kcal) for f in foods] == [("chicken", 1, 450, 100.0)]


PREVIEW_PRODUCTS = {
    OATS: {"name": "Fiocchi d'avena", "base_unit": "g", "nutrients": {"energy.energy": 3.72, "nutrient.protein": 0.135, "nutrient.carb": 0.587, "nutrient.fat": 0.07}},
    SKYR: {"name": "Skyr", "base_unit": "g", "nutrients": {"energy.energy": 0.64, "nutrient.protein": 0.112, "nutrient.carb": 0.04, "nutrient.fat": 0.002}},
    "apple": {"name": "Mela Cosmic Crisp", "base_unit": "g", "nutrients": {"energy.energy": 0.44, "nutrient.protein": 0.003, "nutrient.carb": 0.11, "nutrient.fat": 0.001}},
}
PREVIEW_HUMMUS = {**PLAN_RECIPES[HUMMUS], "nutrients": {"energy.energy": 180, "nutrient.protein": 8, "nutrient.carb": 14, "nutrient.fat": 12}}
APPLE_SNACK = {"products": [product("apple", "snack", 186)], "recipe_portions": [], "simple_products": []}


class PreviewClient(PlanClient):
    """``PlanClient`` with nutrients and goals: what a dry run reads."""

    def __init__(self, diary=None):
        super().__init__(diary=diary)
        self.goal_days = []

    def get_product(self, product_id):
        from personal_trainer.yazio.client import YazioNotFoundError

        if product_id not in PREVIEW_PRODUCTS:
            raise YazioNotFoundError(f"/products/{product_id} not found")
        return PREVIEW_PRODUCTS[product_id]

    def get_recipe(self, recipe_id):
        return PREVIEW_HUMMUS

    def get_goals(self, day):
        self.goal_days.append(day)
        return {"energy.energy": 2100, "nutrient.protein": 160, "nutrient.carb": 210}


def test_preview_plan_totals_the_plan_with_the_day_against_the_goals_and_writes_nothing():
    from personal_trainer.yazio.models import Macros, PlanPreview, SlotTotals

    client = PreviewClient(diary=APPLE_SNACK)
    preview = YazioService(client).preview_plan(
        plan(
            {"meal": "lunch", "product": SKYR, "grams": 150},
            {"meal": "breakfast", "product": OATS, "grams": 60},
            {"meal": "lunch", "recipe": HUMMUS, "portions": 1.5},
        ),
        TODAY,
    )
    assert preview == PlanPreview(
        date(2026, 10, 8),
        [
            SlotTotals("breakfast", "plan", 223, 8, 35, 4),
            SlotTotals("lunch", "plan", 366, 29, 27, 18),
            SlotTotals("snack", "diary", 82, 1, 20, 0),
        ],
        day=Macros(671, 38, 82, 22),
        goals=Macros(2100, 160, 210, None),
        left=Macros(1429, 122, 128, None),
    )
    assert client.goal_days == [date(2026, 10, 8)]
    assert client.added == [] and client.deleted == []


def test_preview_plan_shows_the_diary_and_the_plan_of_a_filled_slot_when_allowed():
    preview = YazioService(PreviewClient(diary=APPLE_SNACK)).preview_plan(plan({"meal": "snack", "product": SKYR, "grams": 150}), TODAY, allow_filled=True)
    assert [(s.meal, s.source, s.kcal) for s in preview.meals] == [("snack", "diary", 82), ("snack", "plan", 96)]


def test_preview_plan_validates_like_write_plan_before_reading_the_goals():
    from personal_trainer.yazio.service import InvalidPlanError

    client = PreviewClient(diary=APPLE_SNACK)
    with pytest.raises(InvalidPlanError) as raised:
        YazioService(client).preview_plan(plan({"meal": "snack", "product": SKYR, "grams": 150}), TODAY)
    assert raised.value.problems == ["entry 1: snack of 2026-10-08 already has entries; pass --allow-filled to add to it"]
    assert client.goal_days == [] and client.added == []


# Real product detail read on 2026-10-20: nutrients per base unit, ``servings`` in base units.
ALMONDS_ID = "c08be6af-6eef-4b37-8fe7-cd1bdff0d8cd"
RAW_ALMONDS = {
    "name": "mandorle tostate salate coop", "is_verified": False, "is_private": False, "is_deleted": False,
    "has_ean": True, "category": "seeds", "producer": "Coop",
    "nutrients": {
        "energy.energy": 6.23, "nutrient.carb": 0.1, "nutrient.dietaryfiber": 0.11, "nutrient.fat": 0.53,
        "nutrient.protein": 0.21, "nutrient.salt": 0.012, "nutrient.saturated": 0.040999999999999995, "nutrient.sugar": 0.049,
    },
    "updated_at": None, "servings": [{"serving": "portion", "amount": 100.0}], "base_unit": "g",
    "eans": ["8001120712981"], "language": "it", "countries": ["IT"],
}


class FoodClient:
    """Serves product and recipe details by id; an unknown id answers 404 like YAZIO."""

    def __init__(self, products=None, recipes=None):
        self.products, self.recipes = products or {}, recipes or {}

    def get_product(self, product_id):
        if product_id not in self.products:
            raise YazioNotFoundError(f"YAZIO has nothing at /products/{product_id}")
        return self.products[product_id]

    def get_recipe(self, recipe_id):
        if recipe_id not in self.recipes:
            raise YazioNotFoundError(f"YAZIO has nothing at /recipes/{recipe_id}")
        return self.recipes[recipe_id]


def test_product_gives_values_per_100_base_units_eans_and_servings():
    product = YazioService(FoodClient(products={ALMONDS_ID: RAW_ALMONDS})).product(ALMONDS_ID)
    assert product == ProductDetail(
        name="mandorle tostate salate coop", brand="Coop", product_id=ALMONDS_ID, eans=("8001120712981",),
        base_unit="g", verified=False, kcal=623, protein_g=21.0, carb_g=10.0, fat_g=53.0,
        fibre_g=11.0, sugars_g=4.9, saturated_fat_g=4.1, salt_g=1.2, servings=(Serving("portion", 100.0),),
    )


def test_product_leaves_a_nutrient_yazio_lacks_as_none_and_keeps_a_real_zero():
    # Real detail read on 2026-10-20: no sugar nor saturated fat, carbs and fibre a real 0, no EAN, no serving.
    chicken_id = "a33799e2-becf-11e6-b7cb-e0071b8a8723"
    raw = {
        "name": "Petto di pollo crudo", "is_verified": True, "producer": "Pollo", "base_unit": "g",
        "nutrients": {
            "energy.energy": 1.0, "nutrient.carb": 0.0, "nutrient.dietaryfiber": 0.0, "nutrient.fat": 0.008,
            "nutrient.protein": 0.233, "nutrient.salt": 0.003,
        },
        "servings": [], "eans": [],
    }
    product = YazioService(FoodClient(products={chicken_id: raw})).product(chicken_id)
    assert (product.kcal, product.protein_g, product.carb_g, product.fat_g) == (100, 23.3, 0.0, 0.8)
    assert (product.fibre_g, product.sugars_g, product.saturated_fat_g, product.salt_g) == (0.0, None, None, 0.3)
    assert (product.eans, product.servings, product.verified) == ((), (), True)
    assert str(product.carb_g) == "0.0"


def test_product_raises_not_found_for_an_unknown_id():
    with pytest.raises(YazioNotFoundError):
        YazioService(FoodClient()).product(ALMONDS_ID)


# Real recipe read on 2026-10-20: nutrients per ONE portion; 102 portions from 1175 g raw,
# so one portion stands for 10 g cooked (1020 g cooked, yield 0.87).
BATATE_ID = "03c0cfea-ad48-4a8e-bb60-c6922bf418bc"
RAW_BATATE = {
    "id": BATATE_ID, "yazio_id": None, "locale": "it", "name": "Torta di batate", "portion_count": 102,
    "nutrients": {
        "energy.energy": 11.379901960784315, "mineral.calcium": 0.0014411764705882352, "nutrient.carb": 2.424509803921569,
        "nutrient.dietaryfiber": 0.20710784313725492, "nutrient.fat": 0.06769607843137256, "nutrient.protein": 0.6763725490196077,
        "nutrient.salt": 0.020245098039215686, "nutrient.saturated": 0.01215686274509804, "nutrient.sugar": 0.6226960784313725,
    },
    "image": None,
    "servings": [
        {"producer": "Coop gli spesotti", "name": "UVA sultanina", "amount": 50.0, "serving": None, "serving_quantity": None,
         "base_unit": "g", "note": None, "product_id": "363fa050-f9c4-44ea-9e46-c83331eeaf2c"},
        {"producer": "Le Naturelle", "name": "Albume d'uovo", "amount": 500.0, "serving": None, "serving_quantity": None,
         "base_unit": "g", "note": None, "product_id": "a6051de8-becf-11e6-982e-e0071b8a8723"},
        {"producer": "Prozis", "name": "Farina di Avena Istantanea al biscotto", "amount": 85.0, "serving": None,
         "serving_quantity": None, "base_unit": "g", "note": None, "product_id": "2a766acc-1c86-4ee0-8b1f-86b87e887beb"},
        {"producer": "Truvia (Eridania)", "name": "Truvia - il dolcificante alle foglie di stevia", "amount": 50.0,
         "serving": None, "serving_quantity": None, "base_unit": "g", "note": None, "product_id": "a741dbec-becf-11e6-934b-e0071b8a8723"},
        {"producer": "Patate americane", "name": "Patate dolci", "amount": 490.0, "serving": None, "serving_quantity": None,
         "base_unit": "g", "note": None, "product_id": "976235bb-d3a6-4aaf-bfbd-2ec6217b41fd"},
    ],
    "instructions": [], "is_yazio_recipe": False, "available_since": None, "is_pro_recipe": True,
}


def test_recipe_in_cooked_grams_gives_values_per_portion_and_per_100_g_cooked():
    recipe = YazioService(FoodClient(recipes={BATATE_ID: RAW_BATATE})).recipe(BATATE_ID)
    assert (recipe.recipe_id, recipe.name, recipe.portion_count) == (BATATE_ID, "Torta di batate", 102)
    assert (recipe.grams_per_portion, recipe.cooked_g) == (10, 1020)
    assert recipe.per_portion == NutrientValues(
        kcal=11, protein_g=0.7, carb_g=2.4, fat_g=0.1, fibre_g=0.2, sugars_g=0.6, saturated_fat_g=0.0, salt_g=0.0,
    )
    assert recipe.per_100g_cooked == NutrientValues(
        kcal=114, protein_g=6.8, carb_g=24.2, fat_g=0.7, fibre_g=2.1, sugars_g=6.2, saturated_fat_g=0.1, salt_g=0.2,
    )
    assert recipe.ingredients[0] == Ingredient(
        name="UVA sultanina", brand="Coop gli spesotti", amount=50.0, base_unit="g", product_id="363fa050-f9c4-44ea-9e46-c83331eeaf2c",
    )
    assert [i.amount for i in recipe.ingredients] == [50.0, 500.0, 85.0, 50.0, 490.0]


def test_recipe_with_real_portions_gives_values_per_portion_only():
    raw = {
        "name": "Humus di ceci", "portion_count": 4,
        "nutrients": {"energy.energy": 182.4, "nutrient.protein": 7.86, "nutrient.carb": 15.04, "nutrient.fat": 9.96},
        "servings": [{"name": "Ceci", "producer": None, "amount": 400.0, "base_unit": "g", "product_id": "a3e6f7f2-becf-11e6-9b72-e0071b8a8723"}],
    }
    recipe = YazioService(FoodClient(recipes={HUMMUS: raw})).recipe(HUMMUS)
    assert (recipe.portion_count, recipe.grams_per_portion, recipe.cooked_g, recipe.per_100g_cooked) == (4, None, None, None)
    assert recipe.per_portion == NutrientValues(
        kcal=182, protein_g=7.9, carb_g=15.0, fat_g=10.0, fibre_g=None, sugars_g=None, saturated_fat_g=None, salt_g=None,
    )
    assert recipe.ingredients == (Ingredient("Ceci", None, 400.0, "g", "a3e6f7f2-becf-11e6-9b72-e0071b8a8723"),)


def test_recipe_raises_not_found_for_an_unknown_id():
    with pytest.raises(YazioNotFoundError):
        YazioService(FoodClient()).recipe(HUMMUS)


def test_search_products_with_eans_reads_each_result_detail():
    # Search rows carry no EAN (checked 2026-10-20): each comes from the product detail.
    gone = {**RAW_ZUCCHINE, "product_id": "gone"}
    client = EanSearchClient([RAW_CHICKPEAS, RAW_ZUCCHINE, gone], {RAW_CHICKPEAS["product_id"]: [CHICKPEAS_EAN], RAW_ZUCCHINE["product_id"]: []})
    candidates = YazioService(client).search_products("ceci", SEARCH_SETTINGS, with_eans=True)
    assert [c.eans for c in candidates] == [(CHICKPEAS_EAN,), (), ()]
    assert client.details == [RAW_CHICKPEAS["product_id"], RAW_ZUCCHINE["product_id"], "gone"]


def test_search_products_reads_no_detail_without_eans():
    client = EanSearchClient([RAW_CHICKPEAS], {RAW_CHICKPEAS["product_id"]: [CHICKPEAS_EAN]})
    assert YazioService(client).search_products("ceci", SEARCH_SETTINGS)[0].eans is None
    assert client.details == []


ALMONDS_ID = "c08be6af-1111-4222-8333-944455556666"
FILTER_DIARY = [
    usual_entry(1, "breakfast", ALMONDS_ID, 20, "g", 122, 4, 1, 11, name="Mandorle tostate salate"),
    usual_entry(1, "lunch", "p-pollo", 200, "g", 220, 46, 0, 3, name="Petto di pollo"),
    usual_entry(2, "breakfast", ALMONDS_ID, 25, "g", 153, 5, 1, 13, name="Mandorle tostate salate"),
    usual_entry(2, "dinner", "r-mandorle", 1, "portion", 210, 6, 20, 12, kind="recipe", name="Biscotti alle mandorle"),
    usual_entry(2, "dinner", None, None, None, 650, 60, 0, 0, kind="quick", name="Pasto non registrato (stima)"),
]


def test_select_entries_matches_a_yazio_id_exactly_and_other_text_in_the_name():
    from personal_trainer.yazio.service import select_entries

    by_id = select_entries(FILTER_DIARY, food=ALMONDS_ID)
    assert [(e.day.day, e.amount) for e in by_id] == [(1, 20), (2, 25)]
    by_text = select_entries(FILTER_DIARY, food="MANDORLE")
    assert [e.name for e in by_text] == ["Mandorle tostate salate", "Mandorle tostate salate", "Biscotti alle mandorle"]


def test_select_entries_keeps_one_meal_slot_and_combines_with_the_food():
    from personal_trainer.yazio.service import select_entries

    assert [e.name for e in select_entries(FILTER_DIARY, meal="dinner")] == ["Biscotti alle mandorle", "Pasto non registrato (stima)"]
    assert [e.name for e in select_entries(FILTER_DIARY, food="mandorle", meal="dinner")] == ["Biscotti alle mandorle"]
    assert select_entries(FILTER_DIARY) == FILTER_DIARY


def test_sum_entries_totals_the_grams_of_one_food():
    from personal_trainer.yazio.models import EntriesSum
    from personal_trainer.yazio.service import sum_entries

    assert sum_entries(FILTER_DIARY[0::2][:2]) == EntriesSum(2, 45, "g", 275, 9, 2, 24)


def test_sum_entries_gives_no_amount_when_the_units_differ():
    from personal_trainer.yazio.models import EntriesSum
    from personal_trainer.yazio.service import sum_entries

    assert sum_entries(FILTER_DIARY[2:]) == EntriesSum(3, None, None, 1013, 71, 21, 25)
    assert sum_entries([]) == EntriesSum(0, None, None, 0, 0, 0, 0)


SLOT_DIARY = [
    usual_entry(1, "breakfast", "p-avena", 80, "g", 400, 20, 50, 10),
    usual_entry(1, "lunch", "p-pollo", 200, "g", 600, 40, 60, 20),
    usual_entry(1, "snack", "p-mela", 186, "g", 80, 0, 20, 0),
    usual_entry(1, "snack", "p-skyr", 150, "g", 150, 15, 10, 5),
    usual_entry(1, "dinner", "p-branzino", 300, "g", 700, 50, 50, 25),
    usual_entry(2, "breakfast", "p-avena", 60, "g", 300, 10, 40, 10),
    usual_entry(2, "lunch", "p-pollo", 150, "g", 500, 30, 50, 15),
    usual_entry(2, "snack", "p-mela", 186, "g", 80, 0, 20, 0),
    usual_entry(2, "dinner", None, None, None, 650, 60, 0, 0, kind="quick", name="Pasto non registrato (stima)"),
    # Day 3 has nothing logged; day 4 is an incomplete log.
    usual_entry(4, "breakfast", "p-avena", 60, "g", 300, 10, 40, 10),
    usual_entry(4, "lunch", "p-pollo", 150, "g", 500, 30, 50, 15),
    # 1030 kcal with the apple, 950 without: complete all the same.
    usual_entry(5, "breakfast", "p-avena", 90, "g", 450, 20, 50, 15),
    usual_entry(5, "snack", "p-mela", 186, "g", 80, 0, 20, 0),
    usual_entry(5, "dinner", "p-branzino", 200, "g", 500, 40, 40, 20),
]


def test_slot_medians_count_complete_days_only_an_empty_slot_as_0_and_leave_out_the_excluded_foods():
    from personal_trainer.yazio.models import SlotMedian, SlotMedians
    from personal_trainer.yazio.service import slot_medians

    medians = slot_medians(SLOT_DIARY, excluded_food_ids={"p-mela"})
    assert medians == SlotMedians(
        complete_days=[date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 5)],
        incomplete_days=[date(2026, 10, 4)],
        slots=[
            SlotMedian("breakfast", 400, 20, 50, 10, empty_days=0),
            SlotMedian("lunch", 500, 30, 50, 15, empty_days=1),
            SlotMedian("snack", 0, 0, 0, 0, empty_days=2),
            # The quick entry of day 2 is food eaten: it stays in.
            SlotMedian("dinner", 650, 50, 40, 20, empty_days=0),
        ],
    )


def test_slot_medians_keep_every_food_without_exclusions():
    from personal_trainer.yazio.service import slot_medians

    snack = slot_medians(SLOT_DIARY, excluded_food_ids=frozenset()).slots[2]
    assert (snack.meal, snack.kcal, snack.empty_days) == ("snack", 80, 0)


def test_slot_medians_without_complete_days_have_no_slots():
    from personal_trainer.yazio.service import slot_medians

    medians = slot_medians(SLOT_DIARY[9:11], excluded_food_ids=frozenset())
    assert (medians.complete_days, medians.incomplete_days, medians.slots) == ([], [date(2026, 10, 4)], [])


def test_service_slot_medians_reads_the_diary_of_the_range():
    day = date(2026, 9, 23)
    client = DiaryClient({day: {"products": [product("chicken", "dinner", 1100), product("pecan", "snack", 30)], "recipe_portions": [], "simple_products": []}})
    medians = YazioService(client).slot_medians(day, day, excluded_food_ids={"pecan"})
    assert medians.complete_days == [day]
    assert [(s.meal, s.kcal) for s in medians.slots] == [("breakfast", 0), ("lunch", 0), ("snack", 0), ("dinner", 1100)]


def training_row(started, name, minutes, energy):
    return {
        "id": "x", "note": None, "date": started, "name": name, "external_id": None, "energy": energy,
        "distance": 0, "duration": minutes, "source": None, "gateway": "apple_health", "steps": 0,
    }


class ExercisesClient:
    """One day's ``/user/exercises`` response per ISO day; a day without workouts has an empty ``training``."""

    def __init__(self, days):
        self._days, self.calls = days, []

    def get_exercises(self, day):
        self.calls.append(day)
        activity = {"energy": 329.057, "distance": 8265, "duration": 0, "source": None, "gateway": "apple_health", "steps": 8847}
        return {"training": self._days.get(day.isoformat(), []), "custom_training": [], "activity": activity}


def test_trainings_reads_every_day_of_the_range_oldest_first_and_ignores_the_daily_activity():
    from datetime import datetime

    from personal_trainer.yazio.models import Training

    client = ExercisesClient({
        "2026-11-13": [training_row("2026-11-13 14:12:36", "running", 40, 452.747)],
        "2026-11-11": [
            training_row("2026-11-11 14:03:13", "strengthtraining", 43, 212.9285),
            training_row("2026-11-11 07:55:05", "walking", 20, 59.4535),
        ],
    })

    trainings = YazioService(client).trainings(date(2026, 11, 11), date(2026, 11, 13))

    # 2026-11-12 has no workout: nothing for it, and its 329 kcal daily activity is never a training.
    assert client.calls == [date(2026, 11, 11), date(2026, 11, 12), date(2026, 11, 13)]
    assert trainings == [
        Training(datetime(2026, 11, 11, 7, 55, 5), "walking", 20, 59.4535, "apple_health"),
        Training(datetime(2026, 11, 11, 14, 3, 13), "strengthtraining", 43, 212.9285, "apple_health"),
        Training(datetime(2026, 11, 13, 14, 12, 36), "running", 40, 452.747, "apple_health"),
    ]
    assert trainings[2].day == date(2026, 11, 13)


def test_trainings_rejects_inverted_range():
    with pytest.raises(ValueError):
        YazioService(ExercisesClient({})).trainings(date(2026, 9, 2), date(2026, 9, 1))


def _trainings(*rows):
    from personal_trainer.yazio.models import Training

    return [Training.from_api(training_row(*row)) for row in rows]


def test_cardio_log_counts_only_the_cardio_types():
    from personal_trainer.yazio.service import cardio_log

    run, ride, gym, walk = _trainings(
        ("2026-11-03 14:56:48", "running", 30, 337.9325),
        ("2026-11-06 10:34:58", "cycling", 85, 730.0),
        ("2026-11-04 13:53:41", "strengthtraining", 36, 168.8075),
        ("2026-10-27 13:04:37", "walking", 35, 288.093),
    )

    log = cardio_log([run, ride, gym, walk], ("running", "cycling"))

    assert (log.counted, log.duplicates) == ([run, ride], [])
    assert log.not_cardio == [walk, gym]
    # 337.9325 + 730.0, summed unrounded: 1067.9325.
    assert log.kcal(date(2026, 11, 2), date(2026, 11, 8)) == pytest.approx(1067.9325)
    assert log.kcal(date(2026, 11, 4), date(2026, 11, 8)) == 730.0
    assert log.kcal(date(2026, 10, 26), date(2026, 11, 1)) == 0


def test_training_type_is_lower_case_like_the_configured_names():
    (run,) = _trainings(("2026-11-03 14:56:48", "Running", 30, 337.9325))

    assert run.training_type == "running"


def test_cardio_log_follows_the_configured_types():
    from personal_trainer.yazio.service import cardio_log

    run, walk = _trainings(("2026-11-03 14:56:48", "running", 30, 337.9325), ("2026-10-27 13:04:37", "walking", 35, 288.093))

    log = cardio_log([run, walk], ("running", "cycling", "walking"))

    assert (log.counted, log.not_cardio) == ([walk, run], [])


def test_cardio_log_keeps_the_longest_of_overlapping_trainings_of_one_type():
    from personal_trainer.yazio.service import cardio_log

    # The real pair of 2026-10-19: the same gym session imported twice, 17 seconds apart.
    short, long = _trainings(
        ("2026-10-19 14:13:43", "strengthtraining", 42, 239.0267), ("2026-10-19 14:14:00", "strengthtraining", 43, 228.972)
    )
    first_run, second_run, long_run, walk = _trainings(
        ("2026-11-10 14:00:00", "running", 30, 300.0),
        ("2026-11-10 14:20:00", "running", 30, 310.0),
        ("2026-11-10 14:40:00", "running", 45, 359.0),
        # Another type at the same time is another workout, not a duplicate.
        ("2026-11-10 14:10:00", "walking", 20, 60.0),
    )

    log = cardio_log([short, long, first_run, second_run, long_run, walk], ("running",))

    # The middle run overlaps both others: the longest stays, then the first one, which overlaps nothing kept.
    assert log.counted == [first_run, long_run]
    assert log.duplicates == [short, second_run]
    assert log.not_cardio == [long, walk]


def test_cardio_log_keeps_the_earlier_of_two_overlapping_trainings_of_equal_length():
    from personal_trainer.yazio.service import cardio_log

    early, late = _trainings(("2026-11-10 14:00:00", "running", 30, 300.0), ("2026-11-10 14:10:00", "running", 30, 310.0))

    assert cardio_log([late, early], ("running",)).counted == [early]


def test_cardio_log_counts_two_sessions_of_one_type_on_the_same_day_when_they_do_not_overlap():
    from personal_trainer.yazio.service import cardio_log

    morning, evening = _trainings(("2026-11-10 08:00:00", "running", 30, 300.0), ("2026-11-10 18:00:00", "running", 30, 310.0))

    log = cardio_log([morning, evening], ("running",))

    assert (log.counted, log.duplicates) == ([morning, evening], [])
