"""Postal address formatting, Saudi short addresses, postal codes and the filter."""

import re
from pathlib import Path

import pytest
from django import forms
from django.core.exceptions import ValidationError
from django.template import Context, Template
from django.utils.html import escape
from django.utils.safestring import SafeString
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import address as address_module
from django_rtl_admin.address import (
    PostalCodeValidator,
    SaudiShortAddress,
    SaudiShortAddressFormField,
    SaudiShortAddressValidator,
    format_address,
    parse_saudi_short_address,
)
from django_rtl_admin.bidi import LRI, PDI, RLI, strip_isolates
from django_rtl_admin.templatetags import rtl_admin as tags

REPO_ROOT = Path(__file__).resolve().parents[1]

FULL_ADDRESS = {
    "name": "شركة النور",
    "building": "12",
    "street": "شارع النيل",
    "district": "حي المروج",
    "city": "الرياض",
    "po_box": "61461",
    "short_address": "RRRD2929",
}

# The documented national line order of every supported country, with the
# five-digit code (three for Oman) and the P.O. Box label per language.
COUNTRY_LINES = {
    "SA": (
        "12613",
        ["شركة النور", "RRRD2929", "12 شارع النيل", "حي المروج", "{box} 61461", "الرياض 12613"],
    ),
    "AE": ("", ["شركة النور", "{box} 61461", "12 شارع النيل", "حي المروج", "الرياض"]),
    "EG": ("12613", ["شركة النور", "12 شارع النيل", "حي المروج", "{box} 61461", "الرياض 12613"]),
    "JO": ("12613", ["شركة النور", "12 شارع النيل", "حي المروج", "{box} 61461", "الرياض 12613"]),
    "KW": ("12613", ["شركة النور", "12 شارع النيل", "حي المروج", "{box} 61461", "12613 الرياض"]),
    "QA": ("", ["شركة النور", "12 شارع النيل", "حي المروج", "{box} 61461", "الرياض"]),
    "BH": ("", ["شركة النور", "12 شارع النيل", "حي المروج", "{box} 61461", "الرياض"]),
    "OM": (
        "112",
        ["شركة النور", "12 شارع النيل", "حي المروج", "{box} 61461", "{pc} 112", "الرياض"],
    ),
    "MA": ("12613", ["شركة النور", "12 شارع النيل", "حي المروج", "{box} 61461", "12613 الرياض"]),
}


def render(template, **context):
    return Template("{% load rtl_admin %}" + template).render(Context(context))


@pytest.fixture(autouse=True)
def _english_by_default():
    """Activate English so message assertions do not depend on test order.

    Other test files may leave a different language active; every test here
    that needs Arabic activates it explicitly with ``override("ar")``.
    """
    with override("en"):
        yield


# -- format_address: every country in Arabic and English ---------------------


@pytest.mark.parametrize("country", sorted(COUNTRY_LINES))
@pytest.mark.parametrize(
    ("language", "box", "pc"), [("ar", "ص.ب", "الرمز البريدي"), ("en", "P.O. Box", "Postal code")]
)
def test_every_country_in_both_languages(country, language, box, pc):
    code, expected = COUNTRY_LINES[country]
    address = {**FULL_ADDRESS, "postal_code": code}
    lines = format_address(address, country=country, language=language)
    assert [strip_isolates(line) for line in lines] == [
        line.format(box=box, pc=pc) for line in expected
    ]
    assert all(lines)


@pytest.mark.parametrize("country", sorted(COUNTRY_LINES))
def test_country_code_is_case_insensitive_and_trimmed(country):
    address = {**FULL_ADDRESS, "postal_code": COUNTRY_LINES[country][0]}
    assert format_address(address, country=f" {country.lower()} ", language="ar") == format_address(
        address, country=country, language="ar"
    )


def test_the_short_address_line_is_saudi_only():
    for country in sorted(COUNTRY_LINES):
        lines = [
            strip_isolates(line)
            for line in format_address(FULL_ADDRESS, country=country, language="ar")
        ]
        assert ("RRRD2929" in lines) == (country == "SA")


def test_unknown_keys_are_ignored():
    assert format_address(
        {"city": "الرياض", "country": "SA", "phone": "+966501234567"},
        country="SA",
        language="ar",
    ) == ["الرياض"]


# -- missing optional fields --------------------------------------------------


