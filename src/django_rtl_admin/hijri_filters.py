"""Browse an admin changelist by Umm al-Qura Hijri periods.

Django's ``DateFieldListFilter`` and ``date_hierarchy`` only offer Gregorian
periods.  :class:`HijriDateListFilter` offers Hijri ones for a ``DateField``
or ``DateTimeField``: today, this and last Hijri month, this Hijri year, and
the Hijri years found in the data, each of which opens its twelve months.

Only the choices are Hijri.  Each one becomes a Gregorian half-open range
``[start, end)`` computed with :func:`~django_rtl_admin.hijri.to_hijri` and
:func:`~django_rtl_admin.hijri.from_hijri`, so the database gets an ordinary
``>=`` / ``<`` comparison on the stored column and can use its index.

The query string has two parameters, ``<field>__hijri_year`` and
``<field>__hijri_month``.  A year or month entry puts its numbers there.  The
four choices that depend on today's date put a reserved word in the year
instead (``today``, ``this-month``, ``last-month`` or ``this-year``), which is
resolved on every request, so a bookmark of *This Hijri month* keeps meaning
the current month.
"""

from __future__ import annotations

import datetime
import re
from typing import TYPE_CHECKING, Any, NamedTuple

from django.conf import settings
from django.contrib.admin import FieldListFilter
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django.db.models import Case, Count, Exists, IntegerField, Q, Value, When
from django.db.models.constants import LOOKUP_SEP
from django.utils import timezone
from django.utils.translation import get_language, gettext, to_locale

from .formatting import numbering_system, transliterate_digits
from .hijri import MAX_YEAR, MIN_YEAR, MONTH_NAMES, MONTHS_PER_YEAR, from_hijri, to_hijri

if TYPE_CHECKING:
    from collections.abc import Iterator

    from django.contrib.admin import ModelAdmin
    from django.contrib.admin.filters import _ListFilterChoices
    from django.contrib.admin.views.main import ChangeList
    from django.db.models import Field, Model, QuerySet
    from django.http import HttpRequest
    from django.utils.functional import _StrOrPromise

    from .hijri import HijriDate

# Query string values are matched as ASCII digits only: ``int()`` alone would
# also take signs, underscores, surrounding whitespace and other scripts.
_YEAR_VALUE = re.compile(r"[0-9]{4}")
_MONTH_VALUE = re.compile(r"[0-9]{1,2}")
_ONE_DAY = datetime.timedelta(days=1)

# Reserved values of ``<field>__hijri_year`` for the choices that follow the
# calendar.  They are resolved against today's date when the page loads.
_TODAY = "today"
_THIS_MONTH = "this-month"
_LAST_MONTH = "last-month"
_THIS_YEAR = "this-year"


class _Period(NamedTuple):
    """A Hijri year of the table, optionally narrowed to one of its months."""

    year: int
    month: int | None = None


_DateRange = tuple[datetime.date, datetime.date]


def _gregorian_range(period: _Period) -> _DateRange:
    """Gregorian ``[start, end)`` of a Hijri year or month of the table."""
    if period.month is None:
        start = from_hijri(period.year, 1, 1)
        return start, _month_end(from_hijri(period.year, MONTHS_PER_YEAR, 1))
    start = from_hijri(period.year, period.month, 1)
    return start, _month_end(start)


def _month_end(month_start: datetime.date) -> datetime.date:
    """First day after the Hijri month that begins on ``month_start``.

    The length comes from the table, so 29- and 30-day months (and the
    table's few irregular ones) end where the next month really begins,
    including after Dhu al-Hijjah 1500, whose successor is not in the table.
    """
    return month_start + datetime.timedelta(days=to_hijri(month_start).month_length)


def _hijri_today() -> HijriDate | None:
    """Today in the current time zone, as ``DateFieldListFilter`` reads it."""
    now = timezone.now()
    if timezone.is_aware(now):
        now = timezone.localtime(now)
    try:
        return to_hijri(now.date())
    except ValueError:  # The clock is outside 1343-1500 AH.
        return None


