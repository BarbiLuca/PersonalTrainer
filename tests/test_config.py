from pathlib import Path

import pytest

from personal_trainer.config import ConfigError, GarminSettings


def test_from_env_builds_settings_with_relative_tokenstore():
    settings = GarminSettings.from_env(
        {"GARMIN_LOGIN": " me@example.com ", "GARMIN_PASSWORD": "pw", "GARMIN_TOKENSTORE": "tok"},
        base_dir=Path("/proj"),
    )
    assert settings.email == "me@example.com"
    assert settings.password == "pw"
    assert settings.tokenstore == Path("/proj/tok")


def test_from_env_treats_empty_password_as_none():
    settings = GarminSettings.from_env({"GARMIN_LOGIN": "me@example.com", "GARMIN_PASSWORD": ""})
    assert settings.password is None


def test_from_env_raises_when_email_missing():
    with pytest.raises(ConfigError):
        GarminSettings.from_env({"GARMIN_PASSWORD": "pw"})


def test_database_path_defaults_to_project_root():
    from personal_trainer.config import database_path

    assert database_path({}, base_dir=Path("/proj")) == Path("/proj/personal_trainer.db")


def test_database_path_honours_absolute_override():
    from personal_trainer.config import database_path

    assert database_path({"PERSONAL_TRAINER_DB": "/data/x.db"}, base_dir=Path("/proj")) == Path("/data/x.db")


def test_technogym_from_env_requires_both_credentials():
    from personal_trainer.config import TechnogymSettings

    assert TechnogymSettings.from_env({"TECHNOGYM_LOGIN": "a", "TECHNOGYM_PASSWORD": "b"}).login == "a"
    with pytest.raises(ConfigError):
        TechnogymSettings.from_env({"TECHNOGYM_LOGIN": "a"})


def test_hevy_from_env_requires_api_key():
    from personal_trainer.config import HevySettings

    assert HevySettings.from_env({"HEVY_API_KEY": "k"}).api_key == "k"
    with pytest.raises(ConfigError):
        HevySettings.from_env({})
    with pytest.raises(ConfigError):
        HevySettings.from_env({"HEVY_API_KEY": "  "})
