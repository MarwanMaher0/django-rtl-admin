"""Hijri entry must round-trip a Gregorian model date without changing its day."""

import re
from datetime import date, datetime, timedelta, timezone
from itertools import permutations

import pytest
from django import forms
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils.html import escape
from django.utils.translation import override

from django_rtl_admin import (
    HijriDateField,
    HijriDateWidget,
    hijri_forms,
    parse_hijri_date,
    to_hijri,
)

ASCII = "0123456789"
ARABIC = "٠١٢٣٤٥٦٧٨٩"
PERSIAN = "۰۱۲۳۴۵۶۷۸۹"
FIRST = date(1924, 8, 1)  # 1343-01-01 AH
LAST = date(2077, 11, 16)  # 1500-12-30 AH
RAMADAN = date(2024, 3, 11)  # 1445-09-01 AH
DAY = timedelta(days=1)


def localize(value, digits):
    return value.translate(str.maketrans(ASCII, digits))


def make_form(data=None, initial=None, **field_kwargs):
    class DateForm(forms.Form):
        when = HijriDateField(**field_kwargs)

    return DateForm(data=data, initial={"when": initial})


def assert_parser_error(raw, code):
    with pytest.raises(ValueError) as exc:
        parse_hijri_date(raw)
    assert exc.value.code == code
    if raw:
        assert str(raw) not in str(exc.value)


def assert_field_error(raw, code, **kwargs):
    with pytest.raises(ValidationError) as exc:
        HijriDateField(**kwargs).clean(raw)
    assert [error.code for error in exc.value.error_list] == [code]


@pytest.mark.parametrize(
    ("system", "digits"), [("latn", ASCII), ("arab", ARABIC), ("arabext", PERSIAN)]
)
def test_sampled_dates_round_trip_through_editable_text(system, digits):
    # An evenly spaced, deterministic sample spanning both ends of the whole table.
    # This exercises form formatting AND parsing, not just from_hijri(to_hijri(...)).
    field = HijriDateField()
    with override_settings(RTL_ADMIN={"NUMERALS": system}):
        for i in range(257):
            value = FIRST + DAY * ((LAST - FIRST).days * i // 256)
            hijri = to_hijri(value)
            canonical = f"{hijri.year:04d}/{hijri.month:02d}/{hijri.day:02d}"
            rendered = field.prepare_value(value)
            assert rendered == localize(canonical, digits)
            assert parse_hijri_date(rendered) == field.clean(rendered) == value, (value, rendered)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1343-01-01", FIRST),
        ("1445-09-01", RAMADAN),
        ("1445-09-30", date(2024, 4, 9)),
        ("1445-10-01", date(2024, 4, 10)),
        ("1446-09-29", date(2025, 3, 29)),
        ("1500-12-30", LAST),
    ],
)
def test_known_umm_al_qura_dates_clean_to_gregorian_dates(raw, expected):
    result = HijriDateField().clean(raw)
    assert type(result) is date  # A datetime isn't a valid substitute for a model date.
    assert result == expected


# The table includes these 28- and 31-day months. Pin the dates here rather than
# asking the converter how long those months are and testing it against itself.
@pytest.mark.parametrize(
    ("year", "month", "length", "last_day"),
    [
        (1343, 9, 28, date(1925, 4, 23)),
        (1345, 5, 31, date(1926, 12, 6)),
        (1345, 8, 28, date(1927, 3, 3)),
        (1348, 11, 31, date(1930, 4, 29)),
        (1348, 12, 28, date(1930, 5, 27)),
        (1349, 10, 28, date(1931, 3, 18)),
        (1349, 11, 31, date(1931, 4, 18)),
        (1364, 8, 28, date(1945, 8, 7)),
    ],
)
def test_corrected_historical_months_end_without_rolling_over(year, month, length, last_day):
    field = HijriDateField()
    assert field.clean(f"{year}-{month:02}-{length}") == last_day
    assert_field_error(f"{year}-{month:02}-{length + 1}", "invalid_day")
    next_year, next_month = year + month // 12, month % 12 + 1
    assert field.clean(f"{next_year}-{next_month:02}-01") == last_day + DAY


