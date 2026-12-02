"""The Hijri date list filter on a stock ModelAdmin and the SQLite test database."""

import datetime
import re
import zoneinfo
from pathlib import Path
from urllib.parse import parse_qsl, quote, quote_plus, urlsplit

import django
import pytest
from django.conf import settings as django_settings
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.contrib.admin.utils import get_fields_from_path
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django.db.models.functions import Lower
from django.test import RequestFactory
from django.test.utils import isolate_apps
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext_lazy

import django_rtl_admin
from django_rtl_admin import HijriDateListFilter, hijri_date_filter, hijri_filters
from django_rtl_admin.formatting import DIGITS, numbering_system
from django_rtl_admin.hijri import MAX_DATE, MAX_YEAR, MIN_DATE, MIN_YEAR, from_hijri, to_hijri

from .testapp.models import Book, Review

UTC = datetime.timezone.utc
RIYADH = zoneinfo.ZoneInfo("Asia/Riyadh")
ONE_DAY = datetime.timedelta(days=1)
# 5 Ramadan 1445. Every test runs at this moment unless it sets another.
NOW = datetime.datetime(2024, 3, 15, 9, 0, tzinfo=UTC)

ANY_DATE, TODAY = "Any date", "Today"
THIS_MONTH, LAST_MONTH, THIS_YEAR = "This Hijri month", "Last Hijri month", "This Hijri year"
SHORTCUTS = [ANY_DATE, TODAY, THIS_MONTH, LAST_MONTH, THIS_YEAR]
# The reserved value of ``<field>__hijri_year`` behind each relative choice.
WORDS = {
    TODAY: "today",
    THIS_MONTH: "this-month",
    LAST_MONTH: "last-month",
    THIS_YEAR: "this-year",
}
FACETS = django.VERSION >= (5, 0)
ENGLISH_MONTHS = [
    "Muharram",
    "Safar",
    "Rabi' al-Awwal",
    "Rabi' al-Thani",
    "Jumada al-Ula",
    "Jumada al-Akhirah",
    "Rajab",
    "Sha'ban",
    "Ramadan",
    "Shawwal",
    "Dhu al-Qi'dah",
    "Dhu al-Hijjah",
]
ARABIC_MONTHS = [
    "محرم",
    "صفر",
    "ربيع الأول",
    "ربيع الآخر",
    "جمادى الأولى",
    "جمادى الآخرة",
    "رجب",
    "شعبان",
    "رمضان",
    "شوال",
    "ذو القعدة",
    "ذو الحجة",
]


@pytest.fixture(autouse=True)
def freeze(monkeypatch):
    """Pin ``timezone.now()``; naive when ``USE_TZ`` is off, as Django returns it."""

    def _freeze(moment):
        def now():
            return moment if django_settings.USE_TZ else moment.replace(tzinfo=None)

        monkeypatch.setattr(timezone, "now", now)

    _freeze(NOW)
    return _freeze


# -- helpers ----------------------------------------------------------------


def make_admin(*list_filter, model=Book, **attrs):
    admin_class = type("HijriAdmin", (admin.ModelAdmin,), {"list_filter": list_filter, **attrs})
    return admin_class(model, AdminSite())


def open_changelist(model_admin=None, **query):
    """Build the ChangeList the way the admin view does on each Django series."""
    if model_admin is None:
        model_admin = make_admin(("published_on", HijriDateListFilter))
    request = RequestFactory().get("/", query)
    request.user = User(is_active=True, is_staff=True, is_superuser=True)
    return model_admin.get_changelist_instance(request)


def choices(changelist, index=0):
    return list(changelist.filter_specs[index].choices(changelist))


def displays(changelist, index=0):
    return [str(choice["display"]) for choice in choices(changelist, index)]


def selected(changelist, index=0):
    return [str(choice["display"]) for choice in choices(changelist, index) if choice["selected"]]


def query_of(choice):
    return dict(parse_qsl(urlsplit(choice["query_string"]).query))


def link_of(changelist, label, index=0):
    """The query string a choice links to, as a dict."""
    return query_of(
        next(choice for choice in choices(changelist, index) if choice["display"] == label)
    )


def period_of(changelist, label, field="published_on"):
    """The Hijri (year[, month]) a year or month entry links to."""
    query = link_of(changelist, label)
    parts = (query.get(f"{field}__hijri_{part}") for part in ("year", "month"))
    return tuple(int(part) for part in parts if part is not None)


def titles(changelist):
    return sorted(changelist.queryset.values_list("title", flat=True))


def hijri_query(year, month=None, field="published_on"):
    parts = {"year": year, "month": month}
    return {
        f"{field}__hijri_{name}": str(value) for name, value in parts.items() if value is not None
    }


def period_range(year, month=None):
    """Gregorian ``[start, end)`` of a Hijri year or month, straight from hijri.py."""
    if month is None:
        return from_hijri(year, 1, 1), from_hijri(year + 1, 1, 1)
    start = from_hijri(year, month, 1)
    return start, start + month_length(year, month) * ONE_DAY


def bind(
    field_path="published_on",
    *,
    filter_class=HijriDateListFilter,
    model=Book,
    model_admin=None,
    **query,
):
    """Bind the filter directly, as ChangeList does, without touching the database."""
    request = RequestFactory().get("/", query)
    params = request.GET.dict() if django.VERSION < (5, 0) else dict(request.GET.lists())
    field = get_fields_from_path(model, field_path)[-1]
    model_admin = model_admin or admin.ModelAdmin(model, AdminSite())
    return filter_class(field, request, params, model, model_admin, field_path), request


def range_lookups(queryset):
    found = []

    def walk(node):
        for child in node.children:
            if hasattr(child, "children"):
                walk(child)
            else:
                found.append(child)

    walk(queryset.query.where)
    return found


def bounds(field_path="published_on", **query):
    """The ``(>=, <)`` values the filter sends to the database; ``None`` if it adds nothing."""
    spec, request = bind(field_path, **query)
    lookups = {
        lookup.lookup_name: lookup.rhs
        for lookup in range_lookups(spec.queryset(request, Book.objects.all()))
    }
    if not lookups:
        return None
    assert set(lookups) == {"gte", "lt"}
    return lookups["gte"], lookups["lt"]


def add_books(*days, field="published_on"):
    for index, day in enumerate(days):
        title = f"undated {index}" if day is None else day.isoformat()
        Book.objects.create(title=title, **{field: day})


def month_length(year, month):
    return to_hijri(from_hijri(year, month, 1)).month_length


# -- Gregorian ranges, checked against hijri.py ------------------------------


@pytest.mark.parametrize(
    ("year", "month"),
    [
        *((1445, month) for month in range(1, 13)),
        (1343, 1),  # first month of the table
        (1343, 9),  # 28 days
        (1345, 5),  # 31 days
        (1400, 6),
        (1446, 9),
        (1448, 6),
        (1499, 12),
        (1500, 11),
    ],
)
def test_month_range_runs_from_its_first_day_to_the_next_months_first_day(year, month):
    start, end = bounds(**hijri_query(year, month))
    assert start == from_hijri(year, month, 1)
    first, last = to_hijri(start), to_hijri(end - ONE_DAY)
    assert (first.year, first.month, first.day) == (year, month, 1)
    assert (last.year, last.month, last.day) == (year, month, last.month_length)
    assert (end - start).days == first.month_length
    # The day before the start and the end itself belong to the neighbouring months.
    after = to_hijri(end)
    assert (after.year, after.month, after.day) == (
        (year, month + 1, 1) if month < 12 else (year + 1, 1, 1)
    )
    if start > MIN_DATE:
        before = to_hijri(start - ONE_DAY)
        assert (before.month, before.day) == (month - 1 or 12, before.month_length)


@pytest.mark.parametrize(
    ("year", "month", "start", "end", "days"),
    [
        (1445, 8, "2024-02-11", "2024-03-11", 29),
        (1445, 9, "2024-03-11", "2024-04-10", 30),
        (1445, 10, "2024-04-10", "2024-05-09", 29),
        (1446, 9, "2025-03-01", "2025-03-30", 29),
        (1446, 10, "2025-03-30", "2025-04-29", 30),
        (1447, 9, "2026-02-18", "2026-03-20", 30),
        (1448, 6, "2026-11-11", "2026-12-10", 29),
    ],
)
def test_29_and_30_day_months_end_where_the_table_says(year, month, start, end, days):
    expected = datetime.date.fromisoformat(start), datetime.date.fromisoformat(end)
    assert bounds(**hijri_query(year, month)) == expected
    assert (expected[1] - expected[0]).days == days == month_length(year, month)


@pytest.mark.parametrize(
    ("year", "month", "days"), [(1343, 9, 28), (1345, 5, 31), (1348, 12, 28), (1349, 11, 31)]
)
def test_irregular_table_months_keep_their_official_length(year, month, days):
    start, end = bounds(**hijri_query(year, month))
    assert (end - start).days == days == month_length(year, month)


