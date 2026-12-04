"""Saudi and Egyptian vehicle registration plate normalization, fields, filter and check."""

from dataclasses import FrozenInstanceError

import pytest
from django import forms
from django.core.checks import Error, run_checks
from django.core.exceptions import ValidationError
from django.db import models
from django.db.migrations.writer import MigrationWriter
from django.template import Context, Template
from django.test.utils import isolate_apps
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import (
    FSI,
    LRI,
    PDI,
    RLI,
    Plate,
    PlateField,
    PlateFormField,
    format_plate,
    normalize_plate,
)
from django_rtl_admin.plates import (
    EG_ARABIC_TO_LATIN,
    EG_LATIN_TO_ARABIC,
    SA_ARABIC_TO_LATIN,
    SA_LATIN_TO_ARABIC,
)
from tests.testapp.models import Vehicle

SA_OFFICIAL_PAIRS = [
    ("ا", "A"),
    ("ب", "B"),
    ("ح", "J"),
    ("د", "D"),
    ("ر", "R"),
    ("س", "S"),
    ("ص", "X"),
    ("ط", "T"),
    ("ع", "E"),
    ("ق", "G"),
    ("ك", "K"),
    ("ل", "L"),
    ("م", "Z"),
    ("ن", "N"),
    ("ه", "H"),
    ("و", "U"),
    ("ى", "V"),
]

EG_DOCUMENTED_PAIRS = [
    ("أ", "A"),
    ("ب", "B"),
    ("ج", "G"),
    ("د", "D"),
    ("ر", "R"),
    ("س", "S"),
    ("ص", "C"),
    ("ط", "T"),
    ("ع", "E"),
    ("ف", "F"),
    ("ق", "K"),
    ("ل", "L"),
    ("م", "M"),
    ("ن", "N"),
    ("ه", "H"),
    ("و", "W"),
    ("ي", "Y"),
]


def _render_plate_template(template_src, context=None, *, autoescape=True):
    tpl = Template("{% load rtl_admin %}" + template_src)
    return tpl.render(Context(context or {}, autoescape=autoescape))


# ---------------------------------------------------------------------------
# Public API and letter tables
# ---------------------------------------------------------------------------


def test_public_api_exports():
    for name in ("Plate", "PlateField", "PlateFormField", "normalize_plate", "format_plate"):
        assert hasattr(django_rtl_admin, name)
        assert name in django_rtl_admin.__all__


def test_official_table_sizes_and_bijections():
    assert len(SA_ARABIC_TO_LATIN) == 17
    assert len(SA_LATIN_TO_ARABIC) == 17
    assert list(SA_ARABIC_TO_LATIN.items()) == SA_OFFICIAL_PAIRS
    assert len(EG_ARABIC_TO_LATIN) == 17
    assert len(EG_LATIN_TO_ARABIC) == 17
    assert list(EG_ARABIC_TO_LATIN.items()) == EG_DOCUMENTED_PAIRS


def test_plate_dataclass_is_frozen():
    plate = normalize_plate("ABJ 1234", country="SA")
    with pytest.raises(FrozenInstanceError):
        plate.digits = "9999"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# SA normalization: every letter both ways, variants, digits, order, spacing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("arabic", "latin"), SA_OFFICIAL_PAIRS)
def test_sa_every_letter_arabic_to_latin_and_latin_to_arabic(arabic, latin):
    from_arabic = normalize_plate(f"{arabic} 1234", country="SA")
    from_latin = normalize_plate(f"{latin} 1234", country="SA")
    from_lower = normalize_plate(f"{latin.lower()} 1234", country="SA")

    expected = Plate(
        country="SA",
        letters=arabic,
        latin_letters=latin,
        digits="1234",
        display=f"{arabic} 1234",
    )
    assert from_arabic == expected
    assert from_latin == expected
    assert from_lower == expected


@pytest.mark.parametrize(
    ("raw", "expected_letters", "expected_latin"),
    [
        ("أ ب ح 1234", "ابح", "ABJ"),
        ("إ ب ح 1234", "ابح", "ABJ"),
        ("آ ب ح 1234", "ابح", "ABJ"),
        ("ٱ ب ح 1234", "ابح", "ABJ"),
        ("ي ب ح 1234", "ىبح", "VBJ"),
        ("ی ب ح 1234", "ىبح", "VBJ"),
        ("هـ ب ا 1234", "هبا", "HBA"),
    ],
)
def test_sa_arabic_letter_variants_and_tatweel(raw, expected_letters, expected_latin):
    plate = normalize_plate(raw)
    assert plate.letters == expected_letters
    assert plate.latin_letters == expected_latin
    assert plate.digits == "1234"


