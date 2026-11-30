"""The ``RTL_ADMIN`` settings namespace."""

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from django_rtl_admin.conf import DEFAULTS, RTLAdminSettings, rtl_settings


def test_every_default_is_readable():
    assert DEFAULTS["ISOLATE_READONLY_FIELDS"] is True
    for key, value in DEFAULTS.items():
        assert getattr(rtl_settings, key) == value


def test_print_styles_defaults_to_true_and_can_be_disabled():
    assert DEFAULTS["PRINT_STYLES"] is True
    assert rtl_settings.PRINT_STYLES is True
    with override_settings(RTL_ADMIN={"PRINT_STYLES": False}):
        assert rtl_settings.PRINT_STYLES is False


@pytest.mark.parametrize("value", [0, 1, None, "False", "True"])
def test_print_styles_requires_a_bool(value):
    with (
        override_settings(RTL_ADMIN={"PRINT_STYLES": value}),
        pytest.raises(ImproperlyConfigured, match=r"PRINT_STYLES.*bool"),
    ):
        rtl_settings.PRINT_STYLES


def test_normalize_input_digits_defaults_to_true_and_can_be_disabled():
    assert rtl_settings.NORMALIZE_INPUT_DIGITS is True
    with override_settings(RTL_ADMIN={"NORMALIZE_INPUT_DIGITS": False}):
        assert rtl_settings.NORMALIZE_INPUT_DIGITS is False


@pytest.mark.parametrize("value", [0, 1, None, "False"])
def test_normalize_input_digits_requires_a_bool(value):
    with (
        override_settings(RTL_ADMIN={"NORMALIZE_INPUT_DIGITS": value}),
        pytest.raises(ImproperlyConfigured, match=r"NORMALIZE_INPUT_DIGITS.*bool"),
    ):
        rtl_settings.NORMALIZE_INPUT_DIGITS


def test_localize_changelist_digits_defaults_to_false_and_can_be_enabled():
    assert DEFAULTS["LOCALIZE_CHANGELIST_DIGITS"] is False
    assert rtl_settings.LOCALIZE_CHANGELIST_DIGITS is False
    with override_settings(RTL_ADMIN={"LOCALIZE_CHANGELIST_DIGITS": True}):
        assert rtl_settings.LOCALIZE_CHANGELIST_DIGITS is True


@pytest.mark.parametrize("value", [0, 1, None, "True", "False"])
def test_localize_changelist_digits_requires_a_bool(value):
    with (
        override_settings(RTL_ADMIN={"LOCALIZE_CHANGELIST_DIGITS": value}),
        pytest.raises(ImproperlyConfigured, match=r"LOCALIZE_CHANGELIST_DIGITS.*bool"),
    ):
        rtl_settings.LOCALIZE_CHANGELIST_DIGITS


def test_fold_arabic_search_defaults_to_true_and_can_be_disabled():
    assert rtl_settings.FOLD_ARABIC_SEARCH is True
    with override_settings(RTL_ADMIN={"FOLD_ARABIC_SEARCH": False}):
        assert rtl_settings.FOLD_ARABIC_SEARCH is False


@pytest.mark.parametrize("value", [0, 1, None, "False"])
def test_fold_arabic_search_requires_a_bool(value):
    with (
        override_settings(RTL_ADMIN={"FOLD_ARABIC_SEARCH": value}),
        pytest.raises(ImproperlyConfigured, match=r"FOLD_ARABIC_SEARCH.*bool"),
    ):
        rtl_settings.FOLD_ARABIC_SEARCH


def test_transliterate_slugs_defaults_to_true_and_can_be_disabled():
    assert rtl_settings.TRANSLITERATE_SLUGS is True
    with override_settings(RTL_ADMIN={"TRANSLITERATE_SLUGS": False}):
        assert rtl_settings.TRANSLITERATE_SLUGS is False


@pytest.mark.parametrize("value", [0, 1, None, "False"])
def test_transliterate_slugs_requires_a_bool(value):
    with (
        override_settings(RTL_ADMIN={"TRANSLITERATE_SLUGS": value}),
        pytest.raises(ImproperlyConfigured, match=r"TRANSLITERATE_SLUGS.*bool"),
    ):
        rtl_settings.TRANSLITERATE_SLUGS


@pytest.mark.parametrize("value", [0, 1, None, "False"])
def test_arabic_ordering_requires_a_bool(value):
    assert rtl_settings.ARABIC_ORDERING is True
    with (
        override_settings(RTL_ADMIN={"ARABIC_ORDERING": value}),
        pytest.raises(ImproperlyConfigured, match=r"ARABIC_ORDERING.*bool"),
    ):
        rtl_settings.ARABIC_ORDERING


def test_unknown_attributes_raise():
    with pytest.raises(AttributeError, match="Invalid RTL_ADMIN setting"):
        rtl_settings.NOT_A_SETTING


@override_settings(RTL_ADMIN={"ENABLE_CSS": False, "CURRENCY": "EGP"})
def test_project_settings_override_the_defaults():
    assert rtl_settings.ENABLE_CSS is False
    assert rtl_settings.CURRENCY == "EGP"
    # untouched keys keep their default
    assert rtl_settings.LANGUAGE_SWITCHER is True


def test_settings_are_reread_after_an_override_is_undone():
    with override_settings(RTL_ADMIN={"CURRENCY": "EGP"}):
        assert rtl_settings.CURRENCY == "EGP"
    assert rtl_settings.CURRENCY == DEFAULTS["CURRENCY"]


@override_settings(RTL_ADMIN={"ISOLATION_DIRECTION": "diagonal"})
def test_a_bad_choice_is_reported():
    with pytest.raises(ImproperlyConfigured, match="ISOLATION_DIRECTION"):
        rtl_settings.ISOLATION_DIRECTION


@override_settings(RTL_ADMIN={"NUMERALS": "roman"})
def test_a_bad_numbering_system_is_reported():
    with pytest.raises(ImproperlyConfigured, match="NUMERALS"):
        rtl_settings.NUMERALS


@override_settings(RTL_ADMIN={"ENABEL_CSS": True, "TYPO": 1})
def test_unknown_keys_are_listed():
    assert rtl_settings.unknown_keys() == ["ENABEL_CSS", "TYPO"]


def test_no_unknown_keys_by_default():
    assert rtl_settings.unknown_keys() == []


@override_settings(RTL_ADMIN={"CURRENCY": "GBP"})
def test_item_access_matches_attribute_access():
    assert rtl_settings["CURRENCY"] == rtl_settings.CURRENCY == "GBP"


def test_a_standalone_instance_uses_its_own_defaults():
    custom = RTLAdminSettings({"ENABLE_CSS": False})
    assert custom.ENABLE_CSS is False


def test_calendar_week_settings_default_to_none_and_can_be_overridden():
    assert DEFAULTS["FIRST_DAY_OF_WEEK"] is None
    assert DEFAULTS["WEEKEND_DAYS"] is None
    assert rtl_settings.FIRST_DAY_OF_WEEK is None
    assert rtl_settings.WEEKEND_DAYS is None
    with override_settings(RTL_ADMIN={"FIRST_DAY_OF_WEEK": 6, "WEEKEND_DAYS": [5, 6]}):
        assert rtl_settings.FIRST_DAY_OF_WEEK == 6
        assert rtl_settings.WEEKEND_DAYS == [5, 6]
    assert rtl_settings.FIRST_DAY_OF_WEEK is None
    assert rtl_settings.WEEKEND_DAYS is None
