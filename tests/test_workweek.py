"""Business-day helpers, the validator, the template filter and the setting."""

import re
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path

import pytest
from django import forms
from django.core.checks import Error, registry
from django.core.exceptions import ValidationError
from django.db import models
from django.template import Context, Template
from django.test import override_settings
from django.utils import timezone
from django.utils.translation import override as override_language

from django_rtl_admin import (
    BusinessDayFieldMixin,
    BusinessDayValidator,
    add_business_days,
    business_days_between,
    checks,
    get_weekend,
    is_business_day,
    next_business_day,
    previous_business_day,
    workweek,
)
from django_rtl_admin.templatetags import rtl_admin as tags
from django_rtl_admin.workweek import BUSINESS_DAY_MESSAGE

FRIDAY_SATURDAY = (4, 5)
SATURDAY_SUNDAY = (5, 6)

# 2024-01-01 is a Monday: the 4th is a Thursday, the 5th a Friday, the 6th a
# Saturday, the 7th a Sunday and the 8th a Monday.
THURSDAY = date(2024, 1, 4)
FRIDAY = date(2024, 1, 5)
SATURDAY = date(2024, 1, 6)
SUNDAY = date(2024, 1, 7)
MONDAY = date(2024, 1, 8)


def render(template, **context):
    return Template("{% load rtl_admin %}" + template).render(Context(context))


# -- the weekend table --------------------------------------------------------


@pytest.mark.parametrize(
    ("country", "weekend"),
    [
        ("SA", FRIDAY_SATURDAY),
        ("EG", FRIDAY_SATURDAY),
        ("JO", FRIDAY_SATURDAY),
        ("KW", FRIDAY_SATURDAY),
        ("QA", FRIDAY_SATURDAY),
        ("BH", FRIDAY_SATURDAY),
        ("OM", FRIDAY_SATURDAY),
        ("AE", SATURDAY_SUNDAY),
        ("MA", SATURDAY_SUNDAY),
    ],
)
def test_every_documented_country_has_its_weekend(country, weekend):
    assert workweek.WEEKENDS[country] == weekend
    assert get_weekend(country) == weekend
    assert set(weekend) < set(workweek.WEEKDAYS)


@pytest.mark.parametrize("country", ["sa", " SA ", "sA"])
def test_country_codes_are_normalized(country):
    assert get_weekend(country) == FRIDAY_SATURDAY


@pytest.mark.parametrize("country", ["ZZ", "XX", "IQ", "US", "FR"])
def test_countries_outside_the_table_use_the_fallback(country):
    assert get_weekend(country) == workweek.DEFAULT_WEEKEND == SATURDAY_SUNDAY
    assert get_weekend(country) == get_weekend(workweek.FALLBACK_COUNTRY)


@pytest.mark.parametrize("country", [None, 42, "", "   "])
def test_an_unusable_country_code_is_rejected(country):
    with pytest.raises(ValueError, match="ISO 3166-1 alpha-2"):
        get_weekend(country)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ([5, 6], (5, 6)),
        ((4, 5), (4, 5)),
        ({5}, (5,)),
        ([6, 6, 5], (6, 5)),
        ([0, 1, 2, 3, 4, 5], (0, 1, 2, 3, 4, 5)),
        ("5,6", None),
        ([], None),
        ((), None),
        (list(range(7)), None),
        ([-1], None),
        ([7], None),
        ([True], None),
        ([5.0], None),
        ([None], None),
        ({"5": "Fri"}, None),
        (5, None),
        (True, None),
        (None, None),
    ],
)
def test_weekend_specs_are_parsed_or_rejected(value, expected):
    assert workweek.parse_weekend(value) == expected
    assert workweek.is_valid_weekend(value) is (expected is not None)


# -- RTL_ADMIN_WEEKEND --------------------------------------------------------


@override_settings(RTL_ADMIN_WEEKEND={"SA": (5, 6)})
def test_the_setting_overrides_one_country_only():
    assert get_weekend("SA") == SATURDAY_SUNDAY
    assert get_weekend("EG") == FRIDAY_SATURDAY
    assert is_business_day(FRIDAY, country="SA") is True
    assert is_business_day(FRIDAY, country="EG") is False


