"""Business-day arithmetic for Arab country weekends and project holidays.

Admin sites for Arab countries count working days -- due dates, SLA targets,
leave -- and the weekend differs by country.  :func:`get_weekend` answers with
weekday numbers in Python's own convention (``date.weekday()``: ``0`` = Monday
through ``6`` = Sunday) from this table:

| Code | Country | Weekend | Weekday numbers |
| --- | --- | --- | --- |
| ``SA`` | Saudi Arabia | Friday, Saturday | ``(4, 5)`` |
| ``EG`` | Egypt | Friday, Saturday | ``(4, 5)`` |
| ``JO`` | Jordan | Friday, Saturday | ``(4, 5)`` |
| ``KW`` | Kuwait | Friday, Saturday | ``(4, 5)`` |
| ``QA`` | Qatar | Friday, Saturday | ``(4, 5)`` |
| ``BH`` | Bahrain | Friday, Saturday | ``(4, 5)`` |
| ``OM`` | Oman | Friday, Saturday | ``(4, 5)`` |
| ``AE`` | United Arab Emirates | Saturday, Sunday (since 2022) | ``(5, 6)`` |
| ``MA`` | Morocco | Saturday, Sunday | ``(5, 6)`` |
| any other code | fallback | Saturday, Sunday | ``(5, 6)`` |

The table records the weekend each country currently applies: seven of the
nine follow the Friday--Saturday working week, the UAE moved to the
international Saturday--Sunday weekend in January 2022, and Morocco's weekend
is Saturday--Sunday.  The fallback is Saturday--Sunday -- the same default
``django_rtl_admin.calendar`` uses for the admin calendar widget (CLDR
territory ``001``) -- so an unlisted country is never treated as if every day
were a weekend.

Two things are easy to mix up, so they are worth repeating:

* This module counts *working days* and speaks ``0`` = Monday.  The admin
  calendar widget is configured by ``RTL_ADMIN["WEEKEND_DAYS"]`` and speaks
  ``0`` = Sunday (``Date.prototype.getDay()``).  The two settings are
  independent and their numbers are not interchangeable.
* Projects override the table per country through the separate
  ``RTL_ADMIN_WEEKEND`` setting -- a mapping of country code to weekend days,
  for example ``RTL_ADMIN_WEEKEND = {"EG": (5, 6)}``.  Unknown country codes
  and malformed values are reported by system check ``rtl_admin.E003`` and
  ignored at runtime (with a logged warning), so a typo cannot silently move
  a deadline.

No holiday data ships with this package, and that is deliberate: Eid
al-Fitr, Eid al-Adha, the Islamic New Year, the Prophet's Birthday and, in
some countries, the start of Ramadan follow a *lunar* calendar that each
country's moon-sighting authority announces shortly before the date, and the
Gregorian date slides back by about eleven days every year.  A table baked
into a generic package would be wrong for every year after the one it was
written for, would disagree between neighbouring countries that begin the
month on different days, and would force a religious-calendar policy on
projects that must choose their own.  Projects therefore pass their own
``holidays`` -- a leave calendar, the official gazette, or a dedicated holiday
package -- as dates, ``(start, end)`` ranges, or a predicate.

Every helper accepts a plain ``date`` or an aware ``datetime``.  A datetime is
read in the *active* time zone (``settings.TIME_ZONE``, or the zone activated
by ``django.utils.timezone.override``), so 23:30 UTC is Friday in
``Asia/Riyadh`` and Thursday in ``UTC``.  Helpers that return a value keep the
type, wall-clock time and UTC offset of their input: the calendar day moves
only by the requested business-day arithmetic, so adding ``0`` days returns
the exact value that went in, and the result read back in the same active
time zone always falls on the computed business day.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any, TypeAlias, overload

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext_lazy

logger = logging.getLogger("django_rtl_admin")

#: Name of the project setting that overrides :data:`WEEKENDS` per country.
WEEKEND_SETTINGS_KEY = "RTL_ADMIN_WEEKEND"

#: Valid weekday numbers (``0`` = Monday .. ``6`` = Sunday).
WEEKDAYS: tuple[int, ...] = tuple(range(7))

#: Built-in weekends: ISO 3166-1 alpha-2 code -> weekday numbers (``0`` = Monday).
WEEKENDS: dict[str, tuple[int, ...]] = {
    "SA": (4, 5),
    "EG": (4, 5),
    "JO": (4, 5),
    "KW": (4, 5),
    "QA": (4, 5),
    "BH": (4, 5),
    "OM": (4, 5),
    "AE": (5, 6),
    "MA": (5, 6),
}

#: Weekend used for every country outside :data:`WEEKENDS` (Saturday, Sunday).
DEFAULT_WEEKEND: tuple[int, ...] = (5, 6)

#: Country code that always resolves to :data:`DEFAULT_WEEKEND`.  ``ZZ`` is an
#: unassigned ISO 3166-1 code, so it can never collide with a real country.
FALLBACK_COUNTRY = "ZZ"

#: One holiday date; the range form is an inclusive ``(start, end)`` pair.
HolidayRange: TypeAlias = "tuple[date, date]"

#: Project-supplied holidays: dates, inclusive ``(start, end)`` ranges, or a
#: ``day -> bool`` predicate answering "is this day a holiday?".
Holidays: TypeAlias = "Iterable[date | HolidayRange] | Callable[[date], bool]"

#: Validation message: an English msgid resolved through the shipped catalogs
#: when it is rendered, so an Arabic page shows Arabic and an English page
#: English.  The message code is :data:`BusinessDayValidator.code`.
BUSINESS_DAY_MESSAGE = gettext_lazy(
    "This date is a weekend day or a public holiday; choose a business day instead."
)

#: Safety net against pathological input (a predicate calling every day a
#: holiday): ``abs(n) * 7`` steps plus a whole year is far more than weekends
#: and realistic closures can consume, and it turns a hang into a clear error.
_MAX_SCAN_DAYS = 366

#: Counts beyond this are rejected instead of walking day by day for years.
#: A million business days is about 3,800 calendar years.
_MAX_BUSINESS_DAYS = 1_000_000


def _country_code(country: Any) -> str:
    """Normalize a country code, or raise ``ValueError`` for unusable input."""
    if isinstance(country, str):
        code = country.strip().upper()
        if code:
            return code
    raise ValueError(
        "country must be a non-empty ISO 3166-1 alpha-2 code such as 'SA'; "
        f"built-in countries are {', '.join(sorted(WEEKENDS))}."
    )


def parse_weekend(value: Any) -> tuple[int, ...] | None:
    """Normalize a weekend spec, or return ``None`` when it is malformed.

    A valid spec is a non-empty collection of weekday integers ``0`` (Monday)
    to ``6`` (Sunday) that leaves at least one working day.  Order is
    preserved and duplicates are dropped.  A bare string, a mapping key, a
    bool, an empty collection and a seven-day "weekend" are all rejected.
    """
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Iterable):
        return None
    days: list[int] = []
    for day in value:
        if not isinstance(day, int) or isinstance(day, bool) or not 0 <= day <= 6:
            return None
        if day not in days:
            days.append(day)
    if not days or len(days) == len(WEEKDAYS):
        return None
    return tuple(days)


def is_valid_weekend(value: Any) -> bool:
    """Return ``True`` when ``value`` is a weekend spec :func:`parse_weekend` accepts."""
    return parse_weekend(value) is not None


def _configured_weekends() -> dict[str, Any] | None:
    """The project's ``RTL_ADMIN_WEEKEND`` mapping, keyed by upper-case country code.

    Returns ``None`` when the setting is absent or unusable; non-string keys
    are dropped (system check ``rtl_admin.E003`` reports them).
    """
    configured: Any = getattr(settings, WEEKEND_SETTINGS_KEY, None)
    if configured is None:
        return None
    if isinstance(configured, Mapping):
        return {
            key.strip().upper(): value for key, value in configured.items() if isinstance(key, str)
        }
    logger.warning(
        "Ignoring %s = %r: expected a mapping of country code to weekend days.",
        WEEKEND_SETTINGS_KEY,
        configured,
    )
    return None


def get_weekend(country: str) -> tuple[int, ...]:
    """Return the weekend weekday numbers (``0`` = Monday .. ``6`` = Sunday).

    ``RTL_ADMIN_WEEKEND`` overrides the built-in table for a country it
    lists::

        RTL_ADMIN_WEEKEND = {"EG": (5, 6)}

    An override is honoured only for a country in :data:`WEEKENDS`; unknown
    country codes fall back to :data:`DEFAULT_WEEKEND`, and a malformed value
    is ignored with a logged warning.  System check ``rtl_admin.E003`` reports
    both problems at ``manage.py check`` time.

    >>> get_weekend("SA")
    (4, 5)
    >>> get_weekend("ae")
    (5, 6)
    >>> get_weekend("ZZ")
    (5, 6)
    """
    code = _country_code(country)
    configured = _configured_weekends()
    if configured is not None and code in WEEKENDS and code in configured:
        parsed = parse_weekend(configured[code])
        if parsed is not None:
            return parsed
        logger.warning(
            "Ignoring %s[%r] = %r: expected a non-empty collection of weekday "
            "numbers 0 (Monday) to 6 (Sunday), leaving at least one working day.",
            WEEKEND_SETTINGS_KEY,
            code,
            configured[code],
        )
    return WEEKENDS.get(code, DEFAULT_WEEKEND)


def _to_date(value: Any) -> date:
    """The calendar day an input stands for, reading datetimes in the active time zone."""
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            return timezone.localtime(value).date()
        return value.date()
    if isinstance(value, date):
        return value
    raise TypeError(f"expected a date or datetime, got {type(value).__name__}.")


def _holiday_predicate(holidays: Holidays | None) -> Callable[[date], bool] | None:
    """Build one ``day -> bool`` predicate from the supported holiday inputs."""
    if holidays is None:
        return None
    if callable(holidays):
        return holidays
    if not isinstance(holidays, Iterable):
        raise TypeError(
            "holidays must be an iterable of dates and (start, end) ranges, "
            f"a day -> bool callable, or None, got {type(holidays).__name__}."
        )
    dates: set[date] = set()
    ranges: list[HolidayRange] = []
    for item in holidays:
        if isinstance(item, (date, datetime)):
            dates.add(_to_date(item))
        elif (
            isinstance(item, Sequence)
            and not isinstance(item, (str, bytes, bytearray))
            and len(item) == 2
            and all(isinstance(part, (date, datetime)) for part in item)
        ):
            first, last = _to_date(item[0]), _to_date(item[1])
            ranges.append((first, last) if first <= last else (last, first))
        else:
            raise TypeError(
                f"holidays must contain dates or (start, end) date ranges, got {item!r}."
            )
    if not dates and not ranges:
        return None
    return lambda day: day in dates or any(first <= day <= last for first, last in ranges)


def _is_business(
    day: date, weekend: frozenset[int], holiday: Callable[[date], bool] | None
) -> bool:
    """One day's verdict: outside the weekend and not a project holiday."""
    if day.weekday() in weekend:
        return False
    return holiday is None or not holiday(day)


