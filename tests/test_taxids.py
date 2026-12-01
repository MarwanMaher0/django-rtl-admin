"""Tax number syntax only: every sample is synthetic, not a taxpayer lookup."""

from dataclasses import FrozenInstanceError
from decimal import Decimal
from importlib import import_module

import pytest
from django import forms
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db.migrations.writer import MigrationWriter
from django.template import Context, Template
from django.utils.html import escape
from django.utils.safestring import mark_safe
from django.utils.translation import override

from django_rtl_admin import (
    LRI,
    PDI,
    TaxIDField,
    TaxIDInfo,
    TaxIDValidator,
    normalize_tax_id,
    parse_tax_id,
    validate_tax_id,
)
from tests.testapp.models import Taxpayer

SAMPLES = {
    "SA": "301234567890123",
    "AE": "123456789012303",
    "BH": "987654321098765",
    "OM": "0123456789",
    "EG": "012345678",
}
DISPLAY = {
    "SA": "301 234 567 890 123",
    "AE": "123 456 789 012 303",
    "BH": "987 654 321 098 765",
    "OM": "012 345 678 9",
    "EG": "012 345 678",
}
ARABIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
PERSIAN = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


@pytest.mark.parametrize("country", SAMPLES)
@pytest.mark.parametrize(
    "alphabet,sep",
    [
        (None, ""),
        (ARABIC, " "),
        (PERSIAN, "-"),
        (None, "\u00a0"),
        (ARABIC, "."),
        (PERSIAN, "/"),
        (None, "\u202f"),
        (ARABIC, "\u2011"),
        (None, "\u2212"),
        (PERSIAN, "\u200f"),
    ],
    ids=["ascii", "arabic", "persian", "nbsp", "dots", "slashes", "nnbsp", "dash", "minus", "bidi"],
)
def test_normalize_validate_and_parse(country, alphabet, sep):
    compact = SAMPLES[country]
    typed = sep.join(compact)
    if alphabet is not None:
        typed = typed.translate(alphabet)
    assert normalize_tax_id(typed) == compact
    assert validate_tax_id(typed, country=country) is None
    assert parse_tax_id(typed, country=f" {country.lower()} ") == TaxIDInfo(
        country=country,
        compact=compact,
        display=DISPLAY[country],
        has_check_digit=False,
    )