@override_settings(RTL_ADMIN_WEEKEND={"sa": (6,)})
def test_the_setting_keys_are_case_insensitive():
    assert get_weekend("SA") == (6,)


@override_settings(RTL_ADMIN_WEEKEND={"SA": (6,)})
def test_a_valid_override_changes_business_day_arithmetic():
    # Friday stays a working day under a Saturday-Sunday weekend.
    assert add_business_days(THURSDAY, 1, country="SA") == FRIDAY


@override_settings(RTL_ADMIN_WEEKEND={"EG": "Fri,Sat"})
def test_a_malformed_value_is_ignored_at_runtime(caplog):
    assert get_weekend("EG") == FRIDAY_SATURDAY
    assert "Ignoring RTL_ADMIN_WEEKEND['EG']" in caplog.text


@override_settings(RTL_ADMIN_WEEKEND={"IQ": (4, 5)})
def test_an_unknown_country_key_falls_back_at_runtime(caplog):
    assert get_weekend("IQ") == SATURDAY_SUNDAY
    assert caplog.text == ""


@override_settings(RTL_ADMIN_WEEKEND=["SA"])
def test_a_non_mapping_setting_is_ignored_at_runtime(caplog):
    assert get_weekend("SA") == FRIDAY_SATURDAY
    assert "expected a mapping" in caplog.text


@override_settings(RTL_ADMIN_WEEKEND={"IQ": (4, 5), "SA": "weekend"})
def test_every_bad_entry_is_reported():
    issues = checks.check_weekend_settings(None)
    assert [issue.id for issue in issues] == ["rtl_admin.E003"] * 2
    assert "unknown country code 'IQ'" in issues[0].msg
    assert "RTL_ADMIN_WEEKEND['SA']" in issues[1].msg


# -- is_business_day ----------------------------------------------------------


@pytest.mark.parametrize("country", sorted(workweek.WEEKENDS))
def test_business_days_skip_the_local_weekend(country):
    weekend = frozenset(get_weekend(country))
    for offset in range(7):
        day = THURSDAY + timedelta(days=offset)
        assert is_business_day(day, country=country) is (day.weekday() not in weekend)


def test_a_holiday_is_not_a_business_day():
    assert is_business_day(THURSDAY, country="SA") is True
    assert is_business_day(THURSDAY, country="SA", holidays=[THURSDAY]) is False
    assert is_business_day(FRIDAY, country="SA", holidays=[THURSDAY]) is False


def test_holidays_as_ranges_are_inclusive():
    holidays = [(THURSDAY, SUNDAY)]
    for offset in range(4):
        day = THURSDAY + timedelta(days=offset)
        assert is_business_day(day, country="SA", holidays=holidays) is False
    assert is_business_day(MONDAY, country="SA", holidays=holidays) is True


def test_holidays_as_reversed_ranges_are_normalized():
    assert is_business_day(FRIDAY, country="SA", holidays=[(SUNDAY, THURSDAY)]) is False


def test_holidays_as_a_callable_predicate():
    def wednesdays(day):
        return day.weekday() == 2

    assert is_business_day(date(2024, 1, 3), country="SA", holidays=wednesdays) is False
    assert is_business_day(THURSDAY, country="SA", holidays=wednesdays) is True


def test_holidays_accept_a_mixed_iterable_of_dates_and_ranges():
    holidays = [THURSDAY, (date(2024, 1, 10), date(2024, 1, 12))]
    assert is_business_day(THURSDAY, country="SA", holidays=holidays) is False
    assert is_business_day(date(2024, 1, 11), country="SA", holidays=holidays) is False
    assert is_business_day(MONDAY, country="SA", holidays=holidays) is True


@pytest.mark.parametrize("holidays", [None, [], (), set()])
def test_no_holidays_changes_nothing(holidays):
    assert is_business_day(THURSDAY, country="SA", holidays=holidays) is True