def test_every_month_of_the_table_tiles_the_calendar_without_gaps_or_overlaps():
    expected_start = MIN_DATE
    for year in range(MIN_YEAR, MAX_YEAR + 1):
        year_start, year_end = bounds(**hijri_query(year))
        assert year_start == expected_start
        for month in range(1, 13):
            start, end = bounds(**hijri_query(year, month))
            assert start == expected_start
            assert 28 <= (end - start).days <= 31
            expected_start = end
        assert year_end == expected_start
    assert expected_start == MAX_DATE + ONE_DAY


@pytest.mark.parametrize(
    ("year", "start", "end", "days"),
    [
        (1343, "1924-08-01", "1925-07-23", 356),
        (1445, "2023-07-19", "2024-07-07", 354),
        (1446, "2024-07-07", "2025-06-26", 354),
        (1447, "2025-06-26", "2026-06-16", 355),
        (1499, "2075-12-09", "2076-11-27", 354),
    ],
)
def test_year_range_ends_on_the_next_1_muharram(year, start, end, days):
    assert bounds(**hijri_query(year)) == (
        datetime.date.fromisoformat(start),
        datetime.date.fromisoformat(end),
    )
    assert bounds(**hijri_query(year))[1] == from_hijri(year + 1, 1, 1)
    assert (from_hijri(year + 1, 1, 1) - from_hijri(year, 1, 1)).days == days


@pytest.mark.parametrize("year", [1343, 1444, 1445, 1499])
def test_dhu_al_hijjah_rolls_over_into_muharram_of_the_next_year(year):
    start, end = bounds(**hijri_query(year, 12))
    assert end == from_hijri(year + 1, 1, 1) == bounds(**hijri_query(year + 1, 1))[0]
    assert end == bounds(**hijri_query(year))[1]
    last = to_hijri(end - ONE_DAY)
    assert (last.year, last.month, last.day) == (year, 12, last.month_length)
    assert start == from_hijri(year, 12, 1)


def test_the_last_table_year_ends_the_day_after_the_last_supported_date():
    # 1501 is not in the table, so the end comes from the length of 1500-12.
    assert bounds(**hijri_query(MAX_YEAR)) == (datetime.date(2076, 11, 27), MAX_DATE + ONE_DAY)
    assert bounds(**hijri_query(MAX_YEAR, 12)) == (
        datetime.date(2077, 10, 18),
        datetime.date(2077, 11, 17),
    )
    assert bounds(**hijri_query(MIN_YEAR, 1))[0] == MIN_DATE


@pytest.mark.parametrize(("year", "month", "day"), [(1445, 9, 1), (1445, 9, 30), (1446, 9, 29)])
def test_today_is_that_single_gregorian_day(freeze, year, month, day):
    today = from_hijri(year, month, day)
    freeze(datetime.datetime.combine(today, datetime.time(12, 0), tzinfo=UTC))
    assert bounds(published_on__hijri_year="today") == (today, today + ONE_DAY)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("year", "month", "expected"),
    [
        (1445, 9, ["2024-03-11", "2024-04-08", "2024-04-09"]),  # 30 days: day 30 is 9 April
        (1445, 10, ["2024-04-10"]),
        (1446, 9, ["2025-03-01", "2025-03-29"]),  # 29 days: no day 30
        (1446, 10, ["2025-03-30"]),
    ],
)
def test_rows_on_the_last_day_stay_in_their_month(year, month, expected):
    add_books(
        *map(
            datetime.date.fromisoformat,
            ["2024-03-10", "2024-03-11", "2024-04-08", "2024-04-09", "2024-04-10"],
        ),
        *map(datetime.date.fromisoformat, ["2025-02-28", "2025-03-01", "2025-03-29", "2025-03-30"]),
        None,
    )
    assert titles(open_changelist(**hijri_query(year, month))) == expected


@pytest.mark.django_db
def test_year_filter_splits_rows_at_1_muharram():
    add_books(
        datetime.date(2023, 7, 18),  # 30 Dhu al-Hijjah 1444
        datetime.date(2023, 7, 19),  # 1 Muharram 1445
        datetime.date(2024, 7, 6),  # 30 Dhu al-Hijjah 1445
        datetime.date(2024, 7, 7),  # 1 Muharram 1446
    )
    assert titles(open_changelist(**hijri_query(1444))) == ["2023-07-18"]
    assert titles(open_changelist(**hijri_query(1445))) == ["2023-07-19", "2024-07-06"]
    assert titles(open_changelist(**hijri_query(1445, 12))) == ["2024-07-06"]
    assert titles(open_changelist(**hijri_query(1446, 1))) == ["2024-07-07"]


# -- DateField and DateTimeField, USE_TZ on and off --------------------------


@pytest.mark.parametrize("use_tz", [True, False])
def test_date_field_bounds_are_plain_dates(settings, use_tz):
    settings.USE_TZ = use_tz
    with timezone.override(RIYADH):
        start, end = bounds("published_on", **hijri_query(1445, 9))
    assert (start, end) == (datetime.date(2024, 3, 11), datetime.date(2024, 4, 10))
    assert not isinstance(start, datetime.datetime)
    assert not isinstance(end, datetime.datetime)


def test_datetime_field_bounds_are_aware_midnights_when_use_tz_is_on():
    query = hijri_query(1445, 9, field="available_from")
    start, end = bounds("available_from", **query)
    assert timezone.is_aware(start) and timezone.is_aware(end)
    assert start == datetime.datetime(2024, 3, 11, tzinfo=UTC)
    assert end == datetime.datetime(2024, 4, 10, tzinfo=UTC)


def test_datetime_field_bounds_follow_the_current_time_zone():
    query = hijri_query(1445, 9, field="available_from")
    with timezone.override(RIYADH):
        start, end = bounds("available_from", **query)
    # Midnight in Riyadh is 21:00 UTC on the previous day.
    assert start == datetime.datetime(2024, 3, 10, 21, 0, tzinfo=UTC)
    assert end == datetime.datetime(2024, 4, 9, 21, 0, tzinfo=UTC)
    assert start.utcoffset() == end.utcoffset() == datetime.timedelta(hours=3)
    assert (start.hour, start.minute, start.day) == (0, 0, 11)


def test_datetime_field_bounds_are_naive_midnights_when_use_tz_is_off(settings):
    settings.USE_TZ = False
    query = hijri_query(1445, 9, field="available_from")
    with timezone.override(RIYADH):  # Ignored without time zone support.
        start, end = bounds("available_from", **query)
    assert timezone.is_naive(start) and timezone.is_naive(end)
    assert start == datetime.datetime(2024, 3, 11)
    assert end == datetime.datetime(2024, 4, 10)


@pytest.mark.parametrize(
    ("day", "start", "hours"),
    [
        # Cairo skips 00:00-01:00 on 26 April 2024 and repeats 23:00-24:00 on 31 October.
        (datetime.date(2024, 4, 26), datetime.datetime(2024, 4, 25, 22, 0, tzinfo=UTC), 23),
        (datetime.date(2024, 10, 31), datetime.datetime(2024, 10, 30, 21, 0, tzinfo=UTC), 25),
    ],
)
def test_datetime_day_range_spans_a_daylight_saving_change(freeze, day, start, hours):
    freeze(datetime.datetime.combine(day, datetime.time(12, 0), tzinfo=UTC))
    with timezone.override(zoneinfo.ZoneInfo("Africa/Cairo")):
        since, until = bounds("available_from", available_from__hijri_year="today")
    # Compare instants: both ends carry Cairo's zone, whose offset changes in between.
    assert since.astimezone(UTC) == start
    assert until.astimezone(UTC) - start == datetime.timedelta(hours=hours)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        (
            UTC,
            [
                "2024-03-11T00:00:00+00:00",
                "2024-04-09T20:59:59+00:00",
                "2024-04-09T21:00:00+00:00",
                "2024-04-09T23:59:59+00:00",
            ],
        ),
        (
            RIYADH,
            ["2024-03-10T21:00:00+00:00", "2024-03-11T00:00:00+00:00", "2024-04-09T20:59:59+00:00"],
        ),
    ],
)
def test_aware_datetimes_are_filtered_in_the_current_time_zone(zone, expected):
    add_books(
        datetime.datetime(2024, 3, 10, 20, 59, 59, tzinfo=UTC),  # 29 Sha'ban in both zones
        datetime.datetime(2024, 3, 10, 21, 0, tzinfo=UTC),  # 1 Ramadan in Riyadh only
        datetime.datetime(2024, 3, 11, 0, 0, tzinfo=UTC),  # 1 Ramadan in UTC too
        datetime.datetime(2024, 4, 9, 20, 59, 59, tzinfo=UTC),  # 30 Ramadan in both zones
        datetime.datetime(2024, 4, 9, 21, 0, tzinfo=UTC),  # already 1 Shawwal in Riyadh
        datetime.datetime(2024, 4, 9, 23, 59, 59, tzinfo=UTC),
        datetime.datetime(2024, 4, 10, 0, 0, tzinfo=UTC),  # 1 Shawwal in both zones
        field="available_from",
    )
    model_admin = make_admin(("available_from", HijriDateListFilter))
    with timezone.override(zone):
        changelist = open_changelist(model_admin, **hijri_query(1445, 9, field="available_from"))
        assert titles(changelist) == expected


