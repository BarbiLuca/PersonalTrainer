"""Typed model for one body circumference reading."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# Tape-measure sites we track. Kept as a fixed set so typos fail fast
# instead of silently creating a new series in the history.
SITES: tuple[str, ...] = ("neck", "chest", "waist", "hips", "arm", "thigh")


class InvalidMeasurementError(ValueError):
    """Raised when a site is unknown or a value is not a plausible circumference."""


@dataclass(frozen=True)
class Measurement:
    """One circumference reading, in centimetres, for one site on one day."""

    day: date
    site: str
    value_cm: float

    def __post_init__(self) -> None:
        if self.site not in SITES:
            raise InvalidMeasurementError(f"unknown site {self.site!r}; expected one of {', '.join(SITES)}")
        if not 10 <= self.value_cm <= 250:
            raise InvalidMeasurementError(f"{self.site}={self.value_cm} cm is outside the plausible 10-250 range")


def parse_assignment(text: str, day: date) -> Measurement:
    """Turn a CLI token like ``waist=98`` into a ``Measurement``.

    @param text: ``site=value`` with the value in centimetres (``.`` or ``,`` decimal separator).
    @param day: Day the reading was taken.
    @return: Validated measurement.
    @throws InvalidMeasurementError: If the token is malformed, the site is unknown or the value implausible.
    """
    site, sep, raw = text.partition("=")
    if not sep or not raw:
        raise InvalidMeasurementError(f"expected site=value, got {text!r}")
    try:
        value = float(raw.replace(",", "."))
    except ValueError as exc:
        raise InvalidMeasurementError(f"{raw!r} is not a number") from exc
    return Measurement(day=day, site=site.strip().lower(), value_cm=value)