@pytest.mark.parametrize("holidays", ["2024-01-04", [(THURSDAY, "Thursday")], [5]])
def test_a_bad_holiday_entry_raises(holidays):
    with pytest.raises(TypeError, match="holidays must contain"):
        is_business_day(THURSDAY, country="SA", holidays=holidays)


def test_holidays_must_be_iterable_or_callable():
    with pytest.raises(TypeError, match="holidays must be an iterable"):
        is_business_day(THURSDAY, country="SA", holidays=5)


def test_a_predicate_that_never_returns_false_raises_instead_of_hanging():
    with pytest.raises(ValueError, match="excludes every candidate day"):
        add_business_days(THURSDAY, 1, country="SA", holidays=lambda day: True)


def test_an_absurd_count_is_rejected_instead_of_walking_for_years():
    with pytest.raises(ValueError, match="too large"):
        add_business_days(THURSDAY, 10**9, country="SA")


# -- add_business_days --------------------------------------------------------


def test_adding_forwards_skips_weekends_and_holidays():
    # Thursday + 1 in Saudi Arabia: Friday and Saturday are the weekend.
    assert add_business_days(THURSDAY, 1, country="SA") == SUNDAY
    assert add_business_days(THURSDAY, 5, country="SA") == date(2024, 1, 11)
    # A Sunday holiday delays the answer by another working day.
    assert add_business_days(THURSDAY, 1, country="SA", holidays=[SUNDAY]) == MONDAY


def test_adding_backwards_skips_weekends_and_holidays():
    assert add_business_days(MONDAY, -2, country="SA") == THURSDAY
    assert add_business_days(MONDAY, -1, country="SA", holidays=[SUNDAY]) == THURSDAY


@pytest.mark.parametrize("count", [0, -0])
def test_zero_business_days_returns_the_value(count):
    for day in (THURSDAY, FRIDAY, SATURDAY):
        assert add_business_days(day, count, country="SA") == day


def test_zero_business_days_returns_a_datetime_unchanged():
    moment = datetime(2024, 1, 5, 23, 45, tzinfo=dt_timezone.utc)
    with timezone.override("Asia/Riyadh"):
        assert add_business_days(moment, 0, country="SA") == moment


def test_starting_on_a_weekend_counts_the_following_business_day():
    assert add_business_days(SATURDAY, 1, country="SA") == SUNDAY  # Friday-Saturday weekend
    assert add_business_days(SUNDAY, 1, country="SA") == MONDAY
    assert add_business_days(SATURDAY, 1, country="AE") == MONDAY  # Saturday-Sunday weekend
    assert add_business_days(SUNDAY, -1, country="SA") == THURSDAY
    assert add_business_days(SATURDAY, -1, country="AE") == FRIDAY


def test_adding_crosses_a_month_boundary():
    # 2024-02-29 (leap day) is a Thursday, 2024-03-01 a Friday.
    assert add_business_days(date(2024, 2, 29), 1, country="AE") == date(2024, 3, 1)
    assert add_business_days(date(2024, 3, 3), -1, country="AE") == date(2024, 3, 1)
    assert add_business_days(date(2024, 3, 3), -1, country="SA") == date(2024, 2, 29)


def test_adding_crosses_a_year_boundary():
    # 2024-12-31 is a Tuesday, 2025-01-01 a Wednesday.
    assert add_business_days(date(2024, 12, 31), 1, country="SA") == date(2025, 1, 1)
    assert add_business_days(date(2025, 1, 1), -1, country="SA") == date(2024, 12, 31)
    assert add_business_days(date(2025, 1, 4), -1, country="SA") == date(2025, 1, 2)


def test_adding_accepts_aware_datetimes_and_keeps_time_and_offset():
    moment = datetime(2024, 1, 4, 9, 30, tzinfo=dt_timezone.utc)
    result = add_business_days(moment, 1, country="SA")
    assert isinstance(result, datetime)
    assert result == datetime(2024, 1, 7, 9, 30, tzinfo=dt_timezone.utc)


def test_adding_a_naive_datetime_keeps_its_calendar_day():
    naive = datetime(2024, 1, 4, 9, 30)
    assert add_business_days(naive, 1, country="SA") == datetime(2024, 1, 7, 9, 30)