@pytest.mark.parametrize(
    ("raw", "expected_digits"),
    [
        ("ابح ٠١٢٣", "0123"),
        ("ابح ٤٥٦٧", "4567"),
        ("ابح ٨٩", "89"),
        ("ابح ۰۱۲۳", "0123"),
        ("ابح ۴۵۶۷", "4567"),
        ("ابح ۸۹", "89"),
        ("ABJ ١2۳4", "1234"),
    ],
)
def test_digit_folding_arabic_indic_and_persian(raw, expected_digits):
    plate = normalize_plate(raw, country="SA")
    assert plate.digits == expected_digits
    assert plate.display == f"ا ب ح {expected_digits}"


@pytest.mark.parametrize(
    "raw",
    [
        "ا ب ح 1234",
        "ابح 1234",
        "ابح1234",
        "1234 ا ب ح",
        "1234ابح",
        "١٢٣٤ - ا ب ح",
        "  ا - ب — ح \u00a0 1234  ",
        "1234\u2212ABJ",
        "ABJ 1234",
        "a b j 1234",
        "1234 abj",
        f"{RLI}ا ب ح{PDI} {LRI}1234{PDI}",
        f"{FSI}ABJ-1234{PDI}",
        "ا\u200fب\u200eح ١٢٣٤",
    ],
)
def test_mixed_order_spacing_dashes_and_bidi_controls(raw):
    plate = normalize_plate(raw, country="SA")
    assert plate == Plate(
        country="SA",
        letters="ابح",
        latin_letters="ABJ",
        digits="1234",
        display="ا ب ح 1234",
    )


@pytest.mark.parametrize(
    ("raw", "expected_letters", "expected_digits"),
    [
        ("ا 1", "ا", "1"),
        ("ا ب 12", "اب", "12"),
        ("ا ب ح 123", "ابح", "123"),
        ("ا ب ح 1234", "ابح", "1234"),
    ],
)
def test_sa_valid_letter_and_digit_lengths(raw, expected_letters, expected_digits):
    plate = normalize_plate(raw, country="SA")
    assert plate.letters == expected_letters
    assert plate.digits == expected_digits


# ---------------------------------------------------------------------------
# EG normalization
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("arabic", "latin"), EG_DOCUMENTED_PAIRS)
def test_eg_every_letter_both_ways(arabic, latin):
    from_arabic = normalize_plate(f"{arabic} 456", country="EG")
    from_latin = normalize_plate(f"{latin} 456", country="EG")

    expected = Plate(
        country="EG",
        letters=arabic,
        latin_letters=latin,
        digits="456",
        display=f"{arabic} 456",
    )
    assert from_arabic == expected
    assert from_latin == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ا ب ج 123", Plate("EG", "أبج", "ABG", "123", "أ ب ج 123")),
        ("إ ب ج ١٢٣٤", Plate("EG", "أبج", "ABG", "1234", "أ ب ج 1234")),
        ("ى ف ق 99", Plate("EG", "يفق", "YFK", "99", "ي ف ق 99")),
        ("7890 م ص ر", Plate("EG", "مصر", "MCR", "7890", "م ص ر 7890")),
        ("123-abg", Plate("EG", "أبج", "ABG", "123", "أ ب ج 123")),
        ("هـ و ي 5", Plate("EG", "هوي", "HWY", "5", "ه و ي 5")),
    ],
)
def test_eg_normalization_and_variants(raw, expected):
    assert normalize_plate(raw, country="EG") == expected
    assert normalize_plate(raw, country=" eg ") == expected