@pytest.mark.parametrize(
    ("address", "country", "expected"),
    [
        ({}, "SA", []),
        ({"city": "الرياض", "postal_code": "12613"}, "SA", ["الرياض 12613"]),
        ({"postal_code": "12613"}, "SA", ["الرمز البريدي 12613"]),
        ({"street": "شارع النيل"}, "EG", ["شارع النيل"]),
        ({"building": "12"}, "EG", ["12"]),
        ({"district": "حي المروج"}, "JO", ["حي المروج"]),
        ({"name": None, "street": "   ", "city": "القاهرة"}, "EG", ["القاهرة"]),
        ({"postal_code": "112", "city": "مسقط"}, "OM", ["الرمز البريدي 112", "مسقط"]),
        ({"po_box": "3"}, "OM", ["ص.ب 3"]),
        ({"po_box": "3", "city": "مسقط"}, "OM", ["ص.ب 3", "مسقط"]),
        ({"city": "دبي"}, "AE", ["دبي"]),
        ({"postal_code": "12613"}, "AE", []),
    ],
)
def test_missing_optional_fields_leave_no_empty_lines(address, country, expected):
    lines = format_address(address, country=country, language="ar")
    assert [strip_isolates(line) for line in lines] == expected


def test_no_stray_commas_or_whitespace_when_parts_are_missing():
    parts = {
        "name": "شركة النور",
        "building": "12",
        "street": "شارع النيل",
        "district": "حي المروج",
        "city": "الرياض",
        "postal_code": "112",
        "po_box": "61461",
    }
    keys = list(parts)
    for country in (*COUNTRY_LINES, "XX"):
        for missing in keys:
            address = {key: value for key, value in parts.items() if key != missing}
            for language in ("ar", "en"):
                lines = format_address(address, country=country, language=language)
                for line in lines:
                    text = strip_isolates(line)
                    assert text and text == text.strip()
                    assert ",," not in text
                    assert not text.startswith(",")
                    assert not text.endswith(",")
                    assert "  " not in text


# -- P.O. Box only addresses --------------------------------------------------


@pytest.mark.parametrize(
    ("country", "expected"),
    [
        ("SA", ["ص.ب 61461", "الرياض 11461"]),
        ("AE", ["ص.ب 12345", "دبي"]),
        ("QA", ["ص.ب 3333", "الدوحة"]),
        ("BH", ["ص.ب 20516", "المنامة"]),
        ("KW", ["ص.ب 5454", "13055 مدينة الكويت"]),
        ("OM", ["ص.ب 3", "الرمز البريدي 112", "مسقط"]),
    ],
)
def test_po_box_only_addresses(country, expected):
    address = {
        "SA": {"po_box": "61461", "city": "الرياض", "postal_code": "11461"},
        "AE": {"po_box": "12345", "city": "دبي"},
        "QA": {"po_box": "3333", "city": "الدوحة"},
        "BH": {"po_box": "20516", "city": "المنامة"},
        "KW": {"po_box": "5454", "city": "مدينة الكويت", "postal_code": "13055"},
        "OM": {"po_box": "3", "postal_code": "112", "city": "مسقط"},
    }[country]
    lines = format_address(address, country=country, language="ar")
    assert [strip_isolates(line) for line in lines] == expected


def test_po_box_alone():
    assert format_address({"po_box": "5"}, country="SA", language="ar") == ["ص.ب 5"]
    assert format_address({"po_box": "5"}, country="SA", language="en") == ["P.O. Box 5"]


def test_the_arabic_om_lines_carry_no_isolate_marks():
    # The box number and the labelled code are separate lines, so no comma
    # is glued to a digit run and nothing needs an LRI..PDI wrapper.
    address = {"po_box": "123", "postal_code": "112", "city": "مسقط"}
    lines = format_address(address, country="OM", language="ar")
    assert lines == ["ص.ب 123", "الرمز البريدي 112", "مسقط"]
    assert all(LRI not in line and RLI not in line and PDI not in line for line in lines)


def test_po_box_numbers_may_be_integers():
    assert format_address({"po_box": 61461}, country="AE", language="en") == ["P.O. Box 61461"]


# -- digits and mixed-direction text ------------------------------------------


def test_arabic_indic_digits_are_displayed_as_entered():
    address = {"building": "١٢", "street": "شارع النيل", "city": "الرياض", "postal_code": "١٢٦١٣"}
    lines = format_address(address, country="SA", language="ar")
    assert [strip_isolates(line) for line in lines] == ["١٢ شارع النيل", "الرياض ١٢٦١٣"]


def test_mixed_street_is_isolated_for_rtl_pages():
    address = {"street": "شارع King Fahd"}
    assert format_address(address, country="SA", language="ar") == [
        "شارع " + LRI + "King Fahd" + PDI
    ]


def test_mixed_street_is_isolated_for_english_labels():
    address = {"street": "شارع King Fahd"}
    assert format_address(address, country="SA", language="en") == [
        RLI + "شارع" + PDI + " King Fahd"
    ]