@pytest.mark.parametrize("count", [1.5, True, "1", None])
def test_only_integer_counts_are_accepted(count):
    with pytest.raises(TypeError, match="integer number of business days"):
        add_business_days(THURSDAY, count, country="SA")


def test_a_date_must_actually_be_a_date():
    with pytest.raises(TypeError, match="expected a date or datetime"):
        is_business_day("2024-01-04", country="SA")


# -- aware datetimes near midnight -------------------------------------------


def test_aware_datetimes_are_read_in_the_active_time_zone():
    # 2024-01-04 21:30 UTC is 2024-01-05 00:30 in Riyadh: Thursday in UTC,
    # Friday -- a weekend day for Saudi Arabia -- in Asia/Riyadh.
    moment = datetime(2024, 1, 4, 21, 30, tzinfo=dt_timezone.utc)
    with timezone.override("Asia/Riyadh"):
        assert timezone.localtime(moment).date() == FRIDAY
        assert is_business_day(moment, country="SA") is False
        assert is_business_day(moment, country="AE") is True
    with timezone.override("UTC"):
        assert timezone.localtime(moment).date() == THURSDAY
        assert is_business_day(moment, country="SA") is True


def test_a_plain_date_is_never_shifted_by_the_time_zone():
    for zone in ("Asia/Riyadh", "UTC"):
        with timezone.override(zone):
            assert is_business_day(FRIDAY, country="SA") is False
            assert is_business_day(THURSDAY, country="SA") is True
            assert add_business_days(THURSDAY, 1, country="SA") == SUNDAY


def test_adding_a_datetime_lands_on_the_business_day_of_the_active_zone():
    moment = datetime(2024, 1, 4, 21, 30, tzinfo=dt_timezone.utc)
    with timezone.override("Asia/Riyadh"):
        result = add_business_days(moment, 1, country="SA")
        assert timezone.localtime(result).date() == SUNDAY
        assert result.time() == moment.time()
        assert result.utcoffset() == moment.utcoffset()
    with timezone.override("UTC"):
        result = add_business_days(moment, 1, country="SA")
        assert timezone.localtime(result).date() == SUNDAY


def test_business_days_between_accepts_aware_datetimes():
    start = datetime(2024, 1, 4, 21, 30, tzinfo=dt_timezone.utc)
    end = datetime(2024, 1, 8, 0, 0, tzinfo=dt_timezone.utc)
    with timezone.override("Asia/Riyadh"):
        # Read in Riyadh the span starts on Friday the 5th.
        assert business_days_between(start, end, country="SA") == 1
    with timezone.override("UTC"):
        assert business_days_between(start, end, country="SA") == 2


def test_next_and_previous_accept_aware_datetimes():
    moment = datetime(2024, 1, 5, 2, 0, tzinfo=dt_timezone.utc)  # Friday in both zones
    with timezone.override("Asia/Riyadh"):
        result = next_business_day(moment, country="SA")
        assert timezone.localtime(result).date() == SUNDAY
        assert result.utcoffset() == moment.utcoffset()


# -- business_days_between ----------------------------------------------------


def test_between_counts_the_half_open_range():
    assert business_days_between(THURSDAY, MONDAY, country="SA") == 2
    assert business_days_between(THURSDAY, MONDAY, country="SA", inclusive=True) == 3


def test_between_is_negative_when_the_end_comes_first():
    assert business_days_between(MONDAY, THURSDAY, country="SA") == -2
    assert business_days_between(MONDAY, THURSDAY, country="SA", inclusive=True) == -3


def test_between_zero_length_counts_only_an_inclusive_business_day():
    assert business_days_between(THURSDAY, THURSDAY, country="SA") == 0
    assert business_days_between(THURSDAY, THURSDAY, country="SA", inclusive=True) == 1
    assert business_days_between(FRIDAY, FRIDAY, country="SA", inclusive=True) == 0