def _relative_ranges(today: HijriDate | None) -> dict[str, _DateRange]:
    """Gregorian range of each reserved word on ``today``, in sidebar order.

    A word that has no range is left out: all four when the clock is outside
    the table, and ``last-month`` in the table's very first month.
    """
    if today is None:
        return {}
    start = from_hijri(today.year, today.month, today.day)
    ranges = {
        _TODAY: (start, start + _ONE_DAY),
        _THIS_MONTH: _gregorian_range(_Period(today.year, today.month)),
    }
    if today.month > 1:
        ranges[_LAST_MONTH] = _gregorian_range(_Period(today.year, today.month - 1))
    elif today.year > MIN_YEAR:
        ranges[_LAST_MONTH] = _gregorian_range(_Period(today.year - 1, MONTHS_PER_YEAR))
    ranges[_THIS_YEAR] = _gregorian_range(_Period(today.year))
    return ranges


def _last(value: object) -> str | None:
    """One query string value; the last one when the parameter is repeated."""
    if isinstance(value, (list, tuple)):
        # Django 5.0+ hands over every repetition of the parameter; like
        # ``request.GET`` and the stock date filter, the last one wins.
        value = value[-1] if value else None
    return value if isinstance(value, str) else None


def _number(value: str | None, pattern: re.Pattern[str], low: int, high: int) -> int | None:
    """``value`` as a number in ``low..high``; anything else is ``None``."""
    if value is None or not pattern.fullmatch(value):
        return None
    number = int(value)
    return number if low <= number <= high else None


def _month_names() -> tuple[str, ...]:
    """Month names for the active language, as ``format_hijri_date()`` picks them."""
    base = to_locale(get_language() or "en").split("_", 1)[0].lower()
    return MONTH_NAMES[base if base in MONTH_NAMES else "en"]


def _check_years(years: object) -> int:
    if isinstance(years, bool) or not isinstance(years, int) or years < 1:
        raise ImproperlyConfigured(
            f"The Hijri date filter's 'years' must be a positive integer, got {years!r}."
        )
    return years