def test_pure_lines_are_not_wrapped():
    assert format_address({"street": "شارع النيل"}, country="EG", language="ar") == ["شارع النيل"]
    assert format_address({"street": "Nile Street"}, country="EG", language="en") == ["Nile Street"]


# -- the generic fallback ------------------------------------------------------


@pytest.mark.parametrize("country", ["XX", "", "fr", "US"])
def test_unknown_countries_use_the_generic_fallback(country):
    address = {**FULL_ADDRESS, "postal_code": "12613"}
    lines = format_address(address, country=country, language="ar")
    assert [strip_isolates(line) for line in lines] == [
        "شركة النور",
        "12 شارع النيل",
        "حي المروج",
        "ص.ب 61461",
        "الرياض 12613",
    ]


def test_bad_argument_types_are_configuration_errors():
    with pytest.raises(TypeError):
        format_address(["شركة النور"], country="SA")
    with pytest.raises(TypeError):
        format_address({}, country=None)


# -- language resolution -------------------------------------------------------


def test_labels_follow_the_active_language():
    address = {"po_box": "5"}
    with override("ar"):
        assert format_address(address, country="SA") == ["ص.ب 5"]
    with override("en"):
        assert format_address(address, country="SA") == ["P.O. Box 5"]


def test_explicit_language_overrides_the_active_one():
    with override("ar"):
        assert format_address({"po_box": "5"}, country="SA", language="en") == ["P.O. Box 5"]
    with override("en"):
        assert format_address({"po_box": "5"}, country="SA", language="ar") == ["ص.ب 5"]


@pytest.mark.parametrize("language", ["ar", "ar-eg", "AR_SA", "ar-Arab-EG"])
def test_arabic_variants_select_arabic_labels(language):
    assert format_address({"po_box": "5"}, country="SA", language=language) == ["ص.ب 5"]


@pytest.mark.parametrize("language", ["en", "he", "fa", "ur"])
def test_other_languages_select_english_labels(language):
    assert format_address({"po_box": "5"}, country="SA", language=language) == ["P.O. Box 5"]


# -- parse_saudi_short_address --------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "RRRD2929",
        "rrrd2929",
        "rrrd 2929",
        " RRRD\t2929 ",
        "rr rd 29 29",
        "RRRD٢٩٢٩",
        "rrrd۲۹۲۹",
        LRI + "rrrd2929" + PDI,
    ],
)
def test_valid_short_addresses_normalize(value):
    info = parse_saudi_short_address(value)
    assert info == SaudiShortAddress(normalized="RRRD2929", letters="RRRD", digits="2929")


def test_the_short_address_dataclass_is_frozen():
    info = parse_saudi_short_address("RRRD2929")
    with pytest.raises(AttributeError):
        info.normalized = "ABCD1234"


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("RRRD292", "invalid_length"),
        ("RRRD29299", "invalid_length"),
        ("RR1D2929", "invalid_characters"),
        ("RRRD292!", "invalid_characters"),
        ("١٢٣٤٥٦٧٨", "invalid_characters"),
        ("RRRRDDDD", "invalid_characters"),
        ("أبجد2929", "invalid_characters"),
        ("RRRD-929", "invalid_characters"),
        (None, "invalid"),
        (29292929, "invalid"),
    ],
)
def test_invalid_short_addresses_raise(value, code):
    with pytest.raises(ValidationError) as exc:
        parse_saudi_short_address(value)
    assert exc.value.code == code


def test_short_address_errors_are_arabic_under_arabic():
    with override("ar"), pytest.raises(ValidationError) as exc:
        parse_saudi_short_address("RRRD292")
    assert exc.value.messages == [
        "يجب أن يتكون العنوان المختصر السعودي من 4 أحرف لاتينية تتبعها 4 أرقام."
    ]
    with override("en"), pytest.raises(ValidationError) as exc:
        parse_saudi_short_address("RRRD292")
    assert exc.value.messages == [
        "A Saudi short address must contain 4 letters followed by 4 digits."
    ]


# -- the validators -------------------------------------------------------------


def test_saudi_short_address_validator():
    validator = SaudiShortAddressValidator()
    validator("rrrd ٢٩٢٩")
    with pytest.raises(ValidationError):
        validator("RRRD292")


def test_saudi_short_address_validator_is_migration_serializable():
    validator = SaudiShortAddressValidator()
    assert validator == SaudiShortAddressValidator()
    assert hash(validator) == hash(SaudiShortAddressValidator())
    assert validator != PostalCodeValidator("SA")
    path, args, kwargs = validator.deconstruct()
    assert path == "django_rtl_admin.address.SaudiShortAddressValidator"
    assert (args, kwargs) == ((), {})


