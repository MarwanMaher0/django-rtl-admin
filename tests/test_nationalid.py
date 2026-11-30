"""Public contract for the local national-ID helpers; all examples are synthetic."""

from dataclasses import fields, is_dataclass
from datetime import date, timedelta

import pytest
from django import forms
from django.core.exceptions import ValidationError
from django.db import models
from django.template import Context, Template
from django.test.utils import isolate_apps
from django.utils.module_loading import import_string
from django.utils.translation import override

from django_rtl_admin import (
    NationalIDField,
    NationalIDInfo,
    NationalIDValidator,
    normalize_national_id,
    parse_national_id,
    validate_national_id,
)
from django_rtl_admin.bidi import LRI, PDI
from tests.national_id_samples import egyptian_id, emirates_id, saudi_id

ASCII = "0123456789"
ARABIC = "٠١٢٣٤٥٦٧٨٩"
PERSIAN = "۰۱۲۳۴۵۶۷۸۹"
SAMPLES = [("EG", egyptian_id()), ("SA", saudi_id()), ("AE", emirates_id())]


def localize(digits, alphabet=ARABIC):
    return digits.translate(str.maketrans(ASCII, alphabet))


def change_digit(value, index=-1):
    index %= len(value)
    return value[:index] + str((int(value[index]) + 1) % 10) + value[index + 1 :]


# Lexical normalization is not a way to bypass validation, nor is it a country detector.
@pytest.mark.parametrize(("country", "digits"), SAMPLES)
@pytest.mark.parametrize("alphabet", [ASCII, ARABIC, PERSIAN])
def test_accepts_each_supported_digit_script(country, digits, alphabet):
    raw = localize(digits, alphabet)
    assert normalize_national_id(raw, country=country.lower()) == digits
    assert validate_national_id(raw, country=country.lower()) is None


@pytest.mark.parametrize(
    "separator",
    [" ", "\t", "\u00a0", "\u202f", "-", "\u2011", "\u2013", "\u2014", "\u2212"],
)
def test_mixed_scripts_and_display_separators(separator):
    assert normalize_national_id(separator.join(["0", "٢", "۴"]), country="eg") == "024"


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
)
def test_strips_bidi_controls_including_mid_number(control):
    assert normalize_national_id(f"{control}٠{control}۵{control}", country="AE") == "05"


@pytest.mark.parametrize(
    "raw",
    [
        None,
        b"12",
        12,
        "",
        " \t—",
        "\u2066\u2069",
        "1e3",
        "١٢م٣",
        "۸ی۹",
        "١٢٫٣",
        "1+2",
        "(12)",
        "0/1",
        "９",
        "१२",
        "²",
        "0\u200b1",
    ],
)
def test_rejects_non_normalizable_values(raw):
    with pytest.raises(ValueError):
        normalize_national_id(raw, country="SA")
    with pytest.raises(ValidationError) as err:
        validate_national_id(raw, country="SA")
    assert err.value.code == "invalid_characters"


@pytest.mark.parametrize("country", ["", "ZZ", "KSA", None])
def test_unsupported_country_is_configuration_error(country):
    for helper in (normalize_national_id, validate_national_id, parse_national_id):
        with pytest.raises(ValueError):
            helper(saudi_id(), country=country)
    for cls in (NationalIDField, NationalIDValidator):
        with pytest.raises(ValueError):
            cls(country=country)


@pytest.mark.parametrize(("country", "digits"), SAMPLES)
@pytest.mark.parametrize("delta", [-1, 1])
def test_length_boundaries_checked_after_normalization(country, digits, delta):
    wrong = digits[:-1] if delta < 0 else digits + "0"
    raw = " - ".join(localize(wrong))
    assert normalize_national_id(raw, country=country) == wrong
    assert_error(raw, country, "invalid_length")


def assert_error(value, country, code):
    # Parsing must not hand out metadata for a structurally invalid identifier.
    for helper in (validate_national_id, parse_national_id):
        with pytest.raises(ValidationError) as err:
            helper(value, country=country)
        assert err.value.code == code


@pytest.mark.parametrize("prefix", ["0", "3", "9"])
def test_sa_prefix_even_when_check_digit_agrees(prefix):
    assert_error(saudi_id(prefix=prefix), "SA", "invalid_prefix")


@pytest.mark.parametrize("prefix", ["084", "704", "780"])
def test_ae_requires_all_three_prefix_digits(prefix):
    assert_error(emirates_id(prefix=prefix), "AE", "invalid_prefix")


