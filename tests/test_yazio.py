from datetime import date

import pytest

from personal_trainer.config import YazioSettings
from personal_trainer.yazio.client import BASE_URL, YazioAuthError, YazioClient
from personal_trainer.yazio.models import DailyGoals, DailyIntake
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
        {"date": "2026-09-15", "energy": 1802.4, "carb": 150.2, "protein": 170.6, "fat": 40.1, "energy_goal": 1750},
        {"date": "2026-09-14", "energy": 1702.67, "carb": 167.262, "protein": 193.0904, "fat": 22.438, "energy_goal": 1750},
    ]
    result = YazioService(FakeClient(rows)).daily_intake(date(2026, 9, 14), date(2026, 9, 15))
    assert result == [
        DailyIntake(date(2026, 9, 14), 1703, 193, 167, 22, 1750),
        DailyIntake(date(2026, 9, 15), 1802, 171, 150, 40, 1750),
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
        self.goals, self.days = goals, []

    def get_goals(self, day):
        self.days.append(day)
        return self.goals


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


# Shapes as returned by the live API on 2026-09-23: product nutrients are per base
# unit (gram), recipe nutrients per portion, quick entries carry absolute values.
CHICKEN = {"name": "Petto di pollo crudo", "base_unit": "g", "nutrients": {"energy.energy": 1.0, "nutrient.protein": 0.233, "nutrient.fat": 0.008, "nutrient.carb": 0.0}}
PECAN = {"name": "Noci pecan", "base_unit": "g", "nutrients": {"energy.energy": 7.3, "nutrient.protein": 0.1, "nutrient.fat": 0.72, "nutrient.carb": 0.04}}
CAKE = {
    "name": "Torta di patate e banane",
    "portion_count": 121,
    "nutrients": {"energy.energy": 14.772314, "nutrient.protein": 0.740384, "nutrient.carb": 3.074331, "nutrient.fat": 0.086508},
    "servings": [{"name": n, "amount": a, "base_unit": "g"} for n, a in (("Farina di carrube", 50.0), ("Farina d'avena", 125.0), ("Manitoba", 90.0), ("Albume", 500.0), ("Patate dolci", 245.0), ("Banana", 240.0), ("Uvetta", 50.0), ("Truvia", 50.0))],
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
        MealEntry(day, "breakfast", "Torta di patate e banane", 147, "g", 217, 11, 45, 1, "e-r", "cake", "recipe"),
        MealEntry(day, "lunch", "Pasto non registrato (stima)", None, None, 650, 60, 0, 0, "e-s", None, "quick"),
        MealEntry(day, "dinner", "Petto di pollo crudo", 450, "g", 450, 105, 0, 4, "e-chicken-450", "chicken", "product"),
    ]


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