@pytest.mark.parametrize("country", ["SA", "EG", "JO", "KW", "MA"])
def test_five_digit_postal_codes(country):
    validator = PostalCodeValidator(country)
    validator("12345")
    validator("١٢٣٤٥")
    validator("۱۲۳۴۵")
    validator(" 123 45 ")
    validator(LRI + "12345" + PDI)
    for bad, code in [
        ("", "empty"),
        ("1234", "invalid_length"),
        ("123456", "invalid_length"),
        ("ABCDE", "invalid_characters"),
        ("1234S", "invalid_characters"),
    ]:
        with pytest.raises(ValidationError) as exc:
            validator(bad)
        assert exc.value.code == code


@pytest.mark.parametrize(
    "value",
    ["13337-1234", "١٣٣٣٧-١٢٣٤", "۱۳۳۳۷-۱۲۳۴", "13337 - 1234", LRI + "13337-1234" + PDI],
)
def test_saudi_postal_codes_accept_the_additional_number(value):
    # The National Address additional number: five digits, a hyphen, four digits.
    PostalCodeValidator("SA")(value)


@pytest.mark.parametrize(
    "value",
    ["13337-123", "13337-12345", "1333-1234", "133371234", "13337-", "13337–1234"],
)
def test_a_malformed_saudi_additional_number_is_rejected(value):
    with pytest.raises(ValidationError):
        PostalCodeValidator("SA")(value)


def test_other_countries_do_not_accept_the_5_plus_4_form():
    with pytest.raises(ValidationError):
        PostalCodeValidator("EG")("13337-1234")


def test_the_saudi_additional_number_is_displayed_as_entered():
    address = {"city": "الرياض", "postal_code": "13337-1234"}
    lines = format_address(address, country="SA", language="ar")
    assert [strip_isolates(line) for line in lines] == ["الرياض 13337-1234"]


def test_omani_postal_codes_are_three_digits():
    validator = PostalCodeValidator("OM")
    validator("112")
    validator("١١٢")
    for bad, code in [("12", "invalid_length"), ("1234", "invalid_length"), ("", "empty")]:
        with pytest.raises(ValidationError) as exc:
            validator(bad)
        assert exc.value.code == code


@pytest.mark.parametrize("country", ["AE", "QA", "BH"])
def test_countries_without_postal_codes_accept_empty(country):
    validator = PostalCodeValidator(country)
    validator("")
    validator("   ")
    validator(None)
    with pytest.raises(ValidationError) as exc:
        validator("12345")
    assert exc.value.code == "no_postal_code"
    assert exc.value.messages == ["This country does not use postal codes; leave the field empty."]


def test_postal_code_errors_are_localized():
    with override("ar"), pytest.raises(ValidationError) as exc:
        PostalCodeValidator("SA")("1234")
    assert exc.value.messages == ["يجب أن يتكون الرمز البريدي في SA من 5 أرقام."]
    with override("ar"), pytest.raises(ValidationError) as exc:
        PostalCodeValidator("AE")("12345")
    assert exc.value.messages == ["لا يستخدم هذا البلد رموزًا بريدية؛ اترك الحقل فارغًا."]


def test_postal_code_validator_equality_and_deconstruction():
    assert PostalCodeValidator("sa") == PostalCodeValidator(" SA ")
    assert hash(PostalCodeValidator("sa")) == hash(PostalCodeValidator("SA"))
    assert PostalCodeValidator("SA") != PostalCodeValidator("EG")
    assert PostalCodeValidator("SA") != SaudiShortAddressValidator()
    path, args, kwargs = PostalCodeValidator(country="om").deconstruct()
    assert path == "django_rtl_admin.address.PostalCodeValidator"
    assert (args, kwargs) == ((), {"country": "om"})


@pytest.mark.parametrize("country", ["XX", "", "FR", None, 12])
def test_unsupported_postal_code_countries_are_configuration_errors(country):
    with pytest.raises(ValueError):
        PostalCodeValidator(country)


# -- the form field in a test form ----------------------------------------------


class AddressForm(forms.Form):
    short_address = SaudiShortAddressFormField()
    postal_code = forms.CharField(validators=[PostalCodeValidator("SA")], required=False)


def test_the_form_field_normalizes_on_clean():
    form = AddressForm({"short_address": "rrrd ٢٩٢٩", "postal_code": "١٢٦١٣"})
    assert form.is_valid(), form.errors
    assert form.cleaned_data["short_address"] == "RRRD2929"
    # A validator checks but does not rewrite the value.
    assert form.cleaned_data["postal_code"] == "١٢٦١٣"