@pytest.mark.parametrize("year", [0, date.today().year + 1, 9999])
def test_ae_invalid_year(year):
    assert_error(emirates_id(year=year), "AE", "invalid_birth_year")


@pytest.mark.parametrize("year", [1900, 2000, date.today().year])
def test_ae_exposes_year_without_inventing_a_birth_date_or_gender(year):
    info = parse_national_id(localize(emirates_id(year=year)), country="ae")
    assert info == NationalIDInfo(country="AE", kind="national", birth_year=year)
    assert info.birth_date is None and info.gender is None and info.governorate is None


@pytest.mark.parametrize(("prefix", "kind"), [("1", "citizen"), ("2", "resident")])
def test_sa_kind_from_prefix_only(prefix, kind):
    info = parse_national_id(localize(saudi_id(prefix=prefix), PERSIAN), country="sa")
    assert info == NationalIDInfo(country="SA", kind=kind)
    assert info.birth_year is None
    assert (info.birth_date, info.gender, info.governorate) == (None, None, None)


@pytest.mark.parametrize(
    ("country", "value", "serial_start"),
    [
        ("SA", saudi_id(serial="00000000"), 1),
        ("SA", saudi_id(prefix="2", serial="98765987"), 1),
        ("AE", emirates_id(serial="0000000"), 7),
        ("AE", emirates_id(serial="8765987"), 7),
    ],
)
def test_checksum_covers_every_serial_digit_and_check_digit(country, value, serial_start):
    assert validate_national_id(value, country=country) is None
    for place in range(serial_start, len(value)):
        assert_error(change_digit(value, place), country, "invalid_checksum")


@pytest.mark.parametrize("century", ["0", "1", "4", "9"])
def test_eg_rejects_unknown_centuries(century):
    assert_error(egyptian_id(century=century), "EG", "invalid_century")


@pytest.mark.parametrize(
    ("century", "encoded"),
    [
        ("2", "000229"),
        ("3", "010229"),
        ("3", "001131"),
        ("2", "991332"),
        ("3", "000010"),
        ("3", "010100"),
    ],
)
def test_eg_rejects_nonexistent_gregorian_dates(century, encoded):
    assert_error(egyptian_id(century=century, yymmdd=encoded), "EG", "invalid_birth_date")


@pytest.mark.parametrize(
    ("century", "encoded", "expected"),
    [
        ("2", "000101", date(1900, 1, 1)),
        ("2", "991231", date(1999, 12, 31)),
        ("3", "000229", date(2000, 2, 29)),
        ("3", "040229", date(2004, 2, 29)),
    ],
)
def test_eg_decodes_century_boundaries_and_leap_days(century, encoded, expected):
    info = parse_national_id(egyptian_id(century=century, yymmdd=encoded), country="eg")
    assert info.birth_date == expected
    assert info.birth_year == expected.year


def test_eg_today_but_not_tomorrow():
    today = date.today()
    assert (
        parse_national_id(egyptian_id(yymmdd=today.strftime("%y%m%d")), country="EG").birth_date
        == today
    )
    assert_error(
        egyptian_id(yymmdd=(today + timedelta(days=1)).strftime("%y%m%d")),
        "EG",
        "invalid_birth_date",
    )


@pytest.mark.parametrize("code", ["01", "04", "11", "19", "21", "29", "31", "35", "88"])
def test_eg_governorate_range_edges_and_birth_abroad(code):
    info = parse_national_id(egyptian_id(governorate=code), country="EG")
    assert info.governorate == code


@pytest.mark.parametrize("code", ["00", "05", "10", "20", "30", "36", "87", "89", "99"])
def test_eg_governorate_gaps(code):
    assert_error(egyptian_id(governorate=code), "EG", "invalid_governorate")


@pytest.mark.parametrize(
    ("serial", "gender"),
    [("1210", "female"), ("2121", "male"), ("0108", "female"), ("1019", "male")],
)
def test_eg_gender_from_serial_units_digit(serial, gender):
    info = parse_national_id(localize(egyptian_id(serial=serial)), country="eg")
    assert info == NationalIDInfo(
        "EG", "national", date(2000, 2, 29), gender, "01", birth_year=2000
    )


@pytest.mark.parametrize("suffix", list(ASCII))
def test_eg_final_digit_is_opaque_and_does_not_determine_gender(suffix):
    # The issuer's check calculation is unpublished. Every decimal suffix is
    # structurally admissible; neither Luhn nor a nonzero-only rule applies.
    sample = egyptian_id()[:-1] + suffix
    assert validate_national_id(sample, country="EG") is None
    assert parse_national_id(sample, country="EG") == NationalIDInfo(
        "EG", "national", date(2000, 2, 29), "male", "01", birth_year=2000
    )


