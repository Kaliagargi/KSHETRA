"""Rules about sowing dates."""

from __future__ import annotations

from datetime import date, timedelta

from kshetra.domain.errors import DateInvalid
from kshetra.domain.types import Season, SowingPeriod, SowingSource, User

MAX_AGE = timedelta(days=365)
MAX_SPAN = timedelta(days=31)


def check_sowing(earliest: date | None, latest: date | None, today: date) -> None:
    """Both or neither; not in the future; at most a year ago; at most a month apart."""
    if earliest is None and latest is None:
        return
    if earliest is None or latest is None or earliest > latest:
        raise DateInvalid("sowing")
    if latest > today or earliest < today - MAX_AGE or latest - earliest > MAX_SPAN:
        raise DateInvalid("sowing")


def check_irrigation(day: date, today: date) -> None:
    if day > today or day < today - MAX_AGE:
        raise DateInvalid("irrigation")


def needs_confirmation(user: User, season: Season | None) -> bool:
    """Ask only when the date is an estimate and the user has not turned the question off."""
    return (
        user.confirm_estimates
        and season is not None
        and season.sowing_source is SowingSource.ESTIMATE
    )


def latest_period(period: SowingPeriod, today: date) -> tuple[date, date] | None:
    """The most recent usual sowing period that has begun, as real dates."""
    for year in (today.year, today.year - 1):
        first = date(year, *period.first)
        last = date(year if period.last >= period.first else year + 1, *period.last)
        if first <= today:
            return (first, min(last, today)) if first >= today - MAX_AGE else None
    return None
