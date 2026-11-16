"""Application settings loaded from the ``.env`` file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    """Raised when a required setting is missing or invalid."""


@dataclass(frozen=True)
class GarminSettings:
    """Credentials and token location for Garmin Connect.

    ``password`` may be empty once a token store exists: the library
    restores the saved session without re-authenticating.
    """

    email: str
    password: str | None
    tokenstore: Path

    @classmethod
    def from_env(cls, env: Mapping[str, str], base_dir: Path = PROJECT_ROOT) -> "GarminSettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @param base_dir: Directory used to resolve a relative ``GARMIN_TOKENSTORE``.
        @return: Validated settings.
        @throws ConfigError: If ``GARMIN_LOGIN`` is missing or empty.
        """
        email = (env.get("GARMIN_LOGIN") or "").strip()
        if not email:
            raise ConfigError("GARMIN_LOGIN is not set in .env")

        password = (env.get("GARMIN_PASSWORD") or "").strip() or None
        tokenstore = Path(env.get("GARMIN_TOKENSTORE") or ".garmin_tokens")
        if not tokenstore.is_absolute():
            tokenstore = base_dir / tokenstore

        return cls(email=email, password=password, tokenstore=tokenstore)


def database_path(env: Mapping[str, str], base_dir: Path = PROJECT_ROOT) -> Path:
    """Resolve the SQLite file that stores local history (body measurements).

    @param env: Mapping of environment variables (usually ``os.environ``).
    @param base_dir: Directory used to resolve a relative ``PERSONAL_TRAINER_DB``.
    @return: Absolute path; defaults to ``<project>/personal_trainer.db``.
    """
    path = Path(env.get("PERSONAL_TRAINER_DB") or "personal_trainer.db")
    return path if path.is_absolute() else base_dir / path


def load_database_path(dotenv_path: Path = PROJECT_ROOT / ".env") -> Path:
    """Load ``.env`` from disk and return the SQLite path.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Absolute database path.
    """
    load_dotenv(dotenv_path)
    return database_path(os.environ)


@dataclass(frozen=True)
class TechnogymSettings:
    """Credentials for the Technogym app backend (mywellness.com)."""

    login: str
    password: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "TechnogymSettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: Validated settings.
        @throws ConfigError: If ``TECHNOGYM_LOGIN`` or ``TECHNOGYM_PASSWORD`` is missing.
        """
        login = (env.get("TECHNOGYM_LOGIN") or "").strip()
        password = (env.get("TECHNOGYM_PASSWORD") or "").strip()
        if not login or not password:
            raise ConfigError("TECHNOGYM_LOGIN and TECHNOGYM_PASSWORD must be set in .env")
        return cls(login=login, password=password)


@dataclass(frozen=True)
class YazioSettings:
    """Account credentials for the YAZIO food diary."""

    login: str
    password: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "YazioSettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: Validated settings.
        @throws ConfigError: If ``YAZIO_LOGIN`` or ``YAZIO_PASSWORD`` is missing.
        """
        login = (env.get("YAZIO_LOGIN") or "").strip()
        password = (env.get("YAZIO_PASSWORD") or "").strip()
        if not login or not password:
            raise ConfigError("YAZIO_LOGIN and YAZIO_PASSWORD must be set in .env")
        return cls(login=login, password=password)


@dataclass(frozen=True)
class YazioSearchSettings:
    """Parameters YAZIO's product search takes besides the query; ``countries`` decides the languages returned.

    Kept apart from ``YazioSettings`` so the diary commands work without them. No defaults:
    ``sex`` belongs to the person of this clone, and YAZIO rejects a search without
    ``sex`` or ``countries`` (HTTP 400, verified 2026-10-18).
    """

    sex: str
    countries: str
    locales: str | None

    SEXES = ("male", "female")

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "YazioSearchSettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: Validated settings; ``locales`` is ``None`` when ``YAZIO_SEARCH_LOCALES`` is missing or blank.
        @throws ConfigError: If ``YAZIO_SEARCH_SEX`` or ``YAZIO_SEARCH_COUNTRIES`` is missing or blank,
            or ``YAZIO_SEARCH_SEX`` is not ``male`` or ``female``.
        """
        sex = (env.get("YAZIO_SEARCH_SEX") or "").strip()
        countries = (env.get("YAZIO_SEARCH_COUNTRIES") or "").strip()
        if not sex or not countries:
            raise ConfigError("YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES must be set in .env")
        # Caught here, a typo exits before the login instead of as an HTTP 400 from YAZIO.
        if sex not in cls.SEXES:
            raise ConfigError(f"YAZIO_SEARCH_SEX must be male or female, got {sex!r}")
        return cls(sex=sex, countries=countries, locales=(env.get("YAZIO_SEARCH_LOCALES") or "").strip() or None)


@dataclass(frozen=True)
class YazioCardioSettings:
    """Which YAZIO workouts count as cardio: only their active kcal enter the energy numbers.

    Kept apart from ``YazioSettings``: it has a default and needs no credentials.
    """

    trainings: tuple[str, ...]

    # Strength sessions and walks are left out by choice (LB-121), not for lack of data.
    DEFAULT_TRAININGS = ("running", "cycling")

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "YazioCardioSettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: The names of ``YAZIO_CARDIO_TRAININGS`` (comma separated, as YAZIO spells them in
            ``pt cardio-kcal --all``), lower case, without repeats; the default when missing or blank.
        @throws ConfigError: If ``YAZIO_CARDIO_TRAININGS`` is set and holds no name.
        """
        raw = (env.get("YAZIO_CARDIO_TRAININGS") or "").strip()
        if not raw:
            return cls(trainings=cls.DEFAULT_TRAININGS)
        # dict.fromkeys drops repeats and keeps the order written.
        names = tuple(dict.fromkeys(name.strip().lower() for name in raw.split(",") if name.strip()))
        if not names:
            raise ConfigError(f"YAZIO_CARDIO_TRAININGS must list workout names separated by commas, got {raw!r}")
        return cls(trainings=names)


