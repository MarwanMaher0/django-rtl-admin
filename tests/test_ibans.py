"""Public contract for Arab-region IBAN helpers; every IBAN is synthetic."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, fields, is_dataclass

import pytest
from django import forms
from django.core.exceptions import ValidationError
from django.db import migrations, models
from django.db.migrations.writer import MigrationWriter
from django.template import Context, Template
from django.test.utils import isolate_apps
from django.utils.module_loading import import_string
from django.utils.safestring import mark_safe
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import (
    IBANField,
    IBANInfo,
    IBANValidator,
    format_iban_display,
    normalize_iban,
    parse_iban,
    validate_iban,
)
from django_rtl_admin import ibans as ibans_module
from django_rtl_admin.bidi import ALM, FSI, LRE, LRI, LRM, LRO, PDF, PDI, RLE, RLI, RLM, RLO
from tests.iban_samples import SYNTHETIC_BBANS, compute_check_digits, synthetic_iban

ASCII_DIGITS = "0123456789"
ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"

EXPECTED_COUNTRY_LENGTHS: dict[str, int] = {
    "SA": 24,
    "AE": 23,
    "EG": 29,
    "JO": 30,
    "KW": 30,
    "BH": 22,
    "QA": 29,
    "LB": 28,
    "IQ": 23,
    "TN": 24,
    "LY": 25,
    "MR": 27,
    "SD": 18,
    "PS": 29,
}

SAMPLES: list[tuple[str, str]] = [
    (country, synthetic_iban(country)) for country in EXPECTED_COUNTRY_LENGTHS
]


def localize_digits(text: str, alphabet: str = ARABIC_DIGITS) -> str:
    return text.translate(str.maketrans(ASCII_DIGITS, alphabet))


def corrupt_check_digits(compact: str) -> str:
    current = int(compact[2:4])
    wrong = 2 if current != 2 else 3
    return f"{compact[:2]}{wrong:02d}{compact[4:]}"


def test_supported_registry_countries_and_dropped_unverified_codes():
    assert dict(ibans_module.IBAN_LENGTHS) == EXPECTED_COUNTRY_LENGTHS
    assert ibans_module.SUPPORTED_COUNTRIES == tuple(EXPECTED_COUNTRY_LENGTHS)
    # Morocco (MA) and Algeria (DZ) are not registered in the public SWIFT ISO 13616 registry.
    assert "MA" not in ibans_module.IBAN_LENGTHS
    assert "DZ" not in ibans_module.IBAN_LENGTHS
    assert "MA" in (ibans_module.__doc__ or "")
    assert "DZ" in (ibans_module.__doc__ or "")


def test_public_exports_from_package_root():
    for name in (
        "IBANField",
        "IBANInfo",
        "IBANValidator",
        "format_iban_display",
        "normalize_iban",
        "parse_iban",
        "validate_iban",
    ):
        assert name in django_rtl_admin.__all__
        assert getattr(django_rtl_admin, name) is getattr(ibans_module, name)


@pytest.mark.parametrize(("country", "compact"), SAMPLES)
@pytest.mark.parametrize("alphabet", [ASCII_DIGITS, ARABIC_DIGITS, PERSIAN_DIGITS])
def test_every_country_validates_in_ascii_arabic_indic_and_persian_digits(
    country: str, compact: str, alphabet: str
):
    assert len(compact) == EXPECTED_COUNTRY_LENGTHS[country]
    raw = localize_digits(compact.lower(), alphabet)
    assert normalize_iban(raw) == compact
    assert validate_iban(raw) is None
    assert validate_iban(raw, countries=(country.lower(),)) is None


@pytest.mark.parametrize(("country", "compact"), SAMPLES)
def test_parse_iban_returns_frozen_iban_info_for_every_country(country: str, compact: str):
    spaced_lower = " ".join(
        compact[index : index + 4].lower() for index in range(0, len(compact), 4)
    )
    info = parse_iban(localize_digits(spaced_lower, ARABIC_DIGITS))
    expected_display = " ".join(compact[index : index + 4] for index in range(0, len(compact), 4))
    assert is_dataclass(info)
    assert {field.name for field in fields(info)} == {
        "country",
        "check_digits",
        "bban",
        "compact",
        "display",
    }
    assert info == IBANInfo(
        country=country,
        check_digits=compact[2:4],
        bban=compact[4:],
        compact=compact,
        display=expected_display,
    )
    with pytest.raises(FrozenInstanceError):
        info.country = "EG"  # type: ignore[misc]


def test_mod97_handles_all_latin_letters_a_through_z_in_bban():
    # QA BBAN length is 25: 4 letters + 21 alphanumeric covers all 25 letters A..Y plus Z test.
    bban_ay = "ABCDEFGHIJKLMNOPQRSTUVWXY"
    iban_ay = synthetic_iban("QA", bban_ay)
    assert validate_iban(iban_ay.lower()) is None
    assert parse_iban(iban_ay).bban == bban_ay

    bban_z = "ZZZZ0123456789ABCDEFGHIJK"
    iban_z = synthetic_iban("QA", bban_z)
    assert validate_iban(iban_z.lower()) is None
    assert parse_iban(iban_z).bban == bban_z


@pytest.mark.parametrize(
    "separator",
    [
        " ",
        "\t",
        "\n",
        "\u00a0",
        "\u202f",
        "\u2009",
        "-",
        "\u2010",
        "\u2011",
        "\u2012",
        "\u2013",
        "\u2014",
        "\u2212",
        ".",
    ],
)
def test_normalize_and_validate_strip_spaces_dashes_and_dots(separator: str):
    compact = synthetic_iban("SA")
    chunks = [compact[i : i + 4] for i in range(0, len(compact), 4)]
    mixed = separator.join(
        localize_digits(chunk.lower(), ARABIC_DIGITS if idx % 2 == 0 else PERSIAN_DIGITS)
        for idx, chunk in enumerate(chunks)
    )
    assert normalize_iban(mixed) == compact
    assert validate_iban(mixed) is None


@pytest.mark.parametrize(
    "control",
    [ALM, LRM, RLM, LRE, RLE, PDF, LRO, RLO, LRI, RLI, FSI, PDI],
)
def test_strips_every_unicode_bidi_control_character(control: str):
    compact = synthetic_iban("AE")
    wrapped = f"{control}{compact[:4].lower()}{control} {localize_digits(compact[4:])}{control}"
    assert normalize_iban(wrapped) == compact
    assert validate_iban(wrapped) is None


@pytest.mark.parametrize(
    "raw",
    [
        None,
        12345,
        b"SA00",
        "",
        "   \t\n  ",
        "---...",
        f"{LRI}{PDI}",
        "SA80_0000",
        "SA80/0000",
        "SA80+0000",
        "(SA80)0000",
        "SA80,0000",
        "SA80\u066b0000",
        "SA80\u200b0000",
        "SA80س0000",
        "saß0000",
        "saı0000",
        "saſ0000",
        "ＳＡ8000",
        "SA９000",
        "SA१२00",
        "SA²000",
    ],
)
def test_rejects_non_normalizable_inputs(raw: object):
    with pytest.raises(ValueError):
        normalize_iban(raw)  # type: ignore[arg-type]
    for helper in (validate_iban, parse_iban):
        with pytest.raises(ValidationError) as exc_info:
            helper(raw)  # type: ignore[arg-type]
        assert exc_info.value.code == "invalid_characters"


@pytest.mark.parametrize(("country", "compact"), SAMPLES)
@pytest.mark.parametrize("delta", [-1, 1])
def test_wrong_length_rejected_for_every_country(country: str, compact: str, delta: int):
    wrong = compact[:-1] if delta < 0 else compact + "0"
    spaced = " ".join(localize_digits(wrong, PERSIAN_DIGITS))
    assert normalize_iban(spaced) == wrong
    for helper in (validate_iban, parse_iban):
        with pytest.raises(ValidationError) as exc_info:
            helper(spaced)
        assert exc_info.value.code == "invalid_length"


@pytest.mark.parametrize(("country", "compact"), SAMPLES)
def test_wrong_check_digits_rejected_for_every_country(country: str, compact: str):
    tampered = corrupt_check_digits(compact)
    assert len(tampered) == EXPECTED_COUNTRY_LENGTHS[country]
    for helper in (validate_iban, parse_iban):
        with pytest.raises(ValidationError) as exc_info:
            helper(tampered)
        assert exc_info.value.code == "invalid_checksum"


def test_single_character_perturbation_in_bban_breaks_mod97():
    compact = synthetic_iban("BH")
    for pos in range(4, len(compact)):
        ch = compact[pos]
        replacement = "Y" if ch == "X" else ("1" if ch == "0" else "0")
        mutated = compact[:pos] + replacement + compact[pos + 1 :]
        with pytest.raises(ValidationError) as exc_info:
            validate_iban(mutated)
        assert exc_info.value.code == "invalid_checksum"


def test_check_digit_boundaries_02_97_98_and_forbidden_00_01_99():
    # Find synthetic 20-digit SA BBANs hitting remainders 0, 1 and 96 modulo 97
    # so valid check digits 98, 97 and 02 are tested alongside forbidden 01, 00 and 99.
    by_check: dict[str, str] = {}
    for n in range(200):
        bban = f"{n:020d}"
        chk = compute_check_digits("SA", bban)
        by_check.setdefault(chk, bban)
    assert {"02", "97", "98"} <= by_check.keys()

    for valid_chk, forbidden_chk in (("97", "00"), ("98", "01"), ("02", "99")):
        bban = by_check[valid_chk]
        assert validate_iban(f"SA{valid_chk}{bban}") is None
        with pytest.raises(ValidationError) as exc_info:
            validate_iban(f"SA{forbidden_chk}{bban}")
        assert exc_info.value.code == "invalid_checksum"

    # Non-digit characters in the check-digit positions are also rejected.
    with pytest.raises(ValidationError) as exc_info:
        validate_iban("SAAA" + SYNTHETIC_BBANS["SA"])
    assert exc_info.value.code == "invalid_checksum"


@pytest.mark.parametrize(
    "unknown_iban",
    [
        "A",
        "12" + "0" * 22,
        "S1" + "0" * 22,
        synthetic_iban("MA", "0" * 24),  # Morocco: not in SWIFT ISO 13616 registry
        synthetic_iban("DZ", "0" * 22),  # Algeria: not in SWIFT ISO 13616 registry
        synthetic_iban("DE", "0" * 18),  # Non-Arab country outside supported table
        synthetic_iban("GB", "XXXX" + "0" * 14),
        synthetic_iban("ZZ", "0" * 20),
    ],
)
def test_unknown_or_unregistered_country_prefix_rejected(unknown_iban: str):
    for helper in (validate_iban, parse_iban):
        with pytest.raises(ValidationError) as exc_info:
            helper(unknown_iban)
        assert exc_info.value.code == "invalid_country"


def test_disallowed_country_rejected_when_countries_restricted():
    sa_iban = synthetic_iban("SA")
    ae_iban = synthetic_iban("AE")
    eg_iban = synthetic_iban("EG")

    assert validate_iban(sa_iban, countries=("sa", "ae")) is None
    assert validate_iban(ae_iban, countries="ae") is None

    with pytest.raises(ValidationError) as exc_info:
        validate_iban(eg_iban, countries=("SA", "AE"))
    assert exc_info.value.code == "disallowed_country"


@pytest.mark.parametrize(
    "bad_countries",
    [
        "",
        "   ",
        "ZZ",
        "MA",
        "DZ",
        "KSA",
        (),
        [],
        set(),
        ("SA", "MA"),
        ("SA", "DZ"),
        ("SA", ""),
        (123,),
        123,
    ],
)
def test_invalid_countries_configuration_raises_value_error(bad_countries: object):
    sa_iban = synthetic_iban("SA")
    with pytest.raises(ValueError):
        validate_iban(sa_iban, countries=bad_countries)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        IBANField(countries=bad_countries)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        IBANValidator(countries=bad_countries)  # type: ignore[arg-type]


def make_bound_form(raw: object, **field_kwargs: object) -> forms.Form:
    class PaymentForm(forms.Form):
        iban = IBANField(**field_kwargs)  # type: ignore[arg-type]

    return PaymentForm({"iban": raw})


@pytest.mark.parametrize(("country", "compact"), SAMPLES)
def test_bound_iban_field_cleans_to_compact_uppercase_and_omits_maxlength(
    country: str, compact: str
):
    spaced = " - ".join(
        localize_digits(compact[i : i + 4].lower(), PERSIAN_DIGITS)
        for i in range(0, len(compact), 4)
    )
    raw = f"{LRI}{spaced}{PDI}"
    form = make_bound_form(raw, countries=(country,), max_length=len(compact))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["iban"] == compact

    widget_html = str(form["iban"])
    assert 'dir="ltr"' in widget_html
    assert 'autocomplete="off"' in widget_html
    assert "maxlength=" not in widget_html


def test_iban_field_preserves_explicit_widget_attrs_and_supports_positional_countries():
    form = make_bound_form(
        synthetic_iban("SA"),
        widget=forms.TextInput(attrs={"dir": "auto", "autocomplete": "on", "class": "custom-iban"}),
    )
    html = str(form["iban"])
    assert 'dir="auto"' in html
    assert 'autocomplete="on"' in html
    assert 'class="custom-iban"' in html
    assert "maxlength=" not in html

    class GulfForm(forms.Form):
        iban = IBANField(("sa", "ae"))

    valid = GulfForm({"iban": synthetic_iban("AE").lower()})
    assert valid.is_valid()
    assert valid.cleaned_data["iban"] == synthetic_iban("AE")

    disallowed = GulfForm({"iban": synthetic_iban("EG")})
    assert not disallowed.is_valid()
    assert disallowed.errors.as_data()["iban"][0].code == "disallowed_country"


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_bound_iban_field_required_and_optional(blank: str | None):
    optional = make_bound_form(blank, required=False)
    assert optional.is_valid()
    assert optional.cleaned_data["iban"] == ""

    required = make_bound_form(blank, required=True)
    assert not required.is_valid()
    assert required.errors.as_data()["iban"][0].code == "required"


@pytest.mark.parametrize(
    ("raw", "options", "expected_code"),
    [
        ("SA80$0000", {}, "invalid_characters"),
        ("DE89370400440532013000", {}, "invalid_country"),
        (synthetic_iban("EG"), {"countries": ("SA",)}, "disallowed_country"),
        ("SA8000", {}, "invalid_length"),
        (corrupt_check_digits(synthetic_iban("SA")), {}, "invalid_checksum"),
        (synthetic_iban("SA"), {"max_length": 10}, "max_length"),
    ],
)
def test_bound_iban_field_error_codes(raw: str, options: dict[str, object], expected_code: str):
    form = make_bound_form(raw, **options)
    assert not form.is_valid()
    assert "iban" not in form.cleaned_data
    assert form.errors.as_data()["iban"][0].code == expected_code


@isolate_apps()
def test_model_full_clean_validates_with_iban_validator_without_rewriting():
    class BankAccount(models.Model):  # noqa: DJ008 -- local unsaved model validation fixture
        iban = models.CharField(
            max_length=50,
            validators=[IBANValidator(countries=("SA", "JO"))],
        )

        class Meta:
            app_label = "iban_tests"

    raw_valid = " ".join(
        localize_digits(synthetic_iban("JO")[i : i + 4].lower(), ARABIC_DIGITS)
        for i in range(0, 30, 4)
    )
    account = BankAccount(iban=raw_valid)
    account.full_clean()
    # Model validators check validity without mutating the stored attribute.
    assert account.iban == raw_valid

    account.iban = synthetic_iban("EG")
    with pytest.raises(ValidationError) as exc_info:
        account.full_clean()
    assert exc_info.value.error_dict["iban"][0].code == "disallowed_country"

    account.iban = corrupt_check_digits(synthetic_iban("SA"))
    with pytest.raises(ValidationError) as exc_info:
        account.full_clean()
    assert exc_info.value.error_dict["iban"][0].code == "invalid_checksum"


def test_iban_validator_equality_hash_and_deconstruct_roundtrip():
    unrestricted_a = IBANValidator()
    unrestricted_b = IBANValidator(None)
    subset_list = IBANValidator(["sa", "ae"])
    subset_tuple = IBANValidator(countries=("AE", "SA"))
    single_str = IBANValidator("sa")
    single_tuple = IBANValidator(("SA",))

    assert unrestricted_a == unrestricted_b
    assert hash(unrestricted_a) == hash(unrestricted_b)
    assert subset_list == subset_tuple
    assert hash(subset_list) == hash(subset_tuple)
    assert single_str == single_tuple
    assert hash(single_str) == hash(single_tuple)
    assert unrestricted_a != subset_tuple
    assert subset_tuple != single_tuple
    assert unrestricted_a != "not-a-validator"

    bucket = {unrestricted_a, subset_list, single_str}
    assert len(bucket) == 3
    assert subset_tuple in bucket
    assert single_tuple in bucket

    for validator in (unrestricted_a, subset_tuple, single_str):
        path, args, kwargs = validator.deconstruct()
        restored = import_string(path)(*args, **kwargs)
        assert restored == validator
        assert hash(restored) == hash(validator)
        serialized, imports = MigrationWriter.serialize(validator)
        assert "IBANValidator" in serialized
        assert any("django_rtl_admin" in imp for imp in imports)
        assert isinstance(migrations.CreateModel, type)


@pytest.mark.parametrize(
    ("raw", "options", "code", "en_fragment", "ar_fragment"),
    [
        ("SA80!BAD!", {}, "invalid_characters", "Latin letters", "الحروف اللاتينية"),
        ("ZZ99000000000000000000", {}, "invalid_country", "country code", "رمز دولة"),
        ("24", {}, "invalid_country", "country code", "رمز دولة"),
        (
            synthetic_iban("AE"),
            {"countries": ("SA",)},
            "disallowed_country",
            "not allowed",
            "غير مسموح",
        ),
        ("SA", {}, "invalid_length", "24", "24"),
        ("SA801234", {}, "invalid_length", "length", "طول"),
        (
            corrupt_check_digits(synthetic_iban("KW")),
            {},
            "invalid_checksum",
            "check digits",
            "رقما التحقق",
        ),
    ],
)
def test_error_messages_translated_name_rule_and_never_echo_iban(
    raw: str,
    options: dict[str, object],
    code: str,
    en_fragment: str,
    ar_fragment: str,
):
    rendered_messages: list[str] = []
    for language, expected_fragment in (("en", en_fragment), ("ar", ar_fragment)):
        with override(language):
            form = make_bound_form(raw, **options)
            assert not form.is_valid()
            err = form.errors.as_data()["iban"][0]
            assert err.code == code
            msg = err.messages[0]
            assert expected_fragment in msg
            assert raw not in msg
            assert raw.upper() not in msg
            rendered_messages.append(msg)
    assert rendered_messages[0] != rendered_messages[1]


def render_iban_filter(value: object, *, autoescape: bool = True) -> str:
    tpl = Template("{% load rtl_admin %}{{ value|iban_display }}")
    return tpl.render(Context({"value": value}, autoescape=autoescape))


@pytest.mark.parametrize(("country", "compact"), SAMPLES)
def test_iban_display_helper_and_filter_group_four_chars_in_ltr_isolate(country: str, compact: str):
    expected_grouped = " ".join(compact[i : i + 4] for i in range(0, len(compact), 4))
    localized_input = f"{LRI}{localize_digits(compact.lower(), ARABIC_DIGITS)}{PDI}"

    py_out = format_iban_display(localized_input)
    tpl_out = render_iban_filter(localized_input)
    assert py_out == f"{LRI}{expected_grouped}{PDI}"
    assert tpl_out == f"{LRI}{expected_grouped}{PDI}"

    blocks = tpl_out[1:-1].split(" ")
    assert all(len(block) == 4 for block in blocks[:-1])
    assert 1 <= len(blocks[-1]) <= 4
    assert "".join(blocks) == compact

    # Displayed text round-trips cleanly back through IBANField.
    form = make_bound_form(tpl_out, countries=(country,))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["iban"] == compact


def test_iban_display_edge_cases_and_autoescaping():
    for empty in (None, "", "   ", f"{LRI}{PDI}"):
        assert format_iban_display(empty) == ""
        assert render_iban_filter(empty) == ""

    # Unrecognized or invalid IBANs are isolated without regrouping.
    tampered = corrupt_check_digits(synthetic_iban("SA"))
    assert format_iban_display(tampered) == f"{LRI}{tampered}{PDI}"
    assert render_iban_filter("not-an-iban") == f"{LRI}not-an-iban{PDI}"
    assert format_iban_display(12345) == f"{LRI}12345{PDI}"
    assert render_iban_filter(12345) == f"{LRI}12345{PDI}"

    # HTML escaping behaviour.
    xss = "<script>alert(1)</script>"
    assert render_iban_filter(xss) == f"{LRI}&lt;script&gt;alert(1)&lt;/script&gt;{PDI}"
    assert render_iban_filter(xss, autoescape=False) == f"{LRI}{xss}{PDI}"
    assert render_iban_filter(mark_safe("<b>IBAN</b>")) == f"{LRI}<b>IBAN</b>{PDI}"