@pytest.mark.django_db
def test_naive_datetimes_are_filtered_without_time_zone_support(settings):
    settings.USE_TZ = False
    add_books(
        datetime.datetime(2024, 3, 10, 23, 59, 59),
        datetime.datetime(2024, 3, 11, 0, 0),
        datetime.datetime(2024, 4, 9, 23, 59, 59),
        datetime.datetime(2024, 4, 10, 0, 0),
        field="available_from",
    )
    model_admin = make_admin(("available_from", HijriDateListFilter))
    changelist = open_changelist(model_admin, **hijri_query(1445, 9, field="available_from"))
    assert titles(changelist) == ["2024-03-11T00:00:00", "2024-04-09T23:59:59"]
    assert displays(changelist)[5:7] == ["1445", "Muharram 1445"]


@pytest.mark.django_db
@pytest.mark.parametrize("use_tz", [True, False])
def test_date_field_rows_do_not_depend_on_time_zone_support(settings, use_tz):
    settings.USE_TZ = use_tz
    add_books(
        datetime.date(2024, 3, 10),
        datetime.date(2024, 3, 11),
        datetime.date(2024, 4, 9),
        datetime.date(2024, 4, 10),
    )
    with timezone.override(RIYADH):
        changelist = open_changelist(**hijri_query(1445, 9))
        assert titles(changelist) == ["2024-03-11", "2024-04-09"]


@pytest.mark.django_db
@pytest.mark.parametrize("zone", [UTC, RIYADH])
def test_datetime_year_list_uses_the_current_time_zone(zone):
    # 1 Muharram 1446 is 7 July 2024; this row is on either side of it.
    add_books(datetime.datetime(2024, 7, 6, 21, 30, tzinfo=UTC), field="available_from")
    model_admin = make_admin(("available_from", HijriDateListFilter))
    with timezone.override(zone):
        assert displays(open_changelist(model_admin))[5:] == ["1446" if zone is RIYADH else "1445"]


# -- today, this month, last month and this year -----------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("now", "zone", "today", "last_month"),
    [
        # 1 Ramadan 1445 starts on 11 March 2024.
        ("2024-03-10T20:59:59", RIYADH, (1445, 8, 29), (1445, 7)),
        ("2024-03-10T21:00:00", RIYADH, (1445, 9, 1), (1445, 8)),
        ("2024-03-10T21:00:00", UTC, (1445, 8, 29), (1445, 7)),
        ("2024-03-10T23:59:59", UTC, (1445, 8, 29), (1445, 7)),
        ("2024-03-11T00:00:00", UTC, (1445, 9, 1), (1445, 8)),
        # 1 Muharram 1446 starts on 7 July 2024.
        ("2024-07-06T20:59:59", RIYADH, (1445, 12, 30), (1445, 11)),
        ("2024-07-06T21:00:00", RIYADH, (1446, 1, 1), (1445, 12)),
        ("2024-07-06T21:00:00", UTC, (1445, 12, 30), (1445, 11)),
    ],
)
def test_shortcuts_change_at_local_midnight(freeze, now, zone, today, last_month):
    freeze(datetime.datetime.fromisoformat(now).replace(tzinfo=UTC))
    day = from_hijri(*today)
    with timezone.override(zone):
        assert displays(open_changelist()) == SHORTCUTS
        assert bounds(published_on__hijri_year="today") == (day, day + ONE_DAY)
        assert bounds(published_on__hijri_year="this-month") == period_range(*today[:2])
        assert bounds(published_on__hijri_year="last-month") == period_range(*last_month)
        assert bounds(published_on__hijri_year="this-year") == period_range(today[0])


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("now", "today", "last_month"),
    [
        ("2024-03-10T23:59:59", (1445, 8, 29), (1445, 7)),
        ("2024-03-11T00:00:00", (1445, 9, 1), (1445, 8)),
    ],
)
def test_shortcuts_use_the_naive_clock_without_time_zone_support(
    settings, freeze, now, today, last_month
):
    settings.USE_TZ = False
    freeze(datetime.datetime.fromisoformat(now))
    day = from_hijri(*today)
    with timezone.override(RIYADH):  # Ignored without time zone support.
        assert bounds(published_on__hijri_year="today") == (day, day + ONE_DAY)
        assert bounds(published_on__hijri_year="last-month") == period_range(*last_month)
        naive = bounds("available_from", available_from__hijri_year="today")
    assert naive == (
        datetime.datetime.combine(day, datetime.time.min),
        datetime.datetime.combine(day + ONE_DAY, datetime.time.min),
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("label", "expected"),
    [
        (TODAY, ["2024-03-10T21:00:00+00:00", "2024-03-11T20:59:59+00:00"]),
        (
            THIS_MONTH,
            ["2024-03-10T21:00:00+00:00", "2024-03-11T20:59:59+00:00", "2024-03-11T21:00:00+00:00"],
        ),
        (LAST_MONTH, ["2024-02-10T21:00:00+00:00", "2024-03-10T20:59:59+00:00"]),
        (
            THIS_YEAR,
            [
                "2024-02-10T20:59:59+00:00",
                "2024-02-10T21:00:00+00:00",
                "2024-03-10T20:59:59+00:00",
                "2024-03-10T21:00:00+00:00",
                "2024-03-11T20:59:59+00:00",
                "2024-03-11T21:00:00+00:00",
            ],
        ),
    ],
)
def test_shortcut_links_filter_datetimes_just_after_midnight_in_riyadh(freeze, label, expected):
    # 00:00:30 on 1 Ramadan 1445 in Riyadh; still 29 Sha'ban in UTC.
    freeze(datetime.datetime(2024, 3, 10, 21, 0, 30, tzinfo=UTC))
    add_books(
        datetime.datetime(2024, 2, 10, 20, 59, 59, tzinfo=UTC),  # 30 Rajab in Riyadh
        datetime.datetime(2024, 2, 10, 21, 0, tzinfo=UTC),  # 1 Sha'ban
        datetime.datetime(2024, 3, 10, 20, 59, 59, tzinfo=UTC),  # 29 Sha'ban
        datetime.datetime(2024, 3, 10, 21, 0, tzinfo=UTC),  # 1 Ramadan, today
        datetime.datetime(2024, 3, 11, 20, 59, 59, tzinfo=UTC),  # still today
        datetime.datetime(2024, 3, 11, 21, 0, tzinfo=UTC),  # 2 Ramadan
        datetime.datetime(2023, 7, 18, 20, 59, 59, tzinfo=UTC),  # 30 Dhu al-Hijjah 1444
        field="available_from",
    )
    model_admin = make_admin(("available_from", HijriDateListFilter))
    with timezone.override(RIYADH):
        changelist = open_changelist(model_admin)
        choice = next(choice for choice in choices(changelist) if choice["display"] == label)
        assert titles(open_changelist(model_admin, **query_of(choice))) == expected


@pytest.mark.django_db
def test_today_on_a_date_field_is_the_local_calendar_day(freeze):
    freeze(datetime.datetime(2024, 3, 10, 21, 0, 30, tzinfo=UTC))
    add_books(datetime.date(2024, 3, 10), datetime.date(2024, 3, 11), datetime.date(2024, 3, 12))
    with timezone.override(RIYADH):
        today = query_of(choices(open_changelist())[1])
        assert titles(open_changelist(**today)) == ["2024-03-11"]
        assert selected(open_changelist(**today)) == [TODAY]
    assert titles(open_changelist(**query_of(choices(open_changelist())[1]))) == ["2024-03-10"]


@pytest.mark.django_db
def test_exactly_the_choice_named_by_the_url_is_marked():
    assert selected(open_changelist()) == [ANY_DATE]
    for label, word in WORDS.items():
        assert selected(open_changelist(published_on__hijri_year=word)) == [label]
    # The numbers of the current month and year are separate, fixed choices.
    assert selected(open_changelist(**hijri_query(1445, 9))) == ["Ramadan 1445"]
    assert selected(open_changelist(**hijri_query(1445))) == ["1445"]
    assert selected(open_changelist(**hijri_query(1444))) == ["1444"]


@pytest.mark.django_db
@pytest.mark.parametrize("query", [{}, hijri_query(1445, 9), hijri_query("this-month")])
def test_shortcut_links_hold_a_reserved_word_and_nothing_else(query):
    add_books(datetime.date(2024, 3, 11))
    changelist = open_changelist(**query)
    assert [link_of(changelist, label) for label in SHORTCUTS] == [
        {},
        {"published_on__hijri_year": "today"},
        {"published_on__hijri_year": "this-month"},
        {"published_on__hijri_year": "last-month"},
        {"published_on__hijri_year": "this-year"},
    ]
    # Year and month entries hold numbers.
    assert link_of(changelist, "1445") == {"published_on__hijri_year": "1445"}