@dataclass(frozen=True)
class HevySettings:
    """API key for the Hevy workout tracker (https://api.hevyapp.com)."""

    api_key: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "HevySettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: Validated settings.
        @throws ConfigError: If ``HEVY_API_KEY`` is missing or blank.
        """
        api_key = (env.get("HEVY_API_KEY") or "").strip()
        if not api_key:
            raise ConfigError("HEVY_API_KEY must be set in .env")
        return cls(api_key=api_key)


@dataclass(frozen=True)
class GrocySettings:
    """Instance and API key of the Grocy household pantry, plus how far back ``grocy sync`` reads the diary."""

    url: str
    api_key: str
    sync_lookback_days: int

    DEFAULT_SYNC_LOOKBACK_DAYS = 7

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "GrocySettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: Validated settings; ``url`` has no trailing slash.
        @throws ConfigError: If ``GROCY_URL`` or ``GROCY_API_KEY`` is missing or blank, or
            ``GROCY_SYNC_LOOKBACK_DAYS`` is not a positive integer.
        """
        url = (env.get("GROCY_URL") or "").strip().rstrip("/")
        api_key = (env.get("GROCY_API_KEY") or "").strip()
        if not url or not api_key:
            raise ConfigError("GROCY_URL and GROCY_API_KEY must be set in .env")

        raw_days = (env.get("GROCY_SYNC_LOOKBACK_DAYS") or "").strip() or str(cls.DEFAULT_SYNC_LOOKBACK_DAYS)
        try:
            days = int(raw_days)
        except ValueError as exc:
            raise ConfigError(f"GROCY_SYNC_LOOKBACK_DAYS must be an integer, got {raw_days!r}") from exc
        if days <= 0:
            raise ConfigError(f"GROCY_SYNC_LOOKBACK_DAYS must be above 0, got {days}")
        return cls(url=url, api_key=api_key, sync_lookback_days=days)


@dataclass(frozen=True)
class PubMedSettings:
    """Optional API key for NCBI E-utilities (PubMed).

    The key is not required: without it NCBI allows 3 requests per second,
    with it 10, and the client paces itself to match.
    """

    api_key: str | None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "PubMedSettings":
        """Build settings from environment variables.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: Settings; ``api_key`` is ``None`` when ``NCBI_API_KEY`` is missing or blank.
        """
        return cls(api_key=(env.get("NCBI_API_KEY") or "").strip() or None)