# ---------------------------------------------------------------------------
# Invalid inputs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "country", "match"),
    [
        ("", "SA", "valid vehicle plate"),
        ("   ---  ", "SA", "valid vehicle plate"),
        (None, "SA", "valid vehicle plate"),
        (1234, "SA", "valid vehicle plate"),
        ("ابح 1234!", "SA", "letters, digits, spaces or dashes"),
        ("ابح/1234", "SA", "letters, digits, spaces or dashes"),
        ("ا 1 ب 2", "SA", "two separate groups"),
        ("12 اب 34", "SA", "two separate groups"),
        ("1234", "SA", "1 to 3 letters"),
        ("ابحد 1234", "SA", "1 to 3 letters"),
        ("ABCD 1234", "SA", "1 to 3 letters"),
        ("ابح", "SA", "1 to 4 digits"),
        ("ابح 12345", "SA", "1 to 4 digits"),
        ("A ب 1234", "SA", "Do not mix Arabic and Latin"),
        ("ف 1234", "SA", "not used on SA plates"),
        ("ج 1234", "SA", "not used on SA plates"),
        ("ت 1234", "SA", "not used on SA plates"),
        ("C 1234", "SA", "not used on SA plates"),
        ("F 1234", "SA", "not used on SA plates"),
        ("W 1234", "SA", "not used on SA plates"),
        ("Y 1234", "SA", "not used on SA plates"),
        ("ح 123", "EG", "not used on EG plates"),
        ("ك 123", "EG", "not used on EG plates"),
        ("ث 123", "EG", "not used on EG plates"),
        ("J 123", "EG", "not used on EG plates"),
        ("V 123", "EG", "not used on EG plates"),
        ("X 123", "EG", "not used on EG plates"),
        ("Z 123", "EG", "not used on EG plates"),
        ("ابح 1234", "AE", "SA or EG"),
        ("ابح 1234", "", "SA or EG"),
        ("ابح 1234", None, "SA or EG"),
    ],
)
def test_invalid_plate_raises_value_error(raw, country, match):
    with pytest.raises(ValueError, match=match):
        normalize_plate(raw, country=country)


def test_sa_rejects_every_non_official_latin_letter():
    disallowed = sorted(set("ABCDEFGHIJKLMNOPQRSTUVWXYZ") - set(SA_LATIN_TO_ARABIC))
    for ch in disallowed:
        with pytest.raises(ValueError, match="SA plates"):
            normalize_plate(f"{ch} 123", country="SA")


def test_eg_rejects_every_non_documented_latin_letter():
    disallowed = sorted(set("ABCDEFGHIJKLMNOPQRSTUVWXYZ") - set(EG_LATIN_TO_ARABIC))
    for ch in disallowed:
        with pytest.raises(ValueError, match="EG plates"):
            normalize_plate(f"{ch} 123", country="EG")


# ---------------------------------------------------------------------------
# format_plate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "country", "style", "expected"),
    [
        ("abj1234", "SA", "arabic", "ا ب ح 1234"),
        ("ابح ١٢٣٤", "SA", "latin", "ABJ 1234"),
        ("1234-abj", "SA", "both", "ا ب ح 1234 / ABJ 1234"),
        ("abg 567", "EG", "arabic", "أ ب ج 567"),
        ("أ ب ج ٥٦٧", "EG", "latin", "ABG 567"),
        ("567 أ ب ج", "EG", "both", "أ ب ج 567 / ABG 567"),
    ],
)
def test_format_plate_styles(raw, country, style, expected):
    assert format_plate(raw, country=country, style=style) == expected
    plate = normalize_plate(raw, country=country)
    assert format_plate(plate, country=country, style=style) == expected


def test_format_plate_rejects_invalid_style_or_country():
    with pytest.raises(ValueError, match="Unsupported plate style"):
        format_plate("ABJ 1234", "SA", "compact")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="SA or EG"):
        format_plate("ABJ 1234", "AE", "arabic")


def test_format_plate_revalidates_plate_instance_for_different_country():
    sa_plate = normalize_plate("ابح 1234", country="SA")
    # ح is not in EG's 17-letter set.
    with pytest.raises(ValueError, match="EG plates"):
        format_plate(sa_plate, country="EG", style="arabic")
    shared_sa = normalize_plate("بد 12", country="SA")
    assert format_plate(shared_sa, country="EG", style="latin") == "BD 12"


# ---------------------------------------------------------------------------
# PlateFormField: cleaning, widget attrs, translated errors in ar & en
# ---------------------------------------------------------------------------