def test_between_skips_holidays():
    assert business_days_between(THURSDAY, MONDAY, country="SA", holidays=[THURSDAY]) == 1
    assert business_days_between(THURSDAY, MONDAY, country="SA", holidays=[SUNDAY]) == 1


def test_between_crosses_month_and_year_boundaries():
    # 2024-02-28 Wednesday .. 2024-03-04 Monday, in the UAE.
    assert business_days_between(date(2024, 2, 28), date(2024, 3, 4), country="AE") == 3
    assert business_days_between(date(2024, 12, 30), date(2025, 1, 2), country="AE") == 3


def test_between_of_a_span_that_ends_on_the_weekend():
    # Friday to Sunday in Saudi Arabia: only Sunday is a working day, and
    # half-open counting stops before it.
    assert business_days_between(FRIDAY, SUNDAY, country="SA") == 0
    assert business_days_between(FRIDAY, SUNDAY, country="SA", inclusive=True) == 1


# -- next and previous --------------------------------------------------------


def test_next_business_day_is_strictly_after_the_input():
    assert next_business_day(THURSDAY, country="AE") == FRIDAY
    assert next_business_day(FRIDAY, country="SA") == SUNDAY
    assert next_business_day(SATURDAY, country="AE") == MONDAY
    assert next_business_day(THURSDAY, country="SA", holidays=[SUNDAY]) == MONDAY


def test_previous_business_day_is_strictly_before_the_input():
    assert previous_business_day(MONDAY, country="SA") == SUNDAY
    assert previous_business_day(SUNDAY, country="SA") == THURSDAY
    assert previous_business_day(MONDAY, country="AE") == FRIDAY
    assert previous_business_day(MONDAY, country="SA", holidays=[SUNDAY]) == THURSDAY


def test_next_and_previous_return_the_same_type_as_their_input():
    assert isinstance(next_business_day(THURSDAY, country="SA"), date)
    assert not isinstance(next_business_day(THURSDAY, country="SA"), datetime)
    moment = datetime(2024, 1, 4, 12, 0, tzinfo=dt_timezone.utc)
    assert isinstance(previous_business_day(moment, country="SA"), datetime)


# -- the validator on model and form fields -----------------------------------


ENGLISH_BUSINESS_DAY_MESSAGE = (
    "This date is a weekend day or a public holiday; choose a business day instead."
)
ARABIC_BUSINESS_DAY_MESSAGE = "هذا التاريخ عطلة نهاية أسبوع أو عطلة عامة؛ اختر يوم عمل بدلاً منه."


class SABookingForm(forms.Form):
    day = forms.DateField(validators=[BusinessDayValidator("SA")])


class AERescheduleForm(forms.Form):
    day = forms.DateField(validators=[BusinessDayValidator("AE", holidays=[FRIDAY])])


def test_the_validator_rejects_a_weekend_date_on_a_form():
    form = SABookingForm(data={"day": "2024-01-05"})  # a Friday
    assert form.is_valid() is False
    message = form.errors["day"][0]
    assert message == ENGLISH_BUSINESS_DAY_MESSAGE
    assert "weekend" in message and "business day" in message
    # One language at a time: the Arabic lives in the ar catalog, not in the
    # message itself.
    assert "عطلة" not in message and "يوم عمل" not in message


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", ENGLISH_BUSINESS_DAY_MESSAGE),
        ("ar", ARABIC_BUSINESS_DAY_MESSAGE),
    ],
)
def test_the_message_is_translated_into_the_active_language(language, expected):
    validator = BusinessDayValidator("SA")
    with override_language(language):
        with pytest.raises(ValidationError) as caught:
            validator(FRIDAY)
        assert caught.value.code == "business_day"
        assert caught.value.messages == [expected]
        # Exactly one language: the other one never appears.
        other = ARABIC_BUSINESS_DAY_MESSAGE if language == "en" else ENGLISH_BUSINESS_DAY_MESSAGE
        assert other.split(";")[0] not in caught.value.messages[0]