def test_the_form_rejects_a_bad_short_address():
    form = AddressForm({"short_address": "RRRD292"})
    assert not form.is_valid()
    assert form.errors["short_address"] == [
        "A Saudi short address must contain 4 letters followed by 4 digits."
    ]


def test_the_form_requires_the_short_address_but_not_the_postal_code():
    form = AddressForm({"short_address": "RRRD2929"})
    assert form.is_valid(), form.errors
    assert form.cleaned_data["postal_code"] == ""
    assert not AddressForm({}).is_valid()


def test_the_form_rejects_a_bad_postal_code():
    form = AddressForm({"short_address": "RRRD2929", "postal_code": "1234"})
    assert not form.is_valid()
    assert form.errors["postal_code"] == ["The postal code for SA must contain 5 digits."]


def test_the_form_field_widget_is_ltr_without_maxlength():
    field = SaudiShortAddressFormField(max_length=8)
    attrs = field.widget.attrs
    assert attrs["dir"] == "ltr"
    assert attrs["autocapitalize"] == "characters"
    assert attrs["autocomplete"] == "off"
    assert "maxlength" not in attrs
    # An explicit widget attribute is never overridden.
    assert "dir" not in SaudiShortAddressFormField().widget_attrs(
        forms.TextInput(attrs={"dir": "auto"})
    )


def test_the_form_field_passes_empty_values_through():
    field = SaudiShortAddressFormField(required=False)
    assert field.clean("") == ""
    assert field.clean(None) == ""


# -- the address_lines filter ----------------------------------------------------


def test_the_filter_is_registered():
    assert "address_lines" in tags.register.filters


def test_the_filter_joins_escaped_lines_with_br():
    address = {"name": "شركة النور", "street": "شارع النيل", "city": "الرياض"}
    output = render('{{ addr|address_lines:"SA" }}', addr=address)
    expected = format_address(address, country="SA")
    assert output == "<br>".join(escape(line) for line in expected)
    assert isinstance(tags.register.filters["address_lines"](address, "SA"), SafeString)


def test_the_filter_takes_a_label_language():
    address = {"po_box": "5"}
    with override("ar"):
        assert render('{{ addr|address_lines:"SA,en" }}', addr=address) == "P.O. Box 5"
        assert render('{{ addr|address_lines:"SA" }}', addr=address) == "ص.ب 5"


def test_the_filter_escapes_html_in_the_input():
    address = {"street": "<script>alert(1)</script>", "city": "الرياض"}
    output = render('{{ addr|address_lines:"SA" }}', addr=address)
    assert "<script>" not in output
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in output
    assert "<br>" in output


def test_the_filter_honours_autoescape_off():
    address = {"street": "<b>Nile</b>", "city": "Cairo"}
    output = render(
        "{% autoescape off %}{{ addr|address_lines:'EG,en' }}{% endautoescape %}", addr=address
    )
    assert output == "<b>Nile</b><br>Cairo"


@pytest.mark.parametrize("value", [None, "", "شارع النيل", 42, ["a"]])
def test_the_filter_renders_non_mappings_empty(value):
    assert render('{{ addr|address_lines:"SA" }}', addr=value) == ""


def test_the_filter_renders_an_empty_address_empty():
    assert render('{{ addr|address_lines:"SA" }}', addr={}) == ""


def test_the_filter_falls_back_for_unknown_countries():
    address = {"po_box": "5", "city": "Paris"}
    output = render('{{ addr|address_lines:"FR,en" }}', addr=address)
    assert output == "P.O. Box 5<br>Paris"


# -- public API and documentation -------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "format_address",
        "parse_saudi_short_address",
        "SaudiShortAddress",
        "SaudiShortAddressValidator",
        "SaudiShortAddressFormField",
        "PostalCodeValidator",
    ],
)
def test_the_helpers_are_exported_from_the_package_root(name):
    assert name in django_rtl_admin.__all__
    assert getattr(django_rtl_admin, name) is getattr(address_module, name)


@pytest.mark.parametrize("page", ["docs/address.md", "docs/address.ar.md"])
def test_the_documented_examples_hold(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", text, re.S)
    assert blocks
    for block in blocks:
        exec(compile(block, page, "exec"), {})


@pytest.mark.parametrize("page", ["docs/api.md", "docs/api.ar.md"])
def test_the_api_entry_examples_hold(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    section = text.split("{ #postal-addresses }", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```python\n(.*?)```", section, re.S)
    assert blocks
    for block in blocks:
        exec(compile(block, page, "exec"), {})