def test_plate_form_field_cleans_and_sets_widget_attrs():
    class VehicleForm(forms.Form):
        sa = PlateFormField(country="SA")
        eg = PlateFormField(country="EG", required=False)

    form = VehicleForm({"sa": "1234-abj", "eg": "   "})
    assert form.is_valid()
    assert form.cleaned_data == {"sa": "ا ب ح 1234", "eg": ""}

    html = str(form["sa"])
    assert 'dir="auto"' in html
    assert 'autocomplete="off"' in html
    assert "maxlength=" not in html


def test_plate_form_field_respects_custom_widget_attrs_and_non_string():
    widget = forms.TextInput(attrs={"dir": "ltr", "autocomplete": "on"})
    field = PlateFormField(country="SA", widget=widget, required=False)
    attrs = field.widget_attrs(widget)
    assert "dir" not in attrs
    assert "autocomplete" not in attrs
    assert "maxlength" not in attrs

    assert field.clean(None) == ""
    assert field.clean("") == ""
    with pytest.raises(ValidationError) as exc_info:
        field.clean(12345)
    assert exc_info.value.code == "invalid"


@pytest.mark.parametrize(
    ("raw", "country", "expected_en", "expected_ar"),
    [
        (
            "ابح 1234!",
            "SA",
            "Use only plate letters, digits, spaces or dashes.",
            "استخدم حروف اللوحة والأرقام والمسافات والشرطات فقط.",
        ),
        (
            "ا 1 ب 2",
            "SA",
            "Letters and digits must form two separate groups.",
            "يجب أن تشكّل الحروف والأرقام مجموعتين منفصلتين.",
        ),
        (
            "ابحد 1234",
            "SA",
            "A vehicle plate must contain 1 to 3 letters.",
            "يجب أن تحتوي لوحة المركبة على حرف واحد إلى 3 أحرف.",
        ),
        (
            "ابح 12345",
            "SA",
            "A vehicle plate must contain 1 to 4 digits.",
            "يجب أن تحتوي لوحة المركبة على رقم واحد إلى 4 أرقام.",
        ),
        (
            "A ب 1234",
            "SA",
            "Do not mix Arabic and Latin letters in one plate.",
            "لا تخلط بين الحروف العربية واللاتينية في لوحة واحدة.",
        ),
        (
            "ف 1234",
            "SA",
            "The plate contains a letter not used on SA plates.",
            "تحتوي اللوحة على حرف غير مستخدم في لوحات SA.",
        ),
        (
            "ح 123",
            "EG",
            "The plate contains a letter not used on EG plates.",
            "تحتوي اللوحة على حرف غير مستخدم في لوحات EG.",
        ),
    ],
)
def test_plate_form_field_errors_in_english_and_arabic(raw, country, expected_en, expected_ar):
    field = PlateFormField(country=country)

    with override("en"):
        with pytest.raises(ValidationError) as en_exc:
            field.clean(raw)
        assert en_exc.value.messages == [expected_en]

    with override("ar"):
        with pytest.raises(ValidationError) as ar_exc:
            field.clean(raw)
        assert ar_exc.value.messages == [expected_ar]


def test_plate_form_field_rejects_bad_country():
    with pytest.raises(ValueError, match="SA or EG"):
        PlateFormField(country="AE")