def test_the_message_constant_is_an_english_msgid_resolved_lazily():
    with override_language("en"):
        assert str(BUSINESS_DAY_MESSAGE) == ENGLISH_BUSINESS_DAY_MESSAGE
    with override_language("ar"):
        assert str(BUSINESS_DAY_MESSAGE) == ARABIC_BUSINESS_DAY_MESSAGE


def test_the_validator_accepts_a_business_day_on_a_form():
    form = SABookingForm(data={"day": "2024-01-04"})
    assert form.is_valid() is True, form.errors
    assert form.cleaned_data["day"] == THURSDAY


def test_the_validator_also_rejects_project_holidays_on_a_form():
    # Friday is a working day in the UAE until the project marks it a holiday.
    assert AERescheduleForm(data={"day": "2024-01-05"}).is_valid() is False
    assert AERescheduleForm(data={"day": "2024-01-04"}).is_valid() is True


def test_the_validator_lets_required_validation_report_empty_input():
    form = SABookingForm(data={"day": ""})
    assert form.is_valid() is False
    assert "weekend" not in " ".join(form.errors["day"])


def test_the_validator_works_on_a_model_date_field():
    field = models.DateField(validators=[BusinessDayValidator("SA")])
    assert field.clean("2024-01-04", None) == THURSDAY
    with pytest.raises(ValidationError) as caught:
        field.clean("2024-01-05", None)
    with override_language("en"):
        assert caught.value.messages == [BUSINESS_DAY_MESSAGE]
        assert caught.value.messages == [ENGLISH_BUSINESS_DAY_MESSAGE]


def test_the_validator_is_deconstructible_and_comparable():
    validator = BusinessDayValidator("SA", holidays=[THURSDAY])
    assert validator == BusinessDayValidator("SA", holidays=[THURSDAY])
    assert validator != BusinessDayValidator("EG")
    assert validator != "SA"
    assert hash(validator) == hash(BusinessDayValidator("SA", holidays=[THURSDAY]))
    assert isinstance(hash(BusinessDayValidator("SA", holidays=lambda day: True)), int)
    path, args, kwargs = validator.deconstruct()
    assert path == "django_rtl_admin.workweek.BusinessDayValidator"
    assert args == ("SA",)
    assert kwargs == {"holidays": [THURSDAY]}


def test_the_validator_normalizes_the_country():
    assert BusinessDayValidator(" sa ").country == "SA"
    with pytest.raises(ValueError, match="ISO 3166-1 alpha-2"):
        BusinessDayValidator("")


# -- the form field mixin -----------------------------------------------------


class BusinessDayDateField(BusinessDayFieldMixin, forms.DateField):
    business_day_country = "SA"


class CustomDateField(BusinessDayFieldMixin, forms.DateField):
    pass


class WeekendForm(forms.Form):
    sa = BusinessDayDateField()
    ae = BusinessDayDateField(country="AE")
    holiday = BusinessDayDateField(country="AE", holidays=[FRIDAY])


def test_the_mixin_rejects_weekends_and_holidays_through_the_field():
    # Friday the 5th: a weekend day in Saudi Arabia, a working day in the
    # UAE, and a project holiday for the third field.
    form = WeekendForm(data={"sa": "2024-01-05", "ae": "2024-01-05", "holiday": "2024-01-05"})
    assert form.is_valid() is False
    assert "sa" in form.errors
    assert "ae" not in form.errors
    assert "holiday" in form.errors


def test_the_mixin_accepts_business_days():
    form = WeekendForm(data={"sa": "2024-01-04", "ae": "2024-01-08", "holiday": "2024-01-08"})
    assert form.is_valid() is True, form.errors


def test_the_mixin_appends_its_validator_to_the_field():
    field = BusinessDayDateField()
    assert isinstance(field.validators[-1], BusinessDayValidator)
    assert field.validators[-1].country == "SA"


def test_the_mixin_requires_a_country_somewhere():
    with pytest.raises(ValueError, match="needs a country"):
        CustomDateField()


# -- the template filter ------------------------------------------------------


def test_the_filter_is_registered():
    assert "add_business_days" in tags.register.filters