def _count_business_days(
    first: date, last: date, weekend: frozenset[int], holiday: Callable[[date], bool] | None
) -> int:
    """Business days in the half-open span ``[first, last)``."""
    count = 0
    current = first
    while current < last:
        if _is_business(current, weekend, holiday):
            count += 1
        current += timedelta(days=1)
    return count


def _shift(
    day: date, n: int, weekend: frozenset[int], holiday: Callable[[date], bool] | None
) -> date:
    """Move ``day`` by ``n`` business days (identity for ``n == 0``)."""
    if n == 0:
        return day
    remaining = abs(n)
    if remaining > _MAX_BUSINESS_DAYS:
        raise ValueError(
            f"n is too large: {n} exceeds the limit of "
            f"{_MAX_BUSINESS_DAYS:,} business days in either direction."
        )
    direction = 1 if n > 0 else -1
    current = day
    scanned = 0
    limit = remaining * 7 + _MAX_SCAN_DAYS
    while remaining:
        current += timedelta(days=direction)
        scanned += 1
        if scanned > limit:
            raise ValueError(
                f"No business day found within {limit} days of {day.isoformat()}; "
                "the holidays argument excludes every candidate day."
            )
        if _is_business(current, weekend, holiday):
            remaining -= 1
    return current


def _require_count(n: Any) -> int:
    """Validate the requested number of business days."""
    if not isinstance(n, int) or isinstance(n, bool):
        raise TypeError(f"n must be an integer number of business days, got {n!r}.")
    return n