# ---------------------------------------------------------------------------
# PlateField: canonical storage, exact & partial lookups, migrations, forms
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_plate_field_stores_canonical_and_matches_exact_and_contains_lookups():
    sa_from_latin = Vehicle.objects.create(label="Riyadh", plate="1234-abj")
    sa_from_arabic = Vehicle.objects.create(
        label="Jeddah",
        plate="هـ و ى ٩٨٧٦",
        egypt_plate="123-abg",
    )

    sa_from_latin.refresh_from_db()
    sa_from_arabic.refresh_from_db()
    assert sa_from_latin.plate == "ا ب ح 1234"
    assert sa_from_arabic.plate == "ه و ى 9876"
    assert sa_from_arabic.egypt_plate == "أ ب ج 123"

    # Exact lookups from Arabic, Latin, reordered, spaced, Arabic-Indic and Plate object.
    for query in (
        "ا ب ح 1234",
        "ابح1234",
        "أ ب ح ١٢٣٤",
        "ABJ 1234",
        "1234 abj",
        "1234-ABJ",
        normalize_plate("ABJ 1234", country="SA"),
    ):
        assert list(Vehicle.objects.filter(plate=query)) == [sa_from_latin]
        assert list(Vehicle.objects.filter(plate__iexact=query)) == [sa_from_latin]

    assert list(Vehicle.objects.filter(plate__in=["abj 1234", "huv 9876"]).order_by("pk")) == [
        sa_from_latin,
        sa_from_arabic,
    ]

    # Egyptian plate exact lookup from both scripts.
    for eg_query in ("أ ب ج 123", "ابج ١٢٣", "ABG 123", "123-abg"):
        assert list(Vehicle.objects.filter(egypt_plate=eg_query)) == [sa_from_arabic]

    # icontains / contains lookups normalize full plates and letter/digit fragments.
    for fragment in ("ABJ", "ابح", "ا ب ح", "١٢٣٤", "1234", "abj1234", "1234-ابح"):
        assert list(Vehicle.objects.filter(plate__icontains=fragment)) == [sa_from_latin]
        assert list(Vehicle.objects.filter(plate__contains=fragment)) == [sa_from_latin]

    # Unparseable queries pass through safely without raising.
    assert list(Vehicle.objects.filter(plate="not-a-plate!!!")) == []
    assert list(Vehicle.objects.filter(plate__iexact="not-a-plate!!!")) == []
    assert list(Vehicle.objects.filter(plate__icontains="   ")) == []
    assert list(Vehicle.objects.filter(plate__icontains="XYZ!")) == []
    assert list(Vehicle.objects.filter(egypt_plate__isnull=True)) == [sa_from_latin]


@pytest.mark.django_db
def test_plate_field_accepts_plate_instance_and_full_clean():
    plate_obj = normalize_plate("ABJ 4321", country="SA")
    vehicle = Vehicle(label="Dammam", plate=plate_obj, egypt_plate="")
    vehicle.full_clean()
    assert vehicle.plate == "ا ب ح 4321"
    assert vehicle.egypt_plate == ""
    vehicle.save()
    vehicle.refresh_from_db()
    assert vehicle.plate == "ا ب ح 4321"

    bad = Vehicle(label="Bad", plate="ف 1234")
    with pytest.raises(ValidationError) as exc_info:
        bad.full_clean()
    assert "plate" in exc_info.value.message_dict


def test_plate_field_deconstruct_and_formfield():
    default_field = PlateField()
    _, _, args, kwargs = default_field.deconstruct()
    assert args == []
    assert kwargs == {}

    eg_field = PlateField(country="eg", max_length=24, blank=True)
    _, _, _, eg_kwargs = eg_field.deconstruct()
    assert eg_kwargs == {"country": "EG", "max_length": 24, "blank": True}

    serialized, imports = MigrationWriter.serialize(eg_field)
    assert "PlateField(" in serialized
    assert any("django_rtl_admin" in line for line in imports)

    form_field = eg_field.formfield()
    assert isinstance(form_field, PlateFormField)
    assert form_field.country == "EG"

    choices_field = PlateField(choices=[("ا ب ح 1234", "Fleet 1")])
    assert isinstance(choices_field.formfield(), forms.TypedChoiceField)


# ---------------------------------------------------------------------------
# Template filter |plate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("template_src", "value", "expected"),
    [
        (
            "{{ v|plate }}",
            "ABJ 1234",
            '<span class="rtl-admin-plate" dir="rtl" lang="ar">ا ب ح 1234</span>',
        ),
        (
            '{{ v|plate:"SA,arabic" }}',
            "1234-abj",
            '<span class="rtl-admin-plate" dir="rtl" lang="ar">ا ب ح 1234</span>',
        ),
        (
            '{{ v|plate:"latin" }}',
            "ابح ١٢٣٤",
            '<span class="rtl-admin-plate" dir="ltr" lang="en">ABJ 1234</span>',
        ),
        (
            '{{ v|plate:"both" }}',
            "ABJ 1234",
            '<span class="rtl-admin-plate" dir="rtl" lang="ar">'
            '<span dir="rtl" lang="ar">ا ب ح 1234</span> / '
            '<span dir="ltr" lang="en">ABJ 1234</span></span>',
        ),
        (
            '{{ v|plate:"EG" }}',
            "abg 567",
            '<span class="rtl-admin-plate" dir="rtl" lang="ar">أ ب ج 567</span>',
        ),
        (
            '{{ v|plate:"EG,latin" }}',
            "أ ب ج ٥٦٧",
            '<span class="rtl-admin-plate" dir="ltr" lang="en">ABG 567</span>',
        ),
        (
            '{{ v|plate:"EG,both" }}',
            "abg 567",
            '<span class="rtl-admin-plate" dir="rtl" lang="ar">'
            '<span dir="rtl" lang="ar">أ ب ج 567</span> / '
            '<span dir="ltr" lang="en">ABG 567</span></span>',
        ),
        (
            "{{ v|plate }}",
            normalize_plate("abg 567", country="EG"),
            '<span class="rtl-admin-plate" dir="rtl" lang="ar">أ ب ج 567</span>',
        ),
        (
            '{{ v|plate:"SA," }}',
            "ABJ 1234",
            '<span class="rtl-admin-plate" dir="rtl" lang="ar">ا ب ح 1234</span>',
        ),
    ],
)
def test_plate_filter_renders_bidi_safe_span(template_src, value, expected):
    assert _render_plate_template(template_src, {"v": value}) == expected