def test_reverse_check_rejects_an_impossible_day_even_if_converter_rolls_forward(monkeypatch):
    def rolling_converter(year, month, day):
        assert (year, month, day) == (1446, 9, 30)  # Ramadan had only 29 days.
        return date(2025, 3, 30)  # 1446-10-01

    monkeypatch.setattr(hijri_forms, "from_hijri", rolling_converter)
    with pytest.raises(ValueError) as exc:
        parse_hijri_date("1446/9/30")
    assert exc.value.code == "invalid_day"
    assert_field_error("١٤٤٦/٩/٣٠", "invalid_day")


@pytest.mark.parametrize(
    ("first", "second"), [("-", "-"), ("/", "/"), (".", "."), (" ", " "), ("   ", "  ")]
)
@pytest.mark.parametrize("digits", [ASCII, ARABIC, PERSIAN], ids=["latin", "arabic", "persian"])
def test_accepts_supported_digits_regardless_of_display_locale(first, second, digits):
    raw = localize(f"1445{first}9{second}1", digits)
    with override("en"):
        assert parse_hijri_date(raw) == HijriDateField().clean(raw) == RAMADAN


@pytest.mark.parametrize(("first", "second"), list(permutations("-/. ", 2)))
def test_mixed_separator_types_are_invalid_format(first, second):
    raw = f"١٤٤٥{first}٩{second}١"
    assert_parser_error(raw, "invalid_format")
    assert_field_error(raw, "invalid_format")


@pytest.mark.parametrize(
    "control",
    [
        "\u061c",
        "\u200e",
        "\u200f",
        "\u202a",
        "\u202b",
        "\u202c",
        "\u202d",
        "\u202e",
        "\u2066",
        "\u2067",
        "\u2068",
        "\u2069",
    ],
    ids=ascii,
)
def test_bidi_controls_are_ignored_without_reordering_digits(control):
    raw = f"\t{control}١4{control}۴٥/{control}9/۱{control}\u00a0"
    assert parse_hijri_date(raw) == RAMADAN
    assert HijriDateField().clean(raw) == RAMADAN


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("", "invalid_format"),
        (None, "invalid_format"),
        (RAMADAN, "invalid_format"),
        ("1501/12/1", "year_range"),
        ("١٤٤٥/١٣/١", "invalid_month"),
        ("۱۳۴۳-۹-۲۹", "invalid_day"),
    ],
)
def test_parser_exposes_stable_codes_without_echoing_input(raw, code):
    assert_parser_error(raw, code)


@pytest.mark.parametrize("raw", [14450901, b"1445/09/01"])
def test_non_text_submission_is_invalid_format(raw):
    assert_parser_error(raw, "invalid_format")
    assert_field_error(raw, "invalid_format")


@pytest.mark.parametrize(
    "raw",
    [
        "14450901",
        "1445",
        "1445-09",
        "1445-09-01-01",
        "1445--01",
        "1/9/1445",  # A formatted day-first label isn't an editable Hijri date.
        "145/09/01",
        "01445/09/01",
        "1445/009/01",
        "1445/09/001",
        "1445-09--1",
        "1445/ 09/ 01",
    ],
)
def test_malformed_structure_is_invalid_format(raw):
    assert_parser_error(raw, "invalid_format")
    assert_field_error(raw, "invalid_format")


@pytest.mark.parametrize(
    "raw",
    [
        "not a date",
        "1445/رمضان/1",
        "١٤٤٥/\u2068X\u2069٩/١",  # Removing controls must not remove other characters.
        "1445-09-01T00:00",
        "1445-09-01 AH",
        "1445-09-01 هـ",
        "+1445-09-01",
        "1445-09-+1",
        "1445:09:01",
        "1445_09_01",
        "1445\\09\\01",
        "1445／09／01",
        "1445∕09∕01",
        "1445-٠٩-०१",
        "１４４５-０９-０１",
        "১৪৪৫-০৯-০১",
        "1445-09-0¹",
        "1445-0\u200b9-01",
        "1445-0\u200d9-01",
        "1445-09-0\x001",
        "1445-0\n9-01",
        "1445\t09\t01",
        "1445\u00a009\u00a001",
        "1445\u200309\u200301",
        "14٬45-09-01",
        "1445-0٫9-01",
    ],
)
def test_unsupported_characters_remaining_after_normalization(raw):
    assert_parser_error(raw, "invalid_characters")
    assert_field_error(raw, "invalid_characters")