class HijriDateListFilter(FieldListFilter):
    """Filter a ``DateField`` or ``DateTimeField`` by Umm al-Qura Hijri periods.

    Use it as ``list_filter = [("created", HijriDateListFilter)]``, or call
    :func:`hijri_date_filter` to set the sidebar title or the number of years.
    The choices are any date, today, this Hijri month, last Hijri month, this
    Hijri year and the newest ``years`` Hijri years that have rows; the
    selected year also lists its twelve months.

    The query string carries ``<field>__hijri_year`` and
    ``<field>__hijri_month``.  The year is a number in 1343-1500, or one of
    the reserved words ``today``, ``this-month``, ``last-month`` and
    ``this-year``, which are resolved against today's date on each request.
    The month is a number in 1-12 and only counts next to a numeric year.
    Any other value is ignored rather than reported, and is never copied
    into the filter's labels or links.
    """

    #: How many Hijri years with rows are listed, newest first.
    years: int = 5

    def __init__(
        self,
        field: Field[Any, Any],
        request: HttpRequest,
        params: dict[str, Any],
        model: type[Model],
        model_admin: ModelAdmin[Any],
        field_path: str,
    ) -> None:
        if not isinstance(field, models.DateField):
            raise ImproperlyConfigured(
                f"{type(self).__name__} needs a DateField or DateTimeField, "
                f"but {field_path!r} is a {type(field).__name__}."
            )
        _check_years(self.years)
        title = self.title  # A subclass may set one; the base class overwrites it.
        self.year_parameter = f"{field_path}__hijri_year"
        self.month_parameter = f"{field_path}__hijri_month"
        self.model_admin = model_admin
        super().__init__(field, request, params, model, model_admin, field_path)
        self.request = request  # Django 4.2 does not keep it.
        if title is not None:
            self.title = title
        # Read the clock once, so the rows and the sidebar of one page agree
        # even when the request straddles midnight.
        self._today = _hijri_today()
        self._relative = _relative_ranges(self._today)
        self.selection = self._requested()
        self._links: list[tuple[str, _Period | str | None]] | None = None

    def expected_parameters(self) -> list[str | None]:
        return [self.year_parameter, self.month_parameter]

    def _requested(self) -> _Period | str | None:
        """What the query string selects: a reserved word, a period, or nothing."""
        year = _last(self.used_parameters.get(self.year_parameter))
        if year in self._relative:
            return year
        number = _number(year, _YEAR_VALUE, MIN_YEAR, MAX_YEAR)
        if number is None:
            return None
        month = _last(self.used_parameters.get(self.month_parameter))
        return _Period(number, _number(month, _MONTH_VALUE, 1, MONTHS_PER_YEAR))

    def _bound(self, day: datetime.date) -> datetime.date | datetime.datetime:
        """A range boundary in the field's own type.

        A ``DateTimeField`` gets midnight at the start of ``day``: in the
        current time zone when ``USE_TZ`` is on, naive otherwise.
        """
        if not isinstance(self.field, models.DateTimeField):
            return day
        midnight = datetime.datetime.combine(day, datetime.time.min)
        return timezone.make_aware(midnight) if settings.USE_TZ else midnight

    def _lookups(self, selection: _Period | str) -> dict[str, datetime.date | datetime.datetime]:
        """The ``__gte`` / ``__lt`` pair for a period or a reserved word."""
        if isinstance(selection, _Period):
            start, end = _gregorian_range(selection)
        else:
            start, end = self._relative[selection]
        return {
            f"{self.field_path}__gte": self._bound(start),
            f"{self.field_path}__lt": self._bound(end),
        }

    def queryset(self, request: HttpRequest, queryset: QuerySet[Any]) -> QuerySet[Any]:
        if self.selection is None:
            return queryset
        result: QuerySet[Any] = queryset.filter(**self._lookups(self.selection))
        return result

    def _years_in_data(self) -> list[int]:
        """The newest ``years`` Hijri years that have at least one row, in one query.

        Both strategies test every year of the table with the same Gregorian
        boundaries the filter itself uses, so a listed year always has rows
        and time zones are honoured without any database date function.  The
        cap is applied afterwards: ``years`` changes neither query.

        Measured through the ORM on SQLite 3.45 with 1,000,000 rows spread
        over ten years and ``years=5``, on one busy core:

        * probing an indexed column: about 0.1 s, the same as with 10,000
          rows.  The database answers in about 1 ms; the rest is Django
          compiling the 158 subqueries.
        * the single scan: 1.0-1.9 s, about 1 µs per row and three to four
          times a ``COUNT(*)`` over the same range.  It grows with the table,
          so it is not fast on a large one; ``date_hierarchy`` pays a similar
          scan for its own year list.
        * probing a column that has no index: 42 s.  This is why the scan
          stays the fallback and the probes need a declared index.
        """
        rows = self.model_admin.get_queryset(self.request).order_by()
        ranges = {year: self._lookups(_Period(year)) for year in range(MIN_YEAR, MAX_YEAR + 1)}
        if self._can_probe(rows):
            years = self._probed_years(rows, ranges)
        else:
            years = self._scanned_years(rows, ranges)
        return sorted(years, reverse=True)[: self.years]

    def _can_probe(self, rows: QuerySet[Any]) -> bool:
        """Whether one index seek per year answers the question.

        That needs an index that starts with the filtered column, and nothing
        else to narrow the rows: with a join or an extra condition, a year
        whose rows all fail it would be read to its end.
        """
        field = self.field
        return (
            LOOKUP_SEP not in self.field_path
            and field.model is self.model_admin.model._meta.concrete_model
            and not rows.query.where
            and (
                field.db_index
                or field.unique
                or any(
                    index.condition is None
                    and index.fields[:1] in ([field.name], [f"-{field.name}"])
                    for index in field.model._meta.indexes
                )
            )
        )

    @staticmethod
    def _probed_years(rows: QuerySet[Any], ranges: dict[int, dict[str, Any]]) -> list[int]:
        """Ask the index once per year: ``SELECT EXISTS(...), ... LIMIT 1``."""
        probes = [Exists(rows.filter(**lookups)) for lookups in ranges.values()]
        for found in rows.values_list(*probes)[:1]:
            return [year for year, has_rows in zip(ranges, found, strict=True) if has_rows]
        return []  # The table is empty.

    def _scanned_years(self, rows: QuerySet[Any], ranges: dict[int, dict[str, Any]]) -> list[int]:
        """Read the rows once: ``SELECT DISTINCT CASE WHEN ... END``."""
        # Rows are usually recent and a CASE stops at its first match, so test
        # the current year first, then the past going back, then the future.
        current = self._today.year if self._today is not None else MAX_YEAR
        candidates = [*range(current, MIN_YEAR - 1, -1), *range(current + 1, MAX_YEAR + 1)]
        since, until = f"{self.field_path}__gte", f"{self.field_path}__lt"
        return list(
            # Leave out empty dates and dates the table does not cover.
            rows.filter(**{since: ranges[MIN_YEAR][since], until: ranges[MAX_YEAR][until]})
            .values_list(
                Case(
                    *(When(**ranges[year], then=Value(year)) for year in candidates),
                    output_field=IntegerField(),
                ),
                flat=True,
            )
            .distinct()
        )

    def _choice_links(self) -> list[tuple[str, _Period | str | None]]:
        """Every choice as ``(label, selection)``; ``None`` is the unfiltered choice."""
        if self._links is not None:
            return self._links
        numerals = numbering_system()

        def digits(number: int) -> str:
            return transliterate_digits(str(number), numerals)

        labels = {
            _TODAY: gettext("Today"),
            _THIS_MONTH: gettext("This Hijri month"),
            _LAST_MONTH: gettext("Last Hijri month"),
            _THIS_YEAR: gettext("This Hijri year"),
        }
        links: list[tuple[str, _Period | str | None]] = [(gettext("Any date"), None)]
        links.extend((labels[word], word) for word in self._relative)

        years = self._years_in_data()
        opened = self.selection.year if isinstance(self.selection, _Period) else None
        if opened is not None and opened not in years:
            # Keep a year reached by a bookmark on screen even when it has no
            # rows or lies beyond the cap.
            years = sorted([*years, opened], reverse=True)
        names = _month_names()
        for year in years:
            links.append((digits(year), _Period(year)))
            if year == opened:
                links.extend(
                    (f"{names[month - 1]} {digits(year)}", _Period(year, month))
                    for month in range(1, MONTHS_PER_YEAR + 1)
                )
        self._links = links
        return links

    def _query(self, selection: _Period | str | None) -> dict[str, str | None]:
        """Query string changes that select ``selection``.

        Both parameters are always set or dropped, and only from a reserved
        word or validated numbers, so nothing that arrived in them is ever
        copied into a URL.
        """
        if isinstance(selection, _Period):
            month = None if selection.month is None else str(selection.month)
            return {self.year_parameter: str(selection.year), self.month_parameter: month}
        return {self.year_parameter: selection, self.month_parameter: None}

    def get_facet_counts(self, pk_attname: str, filtered_qs: QuerySet[Any]) -> dict[str, Count]:
        return {
            f"{index}__c": Count(
                pk_attname, filter=Q() if selection is None else Q(**self._lookups(selection))
            )
            for index, (_label, selection) in enumerate(self._choice_links())
        }

    def choices(self, changelist: ChangeList) -> Iterator[_ListFilterChoices]:
        links = self._choice_links()
        # Facets arrived in Django 5.0; an older changelist never asks for them.
        counts = (
            self.get_facet_queryset(changelist)
            if getattr(changelist, "add_facets", False)
            else None
        )
        # The links keep the rest of the query string.  Other Hijri filters on
        # the page restate their own part of it, so an ignored value of theirs
        # is not carried along either.
        others: dict[str, str | None] = {}
        for spec in changelist.filter_specs:
            if isinstance(spec, HijriDateListFilter) and spec is not self:
                others.update(spec._query(spec.selection))
        numerals = numbering_system()
        for index, (label, selection) in enumerate(links):
            if counts is not None:
                count = transliterate_digits(str(counts[f"{index}__c"]), numerals)
                label = f"{label} ({count})"
            yield {
                "selected": selection == self.selection,
                "query_string": changelist.get_query_string({**others, **self._query(selection)}),
                "display": label,
            }


def hijri_date_filter(
    field_name: str,
    *,
    title: _StrOrPromise | None = None,
    years: int | None = None,
) -> tuple[str, type[HijriDateListFilter]]:
    """Return a ``(field_name, filter class)`` pair for ``ModelAdmin.list_filter``.

    ``field_name`` is a ``DateField`` or ``DateTimeField``, or a related path
    such as ``order__paid_at``.  ``title`` replaces the field's
    ``verbose_name`` as the sidebar heading and ``years`` caps the list of
    Hijri years (5 by default).  Put the result straight into the list::

        list_filter = [hijri_date_filter("created", years=10)]
    """

    class HijriDateFilter(HijriDateListFilter):
        pass

    HijriDateFilter.title = title
    if years is not None:
        HijriDateFilter.years = _check_years(years)
    return field_name, HijriDateFilter