@pytest.mark.parametrize("value", [None, "", "   "])
def test_plate_filter_none_and_blank(value):
    assert _render_plate_template("{{ v|plate }}", {"v": value}) == ""
    assert _render_plate_template("{{ v|plate }}", {"v": value}, autoescape=False) == ""


@pytest.mark.parametrize(
    ("autoescape", "expected_body"),
    [
        (True, "&lt;b&gt;bad &amp; raw&lt;/b&gt;"),
        (False, "<b>bad & raw</b>"),
    ],
)
def test_plate_filter_autoescape_on_and_off_for_invalid_fallback(autoescape, expected_body):
    rendered = _render_plate_template(
        "{{ v|plate }}",
        {"v": "<b>bad & raw</b>"},
        autoescape=autoescape,
    )
    assert rendered == f'<span class="rtl-admin-plate" dir="auto">{expected_body}</span>'


def test_plate_filter_autoescape_off_tag_and_unknown_option():
    valid = _render_plate_template(
        "{% autoescape off %}{{ v|plate }}{% endautoescape %}",
        {"v": "ABJ 1234"},
    )
    assert valid == '<span class="rtl-admin-plate" dir="rtl" lang="ar">ا ب ح 1234</span>'

    invalid = _render_plate_template(
        "{% autoescape off %}{{ v|plate }}{% endautoescape %}",
        {"v": "<em>x</em>"},
    )
    assert invalid == '<span class="rtl-admin-plate" dir="auto"><em>x</em></span>'

    unknown_opt = _render_plate_template(
        '{{ v|plate:"UNKNOWN" }}',
        {"v": "ABJ 1234"},
    )
    assert unknown_opt == '<span class="rtl-admin-plate" dir="auto">ABJ 1234</span>'


# ---------------------------------------------------------------------------
# System check rtl_admin.E006
# ---------------------------------------------------------------------------


@isolate_apps("tests.testapp")
@pytest.mark.parametrize("country", ["SA", "EG", "sa", " eg "])
def test_plate_field_check_passes_for_supported_countries(country):
    class ValidCar(models.Model):
        plate = PlateField(country=country)

        class Meta:
            app_label = "testapp"

        def __str__(self):
            return self.plate

    assert ValidCar.check() == []


@isolate_apps("tests.testapp")
@pytest.mark.parametrize("bad_country", ["AE", "US", "", 123, None])
def test_plate_field_check_reports_e006_for_unsupported_country(bad_country):
    class InvalidCar(models.Model):
        plate = PlateField(country=bad_country)

        class Meta:
            app_label = "testapp"

        def __str__(self):
            return self.plate

    issues = InvalidCar.check()
    assert len(issues) == 1
    issue = issues[0]
    assert isinstance(issue, Error)
    assert issue.id == "rtl_admin.E006"
    assert issue.obj is InvalidCar._meta.get_field("plate")
    assert "SA" in issue.msg and "EG" in issue.msg

    # Django's global run_checks() also surfaces the model's field check.
    global_issues = [
        e for e in run_checks(app_configs=[InvalidCar._meta.app_config]) if e.id == "rtl_admin.E006"
    ]
    assert any(e.obj is InvalidCar._meta.get_field("plate") for e in global_issues)