def is_business_day(
    day: date | datetime, *, country: str, holidays: Holidays | None = None
) -> bool:
    """Is ``day`` a working day for ``country``, given the project's ``holidays``?

    A day is a business day when it is outside the country's weekend (see
    :func:`get_weekend`) and the ``holidays`` argument does not claim it.
    Aware datetimes are read in the active time zone; a plain date or a naive
    datetime is read as the calendar day it already names.

    >>> from datetime import date
    >>> is_business_day(date(2024, 1, 5), country="SA")   # a Friday in Riyadh
    False
    >>> is_business_day(date(2024, 1, 4), country="SA")
    True
    """
    weekend = frozenset(get_weekend(country))
    return _is_business(_to_date(day), weekend, _holiday_predicate(holidays))


@overload
def add_business_days(
    day: datetime, n: int, *, country: str, holidays: Holidays | None = None
) -> datetime: ...


@overload
def add_business_days(
    day: date, n: int, *, country: str, holidays: Holidays | None = None
) -> date: ...


def add_business_days(
    day: date | datetime, n: int, *, country: str, holidays: Holidays | None = None
) -> date | datetime:
    """Move ``day`` forward (``n > 0``) or backward (``n < 0``) by ``n`` business days.

    ``n == 0`` returns ``day`` unchanged, weekends and holidays included; a
    date input returns a date and a datetime input returns a datetime on the
    same wall-clock time and UTC offset as the input, so the calendar day
    moves only by the business days actually counted.

    >>> from datetime import date
    >>> add_business_days(date(2024, 1, 4), 1, country="SA")    # Thursday -> Sunday
    datetime.date(2024, 1, 7)
    >>> add_business_days(date(2024, 1, 8), -2, country="SA")   # skips Fri and Sat
    datetime.date(2024, 1, 4)
    """
    count = _require_count(n)
    weekend = frozenset(get_weekend(country))
    holiday = _holiday_predicate(holidays)
    first = _to_date(day)
    target = _shift(first, count, weekend, holiday)
    if isinstance(day, datetime):
        # A timedelta in whole days keeps the wall-clock time and offset: the
        # result's active-time-zone date is exactly ``target`` and n = 0 is
        # the identity, so no conversion ever shifts a day on its own.
        return day + (target - first)
    return target