@pytest.mark.django_db
def test_a_bookmarked_shortcut_follows_the_calendar(freeze):
    add_books(
        datetime.date(2024, 3, 9),  # 28 Sha'ban 1445
        datetime.date(2024, 3, 15),  # 5 Ramadan 1445
        datetime.date(2024, 3, 20),  # 10 Ramadan 1445
        datetime.date(2024, 4, 14),  # 5 Shawwal 1445
        datetime.date(2024, 7, 10),  # 4 Muharram 1446
    )

    def rows(word):
        return titles(open_changelist(published_on__hijri_year=word))

    # 5 Ramadan 1445.
    assert rows("today") == ["2024-03-15"]
    assert rows("this-month") == ["2024-03-15", "2024-03-20"]
    assert rows("last-month") == ["2024-03-09"]
    assert rows("this-year") == ["2024-03-09", "2024-03-15", "2024-03-20", "2024-04-14"]

    # The same four links, opened again on 5 Shawwal 1445...
    freeze(datetime.datetime(2024, 4, 14, 9, 0, tzinfo=UTC))
    assert rows("today") == ["2024-04-14"]
    assert rows("this-month") == ["2024-04-14"]
    assert rows("last-month") == ["2024-03-15", "2024-03-20"]
    assert rows("this-year") == ["2024-03-09", "2024-03-15", "2024-03-20", "2024-04-14"]

    # ...and on 4 Muharram 1446, when last month is in the year before.
    freeze(datetime.datetime(2024, 7, 10, 9, 0, tzinfo=UTC))
    assert rows("today") == rows("this-month") == rows("this-year") == ["2024-07-10"]
    assert rows("last-month") == []
    assert bounds(published_on__hijri_year="last-month") == period_range(1445, 12)

    # A year or month entry is a fixed period whatever the date.
    assert titles(open_changelist(**hijri_query(1445, 9))) == ["2024-03-15", "2024-03-20"]
    assert selected(open_changelist(**hijri_query(1445, 9))) == ["Ramadan 1445"]


@pytest.mark.django_db
def test_a_shortcut_does_not_open_a_year():
    add_books(datetime.date(2024, 3, 11), datetime.date(2025, 1, 1))
    for word in WORDS.values():
        changelist = open_changelist(published_on__hijri_year=word)
        assert displays(changelist) == [*SHORTCUTS, "1446", "1445"]


@pytest.mark.parametrize("word", WORDS.values())
@pytest.mark.parametrize("month", ["9", "13", "abc", ""])
def test_a_month_next_to_a_reserved_word_is_ignored(word, month):
    query = {"published_on__hijri_year": word, "published_on__hijri_month": month}
    spec, _request = bind(**query)
    assert spec.selection == word
    assert bounds(**query) == bounds(published_on__hijri_year=word)


@pytest.mark.django_db
def test_last_month_is_dropped_in_the_first_month_of_the_table(freeze):
    freeze(datetime.datetime(1924, 8, 5, 12, 0, tzinfo=UTC))
    changelist = open_changelist()
    assert displays(changelist) == [ANY_DATE, TODAY, THIS_MONTH, THIS_YEAR]
    today = datetime.date(1924, 8, 5)  # 5 Muharram 1343
    assert bounds(published_on__hijri_year="today") == (today, today + ONE_DAY)
    assert bounds(published_on__hijri_year="this-month") == period_range(1343, 1)
    # There is no month before the table, so the word selects nothing.
    assert bounds(published_on__hijri_year="last-month") is None
    assert selected(open_changelist(published_on__hijri_year="last-month")) == [ANY_DATE]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "now", ["1924-07-31T23:59:59", "2077-11-17T00:00:00", "2100-01-01T00:00:00"]
)
def test_shortcuts_are_left_out_when_the_clock_is_outside_the_table(freeze, now):
    freeze(datetime.datetime.fromisoformat(now).replace(tzinfo=UTC))
    add_books(datetime.date(2024, 3, 11))
    changelist = open_changelist()
    assert displays(changelist) == [ANY_DATE, "1445"]
    assert titles(open_changelist(**hijri_query(1445))) == ["2024-03-11"]
    # A bookmarked shortcut has nothing to resolve to: it is ignored.
    for word in WORDS.values():
        assert bounds(published_on__hijri_year=word) is None
        bookmarked = open_changelist(published_on__hijri_year=word)
        assert titles(bookmarked) == ["2024-03-11"]
        assert selected(bookmarked) == [ANY_DATE]


# -- the year list -----------------------------------------------------------


@pytest.mark.django_db
def test_empty_table_offers_only_the_shortcuts():
    changelist = open_changelist()
    assert displays(changelist) == SHORTCUTS
    assert selected(changelist) == [ANY_DATE]
    assert titles(changelist) == []
    assert changelist.filter_specs[0].has_output()


@pytest.mark.django_db
def test_rows_without_a_usable_date_add_no_year():
    add_books(None, None, datetime.date(1900, 1, 1), MIN_DATE - ONE_DAY, MAX_DATE + ONE_DAY)
    assert displays(open_changelist()) == SHORTCUTS


@pytest.mark.django_db
def test_years_present_in_the_data_are_listed_newest_first():
    add_books(
        datetime.date(2019, 1, 1),  # 1440
        datetime.date(2024, 3, 11),  # 1445
        datetime.date(2024, 4, 9),  # 1445 again
        datetime.date(2026, 12, 1),  # 1448
        MIN_DATE,  # 1343
        MAX_DATE,  # 1500
        None,
    )
    changelist = open_changelist(make_admin(hijri_date_filter("published_on", years=10)))
    # Only years with rows: nothing is invented between 1440 and 1445.
    assert displays(changelist)[5:] == ["1500", "1448", "1445", "1440", "1343"]
    assert [period_of(changelist, year) for year in ("1500", "1343")] == [(1500,), (1343,)]


@pytest.mark.django_db
def test_year_list_is_capped_at_five_by_default():
    add_books(*(from_hijri(year, 6, 15) for year in range(1438, 1449)))
    assert HijriDateListFilter.years == 5
    assert displays(open_changelist())[5:] == ["1448", "1447", "1446", "1445", "1444"]


@pytest.mark.django_db
@pytest.mark.parametrize("years", [1, 3, 8, 50])
def test_factory_years_caps_the_list(years):
    add_books(*(from_hijri(year, 6, 15) for year in range(1438, 1449)))
    changelist = open_changelist(make_admin(hijri_date_filter("published_on", years=years)))
    expected = [str(year) for year in range(1448, 1437, -1)][:years]
    assert displays(changelist)[5:] == expected


@pytest.mark.django_db
def test_subclass_years_attribute_caps_the_list():
    class TwoYears(HijriDateListFilter):
        years = 2

    add_books(*(from_hijri(year, 1, 1) for year in range(1440, 1446)))
    assert displays(open_changelist(make_admin(("published_on", TwoYears))))[5:] == ["1445", "1444"]


@pytest.mark.django_db
def test_selected_year_opens_its_twelve_months_in_place():
    add_books(datetime.date(2023, 1, 1), datetime.date(2024, 3, 11), datetime.date(2025, 1, 1))
    changelist = open_changelist(**hijri_query(1445))
    labels = displays(changelist)
    assert labels[5:] == ["1446", "1445", *(f"{name} 1445" for name in ENGLISH_MONTHS), "1444"]
    assert [period_of(changelist, f"{name} 1445") for name in ENGLISH_MONTHS] == [
        (1445, month) for month in range(1, 13)
    ]
    # Only the selected year is opened.
    assert not any(label.endswith(" 1446") or label.endswith(" 1444") for label in labels)


@pytest.mark.django_db
def test_selected_month_keeps_its_year_open():
    add_books(datetime.date(2024, 3, 11), datetime.date(2025, 1, 1))
    changelist = open_changelist(**hijri_query(1446, 7))
    assert displays(changelist)[5:] == [
        "1446",
        *(f"{name} 1446" for name in ENGLISH_MONTHS),
        "1445",
    ]
    assert selected(changelist) == ["Rajab 1446"]
    assert titles(changelist) == ["2025-01-01"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (1500, ["1500", "1448", "1447", "1446"]),  # no rows
        (1447, ["1448", "1447", "1446"]),
        (1441, ["1448", "1447", "1446", "1441"]),  # has rows, beyond the cap
        (1343, ["1448", "1447", "1446", "1343"]),
    ],
)
def test_selected_year_stays_listed_beyond_the_cap_or_without_rows(year, expected):
    add_books(*(from_hijri(year, 6, 15) for year in range(1440, 1449)))
    changelist = open_changelist(
        make_admin(hijri_date_filter("published_on", years=3)), **hijri_query(year)
    )
    years = [label for label in displays(changelist)[5:] if label.isdigit()]
    assert years == expected
    assert len(displays(changelist)) == 5 + len(expected) + 12
    assert str(year) in selected(changelist)