@dataclass(frozen=True)
class EasyCoopSettings:
    """Connection and crawl pacing for the EasyCoop GraphQL API (Coop Alleanza 3.0 online shop).

    No credentials: the catalogue is public. Every field has a default, so the
    ``EASYCOOP_*`` variables are only needed to override them.
    """

    base_url: str
    store: str
    page_size: int
    prices_page_size: int
    request_delay_s: float

    DEFAULT_BASE_URL = "https://www.easycoop.com"
    DEFAULT_STORE = "c_901"
    DEFAULT_PAGE_SIZE = 100
    # The price-only crawl asks for no attributes, so pages are light (about 3 s
    # for 500 products, measured 2026-10-09) and the shop's attribute errors
    # cannot occur: the largest page keeps it to about 25 requests.
    DEFAULT_PRICES_PAGE_SIZE = 500
    # Above 500 the API silently answers total_count 0 with no items, which
    # would look like an empty catalogue instead of an error.
    MAX_PAGE_SIZE = 500
    DEFAULT_REQUEST_DELAY_S = 1.0

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "EasyCoopSettings":
        """Build settings from environment variables, falling back to the defaults.

        @param env: Mapping of environment variables (usually ``os.environ``).
        @return: Validated settings.
        @throws ConfigError: If ``EASYCOOP_PAGE_SIZE`` or ``EASYCOOP_PRICES_PAGE_SIZE`` is not
            an integer in 1-500, or ``EASYCOOP_REQUEST_DELAY_S`` is not a non-negative number.
        """
        base_url = (env.get("EASYCOOP_BASE_URL") or "").strip().rstrip("/") or cls.DEFAULT_BASE_URL
        store = (env.get("EASYCOOP_STORE") or "").strip() or cls.DEFAULT_STORE
        page_size = cls._page_size(env, "EASYCOOP_PAGE_SIZE", cls.DEFAULT_PAGE_SIZE)
        prices_page_size = cls._page_size(env, "EASYCOOP_PRICES_PAGE_SIZE", cls.DEFAULT_PRICES_PAGE_SIZE)

        raw_delay = (env.get("EASYCOOP_REQUEST_DELAY_S") or "").strip() or str(cls.DEFAULT_REQUEST_DELAY_S)
        try:
            delay = float(raw_delay)
        except ValueError as exc:
            raise ConfigError(f"EASYCOOP_REQUEST_DELAY_S must be a number of seconds, got {raw_delay!r}") from exc
        if delay < 0:
            raise ConfigError(f"EASYCOOP_REQUEST_DELAY_S must not be negative, got {delay}")

        return cls(
            base_url=base_url, store=store, page_size=page_size, prices_page_size=prices_page_size, request_delay_s=delay
        )

    @classmethod
    def _page_size(cls, env: Mapping[str, str], name: str, default: int) -> int:
        """Read one page-size variable, falling back to ``default``.

        @throws ConfigError: If the value is not an integer in 1-500.
        """
        raw = (env.get(name) or "").strip() or str(default)
        try:
            page_size = int(raw)
        except ValueError as exc:
            raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
        if not 1 <= page_size <= cls.MAX_PAGE_SIZE:
            raise ConfigError(f"{name} must be between 1 and {cls.MAX_PAGE_SIZE}, got {page_size}")
        return page_size


def load_garmin_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> GarminSettings:
    """Load ``.env`` from disk and return the Garmin settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated Garmin settings.
    @throws ConfigError: If required variables are missing.
    """
    load_dotenv(dotenv_path)
    return GarminSettings.from_env(os.environ)


def load_technogym_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> TechnogymSettings:
    """Load ``.env`` from disk and return the Technogym settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated Technogym settings.
    @throws ConfigError: If required variables are missing.
    """
    load_dotenv(dotenv_path)
    return TechnogymSettings.from_env(os.environ)


def load_yazio_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> YazioSettings:
    """Load ``.env`` from disk and return the YAZIO settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated YAZIO settings.
    @throws ConfigError: If required variables are missing.
    """
    load_dotenv(dotenv_path)
    return YazioSettings.from_env(os.environ)


def load_yazio_search_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> YazioSearchSettings:
    """Load ``.env`` from disk and return the YAZIO product search settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated search settings.
    @throws ConfigError: If ``YAZIO_SEARCH_SEX`` or ``YAZIO_SEARCH_COUNTRIES`` is missing.
    """
    load_dotenv(dotenv_path)
    return YazioSearchSettings.from_env(os.environ)


def load_yazio_cardio_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> YazioCardioSettings:
    """Load ``.env`` from disk and return which YAZIO workouts count as cardio.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated settings; the default list without ``YAZIO_CARDIO_TRAININGS``.
    @throws ConfigError: If ``YAZIO_CARDIO_TRAININGS`` holds no name.
    """
    load_dotenv(dotenv_path)
    return YazioCardioSettings.from_env(os.environ)


def load_hevy_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> HevySettings:
    """Load ``.env`` from disk and return the Hevy settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated Hevy settings.
    @throws ConfigError: If ``HEVY_API_KEY`` is missing.
    """
    load_dotenv(dotenv_path)
    return HevySettings.from_env(os.environ)


def load_grocy_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> GrocySettings:
    """Load ``.env`` from disk and return the Grocy settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated Grocy settings.
    @throws ConfigError: If a ``GROCY_*`` variable is missing or invalid.
    """
    load_dotenv(dotenv_path)
    return GrocySettings.from_env(os.environ)


def load_pubmed_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> PubMedSettings:
    """Load ``.env`` from disk and return the PubMed settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Settings, with or without an API key.
    """
    load_dotenv(dotenv_path)
    return PubMedSettings.from_env(os.environ)


def load_easycoop_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> EasyCoopSettings:
    """Load ``.env`` from disk and return the EasyCoop settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated EasyCoop settings.
    @throws ConfigError: If an ``EASYCOOP_*`` override is invalid.
    """
    load_dotenv(dotenv_path)
    return EasyCoopSettings.from_env(os.environ)
