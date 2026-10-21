"""Thin client over the ``garminconnect`` library: one method per endpoint.

Nothing here interprets the data. Responses are returned exactly as the
Garmin Connect API produces them; ``GarminService`` turns them into models.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from garminconnect import Garmin

from personal_trainer.config import GarminSettings

ApiFactory = Callable[..., Garmin]
MfaPrompt = Callable[[], str]


class GarminClientError(RuntimeError):
    """Raised when the client is used in an invalid state (e.g. before login)."""


class GarminClient:
    """Wraps the Garmin Connect session and exposes the endpoints we use."""

    def __init__(self, settings: GarminSettings, api_factory: ApiFactory = Garmin) -> None:
        """
        @param settings: Credentials and token store location.
        @param api_factory: Callable that builds the underlying ``Garmin`` object.
            Injected so tests can substitute a fake without network access.
        """
        self._settings = settings
        self._api_factory = api_factory
        self._api: Garmin | None = None

    def login(self, prompt_mfa: MfaPrompt | None = None) -> None:
        """Authenticate, reusing saved tokens when available.

        On first login the session tokens are written to ``settings.tokenstore``
        so later runs do not need the password or the MFA code.

        @param prompt_mfa: Callable returning the MFA code when Garmin asks for one.
        @throws garminconnect.GarminConnectAuthenticationError: Wrong credentials,
            or no password and no usable token store.
        @throws garminconnect.GarminConnectConnectionError: Network or HTTP failure.
        """
        api = self._api_factory(
            email=self._settings.email,
            password=self._settings.password,
            prompt_mfa=prompt_mfa,
        )
        api.login(tokenstore=str(self._settings.tokenstore))
        self._api = api

    def get_user_summary(self, day: date) -> dict[str, Any]:
        """Daily wellness summary: steps, calories, heart rate, stress, body battery.

        @param day: Calendar day to fetch.
        @return: Raw ``usersummary-service`` response.
        @throws GarminClientError: If called before ``login``.
        """
        return self._require_api().get_user_summary(day.isoformat())

    def get_weigh_ins(self, start: date, end: date) -> dict[str, Any]:
        """Weigh-ins recorded between two dates, inclusive.

        @param start: First day of the range.
        @param end: Last day of the range.
        @return: Raw ``weight-service`` range response.
        @throws GarminClientError: If called before ``login``.
        """
        return self._require_api().get_weigh_ins(start.isoformat(), end.isoformat())

    def get_sleep_data(self, day: date) -> dict[str, Any]:
        """Sleep detail for the night ending on ``day``.

        @param day: Calendar day the sleep belongs to.
        @return: Raw ``sleep-service`` response with ``dailySleepDTO``.
        @throws GarminClientError: If called before ``login``.
        """
        return self._require_api().get_sleep_data(day.isoformat())

    def get_activities_by_date(self, start: date, end: date) -> list[dict[str, Any]]:
        """Recorded activities (workouts) between two dates, inclusive.

        @param start: First day of the range.
        @param end: Last day of the range.
        @return: Raw list of activity summaries, oldest first.
        @throws GarminClientError: If called before ``login``.
        """
        return self._require_api().get_activities_by_date(
            start.isoformat(), end.isoformat(), sortorder="asc"
        )

    def get_user_profile(self) -> dict[str, Any]:
        """Account settings, with sex, birth date and height under ``userData``.

        @return: Raw ``userprofile-service/userprofile/user-settings`` response.
        @throws GarminClientError: If called before ``login``.
        """
        return self._require_api().get_user_profile()

    def _require_api(self) -> Garmin:
        if self._api is None:
            raise GarminClientError("GarminClient.login() must be called first")
        return self._api