@pytest.mark.django_db
def test_year_list_follows_the_model_admins_queryset():
    add_books(datetime.date(2019, 1, 1), datetime.date(2024, 3, 11))

    class RecentOnly(admin.ModelAdmin):
        list_filter = (("published_on", HijriDateListFilter),)

        def get_queryset(self, request):
            return super().get_queryset(request).filter(published_on__year__gte=2020)

    assert displays(open_changelist(RecentOnly(Book, AdminSite())))[5:] == ["1445"]


@pytest.mark.django_db
def test_related_field_path_filters_and_lists_years():
    old = Book.objects.create(title="old", published_on=datetime.date(2019, 1, 1))
    new = Book.objects.create(title="new", published_on=datetime.date(2024, 3, 11))
    for reviewer, book in (("a", old), ("b", new), ("c", new)):
        Review.objects.create(book=book, reviewer=reviewer, body="-")
    model_admin = make_admin(hijri_date_filter("book__published_on"), model=Review)
    changelist = open_changelist(model_admin)
    assert changelist.filter_specs[0].expected_parameters() == [
        "book__published_on__hijri_year",
        "book__published_on__hijri_month",
    ]
    assert displays(changelist)[5:] == ["1445", "1440"]
    filtered = open_changelist(model_admin, **hijri_query(1445, 9, field="book__published_on"))
    assert sorted(filtered.queryset.values_list("reviewer", flat=True)) == ["b", "c"]


# -- queries -----------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "query", [{}, hijri_query(1445), hijri_query(1445, 9), hijri_query("today")]
)
def test_year_list_costs_one_query(django_assert_num_queries, query):
    add_books(*(from_hijri(year, 6, 15) for year in range(1440, 1449)), None)
    changelist = open_changelist(**query)
    spec = changelist.filter_specs[0]
    with django_assert_num_queries(1) as captured:
        first = list(spec.choices(changelist))
    with django_assert_num_queries(0):
        assert list(spec.choices(changelist)) == first
    sql = captured.captured_queries[0]["sql"]
    # ``published_on`` has no index, so the rows are read once.
    assert "DISTINCT" in sql and "CASE WHEN" in sql and "EXISTS" not in sql
    # Buckets are plain comparisons: no date function runs on the column.
    assert "django_date" not in sql and "strftime" not in sql.lower()


@pytest.mark.django_db
def test_datetime_year_list_costs_one_query_in_another_time_zone(django_assert_num_queries):
    add_books(datetime.datetime(2024, 3, 11, 12, 0, tzinfo=UTC), field="available_from")
    model_admin = make_admin(("available_from", HijriDateListFilter))
    with timezone.override(RIYADH):
        changelist = open_changelist(model_admin)
        with django_assert_num_queries(1) as captured:
            assert displays(changelist)[5:] == ["1445"]
    assert "django_datetime" not in captured.captured_queries[0]["sql"]


def session_admin(**attrs):
    """``Session.expire_date`` is a ``DateTimeField`` with ``db_index=True``."""
    return make_admin(("expire_date", HijriDateListFilter), model=Session, **attrs)


def add_sessions(*moments):
    for index, moment in enumerate(moments):
        Session.objects.create(session_key=f"key{index}", session_data="", expire_date=moment)


@pytest.mark.django_db
@pytest.mark.parametrize("query", [{}, hijri_query(1445, field="expire_date")])
def test_indexed_column_is_probed_once_per_year_in_one_query(django_assert_num_queries, query):
    add_sessions(
        datetime.datetime(2019, 1, 1, 12, 0, tzinfo=UTC),  # 1440
        datetime.datetime(2024, 3, 11, 12, 0, tzinfo=UTC),  # 1445
        datetime.datetime(2024, 4, 9, 12, 0, tzinfo=UTC),  # 1445 again
        datetime.datetime(2025, 1, 1, 12, 0, tzinfo=UTC),  # 1446
        datetime.datetime(1924, 8, 1, 0, 0, tzinfo=UTC),  # 1343, the first instant
        datetime.datetime(2077, 11, 16, 23, 59, 59, tzinfo=UTC),  # 1500, the last second
        datetime.datetime(1924, 7, 31, 23, 59, 59, tzinfo=UTC),  # before the table
        datetime.datetime(2077, 11, 17, 0, 0, tzinfo=UTC),  # after it
    )
    changelist = open_changelist(session_admin(), **query)
    spec = changelist.filter_specs[0]
    with django_assert_num_queries(1) as captured:
        labels = [choice["display"] for choice in spec.choices(changelist)]
    with django_assert_num_queries(0):
        list(spec.choices(changelist))
    assert [label for label in labels[5:] if label.isdigit()] == [
        "1500",
        "1446",
        "1445",
        "1440",
        "1343",
    ]
    sql = captured.captured_queries[0]["sql"]
    assert sql.count("EXISTS(") == MAX_YEAR - MIN_YEAR + 1
    assert "CASE WHEN" not in sql and "DISTINCT" not in sql
    assert "django_date" not in sql and "strftime" not in sql.lower()


@pytest.mark.django_db
def test_probing_an_empty_indexed_table_lists_no_year(django_assert_num_queries):
    changelist = open_changelist(session_admin())
    with django_assert_num_queries(1):
        assert displays(changelist) == SHORTCUTS


@pytest.mark.django_db
@pytest.mark.parametrize("zone", [UTC, RIYADH])
def test_probed_years_use_the_current_time_zone(zone):
    # 1 Muharram 1446 is 7 July 2024; this row is on either side of it.
    add_sessions(datetime.datetime(2024, 7, 6, 21, 30, tzinfo=UTC))
    with timezone.override(zone):
        years = displays(open_changelist(session_admin()))[5:]
    assert years == ["1446" if zone is RIYADH else "1445"]


@pytest.mark.django_db
def test_probed_years_are_capped_like_scanned_ones():
    add_sessions(
        *(
            datetime.datetime.combine(from_hijri(year, 6, 15), datetime.time(12), tzinfo=UTC)
            for year in range(1438, 1449)
        )
    )
    assert displays(open_changelist(session_admin()))[5:] == [
        "1448",
        "1447",
        "1446",
        "1445",
        "1444",
    ]


@pytest.mark.django_db
def test_a_narrowed_queryset_is_scanned_even_on_an_indexed_column(django_assert_num_queries):
    add_sessions(
        datetime.datetime(2019, 1, 1, 12, 0, tzinfo=UTC),
        datetime.datetime(2024, 3, 11, 12, 0, tzinfo=UTC),
    )

    class RecentOnly(admin.ModelAdmin):
        list_filter = (("expire_date", HijriDateListFilter),)

        def get_queryset(self, request):
            return super().get_queryset(request).exclude(session_key="key0")

    changelist = open_changelist(RecentOnly(Session, AdminSite()))
    with django_assert_num_queries(1) as captured:
        assert displays(changelist)[5:] == ["1445"]
    sql = captured.captured_queries[0]["sql"]
    assert "CASE WHEN" in sql and "EXISTS" not in sql


@pytest.mark.django_db
@pytest.mark.parametrize("field", ["published_on", "available_from"])
@pytest.mark.parametrize("zone", [UTC, RIYADH])
def test_probing_and_scanning_find_the_same_years(monkeypatch, field, zone):
    days = [
        *(from_hijri(year, 1, 1) for year in (1343, 1400, 1444, 1445, 1446, 1447, 1500)),
        *(from_hijri(year, 12, 29) for year in (1343, 1399, 1445, 1449, 1500)),
        MIN_DATE - ONE_DAY,
        MAX_DATE + ONE_DAY,
    ]
    if field == "available_from":
        days = [datetime.datetime.combine(day, datetime.time(22, 30), tzinfo=UTC) for day in days]
    add_books(*days, None, field=field)
    model_admin = make_admin(hijri_date_filter(field, years=200))
    with timezone.override(zone):
        scanned = displays(open_changelist(model_admin))[5:]
        monkeypatch.setattr(HijriDateListFilter, "_can_probe", lambda self, rows: True)
        probed = displays(open_changelist(model_admin))[5:]
    assert probed == scanned
    assert len(scanned) >= 8


def can_probe(model, field_path, model_admin=None):
    model_admin = model_admin or admin.ModelAdmin(model, AdminSite())
    spec, request = bind(field_path, model=model, model_admin=model_admin)
    return bool(spec._can_probe(model_admin.get_queryset(request).order_by()))


def test_only_a_plain_indexed_column_of_the_model_itself_is_probed():
    assert can_probe(Session, "expire_date")
    # No index on either of these.
    assert not can_probe(Book, "published_on")
    assert not can_probe(Book, "available_from")
    # A join: the related rows of a year might all belong to other parents.
    assert not can_probe(Review, "book__published_on")

    class Unexpired(admin.ModelAdmin):
        def get_queryset(self, request):
            return super().get_queryset(request).filter(session_data="")

    assert not can_probe(Session, "expire_date", Unexpired(Session, AdminSite()))