def test_parsed_metadata_excludes_identifier_and_serial():
    info = parse_national_id(egyptian_id(), country="EG")
    assert is_dataclass(info)
    assert {field.name for field in fields(info)} == {
        "country",
        "kind",
        "birth_date",
        "birth_year",
        "gender",
        "governorate",
    }


@pytest.mark.parametrize(
    ("country", "value", "allowed", "forbidden"),
    [
        ("SA", saudi_id(), "citizen", "resident"),
        ("SA", saudi_id(prefix="2"), "resident", "citizen"),
        ("EG", egyptian_id(), "national", "citizen"),
        ("AE", emirates_id(), "national", "resident"),
    ],
)
def test_kind_restrictions(country, value, allowed, forbidden):
    assert validate_national_id(value, country=country, kinds=(allowed,)) is None
    with pytest.raises(ValidationError) as err:
        validate_national_id(value, country=country, kinds=(forbidden,))
    assert err.value.code == "invalid_kind"


def bound_form(raw, country="SA", **options):
    class Intake(forms.Form):
        identifier = NationalIDField(country=country, **options)

    return Intake({"identifier": raw})


@pytest.mark.parametrize(("country", "value"), SAMPLES)
def test_bound_field_cleans_pasted_local_digits_before_length_validators(country, value):
    raw = f"{LRI}{'-'.join(localize(value, PERSIAN))}{PDI}"
    form = bound_form(raw, country=country, max_length=len(value))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["identifier"] == value
    widget_html = str(form["identifier"])
    assert 'dir="ltr"' in widget_html and 'inputmode="numeric"' in widget_html
    assert "maxlength=" not in widget_html  # raw paste can be longer than the stored number


def test_field_preserves_explicit_widget_attributes():
    form = bound_form(
        saudi_id(),
        widget=forms.TextInput(attrs={"dir": "auto", "inputmode": "text", "class": "identifier"}),
    )
    html = str(form["identifier"])
    assert 'dir="auto"' in html and 'inputmode="text"' in html and 'class="identifier"' in html


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_bound_field_honors_required(blank):
    optional = bound_form(blank, required=False)
    assert optional.is_valid()
    assert optional.cleaned_data["identifier"] == ""
    required = bound_form(blank)
    assert not required.is_valid()
    assert required.errors.as_data()["identifier"][0].code == "required"


@pytest.mark.parametrize(
    ("value", "options", "code"),
    [
        ("letters", {}, "invalid_characters"),
        ("123", {}, "invalid_length"),
        (change_digit(saudi_id()), {}, "invalid_checksum"),
        (saudi_id(), {"kinds": ("resident",)}, "invalid_kind"),
        (saudi_id(), {"max_length": 9}, "max_length"),
    ],
)
def test_bound_field_reports_validation_codes(value, options, code):
    form = bound_form(value, **options)
    assert not form.is_valid()
    assert "identifier" not in form.cleaned_data
    assert form.errors.as_data()["identifier"][0].code == code


@pytest.mark.parametrize(
    ("country", "kinds", "valid", "invalid", "code"),
    [
        ("SA", ("resident",), saudi_id(prefix="2"), saudi_id(), "invalid_kind"),
        ("AE", None, emirates_id(), change_digit(emirates_id()), "invalid_checksum"),
        ("EG", None, egyptian_id(), egyptian_id(yymmdd="120431"), "invalid_birth_date"),
    ],
)
@isolate_apps()
def test_model_full_clean_runs_validator_without_rewriting_data(
    country, kinds, valid, invalid, code
):
    class Applicant(models.Model):  # noqa: DJ008 -- local, unsaved validation fixture
        identifier = models.CharField(
            max_length=40, validators=[NationalIDValidator(country=country, kinds=kinds)]
        )

        class Meta:
            app_label = "national_id_tests"

    raw = localize(valid, PERSIAN)
    instance = Applicant(identifier=raw)
    instance.full_clean()
    assert instance.identifier == raw
    instance.identifier = invalid
    with pytest.raises(ValidationError) as err:
        instance.full_clean()
    assert err.value.error_dict["identifier"][0].code == code


