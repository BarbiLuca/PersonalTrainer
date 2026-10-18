"""Thin client over the YAZIO app API: one method per endpoint.

YAZIO has no public API. These are the endpoints the mobile app calls, as
documented by the community (saganos/yazio_public_api). The OAuth client id
and secret below identify the YAZIO app itself, not the user, and are public.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Callable

import requests

from personal_trainer.config import YazioSettings

BASE_URL = "https://yzapi.yazio.com/v15"
APP_CLIENT_ID = "1_4hiybetvfksgw40o0sog4s884kwc840wwso8go4k8c04goo4c"
APP_CLIENT_SECRET = "6rok2m65xuskgkgogw40wkkk8sw0osg84s8cggsc4woos4s8o"
REQUEST_TIMEOUT_S = 30
GOAL_KEYS = frozenset(
    {"energy.energy", "nutrient.protein", "nutrient.carb", "nutrient.fat", "bodyvalue.weight", "activity.step", "water"}
)

HttpFactory = Callable[[], requests.Session]


class YazioError(RuntimeError):
    """Base class for YAZIO client failures."""


class YazioAuthError(YazioError):
    """Login rejected, or an endpoint called before ``login``."""


class YazioWriteError(YazioError):
    """A diary write failed; YAZIO may still have saved the entry (e.g. a timeout after the save)."""

    def __init__(self, message: str, entry_id: str) -> None:
        """
        @param message: What failed.
        @param entry_id: Id the entry was sent with; deleting it is safe either way,
            YAZIO answers 204 to unknown ids (verified 2026-10-07).
        """
        super().__init__(message)
        self.entry_id = entry_id


class YazioNotFoundError(YazioError):
    """The requested product, recipe or entry does not exist (HTTP 404)."""


class YazioClient:
    """Authenticated session against the YAZIO API."""

    def __init__(self, settings: YazioSettings, http_factory: HttpFactory = requests.Session) -> None:
        """
        @param settings: Account credentials.
        @param http_factory: Builds the HTTP session; injected so tests avoid the network.
        """
        self._settings = settings
        self._http = http_factory()
        self._logged_in = False

    def login(self) -> None:
        """Obtain a bearer token with the OAuth password grant.

        @throws YazioAuthError: Wrong credentials or unexpected response.
        @throws requests.RequestException: Network failure.
        """
        response = self._http.post(
            f"{BASE_URL}/oauth/token",
            data={
                "client_id": APP_CLIENT_ID,
                "client_secret": APP_CLIENT_SECRET,
                "grant_type": "password",
                "username": self._settings.login,
                "password": self._settings.password,
            },
            timeout=REQUEST_TIMEOUT_S,
        )
        if response.status_code in (400, 401):
            raise YazioAuthError(f"YAZIO rejected the credentials (HTTP {response.status_code})")
        response.raise_for_status()
        token = response.json().get("access_token")
        if not token:
            raise YazioAuthError("Login response has no access_token")
        self._http.headers["Authorization"] = f"Bearer {token}"
        self._logged_in = True

    def get_nutrients_daily(self, start: date, end: date) -> list[dict[str, Any]]:
        """Energy and macronutrient totals per day, inclusive range, one call.

        @param start: First day.
        @param end: Last day.
        @return: Raw list of ``{date, energy, protein, carb, fat, energy_goal}``.
        @throws YazioAuthError: If called before ``login``.
        """
        return self._get("/user/consumed-items/nutrients-daily", {"start": start.isoformat(), "end": end.isoformat()})

    def get_consumed_items(self, day: date) -> dict[str, Any]:
        """Diary entries of one day, without names or nutrients for products and recipes.

        @param day: Calendar day.
        @return: Raw ``{products, recipe_portions, simple_products}``; each entry has
            ``daytime`` (meal slot) and ``date`` (when it was logged, not eaten).
            Products carry ``product_id`` and ``amount`` in the product's base unit,
            recipes ``recipe_id`` and ``portion_count``, quick entries ``name`` and ``nutrients``.
        @throws YazioAuthError: If called before ``login``.
        """
        return self._get("/user/consumed-items", {"date": day.isoformat()})

    def get_product(self, product_id: str) -> dict[str, Any]:
        """One product of the food database.

        @param product_id: Id from a consumed product entry.
        @return: Raw product with ``name``, ``base_unit`` (``g`` or ``ml``) and
            ``nutrients`` per ONE base unit (kcal per gram, grams per gram).
        @throws YazioNotFoundError: No product with this id.
        @throws YazioAuthError: If called before ``login``.
        """
        return self._get(f"/products/{product_id}", {})

    def search_products(self, query: str, sex: str, countries: str, locales: str | None = None) -> list[dict[str, Any]]:
        """Products of the food database matching a name, best match first.

        @param query: Words to search; YAZIO answers an empty one with HTTP 400.
        @param sex: ``male`` or ``female``; required by YAZIO (its effect on the results is not verified).
        @param countries: Country code such as ``IT``; required by YAZIO, it decides which
            languages come back (``IT`` gives a mix, e.g. Italian and German for ``zucchine``; ``DE`` only German).
        @param locales: Locale such as ``it_IT``; left out of the request when ``None``.
        @return: Raw list, up to 50 rows, each with ``product_id``, ``name``, ``producer``
            (brand, may be ``null``), ``language``, ``is_verified``, ``base_unit`` and
            ``nutrients`` per ONE base unit, as in ``get_product``.
        @throws YazioAuthError: If called before ``login``.
        """
        params = {"query": query, "sex": sex, "countries": countries}
        if locales is not None:
            params["locales"] = locales
        return self._get("/products/search", params)

    def get_recipe(self, recipe_id: str) -> dict[str, Any]:
        """One recipe, the user's own or a public one.

        @param recipe_id: Id from a consumed recipe entry.
        @return: Raw recipe with ``name``, ``nutrients`` per ONE portion, ``portion_count``
            and ``servings`` (ingredients with ``amount`` and ``base_unit``).
        @throws YazioNotFoundError: No recipe with this id.
        @throws YazioAuthError: If called before ``login``.
        """
        return self._get(f"/recipes/{recipe_id}", {})

    def get_exercises(self, day: date) -> dict[str, Any]:
        """Exercise entries and the activity imported from Apple Health for one day.

        @param day: Calendar day.
        @return: Raw ``{training, custom_training, activity}``; ``activity`` carries steps and energy.
        @throws YazioAuthError: If called before ``login``.
        """
        return self._get("/user/exercises", {"date": day.isoformat()})

    def get_goals(self, day: date) -> dict[str, float]:
        """Daily goals set in the app, as of one day.

        @param day: Calendar day.
        @return: Raw map, keys such as ``energy.energy`` (kcal), ``nutrient.protein``
            (g), ``bodyvalue.weight`` (kg), ``activity.step``, ``water`` (ml).
        @throws YazioAuthError: If called before ``login``.
        """
        return self._get("/user/goals", {"date": day.isoformat()})

    def update_goals(self, day: date, goals: dict[str, float]) -> None:
        """Change one or more daily goals from ``day`` on; keys not given are left untouched.

        @param day: First day the new goals apply to.
        @param goals: Subset of the keys returned by ``get_goals``.
        @throws ValueError: Empty map or a key YAZIO does not know.
        @throws YazioAuthError: If called before ``login``.
        """
        if not goals:
            raise ValueError("update_goals needs at least one goal")
        unknown = set(goals) - GOAL_KEYS
        if unknown:
            raise ValueError(f"Unknown goal keys: {sorted(unknown)}")
        self._send("PATCH", "/user/goals", {"date": day.isoformat(), "goals": goals})

    def add_simple_product(self, moment: datetime, daytime: str, name: str, nutrients: dict[str, float]) -> str:
        """Log a quick entry (free text plus nutrient values) in the diary.

        This is what the app's "quick add" does; no product lookup involved.

        @param moment: Local date and time of the meal.
        @param daytime: One of ``breakfast``, ``lunch``, ``dinner``, ``snack``.
        @param name: Label shown in the diary.
        @param nutrients: Keys as YAZIO names them: ``energy.energy`` (kcal),
            ``nutrient.protein`` / ``nutrient.carb`` / ``nutrient.fat`` (grams).
        @return: The id of the created entry, needed to delete it.
        @throws YazioWriteError: The request failed; carries the id the entry was sent with.
        @throws YazioAuthError: If called before ``login``.
        """
        return self._post_entry("simple_products", "simple_product", moment, daytime, {
            "name": name,
            "nutrients": nutrients,
            "is_ai_generated": False,
        })

    def add_product(
        self,
        moment: datetime,
        daytime: str,
        product_id: str,
        amount: float,
        serving: str | None = None,
        serving_quantity: float | None = None,
    ) -> str:
        """Log a food-database product in the diary.

        @param moment: Local date and time of the meal.
        @param daytime: One of ``breakfast``, ``lunch``, ``dinner``, ``snack``.
        @param product_id: Id as found in ``get_consumed_items`` entries.
        @param amount: Quantity in the product's base unit (grams or ml).
        @param serving: Optional app serving (``portion``, ``each``, ``teaspoon``...);
            without it the app shows the plain base-unit amount.
        @param serving_quantity: Number of servings, required together with ``serving``.
        @return: The id of the created entry, needed to delete it.
        @throws ValueError: ``serving`` and ``serving_quantity`` not given together.
        @throws YazioWriteError: The request failed; carries the id the entry was sent with.
        @throws YazioAuthError: If called before ``login``.
        """
        if (serving is None) != (serving_quantity is None):
            raise ValueError("serving and serving_quantity must be given together")
        return self._post_entry("products", "product", moment, daytime, {
            "product_id": product_id,
            "amount": amount,
            "serving": serving,
            "serving_quantity": serving_quantity,
        })

    def add_recipe_portion(self, moment: datetime, daytime: str, recipe_id: str, portion_count: float) -> str:
        """Log portions of a recipe (the user's own or a public one) in the diary.

        @param moment: Local date and time of the meal.
        @param daytime: One of ``breakfast``, ``lunch``, ``dinner``, ``snack``.
        @param recipe_id: Id as found in ``get_consumed_items`` entries.
        @param portion_count: Portions eaten; fractions allowed.
        @return: The id of the created entry, needed to delete it.
        @throws YazioWriteError: The request failed; carries the id the entry was sent with.
        @throws YazioAuthError: If called before ``login``.
        """
        return self._post_entry("recipe_portions", "recipe_portion", moment, daytime, {
            "recipe_id": recipe_id,
            "portion_count": portion_count,
        })

    def _post_entry(self, collection: str, entry_type: str, moment: datetime, daytime: str, fields: dict[str, Any]) -> str:
        # The endpoint takes all three collections in every call, empty ones included.
        entry_id = str(uuid.uuid4())
        entry = {
            "id": entry_id,
            "date": moment.strftime("%Y-%m-%d %H:%M:%S"),
            "daytime": daytime,
            "type": entry_type,
            **fields,
        }
        payload: dict[str, list[dict[str, Any]]] = {"products": [], "recipe_portions": [], "simple_products": []}
        payload[collection].append(entry)
        try:
            self._send("POST", "/user/consumed-items", payload)
        except YazioAuthError:
            raise
        except YazioError as exc:
            raise YazioWriteError(str(exc), entry_id) from exc
        return entry_id

    def delete_consumed_items(self, entry_ids: list[str]) -> None:
        """Remove diary entries by id (products, recipes or quick entries alike).

        @param entry_ids: Ids as returned by the API or by ``add_simple_product``.
        @throws YazioAuthError: If called before ``login``.
        """
        self._send("DELETE", "/user/consumed-items", entry_ids)

    def _send(self, method: str, path: str, payload: Any) -> None:
        if not self._logged_in:
            raise YazioAuthError("YazioClient.login() must be called first")
        # Wrapped so the service can react to a failed write without knowing about requests.
        try:
            response = self._http.request(method, f"{BASE_URL}{path}", json=payload, timeout=REQUEST_TIMEOUT_S)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise YazioError(f"{method} {path} failed: {exc}") from exc

    def _get(self, path: str, params: dict[str, str]) -> Any:
        if not self._logged_in:
            raise YazioAuthError("YazioClient.login() must be called first")
        try:
            response = self._http.get(f"{BASE_URL}{path}", params=params, timeout=REQUEST_TIMEOUT_S)
            if response.status_code == 404:
                raise YazioNotFoundError(f"YAZIO has nothing at {path}")
            response.raise_for_status()
        except requests.RequestException as exc:
            raise YazioError(f"GET {path} failed: {exc}") from exc
        return response.json()