@isolate_apps("tests.testapp")
def test_an_index_counts_when_it_starts_with_the_column():
    def model_with(name, field=None, **meta):
        attrs = {
            "__module__": __name__,
            "label": models.CharField(max_length=10),
            "day": field or models.DateField(),
            "parent": models.ForeignKey("self", null=True, on_delete=models.CASCADE),
            "Meta": type("Meta", (), {"app_label": "testapp", **meta}),
        }
        return type(name, (models.Model,), attrs)

    assert not can_probe(model_with("Plain"), "day")
    assert can_probe(model_with("Flagged", models.DateField(db_index=True)), "day")
    assert can_probe(model_with("Unique", models.DateField(unique=True)), "day")
    assert can_probe(model_with("Leading", indexes=[models.Index(fields=["day"])]), "day")
    descending = [models.Index(fields=["-day", "label"])]
    assert can_probe(model_with("Descending", indexes=descending), "day")
    trailing = [models.Index(fields=["label", "day"])]
    assert not can_probe(model_with("Trailing", indexes=trailing), "day")
    partial = [models.Index(fields=["day"], condition=models.Q(label="x"), name="partial")]
    assert not can_probe(model_with("Partial", indexes=partial), "day")
    expression = [models.Index(Lower("label"), name="lowered")]
    assert not can_probe(model_with("Expression", indexes=expression), "day")
    # The index is on the parent's table, reached through a join.
    indexed = model_with("Indexed", models.DateField(db_index=True))
    assert not can_probe(indexed, "parent__day")


@pytest.mark.django_db
@pytest.mark.parametrize("query", [{}, hijri_query(1445, 9), {"published_on__hijri_year": "x"}])
def test_binding_and_filtering_run_no_query(django_assert_num_queries, query):
    with django_assert_num_queries(0):
        spec, request = bind(**query)
        spec.queryset(request, Book.objects.all())


@pytest.mark.parametrize("field", ["published_on", "available_from"])
def test_filter_is_a_plain_range_lookup_on_the_column(field):
    spec, request = bind(field, **hijri_query(1445, 9, field=field))
    queryset = spec.queryset(request, Book.objects.all())
    lookups = range_lookups(queryset)
    assert [lookup.lookup_name for lookup in lookups] == ["gte", "lt"]
    # The stored column is compared as is, so an index on it can serve the range.
    assert all(lookup.lhs.target is Book._meta.get_field(field) for lookup in lookups)
    sql = str(queryset.query)
    assert f'"testapp_book"."{field}" >= ' in sql and f'"testapp_book"."{field}" < ' in sql
    assert "django_" not in sql and "BETWEEN" not in sql


# -- invalid parameters ------------------------------------------------------

INVALID_YEARS = [
    "",
    "abc",
    "0",
    "1342",
    "1501",
    "9999",
    "14470",
    "144",
    "-1447",
    "+1447",
    " 1447",
    "1447 ",
    "1447\n",
    "1_447",
    "1447.0",
    "1e3",
    "١٤٤٧",
    "۱۴۴۷",
    "0x5A7",
    "<script>alert(1)</script>",
    "1447' OR '1'='1",
    "\x00",
    # Reserved words are matched exactly.
    "TODAY",
    "today ",
    "this_month",
    "this month",
    "thisyear",
    "yesterday",
    "today,1445",
]


@pytest.mark.django_db
@pytest.mark.parametrize("value", INVALID_YEARS)
def test_invalid_year_is_ignored_and_never_echoed(value):
    add_books(datetime.date(2024, 3, 11), datetime.date(2025, 1, 1))
    query = {"published_on__hijri_year": value, "published_on__hijri_month": "9"}
    assert bounds(**query) is None
    changelist = open_changelist(**query)
    assert titles(changelist) == ["2024-03-11", "2025-01-01"]
    assert selected(changelist) == [ANY_DATE]
    assert displays(changelist) == [*SHORTCUTS, "1446", "1445"]
    # The filter's own links are rebuilt from the reserved words and the
    # years in the data, never from the value that came in. No year is
    # open, so the month that came with it is dropped from every link.
    for choice in choices(changelist):
        parts = query_of(choice)
        assert parts.keys() <= {"published_on__hijri_year"}
        assert parts.get("published_on__hijri_year", "1445") in {"1445", "1446", *WORDS.values()}
        if value and not (value.isascii() and value.isdigit()):
            assert value not in choice["display"]
            assert value not in choice["query_string"]
            assert quote(value) not in choice["query_string"]


YEAR, MONTH = "published_on__hijri_year", "published_on__hijri_month"
OTHER_YEAR, OTHER_MONTH = "available_from__hijri_year", "available_from__hijri_month"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("query", "rejected"),
    [
        # One ignored value.
        ({YEAR: "<script>alert(1)</script>"}, ["<script>alert(1)</script>"]),
        ({YEAR: "1447' OR '1'='1", MONTH: "9"}, ["1447' OR '1'='1"]),
        ({YEAR: "1501", MONTH: "9"}, ["1501"]),
        ({YEAR: "TODAY"}, ["TODAY"]),
        ({YEAR: "this month"}, ["this month"]),
        ({YEAR: "١٤٤٥"}, ["١٤٤٥"]),
        ({YEAR: "1445", MONTH: "13"}, ["13"]),
        ({YEAR: "1445", MONTH: '"><img src=x>'}, ['"><img src=x>']),
        ({MONTH: "junk"}, ["junk"]),
        ({YEAR: "today", MONTH: "junk"}, ["junk"]),
        ({YEAR: "this-year", MONTH: "7"}, []),
        # A repeated parameter: only its last value counts, and only if it is valid.
        ({YEAR: ["first&evil", "1445"]}, ["first&evil"]),
        ({YEAR: ["1445", "last evil"]}, ["last evil"]),
        ({YEAR: ["1401", "1445"]}, ["1401"]),
        ({YEAR: ["1445", "1401", "today"]}, ["1401"]),
        ({YEAR: ["a", "b", "c"]}, ["=a", "=b", "=c"]),
        ({YEAR: "1445", MONTH: ["zz", "9"]}, ["zz"]),
        ({YEAR: "1445", MONTH: ["9", "zz"]}, ["zz"]),
        ({YEAR: "1445", MONTH: ["3", "9"]}, []),
        # The other Hijri filter on the page.
        ({OTHER_YEAR: "other<evil>", OTHER_MONTH: "9"}, ["other<evil>"]),
        (
            {YEAR: "1445", OTHER_YEAR: ["1401", "1446"], OTHER_MONTH: ["x y", "77"]},
            ["1401", "x y", "77"],
        ),
        (
            {YEAR: "bad one", OTHER_YEAR: "bad two", "status__exact": "draft"},
            ["bad one", "bad two"],
        ),
    ],
)
def test_ignored_and_repeated_values_never_reach_a_generated_link(query, rejected):
    add_books(datetime.date(2024, 3, 11), datetime.date(2025, 1, 1))
    Book.objects.update(available_from=datetime.datetime(2025, 1, 1, 9, 30, tzinfo=UTC))
    model_admin = make_admin(
        ("published_on", HijriDateListFilter),
        hijri_date_filter("available_from", title="Availability"),
        "status",
    )
    changelist = open_changelist(model_admin, **query)
    links = [
        choice["query_string"]
        for spec in changelist.filter_specs[:2]
        for choice in spec.choices(changelist)
    ]
    assert len(links) >= 2 * len(SHORTCUTS)
    hijri_names = {YEAR, MONTH, OTHER_YEAR, OTHER_MONTH}
    for link in links:
        pairs = parse_qsl(urlsplit(link).query, keep_blank_values=True)
        names = [name for name, _value in pairs]
        # No parameter is repeated, and the links add none of their own.
        assert len(names) == len(set(names))
        assert set(names) <= hijri_names | {"status__exact"}
        for name, value in pairs:
            if name.endswith("__hijri_year"):
                assert value in WORDS.values() or (
                    re.fullmatch("[0-9]{4}", value) and MIN_YEAR <= int(value) <= MAX_YEAR
                )
            elif name.endswith("__hijri_month"):
                assert re.fullmatch("[0-9]{1,2}", value) and 1 <= int(value) <= 12
            else:
                assert (name, value) == ("status__exact", "draft")
        for text in rejected:
            assert text not in link
            assert quote(text, safe="=") not in link
            assert quote_plus(text, safe="=") not in link
    # The valid part of the request is still what the links start from.
    if query.get("status__exact"):
        assert all("status__exact=draft" in link for link in links)


@pytest.mark.parametrize("value", ["", "0", "13", "99", "abc", "-9", "9.0", "009", "٩", " 9", "9 "])
def test_invalid_month_falls_back_to_the_year(value):
    query = {"published_on__hijri_year": "1445", "published_on__hijri_month": value}
    assert bounds(**query) == bounds(**hijri_query(1445))
    assert bind(**query)[0].selection == (1445, None)


def test_a_month_means_nothing_without_a_year():
    query = {"published_on__hijri_month": "9"}
    assert bind(**query)[0].selection is None
    assert bounds(**query) is None


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["1445", "1446"], (1446, None)),
        (["1446", "1445"], (1445, None)),
        (["1445", "abc"], None),
        (["1445", "today"], "today"),
        (["today", "1445"], (1445, None)),
    ],
)
def test_a_repeated_parameter_uses_its_last_value(values, expected):
    spec, _request = bind(published_on__hijri_year=values)
    assert spec.selection == expected