def business_days_between(
    start: date | datetime,
    end: date | datetime,
    *,
    country: str,
    holidays: Holidays | None = None,
    inclusive: bool = False,
) -> int:
    """Count the business days between ``start`` and ``end``.

    By default the count covers the half-open range ``[start, end)``: the
    start day counts when it is a business day and the end day does not.
    ``inclusive=True`` counts ``[start, end]`` instead.  When ``end``
    precedes ``start`` the result is negative, and both dates are read in the
    active time zone when they are aware datetimes.

    Saudi Arabia's working week runs Sunday to Thursday, so the weekend in
    between is skipped twice over:

    >>> from datetime import date
    >>> business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA")
    2
    >>> business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA", inclusive=True)
    3
    """
    first = _to_date(start)
    last = _to_date(end)
    weekend = frozenset(get_weekend(country))
    holiday = _holiday_predicate(holidays)
    sign = 1
    if last < first:
        first, last = last, first
        sign = -1
    if inclusive:
        return sign * _count_business_days(first, last + timedelta(days=1), weekend, holiday)
    return sign * _count_business_days(first, last, weekend, holiday)


@overload
def next_business_day(
    day: datetime, *, country: str, holidays: Holidays | None = None
) -> datetime: ...


@overload
def next_business_day(day: date, *, country: str, holidays: Holidays | None = None) -> date: ...