@pytest.mark.parametrize("raw", ["0000-09-01", "1342-12-30", "1501-01-01", "2024-03-11"])
def test_out_of_table_year_is_not_interpreted_as_gregorian(raw):
    assert_field_error(raw, "year_range")


@pytest.mark.parametrize("raw", ["1445-00-01", "1445-13-01", "١٤٤٥-٩٩-٠١"])
def test_month_out_of_range(raw):
    assert_field_error(raw, "invalid_month")


@pytest.mark.parametrize(
    "raw", ["1445-09-00", "1445-09-31", "1445-10-30", "1446-09-30", "1500-12-31"]
)
def test_day_out_of_range_for_this_particular_month_and_year(raw):
    assert_field_error(raw, "invalid_day")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1445-08-29", "min_date"),
        ("1445-09-01", RAMADAN),
        ("1445-09-02", RAMADAN + DAY),
        ("1445-09-03", RAMADAN + 2 * DAY),
        ("1445-09-04", "max_date"),
    ],
)
def test_gregorian_bounds_are_applied_after_conversion_and_are_inclusive(raw, expected):
    limits = {"min_date": RAMADAN, "max_date": RAMADAN + 2 * DAY}
    if isinstance(expected, str):
        assert_field_error(raw, expected, **limits)
    else:
        assert HijriDateField(**limits).clean(raw) == expected


@pytest.mark.parametrize(
    ("raw", "code", "kwargs"),
    [
        ("1445/09-01", "invalid_format", {}),
        ("<not-a-date>", "invalid_characters", {}),
        ("١٥٥٠/٠٤/٠١", "year_range", {}),
        ("۱۴۴۵/۱۳/۰۲", "invalid_month", {}),
        ("١٤٤٥/٠٩/٣٥", "invalid_day", {}),
        ("١٤٤٥/٠٨/٢٩", "min_date", {"min_date": RAMADAN}),
        ("۱۴۴۵/۰۹/۰۴", "max_date", {"max_date": RAMADAN + 2 * DAY}),
        ("", "required", {}),
    ],
)
def test_messages_are_localized_and_never_echo_the_submission(raw, code, kwargs):
    messages = {}
    for lang in ("en", "ar"):
        with override(lang):
            form = make_form({"when": raw}, **kwargs)
            assert not form.is_valid()
            [error] = form.errors.get_json_data()["when"]
            assert error["code"] == code
            message = messages[lang] = error["message"]
            assert message.strip()
            if raw:
                assert raw not in message
    assert re.search("[A-Za-z]", messages["en"])
    assert re.search("[ء-ي]", messages["ar"])
    assert messages["en"] != messages["ar"]
    if code in ("min_date", "max_date"):
        assert f"\u2066{kwargs[code].isoformat()}\u2069" in messages["ar"]  # LRI + ISO + PDI


@pytest.mark.parametrize(
    ("system", "digits"), [("latn", ASCII), ("arab", ARABIC), ("arabext", PERSIAN)]
)
def test_prepare_value_for_initial_and_valid_bound_matches_the_widget(system, digits):
    expected = localize("1445/09/01", digits)
    with override_settings(RTL_ADMIN={"NUMERALS": system}):
        for form in (make_form(initial=RAMADAN), make_form({"when": "۱۴۴۵.۹.۱"})):
            assert isinstance(form.fields["when"].widget, HijriDateWidget)
            assert form["when"].value() == expected
            assert f'value="{expected}"' in str(form["when"])
            if form.is_bound:
                assert form.is_valid(), form.errors
                assert form.cleaned_data["when"] == RAMADAN
                assert form.data["when"] == "۱۴۴۵.۹.۱"  # Don't mutate the POST.