@pytest.mark.parametrize(
    ("value", "valid"), [("1343", True), ("1500", True), ("1342", False), ("1501", False)]
)
def test_year_range_matches_the_table(value, valid):
    assert (bounds(published_on__hijri_year=value) is not None) is valid
    assert (MIN_YEAR, MAX_YEAR) == (1343, 1500)


@pytest.mark.django_db
def test_hijri_parameters_are_consumed_and_other_filters_survive():
    add_books(datetime.date(2024, 3, 11))
    model_admin = make_admin(("published_on", HijriDateListFilter), "status")
    changelist = open_changelist(model_admin, status__exact="draft", **hijri_query(1445, 9))
    assert changelist.has_active_filters
    year, any_date = choices(changelist)[5], choices(changelist)[0]
    assert year["display"] == "1445"
    # Picking a year drops the month; picking "Any date" drops every Hijri parameter.
    assert query_of(year) == {"published_on__hijri_year": "1445", "status__exact": "draft"}
    assert query_of(any_date) == {"status__exact": "draft"}
    assert titles(changelist) == ["2024-03-11"]


# -- labels, digits and translations -----------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("language", ["ar", "ar-eg", "ar-sa"])
def test_arabic_labels(language):
    add_books(datetime.date(2024, 3, 11), datetime.date(2025, 1, 1))
    with translation.override(language):
        digits = DIGITS[numbering_system()]
        labels = displays(open_changelist(**hijri_query(1445)))
    year, other = ("".join(digits[int(char)] for char in number) for number in ("1445", "1446"))
    assert labels == [
        "أي تاريخ",
        "اليوم",
        "الشهر الهجري الحالي",
        "الشهر الهجري الماضي",
        "السنة الهجرية الحالية",
        other,
        year,
        *(f"{name} {year}" for name in ARABIC_MONTHS),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("language", ["ar-eg", "ar-sa"])
def test_arabic_indic_digits_in_year_and_month_labels(language):
    add_books(datetime.date(2024, 3, 11))
    with translation.override(language):
        changelist = open_changelist(**hijri_query(1445, 9))
        labels = displays(changelist)
        assert labels[5] == "١٤٤٥"
        assert labels[14] == "رمضان ١٤٤٥"
        assert selected(changelist) == ["رمضان ١٤٤٥"]
        # Links stay in ASCII digits whatever the labels use.
        assert query_of(choices(changelist)[14]) == hijri_query(1445, 9)
    assert not any(char in "".join(labels) for char in DIGITS["latn"])


@pytest.mark.django_db
@pytest.mark.parametrize("language", ["en", "en-gb"])
def test_english_labels_use_transliterated_month_names_and_latin_digits(language):
    add_books(datetime.date(2024, 3, 11))
    with translation.override(language):
        labels = displays(open_changelist(**hijri_query(1445)))
    assert labels == [*SHORTCUTS, "1445", *(f"{name} 1445" for name in ENGLISH_MONTHS)]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("language", "year", "ramadan"),
    [
        ("fa", "۱۴۴۵", "رمضان ۱۴۴۵"),
        ("ur", "1445", "رمضان 1445"),
        ("he", "1445", "Ramadan 1445"),
        ("ckb", "١٤٤٥", "Ramadan ١٤٤٥"),
    ],
)
def test_other_languages_follow_format_hijri_date(language, year, ramadan):
    add_books(datetime.date(2024, 3, 11))
    with translation.override(language):
        labels = displays(open_changelist(**hijri_query(1445)))
    assert labels[5] == year
    assert labels[14] == ramadan


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("numerals", "language", "year"),
    [
        ("arab", "ar", "١٤٤٥"),
        ("arab", "en", "١٤٤٥"),
        ("latn", "ar-eg", "1445"),
        ("arabext", "ar", "۱۴۴۵"),
    ],
)
def test_numerals_setting_overrides_the_locale_digits(settings, numerals, language, year):
    settings.RTL_ADMIN = {"NUMERALS": numerals}
    add_books(datetime.date(2024, 3, 11))
    with translation.override(language):
        labels = displays(open_changelist(**hijri_query(1445, 9)))
    assert labels[5] == year
    assert labels[14].endswith(f" {year}")


@pytest.mark.django_db
@pytest.mark.parametrize("language", ["ar", "ckb", "fa", "he", "ug", "ur"])
def test_every_shipped_catalog_translates_the_shortcuts(language):
    with translation.override(language):
        labels = displays(open_changelist())
    assert len(labels) == len(set(labels)) == 5
    assert not set(labels) & set(SHORTCUTS)


@pytest.mark.django_db
def test_labels_fall_back_to_english_without_an_active_language():
    add_books(datetime.date(2024, 3, 11))
    with translation.override(None):
        labels = displays(open_changelist(**hijri_query(1445)))
    assert labels[:7] == [*SHORTCUTS, "1445", "Muharram 1445"]


@pytest.mark.django_db
def test_title_defaults_to_the_verbose_name_and_the_factory_overrides_it():
    model_admin = make_admin(
        ("published_on", HijriDateListFilter),
        hijri_date_filter("available_from", title=gettext_lazy("Language")),
        hijri_date_filter("available_from", title="Availability"),
        hijri_date_filter("available_from"),
    )
    with translation.override("ar"):
        specs = open_changelist(model_admin).filter_specs
        assert [str(spec.title) for spec in specs] == [
            "published on",
            "اللغة",
            "Availability",
            "available from",
        ]


# -- facets ------------------------------------------------------------------
#
# Django 5.0 added counts next to each choice. These tests run on every
# supported Django: with facets the counts must be right, and on 4.2, which
# has none, the same changelist must render without them.


def facet_admin(*list_filter, always=True):
    if not FACETS:
        return make_admin(*list_filter)
    show = admin.ShowFacets.ALWAYS if always else admin.ShowFacets.ALLOW
    return make_admin(*list_filter, show_facets=show)


def without_counts(labels):
    return [label.rsplit(" (", 1)[0] for label in labels]


def add_facet_books():
    add_books(
        datetime.date(2024, 3, 15),  # today
        datetime.date(2024, 3, 11),
        datetime.date(2024, 3, 10),
        datetime.date(2025, 1, 1),
        None,
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        (
            "en",
            [
                "Any date (5)",
                "Today (1)",
                "This Hijri month (2)",
                "Last Hijri month (1)",
                "This Hijri year (3)",
                "1446 (1)",
                "1445 (3)",
            ],
        ),
        (
            "ar-eg",
            [
                "أي تاريخ (٥)",
                "اليوم (١)",
                "الشهر الهجري الحالي (٢)",
                "الشهر الهجري الماضي (١)",
                "السنة الهجرية الحالية (٣)",
                "١٤٤٦ (١)",
                "١٤٤٥ (٣)",
            ],
        ),
    ],
)
def test_facet_counts_follow_each_choice(django_assert_num_queries, language, expected):
    add_facet_books()
    model_admin = facet_admin(("published_on", HijriDateListFilter))
    with translation.override(language):
        changelist = open_changelist(model_admin)
        # The year list, and one aggregate where Django has facets.
        with django_assert_num_queries(2 if FACETS else 1):
            labels = displays(changelist)
        opened = displays(open_changelist(model_admin, **hijri_query(1445)))
    assert labels == (expected if FACETS else without_counts(expected))
    digits = DIGITS[numbering_system(language)]
    months = [
        f"{name} {''.join(digits[int(char)] for char in '1445')} ({digits[count]})"
        for name, count in zip(
            ENGLISH_MONTHS if language == "en" else ARABIC_MONTHS,
            [0, 0, 0, 0, 0, 0, 0, 1, 2, 0, 0, 0],
            strict=True,
        )
    ]
    assert opened[7:19] == (months if FACETS else without_counts(months))


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        # Each count is what the choice would show next to the other filters.
        ({"status__exact": "published"}, [0, 0, 0, 0, 0, 0, 0]),
        ({"status__exact": "draft"}, [5, 1, 2, 1, 3, 1, 3]),
        # The filter's own selection does not narrow its counts.
        (hijri_query("this-month"), [5, 1, 2, 1, 3, 1, 3]),
        (hijri_query(1446), [5, 1, 2, 1, 3, 1, *([0] * 6), 1, *([0] * 5), 3]),
    ],
)
def test_facet_counts_respect_the_other_filters(query, expected):
    add_facet_books()
    model_admin = facet_admin(("published_on", HijriDateListFilter), "status")
    labels = displays(open_changelist(model_admin, **query))
    plain = without_counts(labels)
    assert plain[:5] == SHORTCUTS
    if FACETS:
        assert labels == [
            f"{label} ({count})" for label, count in zip(plain, expected, strict=True)
        ]
    else:
        assert labels == plain and len(plain) == len(expected)