def test_model_validator_hash_matches_equality():
    first = NationalIDValidator("sa", kinds=["citizen", "resident"])
    equivalent = NationalIDValidator("SA", kinds=("resident", "citizen"))
    resident_only = NationalIDValidator("SA", kinds="resident")
    assert first == equivalent
    assert hash(first) == hash(equivalent)
    validators = {first, resident_only}
    assert len(validators) == 2
    assert equivalent in validators


@pytest.mark.parametrize(("country", "value"), SAMPLES)
def test_model_validator_deconstruct_roundtrip(country, value):
    kind = "citizen" if country == "SA" else "national"
    validator = NationalIDValidator(country=country.lower(), kinds=(kind,))
    path, args, kwargs = validator.deconstruct()
    restored = import_string(path)(*args, **kwargs)
    assert restored == validator
    assert restored(value) is None
    with pytest.raises(ValidationError) as err:
        restored("oops")
    assert err.value.code == "invalid_characters"
    assert restored != NationalIDValidator(country=country, kinds=())


@pytest.mark.parametrize(
    ("country", "value", "kinds", "code", "english", "arabic"),
    [
        ("EG", "bad!", None, "invalid_characters", "digits", "الأرقام"),
        ("AE", "123", None, "invalid_length", "15", "15"),
        ("SA", saudi_id(prefix="9"), None, "invalid_prefix", "Saudi", "السعودية"),
        ("AE", emirates_id(prefix="748"), None, "invalid_prefix", "784", "784"),
        ("EG", egyptian_id(century="4"), None, "invalid_century", "century", "قرن"),
        ("EG", egyptian_id(yymmdd="000230"), None, "invalid_birth_date", "birth", "الميلاد"),
        (
            "EG",
            egyptian_id(governorate="06"),
            None,
            "invalid_governorate",
            "governorate",
            "المحافظة",
        ),
        ("AE", emirates_id(year=0), None, "invalid_birth_year", "birth year", "سنة الميلاد"),
        ("SA", change_digit(saudi_id()), None, "invalid_checksum", "check digit", "التحقق"),
        ("SA", saudi_id(), ("resident",), "invalid_kind", "kind", "النوع"),
    ],
)
def test_bound_errors_translated_without_echoing_id(country, value, kinds, code, english, arabic):
    messages = []
    for language, fragment in [("en", english), ("ar", arabic)]:
        with override(language):
            form = bound_form(value, country=country, kinds=kinds)
            assert not form.is_valid()
            error = form.errors.as_data()["identifier"][0]
            assert error.code == code
            message = error.messages[0]
            assert fragment in message
            assert value not in message
            messages.append(message)
    assert messages[0] != messages[1]


def render_display(value, country, autoescape=True):
    template = Template("{% load rtl_admin %}{{ value|national_id_display:country }}")
    return template.render(Context({"country": country, "value": value}, autoescape=autoescape))


@pytest.mark.parametrize(
    ("country", "value", "groups", "separator"),
    [
        ("SA", saudi_id(), [1, 4, 4, 1], " "),
        ("EG", egyptian_id(), [1, 6, 2, 4, 1], " "),
        ("AE", emirates_id(), [3, 4, 7, 1], "-"),
    ],
)
def test_filter_outputs_one_ltr_isolate_around_canonical_display(country, value, groups, separator):
    result = render_display(f"{LRI}{localize(value)}{PDI}", country.lower())
    assert result.startswith(LRI) and result.endswith(PDI)
    parts = result[1:-1].split(separator)
    assert [len(part) for part in parts] == groups
    assert "".join(parts) == value
    # Displayed groups (including the 784-YYYY-NNNNNNN-C form) can be pasted
    # straight back into a field without first removing the LTR controls.
    form = bound_form(localize(result), country=country)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["identifier"] == value


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_filter_empty(raw):
    assert render_display(raw, "EG") == ""


@pytest.mark.parametrize("country", ["SA", "EG", "AE"])
def test_filter_does_not_reformat_invalid_original(country):
    assert render_display(" ١-۲ 3 ", country) == f"{LRI} ١-۲ 3 {PDI}"


def test_filter_rejects_valid_looking_number_with_wrong_checksum():
    raw = localize(change_digit(emirates_id()))
    assert render_display(raw, "AE") == f"{LRI}{raw}{PDI}"


@pytest.mark.parametrize(
    ("autoescape", "expected"),
    [(True, "&lt;em&gt;أ &amp; ب&lt;/em&gt;"), (False, "<em>أ & ب</em>")],
)
def test_filter_fallback_respects_template_autoescaping(autoescape, expected):
    assert render_display("<em>أ & ب</em>", "EG", autoescape) == f"{LRI}{expected}{PDI}"