@pytest.mark.parametrize(
    ("language", "digits"), [("en", ASCII), ("ar-eg", ARABIC), ("fa", PERSIAN)]
)
def test_auto_numerals_follow_active_language_after_field_construction(language, digits):
    field = HijriDateField()
    with override_settings(RTL_ADMIN={"NUMERALS": "auto"}), override(language):
        assert field.prepare_value(RAMADAN) == localize("1445/09/01", digits)


def test_widget_is_numeric_text_not_a_gregorian_date_picker():
    field = make_form()["when"]
    widget_html = str(field)
    assert 'type="text"' in widget_html
    assert 'inputmode="numeric"' in widget_html
    assert 'dir="ltr"' in widget_html
    assert 'placeholder="1447/03/15"' in widget_html
    assert field.value() in (None, "")


@pytest.mark.parametrize(
    "raw", ["  bad date  ", 'date <here> & "here"', "١٤٤٥/١٣/٠١", "۱۴۴۵/۰۹/۳۱"]
)
def test_invalid_bound_text_is_preserved_for_correction_and_html_escaped(raw):
    form = make_form({"when": raw}, initial=RAMADAN)
    assert not form.is_valid()
    assert form["when"].value() == raw
    assert f'value="{escape(raw)}"' in str(form["when"])


@pytest.mark.parametrize("data", [{}, {"when": ""}])
@pytest.mark.parametrize("required", [False, True])
def test_missing_and_blank_bound_values(data, required):
    form = make_form(data, initial=RAMADAN, required=required)
    if required:
        assert form.has_error("when", "required")
    else:
        assert form.is_valid()
        assert form.cleaned_data["when"] is None  # An optional date can be cleared.


@pytest.mark.parametrize("value", [date(1445, 9, 1), FIRST - DAY, LAST + DAY])
def test_out_of_table_gregorian_initial_cannot_be_resubmitted_as_a_hijri_date(value):
    form = make_form(initial=value)
    rendered = form["when"].value()
    assert value.isoformat() in rendered
    assert not make_form({"when": rendered}, initial=value).is_valid()
    assert_field_error(value, "year_range")


@pytest.mark.parametrize(
    "initial",
    [
        datetime(2024, 3, 11, 0, 0),
        # The UTC instant is still 10 March, but in Riyadh it's 1 Ramadan (11 March).
        datetime(2024, 3, 10, 22, 0, tzinfo=timezone.utc),
    ],
    ids=["naive", "aware-crosses-midnight"],
)
@override_settings(USE_TZ=True, TIME_ZONE="Asia/Riyadh", RTL_ADMIN={"NUMERALS": "latn"})
def test_datetime_initial_uses_local_day_and_cleans_to_a_plain_date(initial):
    form = make_form({}, initial=initial, disabled=True)
    assert form.is_valid(), form.errors
    assert type(form.cleaned_data["when"]) is date
    assert form.cleaned_data["when"] == RAMADAN
    assert form["when"].value() == "1445/09/01"


@pytest.mark.parametrize("data", [{}, {"when": "garbage"}, {"when": "1446-09-01"}])
def test_disabled_date_uses_the_original_gregorian_value(data):
    form = make_form(data, initial=RAMADAN, disabled=True)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["when"] == RAMADAN
    assert not form.has_changed()
    assert form["when"].value() == make_form(initial=RAMADAN)["when"].value()


def test_disabled_required_field_cannot_be_set_from_post():
    form = make_form({"when": "1445-09-01"}, disabled=True)
    assert form.has_error("when", "required")
    assert not form.has_changed()


@pytest.mark.parametrize(
    ("initial", "raw", "changed"),
    [
        (RAMADAN, "1445-09-01", False),
        (RAMADAN, "١٤٤٥/٠٩/٠١", False),
        (RAMADAN, "۱۴۴۵/۰۹/۰۱", False),
        (RAMADAN, "١٤٤٥/٠٩/٠٢", True),
        (RAMADAN, "invalid", True),
        (RAMADAN, "", True),
        (None, "", False),
        (None, "1445-09-01", True),
    ],
)
def test_changed_data_compares_dates_not_spellings(initial, raw, changed):
    form = make_form({"when": raw}, initial=initial, required=False)
    assert form.changed_data == (["when"] if changed else [])
