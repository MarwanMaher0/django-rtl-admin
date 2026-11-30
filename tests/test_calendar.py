"""Locale-aware first-day-of-week and weekend configuration for the admin calendar."""

from __future__ import annotations

import sys
from types import ModuleType

import pytest
from django.test import override_settings
from django.utils import formats, translation

from django_rtl_admin.calendar import (
    DEFAULT_FIRST_DAY_OF_WEEK,
    DEFAULT_WEEKEND_DAYS,
    LOCALE_WEEK_DEFAULTS,
    WEEKDAYS,
    CalendarWeekConfig,
    LocaleWeekDefaults,
    calendar_week_config,
    get_first_day_of_week,
    get_weekend_days,
    is_valid_first_day_of_week,
    is_valid_weekday,
    is_valid_weekend_days,
    locale_week_defaults,
)


@pytest.mark.parametrize(
    ("code", "expected_first_day", "expected_weekend"),
    [
        ("ar", 6, (5, 6)),
        ("ar-sa", 0, (5, 6)),
        ("ar-eg", 6, (5, 6)),
        ("ar-ae", 1, (6, 0)),
        ("fa", 6, (5,)),
        ("he", 0, (5, 6)),
        ("ur", 0, (6, 0)),
    ],
)
def test_builtin_locale_table_covers_documented_locales(code, expected_first_day, expected_weekend):
    assert set(LOCALE_WEEK_DEFAULTS) == {"ar", "ar-sa", "ar-eg", "ar-ae", "fa", "he", "ur"}
    entry = LOCALE_WEEK_DEFAULTS[code]
    assert entry == LocaleWeekDefaults(
        locale=code,
        first_day_of_week=expected_first_day,
        weekend_days=expected_weekend,
    )
    assert entry.first_day_of_week in WEEKDAYS
    assert all(day in WEEKDAYS for day in entry.weekend_days)


@pytest.mark.parametrize(
    ("raw_code", "expected_locale"),
    [
        ("ar", "ar"),
        ("AR_SA", "ar-sa"),
        ("ar-EG", "ar-eg"),
        ("ar_ae", "ar-ae"),
        ("ar-kw", "ar"),
        ("ar-Arab-EG", "ar-eg"),
        ("ar-Arab-KW", "ar"),
        ("fa-IR", "fa"),
        ("he_IL", "he"),
        ("ur_PK", "ur"),
    ],
)
def test_locale_week_defaults_normalizes_subtags(raw_code, expected_locale):
    resolved = locale_week_defaults(raw_code)
    assert resolved is not None
    assert resolved.locale == expected_locale


@pytest.mark.parametrize("code", ["en", "en-us", "en-gb", "fr", "de", "ckb", "ug", "xx-Latn-YY"])
def test_locale_week_defaults_returns_none_for_unlisted_locales(code):
    assert locale_week_defaults(code) is None


@pytest.mark.parametrize(
    ("code", "expected_first", "expected_weekend"),
    [
        ("en", 0, (6, 0)),
        ("en-gb", 1, (6, 0)),
        ("fr", 1, (6, 0)),
        ("ar", 6, (5, 6)),
        ("ar-sa", 0, (5, 6)),
        ("ar-eg", 6, (5, 6)),
        ("ar-ae", 1, (6, 0)),
        ("ar-dz", 0, (5, 6)),
        ("fa", 6, (5,)),
        ("he", 0, (5, 6)),
        ("ur", 0, (6, 0)),
    ],
)
def test_default_resolution_uses_locale_formats_and_builtin_table(
    code, expected_first, expected_weekend
):
    with translation.override(code):
        assert get_first_day_of_week() == expected_first
        assert get_weekend_days() == expected_weekend
        assert calendar_week_config() == CalendarWeekConfig(
            first_day_of_week=expected_first,
            weekend_days=expected_weekend,
        )


def test_explicit_language_argument_overrides_active_translation():
    with translation.override("en"):
        assert get_first_day_of_week("ar-eg") == 6
        assert get_weekend_days("ar-eg") == (5, 6)
        assert get_first_day_of_week("ar-ae") == 1
        assert get_weekend_days("ar-ae") == (6, 0)


def test_deactivated_translation_falls_back_to_language_code():
    current = translation.get_language()
    try:
        translation.deactivate_all()
        with override_settings(LANGUAGE_CODE="ar-eg"):
            assert get_first_day_of_week() == 6
            assert get_weekend_days() == (5, 6)
        with override_settings(LANGUAGE_CODE=""):
            assert get_first_day_of_week() == DEFAULT_FIRST_DAY_OF_WEEK
            assert get_weekend_days() == DEFAULT_WEEKEND_DAYS
    finally:
        if current:
            translation.activate(current)


