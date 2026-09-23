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


def load_hevy_settings(dotenv_path: Path = PROJECT_ROOT / ".env") -> HevySettings:
    """Load ``.env`` from disk and return the Hevy settings.

    @param dotenv_path: Path of the ``.env`` file to read.
    @return: Validated Hevy settings.
    @throws ConfigError: If ``HEVY_API_KEY`` is missing.
    """
    load_dotenv(dotenv_path)
    return HevySettings.from_env(os.environ)
