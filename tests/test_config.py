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


def test_easycoop_from_env_uses_defaults():
    from personal_trainer.config import EasyCoopSettings

    settings = EasyCoopSettings.from_env({})
    assert settings == EasyCoopSettings(
        base_url="https://www.easycoop.com", store="c_901", page_size=100, prices_page_size=500, request_delay_s=1.0
    )


def test_easycoop_from_env_reads_overrides_and_strips_trailing_slash():
    from personal_trainer.config import EasyCoopSettings

    settings = EasyCoopSettings.from_env(
        {
            "EASYCOOP_BASE_URL": "https://example.test/ ",
            "EASYCOOP_STORE": "c_902",
            "EASYCOOP_PAGE_SIZE": "500",
            "EASYCOOP_PRICES_PAGE_SIZE": "250",
            "EASYCOOP_REQUEST_DELAY_S": "0.5",
        }
    )
    assert (
        settings.base_url, settings.store, settings.page_size, settings.prices_page_size, settings.request_delay_s
    ) == ("https://example.test", "c_902", 500, 250, 0.5)


@pytest.mark.parametrize("page_size", ["0", "501", "-1", "abc", "1.5"])
def test_easycoop_from_env_rejects_page_size_outside_1_to_500(page_size):
    from personal_trainer.config import EasyCoopSettings

    with pytest.raises(ConfigError, match="EASYCOOP_PAGE_SIZE"):
        EasyCoopSettings.from_env({"EASYCOOP_PAGE_SIZE": page_size})


@pytest.mark.parametrize("page_size", ["0", "501", "abc"])
def test_easycoop_from_env_rejects_prices_page_size_outside_1_to_500(page_size):
    from personal_trainer.config import EasyCoopSettings

    with pytest.raises(ConfigError, match="EASYCOOP_PRICES_PAGE_SIZE"):
        EasyCoopSettings.from_env({"EASYCOOP_PRICES_PAGE_SIZE": page_size})


@pytest.mark.parametrize("delay", ["-1", "abc"])
def test_easycoop_from_env_rejects_negative_or_non_numeric_delay(delay):
    from personal_trainer.config import EasyCoopSettings

    with pytest.raises(ConfigError, match="EASYCOOP_REQUEST_DELAY_S"):
        EasyCoopSettings.from_env({"EASYCOOP_REQUEST_DELAY_S": delay})


def test_pubmed_from_env_reads_optional_api_key():
    from personal_trainer.config import PubMedSettings

    assert PubMedSettings.from_env({"NCBI_API_KEY": " abc123 "}).api_key == "abc123"


def test_pubmed_from_env_treats_missing_or_blank_key_as_none():
    from personal_trainer.config import PubMedSettings

    assert PubMedSettings.from_env({}).api_key is None
    assert PubMedSettings.from_env({"NCBI_API_KEY": "  "}).api_key is None


def test_grocy_from_env_reads_url_key_and_default_lookback():
    from personal_trainer.config import GrocySettings

    settings = GrocySettings.from_env({"GROCY_URL": " https://grocy.example.test/ ", "GROCY_API_KEY": " k "})
    assert settings == GrocySettings(url="https://grocy.example.test", api_key="k", sync_lookback_days=7)


def test_grocy_from_env_reads_lookback_override():
    from personal_trainer.config import GrocySettings

    env = {"GROCY_URL": "https://g.test", "GROCY_API_KEY": "k", "GROCY_SYNC_LOOKBACK_DAYS": "14"}
    assert GrocySettings.from_env(env).sync_lookback_days == 14


@pytest.mark.parametrize(
    "env",
    [{}, {"GROCY_URL": "https://g.test"}, {"GROCY_API_KEY": "k"}, {"GROCY_URL": " ", "GROCY_API_KEY": "k"}],
)
def test_grocy_from_env_requires_url_and_api_key(env):
    from personal_trainer.config import GrocySettings

    with pytest.raises(ConfigError, match="GROCY_URL and GROCY_API_KEY"):
        GrocySettings.from_env(env)


@pytest.mark.parametrize("days", ["abc", "1.5", "0", "-3"])
def test_grocy_from_env_rejects_non_positive_or_non_integer_lookback(days):
    from personal_trainer.config import GrocySettings

    env = {"GROCY_URL": "https://g.test", "GROCY_API_KEY": "k", "GROCY_SYNC_LOOKBACK_DAYS": days}
    with pytest.raises(ConfigError, match="GROCY_SYNC_LOOKBACK_DAYS"):
        GrocySettings.from_env(env)


def test_yazio_search_from_env_reads_sex_countries_and_locales():
    from personal_trainer.config import YazioSearchSettings

    env = {"YAZIO_SEARCH_SEX": " male ", "YAZIO_SEARCH_COUNTRIES": " IT ", "YAZIO_SEARCH_LOCALES": " it_IT "}
    assert YazioSearchSettings.from_env(env) == YazioSearchSettings(sex="male", countries="IT", locales="it_IT")


def test_yazio_search_from_env_treats_missing_or_blank_locales_as_none():
    from personal_trainer.config import YazioSearchSettings

    env = {"YAZIO_SEARCH_SEX": "female", "YAZIO_SEARCH_COUNTRIES": "IT"}
    assert YazioSearchSettings.from_env(env).locales is None
    assert YazioSearchSettings.from_env({**env, "YAZIO_SEARCH_LOCALES": "  "}).locales is None


@pytest.mark.parametrize(
    "env",
    [{}, {"YAZIO_SEARCH_SEX": "male"}, {"YAZIO_SEARCH_COUNTRIES": "IT"}, {"YAZIO_SEARCH_SEX": " ", "YAZIO_SEARCH_COUNTRIES": "IT"}],
)
def test_yazio_search_from_env_requires_sex_and_countries(env):
    from personal_trainer.config import YazioSearchSettings

    with pytest.raises(ConfigError, match="YAZIO_SEARCH_SEX and YAZIO_SEARCH_COUNTRIES"):
        YazioSearchSettings.from_env(env)


def test_yazio_search_from_env_rejects_a_sex_yazio_does_not_know():
    from personal_trainer.config import YazioSearchSettings

    with pytest.raises(ConfigError, match="YAZIO_SEARCH_SEX must be male or female"):
        YazioSearchSettings.from_env({"YAZIO_SEARCH_SEX": "m", "YAZIO_SEARCH_COUNTRIES": "IT"})


def test_yazio_cardio_from_env_defaults_to_running_and_cycling():
    from personal_trainer.config import YazioCardioSettings

    assert YazioCardioSettings.from_env({}).trainings == ("running", "cycling")
    assert YazioCardioSettings.from_env({"YAZIO_CARDIO_TRAININGS": "  "}).trainings == ("running", "cycling")


def test_yazio_cardio_from_env_reads_a_comma_separated_list():
    from personal_trainer.config import YazioCardioSettings

    env = {"YAZIO_CARDIO_TRAININGS": " running, Cycling ,walking,running,"}
    assert YazioCardioSettings.from_env(env).trainings == ("running", "cycling", "walking")


def test_yazio_cardio_from_env_rejects_a_list_without_names():
    from personal_trainer.config import YazioCardioSettings

    with pytest.raises(ConfigError, match="YAZIO_CARDIO_TRAININGS"):
        YazioCardioSettings.from_env({"YAZIO_CARDIO_TRAININGS": " , "})