@pytest.mark.parametrize("day", list(WEEKDAYS))
def test_explicit_first_day_of_week_setting_overrides_locale(day):
    with (
        override_settings(RTL_ADMIN={"FIRST_DAY_OF_WEEK": day}),
        translation.override("ar-eg"),
    ):
        assert get_first_day_of_week() == day


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        ([], ()),
        ((), ()),
        ([4, 5], (4, 5)),
        ((5, 6, 5), (5, 6)),
        ({6, 0}, (0, 6)),
        (frozenset({5}), (5,)),
    ],
)
def test_explicit_weekend_days_setting_overrides_locale(configured, expected):
    with (
        override_settings(RTL_ADMIN={"WEEKEND_DAYS": configured}),
        translation.override("ar-sa"),
    ):
        assert get_weekend_days() == expected


def test_custom_format_module_path_takes_precedence_when_first_day_is_none(monkeypatch):
    pkg = ModuleType("_custom_formats_pkg")
    pkg.__path__ = []  # type: ignore[attr-defined]
    ar_pkg = ModuleType("_custom_formats_pkg.ar")
    ar_pkg.__path__ = []  # type: ignore[attr-defined]
    ar_formats = ModuleType("_custom_formats_pkg.ar.formats")
    ar_formats.FIRST_DAY_OF_WEEK = 2  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "_custom_formats_pkg", pkg)
    monkeypatch.setitem(sys.modules, "_custom_formats_pkg.ar", ar_pkg)
    monkeypatch.setitem(sys.modules, "_custom_formats_pkg.ar.formats", ar_formats)
    formats.reset_format_cache()
    try:
        with (
            override_settings(FORMAT_MODULE_PATH=["_custom_formats_pkg"]),
            translation.override("ar"),
        ):
            assert get_first_day_of_week() == 2
    finally:
        formats.reset_format_cache()


def test_overridden_django_first_day_of_week_applies_when_locale_format_omits_it():
    formats.reset_format_cache()
    try:
        with override_settings(FIRST_DAY_OF_WEEK=3), translation.override("ar"):
            assert get_first_day_of_week() == 3
        with override_settings(FIRST_DAY_OF_WEEK=99), translation.override("ar"):
            assert get_first_day_of_week() == 6
        with translation.override("zz"):
            assert get_first_day_of_week() == DEFAULT_FIRST_DAY_OF_WEEK
        with override_settings(USE_I18N=False, FIRST_DAY_OF_WEEK=4):
            formats.reset_format_cache()
            assert get_first_day_of_week("ar") == 4
        with override_settings(USE_I18N=False, FIRST_DAY_OF_WEEK=99):
            formats.reset_format_cache()
            assert get_first_day_of_week("en") == DEFAULT_FIRST_DAY_OF_WEEK
    finally:
        formats.reset_format_cache()


@pytest.mark.parametrize("bad_value", [True, False, -1, 7, "6", [6]])
def test_invalid_first_day_of_week_logs_warning_and_falls_back(bad_value, caplog):
    with (
        caplog.at_level("WARNING", logger="django_rtl_admin"),
        override_settings(RTL_ADMIN={"FIRST_DAY_OF_WEEK": bad_value}),
        translation.override("ar"),
    ):
        assert get_first_day_of_week() == 6
    assert any("FIRST_DAY_OF_WEEK" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("bad_value", ["5,6", 5, True, [7], [-1], [True], {7}, {5: "Fri"}])
def test_invalid_weekend_days_logs_warning_and_falls_back(bad_value, caplog):
    with (
        caplog.at_level("WARNING", logger="django_rtl_admin"),
        override_settings(RTL_ADMIN={"WEEKEND_DAYS": bad_value}),
        translation.override("ar-ae"),
    ):
        assert get_weekend_days() == (6, 0)
    assert any("WEEKEND_DAYS" in record.getMessage() for record in caplog.records)


def test_validation_helpers():
    for day in range(7):
        assert is_valid_weekday(day) is True
        assert is_valid_first_day_of_week(day) is True
    assert is_valid_first_day_of_week(None) is True
    assert is_valid_weekday(True) is False
    assert is_valid_weekday(False) is False
    assert is_valid_weekday(-1) is False
    assert is_valid_weekday(7) is False
    assert is_valid_weekend_days(None) is True
    assert is_valid_weekend_days([5, 6]) is True
    assert is_valid_weekend_days("5,6") is False