@pytest.mark.parametrize(
    "mark", list("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
)
def test_removes_each_unicode_bidi_control(mark):
    assert normalize_tax_id(f"{mark}٠١٢{mark} ۳۴۵ {mark}678{mark}") == SAMPLES["EG"]


@pytest.mark.parametrize("country", SAMPLES)
@pytest.mark.parametrize("delta", [-1, 1, 2])
def test_incorrect_lengths(country, delta):
    compact = SAMPLES[country]
    wrong = compact[:3] + ("0" * delta if delta > 0 else "") + compact[3 - min(delta, 0) :]
    assert len(wrong) == len(compact) + delta
    with pytest.raises(ValidationError) as caught:
        validate_tax_id(wrong, country=country)
    assert caught.value.code == "invalid_length"
    assert wrong not in str(caught.value)


@pytest.mark.parametrize(
    ("country", "index", "digit", "code"),
    [
        ("SA", 0, "9", "invalid_prefix"),
        ("SA", 14, "9", "invalid_suffix"),
        ("AE", 0, "9", "invalid_prefix"),
        ("AE", 13, "9", "invalid_suffix"),
        ("AE", 14, "9", "invalid_suffix"),
    ],
)
def test_documented_fixed_digits(country, index, digit, code):
    compact = SAMPLES[country]
    wrong = compact[:index] + digit + compact[index + 1 :]
    assert normalize_tax_id(wrong) == wrong
    with pytest.raises(ValidationError) as caught:
        parse_tax_id(wrong, country=country)
    assert caught.value.code == code
    assert wrong not in str(caught.value)


@pytest.mark.parametrize("country", SAMPLES)
def test_no_unpublished_checksum_is_enforced(country):
    compact = SAMPLES[country]
    # Alter one non-fixed digit without adjusting any other digits.
    changed = compact[:5] + str((int(compact[5]) + 1) % 10) + compact[6:]
    assert validate_tax_id(changed, country=country) is None
    assert parse_tax_id(changed, country=country).has_check_digit is False


@pytest.mark.parametrize(
    "value",
    [
        "A012345678",
        "012ن345678",
        "٠١٢٬٣٤٥٦٧٨",
        "012,345,678",
        "012\\345678",
        "+012345678",
        "012_345678",
        "012\u200b345678",  # Zero-width space isn't whitespace or Bidi_Control.
        "012\u200d345678",  # Zero-width joiner isn't Bidi_Control.
        "012\ufeff345678",  # No arbitrary format/control characters.
        "012\x00345678",
        "012\x1c345678",
        "012\x1d345678",
        "012\x1e345678",
        "012\x1f345678",
        "０１２３４５６７８",  # Fullwidth and other scripts aren't silently mapped.
        "०१२३४५६७८",
        "⁰¹²³⁴⁵⁶⁷⁸",
        "",
        " .- /\u2066\u2069 ",
        None,
        123456789,
        b"012345678",
    ],
)
def test_rejects_everything_outside_the_input_alphabet(value):
    with pytest.raises(ValueError):
        normalize_tax_id(value)
    with pytest.raises(ValidationError) as caught:
        validate_tax_id(value, country="EG")
    assert caught.value.code == "invalid_characters"


@pytest.mark.parametrize("value", ["OM0123456789", "012345678X", "OM012345678X"])
def test_omani_api_requires_numeric_body(value):
    with pytest.raises(ValidationError) as caught:
        validate_tax_id(value, country="OM")
    assert caught.value.code == "invalid_characters"


@pytest.mark.parametrize("country", ["US", "", "Egypt", None, 123])
def test_rejects_unsupported_country_configuration(country):
    with pytest.raises(ValueError):
        validate_tax_id(SAMPLES["EG"], country=country)
    with pytest.raises(ValueError):
        parse_tax_id(SAMPLES["EG"], country=country)
    with pytest.raises(ValueError):
        TaxIDField(country=country)
    with pytest.raises(ValueError):
        TaxIDValidator(country=country)


def test_parsed_value_is_frozen():
    info = parse_tax_id(SAMPLES["EG"], country="EG")
    with pytest.raises(FrozenInstanceError):
        info.compact = "000000000"


class TaxForm(forms.Form):
    tax_id = TaxIDField(country="EG", max_length=9, widget=forms.TextInput(attrs={"maxlength": 9}))


def test_bound_form_cleans_and_renders_without_maxlength():
    form = TaxForm({"tax_id": " \u2066٠١٢ / ۳۴۵ - ٦٧٨\u2069 "})
    assert form.is_valid(), form.errors
    assert form.cleaned_data == {"tax_id": SAMPLES["EG"]}
    rendered = str(form["tax_id"])
    for attr in ('dir="ltr"', 'inputmode="numeric"', 'autocomplete="off"', 'type="text"'):
        assert attr in rendered
    assert "maxlength" not in rendered


def test_bound_form_rejects_invalid_submission():
    form = TaxForm({"tax_id": "٠١٢ / ۳۴۵ - ٦٧a"})
    assert not form.is_valid()
    assert form.errors.as_data()["tax_id"][0].code == "invalid_characters"
    assert "tax_id" not in form.cleaned_data


def test_country_is_required():
    with pytest.raises(TypeError):
        TaxIDField()


@pytest.mark.parametrize("value", [Decimal("12345.6789"), "\x1f012345678", "\x1e"])
def test_form_does_not_coerce_non_text_or_trim_non_whitespace_controls(value):
    form = TaxForm({"tax_id": value})
    assert not form.is_valid()
    assert form.errors.as_data()["tax_id"][0].code == "invalid_characters"


@pytest.mark.parametrize("value", [None, "", " \t "])
def test_empty_field_follows_django_required_semantics(value):
    assert TaxIDField(country="EG", required=False).clean(value) == ""
    with pytest.raises(ValidationError) as caught:
        TaxIDField(country="EG").clean(value)
    assert caught.value.code == "required"


def test_optional_field_supports_custom_empty_value():
    assert TaxIDField(country="EG", required=False, empty_value=None).clean(None) is None


def test_django_validators_run_on_compact_form_value():
    seen = []
    TaxIDField(country="EG", validators=[seen.append]).clean("٠١٢/٣٤٥.٦٧٨")
    assert seen == [SAMPLES["EG"]]


def test_full_clean_validates_but_does_not_rewrite_the_model_field():
    raw = SAMPLES["EG"].translate(PERSIAN)
    taxpayer = Taxpayer(tax_id=raw)
    taxpayer.full_clean()
    assert taxpayer.tax_id == raw
    taxpayer.tax_id = "٠١٢٣٤٥٦٧"
    with pytest.raises(ValidationError) as caught:
        taxpayer.full_clean()
    assert caught.value.error_dict["tax_id"][0].code == "invalid_length"


def test_validator_deconstruction_hash_and_migration_serialization():
    validator = TaxIDValidator(country=" eg ")
    path, args, kwargs = validator.deconstruct()
    module, name = path.rsplit(".", 1)
    rebuilt = getattr(import_module(module), name)(*args, **kwargs)
    assert path == "django_rtl_admin.taxids.TaxIDValidator"
    assert validator == rebuilt == TaxIDValidator("EG")
    assert validator != TaxIDValidator("OM")
    assert validator != "EG"
    assert len({validator, rebuilt, TaxIDValidator("OM")}) == 2
    serialized, imports = MigrationWriter.serialize(validator)
    assert serialized == "django_rtl_admin.taxids.TaxIDValidator(country=' eg ')"
    assert imports == {"import django_rtl_admin.taxids"}


@pytest.mark.parametrize(
    ("value", "country", "code", "english", "arabic"),
    [
        ("FAKE012345678", "EG", "invalid_characters", "Use only digits", "الأرقام"),
        ("01234567", "EG", "invalid_length", "must contain 9 digits", "9"),
        ("901234567890123", "SA", "invalid_prefix", "must start with 3", "يبدأ"),
        ("301234567890129", "SA", "invalid_suffix", "must end with 3", "ينتهي"),
    ],
)
def test_rule_errors_in_english_and_arabic(value, country, code, english, arabic):
    with override("en"):
        with pytest.raises(ValidationError) as caught:
            validate_tax_id(value, country=country)
        en_message = caught.value.messages[0]
    with override("ar"):
        with pytest.raises(ValidationError) as caught:
            validate_tax_id(value, country=country)
        ar_message = caught.value.messages[0]
    assert caught.value.code == code
    assert english in en_message
    assert arabic in ar_message and "الضريبي" in ar_message
    assert value not in en_message and value not in ar_message


def test_normalization_error_is_also_translated():
    for language, fragment in [("en", "Use only digits"), ("ar", "الأرقام")]:
        with override(language), pytest.raises(ValueError, match=fragment):
            normalize_tax_id("FAKE012345678")


def test_errors_are_usable_before_django_setup(monkeypatch):
    monkeypatch.setattr(apps, "apps_ready", False)
    with pytest.raises(ValueError, match="Use only digits"):
        normalize_tax_id("x")
    with pytest.raises(ValidationError, match="must contain 9 digits"):
        validate_tax_id("0", country="EG")


@pytest.mark.parametrize("country", SAMPLES)
@pytest.mark.parametrize("explicit_country", [False, True])
def test_template_filter_groups_and_isolates(country, explicit_country):
    arg = ":country" if explicit_country else ""
    template = Template("{% load rtl_admin %}الرقم: {{ value|tax_id_display" + arg + " }}.")
    value = DISPLAY[country].translate(ARABIC).replace(" ", "/")
    assert template.render(Context({"value": value, "country": country})) == (
        f"الرقم: {LRI}{DISPLAY[country]}{PDI}."
    )


@pytest.mark.parametrize("value", ["1  23", "١٢٣abc", "012-345-6789", "\u202e12", " ", "", None])
def test_template_filter_leaves_unrecognized_values_ungrouped(value):
    template = Template('{% load rtl_admin %}{{ value|tax_id_display:"EG" }}')
    assert template.render(Context({"value": value})) == (value or "")


def test_template_filter_leaves_short_input_unchanged_without_a_country():
    template = Template("{% load rtl_admin %}{{ value|tax_id_display }}")
    assert template.render(Context({"value": "1-23"})) == "1-23"


def test_template_filter_does_not_guess_when_country_is_specified():
    template = Template('{% load rtl_admin %}{{ value|tax_id_display:"US" }}')
    assert template.render(Context({"value": SAMPLES["EG"]})) == SAMPLES["EG"]


@pytest.mark.parametrize("autoescape", [False, True])
@pytest.mark.parametrize("mark_input_safe", [False, True])
def test_template_filter_escapes_invalid_values_even_if_marked_safe(autoescape, mark_input_safe):
    template = Template("{% load rtl_admin %}{{ value|tax_id_display }}")
    raw = '<img src="bad"> & ٠١٢'
    value = mark_safe(raw) if mark_input_safe else raw
    assert template.render(Context({"value": value}, autoescape=autoescape)) == escape(raw)