def test_the_filter_adds_business_days_with_an_explicit_country():
    assert render('{{ d|add_business_days:"1,SA" }}', d=THURSDAY) == "Jan. 7, 2024"


def test_the_filter_walks_backwards():
    assert render('{{ d|add_business_days:"-2,SA" }}', d=MONDAY) == "Jan. 4, 2024"


def test_the_filter_defaults_to_the_region_of_the_active_language():
    with override_language("ar-eg"):
        # Egypt's weekend is Friday-Saturday: Thursday + 1 skips to Sunday.
        rendered = render('{{ d|add_business_days:"1" }}', d=THURSDAY)
    assert "يناير" in rendered and "7" in rendered


def test_the_filter_without_a_country_follows_the_language_region():
    # The region of the active language picks the country, so the same
    # template, the same count and the same date give Sunday's result on an
    # ar-eg and an ar-sa page (Friday-Saturday weekend) and Monday's on an
    # ar-ae page (Saturday-Sunday weekend).
    template = '{{ d|add_business_days:"1" }}'
    with override_language("ar-eg"):
        egypt = render(template, d=FRIDAY)
        assert egypt == render('{{ d|add_business_days:"1,EG" }}', d=FRIDAY)
    with override_language("ar-sa"):
        saudi = render(template, d=FRIDAY)
        assert saudi == render('{{ d|add_business_days:"1,SA" }}', d=FRIDAY)
    with override_language("ar-ae"):
        emirates = render(template, d=FRIDAY)
        assert emirates == render('{{ d|add_business_days:"1,AE" }}', d=FRIDAY)
    assert egypt == saudi != emirates

    # EG and SA only agree while their weekends agree: an override keyed by
    # country is enough for one template to render a different date on the
    # ar-eg page than on the ar-sa page, so the country matters.
    with override_settings(RTL_ADMIN_WEEKEND={"EG": (5, 6)}):
        with override_language("ar-eg"):
            overridden = render(template, d=FRIDAY)
        with override_language("ar-sa"):
            unchanged = render(template, d=FRIDAY)
    assert overridden != egypt
    assert unchanged == saudi


def test_the_filter_falls_back_without_a_region_in_the_language():
    # No region in "en": Saturday-Sunday fallback, so Friday + 1 lands Monday.
    assert render('{{ d|add_business_days:"1" }}', d=FRIDAY) == "Jan. 8, 2024"


def test_the_filter_accepts_an_integer_argument():
    # A literal argument reaches the filter as an int; "en" uses the fallback
    # weekend, so Thursday + 1 is Friday.
    assert render("{{ d|add_business_days:1 }}", d=THURSDAY) == "Jan. 5, 2024"


def test_the_filter_keeps_datetimes():
    moment = datetime(2024, 1, 4, 9, 30, tzinfo=dt_timezone.utc)
    rendered = render('{{ d|add_business_days:"1,SA" }}', d=moment)
    assert rendered.startswith("Jan. 7, 2024")


@pytest.mark.parametrize("argument", ["x", "x,SA", "", "1,SA,extra", "1,", None, True])
def test_an_unusable_argument_returns_the_value(argument):
    assert render("{{ d|add_business_days:a }}", d=THURSDAY, a=argument) == "Jan. 4, 2024"


def test_a_bad_argument_is_returned_unchanged_without_any_sign():
    # "x,SA" is not a count: the filter neither raises nor reports anything,
    # it hands the date back exactly as it came in.
    rendered = render('{{ d|add_business_days:"x,SA" }}', d=THURSDAY)
    assert rendered == render("{{ d }}", d=THURSDAY) == "Jan. 4, 2024"
    assert "x,SA" not in rendered


@pytest.mark.parametrize("value", [None, "", "not a date", 42])
def test_non_dates_render_empty_or_unchanged(value):
    rendered = render('{{ d|add_business_days:"1,SA" }}', d=value)
    if value is None or value == "":
        assert rendered == ""
    else:
        assert rendered in {value, str(value)}


def test_an_impossible_count_keeps_the_value_instead_of_crashing():
    # The filter fails silently, like Django's own argument-taking filters.
    assert render('{{ d|add_business_days:"999999999,SA" }}', d=THURSDAY) == "Jan. 4, 2024"