def next_business_day(
    day: date | datetime, *, country: str, holidays: Holidays | None = None
) -> date | datetime:
    """The first business day strictly after ``day`` (``add_business_days(day, 1)``).

    >>> from datetime import date
    >>> next_business_day(date(2024, 1, 5), country="SA")   # Friday -> Sunday
    datetime.date(2024, 1, 7)
    """
    return add_business_days(day, 1, country=country, holidays=holidays)


@overload
def previous_business_day(
    day: datetime, *, country: str, holidays: Holidays | None = None
) -> datetime: ...


@overload
def previous_business_day(day: date, *, country: str, holidays: Holidays | None = None) -> date: ...


def previous_business_day(
    day: date | datetime, *, country: str, holidays: Holidays | None = None
) -> date | datetime:
    """The last business day strictly before ``day`` (``add_business_days(day, -1)``).

    >>> from datetime import date
    >>> previous_business_day(date(2024, 1, 8), country="SA")   # Monday -> Sunday
    datetime.date(2024, 1, 7)
    """
    return add_business_days(day, -1, country=country, holidays=holidays)


@deconstructible
class BusinessDayValidator:
    """Reject weekend and holiday values on a model or form date field.

    Use it on a ``DateField`` (or any field carrying dates)::

        from django.db import models
        from django_rtl_admin import BusinessDayValidator

        class Booking(models.Model):
            day = models.DateField(validators=[BusinessDayValidator("SA")])

    Validation never rewrites the value: it only raises
    :class:`~django.core.exceptions.ValidationError` with
    :data:`BUSINESS_DAY_MESSAGE`, the English msgid translated by the
    package's own catalogs -- Arabic under ``translation.override("ar")``,
    English under ``translation.override("en")`` -- and keeps the message
    ``code="business_day"``.
    """

    message = BUSINESS_DAY_MESSAGE
    code = "business_day"

    def __init__(self, country: str, holidays: Holidays | None = None) -> None:
        self.country = _country_code(country)
        self.holidays = holidays

    def __call__(self, value: date | datetime) -> None:
        if not isinstance(value, (date, datetime)) or not is_business_day(
            value, country=self.country, holidays=self.holidays
        ):
            raise ValidationError(self.message, code=self.code)

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, BusinessDayValidator)
            and self.country == other.country
            and self.holidays == other.holidays
        )

    def __hash__(self) -> int:
        try:
            hash(self.holidays)
        except TypeError:
            return hash((self.country, "unhashable-holidays"))
        return hash((self.country, self.holidays))


class BusinessDayFieldMixin:
    """Form field mixin that adds a :class:`BusinessDayValidator` on ``__init__``.

    Use it ahead of a Django form field and give the field a country, either
    as a class attribute or per instance::

        from django import forms
        from django_rtl_admin import BusinessDayFieldMixin

        class BusinessDayDateField(BusinessDayFieldMixin, forms.DateField):
            business_day_country = "SA"

        class BookingForm(forms.Form):
            day = BusinessDayDateField()                 # class attribute
            rescheduled = BusinessDayDateField(country="AE")   # per instance

    Empty values are not validated (Django skips validators for empty input),
    and the country defaults to ``business_day_country``; passing neither
    raises ``ValueError``.  ``holidays`` accepts the same values as the other
    helpers in this module.
    """

    #: Country used when the field is instantiated without ``country=``.
    business_day_country: str = ""

    #: Provided by ``django.forms.Field``; declared for type checkers only.
    validators: list[Any]

    def __init__(
        self,
        *args: Any,
        country: str | None = None,
        holidays: Holidays | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        selected = self.business_day_country if country is None else country
        if not selected:
            raise ValueError(
                "BusinessDayFieldMixin needs a country: pass country='SA' or set "
                "business_day_country on the field class."
            )
        self.validators.append(BusinessDayValidator(selected, holidays=holidays))