@pytest.mark.django_db
def test_counts_appear_only_when_the_changelist_asks_for_them(django_assert_num_queries):
    add_facet_books()
    model_admin = facet_admin(("published_on", HijriDateListFilter), always=False)
    plain = [*SHORTCUTS, "1446", "1445"]
    changelist = open_changelist(model_admin)
    with django_assert_num_queries(1):
        assert displays(changelist) == plain
    if FACETS:
        # The "Show counts" link of the stock sidebar.
        asked = open_changelist(model_admin, _facets="True")
        assert displays(asked)[0] == "Any date (5)"
        # The links keep the switch on.
        assert all(query_of(choice).get("_facets") == "True" for choice in choices(asked))
    else:
        # Django 4.2 has no such switch and never calls the facet hooks.
        assert not hasattr(changelist, "add_facets")
        assert not hasattr(admin, "ShowFacets")


# -- configuration -----------------------------------------------------------


def test_factory_returns_a_field_and_filter_class_pair():
    field_name, filter_class = hijri_date_filter("created", title="Created", years=7)
    assert field_name == "created"
    assert issubclass(filter_class, HijriDateListFilter)
    assert issubclass(filter_class, admin.FieldListFilter)
    assert (filter_class.title, filter_class.years) == ("Created", 7)
    default = hijri_date_filter("created")[1]
    assert (default.title, default.years) == (None, 5)
    # Each call configures its own class and leaves the base untouched.
    assert default is not filter_class
    assert (HijriDateListFilter.title, HijriDateListFilter.years) == (None, 5)


@pytest.mark.parametrize("years", [0, -1, True, "5", 2.5])
def test_factory_rejects_a_bad_years_value(years):
    with pytest.raises(ImproperlyConfigured, match="positive integer"):
        hijri_date_filter("published_on", years=years)


def test_subclass_with_a_bad_years_value_is_reported():
    class Broken(HijriDateListFilter):
        years = 0

    with pytest.raises(ImproperlyConfigured, match="positive integer"):
        bind(filter_class=Broken)


@pytest.mark.parametrize("field", ["title", "price", "launch_time", "category"])
def test_non_date_field_is_reported(field):
    with pytest.raises(ImproperlyConfigured, match="needs a DateField or DateTimeField"):
        bind(field)


def test_both_forms_pass_the_admin_system_checks():
    model_admin = make_admin(
        ("published_on", HijriDateListFilter),
        hijri_date_filter("available_from", years=3),
        model=Book,
    )
    assert model_admin.check() == []


def test_names_are_exported_lazily_from_the_package_root():
    assert django_rtl_admin.HijriDateListFilter is hijri_filters.HijriDateListFilter
    assert django_rtl_admin.hijri_date_filter is hijri_filters.hijri_date_filter
    assert {"HijriDateListFilter", "hijri_date_filter"} <= set(django_rtl_admin.__all__)
    assert {"HijriDateListFilter", "hijri_date_filter"} <= set(dir(django_rtl_admin))


# -- the admin changelist view -----------------------------------------------

CHANGELIST = "hijri_filter_admin:testapp_book_changelist"


@pytest.fixture
def library(db):
    add_books(
        datetime.date(2024, 3, 10),  # 29 Sha'ban 1445
        datetime.date(2024, 3, 11),  # 1 Ramadan 1445
        datetime.date(2024, 4, 9),  # 30 Ramadan 1445
        datetime.date(2024, 4, 10),  # 1 Shawwal 1445
        datetime.date(2025, 3, 1),  # 1 Ramadan 1446
    )


def result_titles(response):
    return sorted(book.title for book in response.context["cl"].result_list)


@pytest.mark.urls("tests.testapp.hijri_filter_urls")
def test_changelist_view_filters_by_hijri_month(admin_client, library):
    response = admin_client.get(reverse(CHANGELIST), hijri_query(1445, 9))
    assert response.status_code == 200
    assert result_titles(response) == ["2024-03-11", "2024-04-09"]
    content = response.content.decode()
    assert "Ramadan 1445" in content
    assert "?published_on__hijri_month=10&amp;published_on__hijri_year=1445" in content
    assert 'data-filter-title="Availability"' in content or "By Availability" in content


@pytest.mark.urls("tests.testapp.hijri_filter_urls")
def test_changelist_view_resolves_a_reserved_word_on_each_request(
    admin_client, admin_user, library, freeze
):
    url, query = reverse(CHANGELIST), {"published_on__hijri_year": "this-month"}
    response = admin_client.get(url, query)
    assert response.status_code == 200
    assert result_titles(response) == ["2024-03-11", "2024-04-09"]  # Ramadan 1445
    content = response.content.decode()
    for word in WORDS.values():
        assert f'href="?published_on__hijri_year={word}"' in content
    # The same address a month later, in a new session: the first one has expired.
    freeze(datetime.datetime(2024, 4, 14, 9, 0, tzinfo=UTC))
    admin_client.force_login(admin_user)
    assert result_titles(admin_client.get(url, query)) == ["2024-04-10"]  # Shawwal 1445


@pytest.mark.urls("tests.testapp.hijri_filter_urls")
def test_changelist_view_in_arabic(admin_client, library):
    with translation.override("ar-eg"):
        response = admin_client.get(
            reverse(CHANGELIST), hijri_query(1446), HTTP_ACCEPT_LANGUAGE="ar-eg"
        )
    assert response.status_code == 200
    assert result_titles(response) == ["2025-03-01"]
    content = response.content.decode()
    for label in ("أي تاريخ", "الشهر الهجري الحالي", "١٤٤٦", "١٤٤٥", "رمضان ١٤٤٦"):
        assert label in content


@pytest.mark.urls("tests.testapp.hijri_filter_urls")
@pytest.mark.parametrize(
    "query",
    [
        {"published_on__hijri_year": "<script>alert(1)</script>"},
        {"published_on__hijri_year": "1501", "published_on__hijri_month": "9"},
        {"published_on__hijri_year": "1342"},
        {"published_on__hijri_month": "9"},
        {"published_on__hijri_year": "abc", "published_on__hijri_month": "xyz"},
        {"published_on__hijri_year": "Today"},
        {"available_from__hijri_year": "0", "available_from__hijri_month": "<b>"},
    ],
)
def test_changelist_view_ignores_invalid_values(admin_client, library, query):
    response = admin_client.get(reverse(CHANGELIST), query)
    # Not the "?e=1" redirect Django uses for a lookup it cannot apply.
    assert response.status_code == 200
    assert len(result_titles(response)) == 5
    content = response.content.decode()
    assert "<script>alert(1)</script>" not in content and "<b>" not in content
    for spec in response.context["cl"].filter_specs[:2]:
        assert spec.selection is None


@pytest.mark.urls("tests.testapp.hijri_filter_urls")
def test_changelist_view_keeps_the_valid_year_of_a_bad_month(admin_client, library):
    query = {"published_on__hijri_year": "1445", "published_on__hijri_month": "13"}
    response = admin_client.get(reverse(CHANGELIST), query)
    assert response.status_code == 200
    assert result_titles(response) == ["2024-03-10", "2024-03-11", "2024-04-09", "2024-04-10"]


# -- documentation -----------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("page", ["docs/api.md", "docs/api.ar.md"])
def test_the_documented_range_example_holds(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    section = text.split("{ #hijri-date-list-filter }", 1)[1].split("\n## ", 1)[0]
    setup, example = re.findall(r"```python\n(.*?)```", section, re.S)
    assert '("published_on", HijriDateListFilter)' in setup
    assert "hijri_date_filter(" in setup
    exec(compile(example, page, "exec"), {})
    for name in ("__hijri_year", "__hijri_month", "USE_TZ", "NUMERALS", *WORDS.values()):
        assert name in section
    assert "__hijri_day" not in text


@pytest.mark.parametrize(
    ("query", "selection"),
    [
        (hijri_query(1445), (1445, None)),
        (hijri_query(1445, 9), (1445, 9)),
        (hijri_query(1445, 13), (1445, None)),
        (hijri_query("today"), "today"),
        (hijri_query("this-month"), "this-month"),
        (hijri_query("last-month"), "last-month"),
        (hijri_query("this-year"), "this-year"),
        (hijri_query("this-month", 9), "this-month"),
        (hijri_query(1501), None),
        ({"published_on__hijri_year": "abc"}, None),
        ({"published_on__hijri_month": "9"}, None),
    ],
)
def test_the_documented_query_strings_hold(query, selection):
    for page in ("docs/api.md", "docs/api.ar.md"):
        text = (REPO_ROOT / page).read_text(encoding="utf-8")
        assert "`?" + "&".join(f"{name}={value}" for name, value in query.items()) + "`" in text
    assert bind(**query)[0].selection == selection


@pytest.mark.parametrize("name", ["README.md", "README.ar.md", "CHANGELOG.md"])
def test_the_filter_is_announced(name):
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    for word in ("HijriDateListFilter", "hijri_date_filter", "__hijri_year", "__hijri_month"):
        assert word in text
    assert "__hijri_day" not in text
    if name != "CHANGELOG.md":
        assert "/api/#hijri-date-list-filter" in text