# -- the system check ---------------------------------------------------------


def test_the_check_is_registered_with_django():
    names = {check.__name__ for check in registry.registry.get_checks()}
    assert "check_weekend_settings" in names


def test_the_check_is_silent_without_the_setting():
    assert checks.check_weekend_settings(None) == []


@override_settings(RTL_ADMIN_WEEKEND={"SA": (4, 5), "AE": (5, 6), "EG": {5, 6}})
def test_valid_overrides_pass_the_check():
    assert checks.check_weekend_settings(None) == []


@override_settings(RTL_ADMIN_WEEKEND={"XX": (4, 5)})
def test_an_unknown_country_code_is_rejected():
    issues = checks.check_weekend_settings(None)
    assert [issue.id for issue in issues] == ["rtl_admin.E003"]
    assert isinstance(issues[0], Error)
    assert "unknown country code 'XX'" in issues[0].msg
    assert "SA" in issues[0].hint


@pytest.mark.parametrize("key", ["SAU", "KSA", "saudi arabia", 42, None, "S1"])
def test_malformed_country_keys_are_rejected(key):
    with override_settings(RTL_ADMIN_WEEKEND={key: (4, 5)}):
        issues = checks.check_weekend_settings(None)
    assert [issue.id for issue in issues] == ["rtl_admin.E003"]


@pytest.mark.parametrize(
    "value",
    ["Fri,Sat", [], {}, [7], [-1], [4, 7], list(range(7)), 5, True, [4, 5.0], [None]],
)
def test_malformed_weekend_values_are_rejected(value):
    with override_settings(RTL_ADMIN_WEEKEND={"SA": value}):
        issues = checks.check_weekend_settings(None)
    assert [issue.id for issue in issues] == ["rtl_admin.E003"]
    assert "weekday numbers" in issues[0].msg


@override_settings(RTL_ADMIN_WEEKEND="SA=Fri,Sat")
def test_a_non_mapping_setting_is_rejected():
    issues = checks.check_weekend_settings(None)
    assert [issue.id for issue in issues] == ["rtl_admin.E003"]
    assert "must be a mapping" in issues[0].msg


@override_settings(RTL_ADMIN_WEEKEND={"SA": [], "KW": "weekend", "ZZ": (4, 5)})
def test_every_problem_is_reported_together():
    issues = checks.check_weekend_settings(None)
    assert [issue.id for issue in issues] == ["rtl_admin.E003"] * 3
    assert "unknown country code 'ZZ'" in issues[2].msg


# -- the documented examples --------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]


def python_blocks(text):
    return re.findall(r"```python\n(.*?)```", text, flags=re.S)


@pytest.mark.parametrize("page", ["docs/workweek.md", "docs/workweek.ar.md"])
def test_the_documented_workweek_examples_hold(page):
    blocks = python_blocks((REPO_ROOT / page).read_text(encoding="utf-8"))
    assert len(blocks) >= 8
    for block in blocks:
        if "models.Model" in block:
            continue  # a model needs an app to register itself in
        exec(compile(block, page, "exec"), {"__name__": page})


@pytest.mark.parametrize("page", ["docs/api.md", "docs/api.ar.md"])
def test_the_documented_api_examples_hold(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    section = text.split("{ #business-days }", 1)[1].split("\n## ", 1)[0]
    blocks = python_blocks(section)
    assert blocks
    for block in blocks:
        exec(compile(block, page, "exec"), {"__name__": page})


@pytest.mark.parametrize(
    ("page", "marker"),
    [
        ("README.md", "### Count working days: due dates, SLAs and leave"),
        ("README.ar.md", "## حساب أيام العمل والمواعيد النهائية"),
    ],
)
def test_the_documented_readme_examples_hold(page, marker):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    section = text.split(marker, 1)[1].split("\n### ", 1)[0].split("\n## ", 1)[0]
    blocks = python_blocks(section)
    assert blocks
    for block in blocks:
        exec(compile(block, page, "exec"), {"__name__": page})
