"""Template filter and tag registration and rendering."""

import datetime
import decimal

import pytest
from django.template import Context, Template, engines
from django.template.library import InvalidTemplateLibrary
from django.test import override_settings
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.utils.translation import override as override_language

from django_rtl_admin import formatting
from django_rtl_admin.bidi import FSI, LRI, PDI, RLI
from django_rtl_admin.formatting import DIGITS
from django_rtl_admin.templatetags import rtl_admin as tags

ARABIC = "مرحبا"

EXPECTED_FILTERS = {
    "add_business_days",
    "bidi_isolate",
    "bidi_runs",
    "bidi_strip",
    "bidi_dir",
    "bidi_truncatechars",
    "bidi_truncatewords",
    "safe_filename",
    "display_filename",
    "l10n_number",
    "l10n_currency",
    "l10n_percent",
    "l10n_timedelta",
    "l10n_timesince",
    "l10n_filesize",
    "l10n_date",
    "l10n_datetime",
    "l10n_time",
    "local_digits",
    "iban_display",
    "phone_display",
    "ordinal_ar",
    "ordinal_short",
    "arabic_words",
    "amount_in_words",
    "rtl_admin_accessible_viewport",
    "rtl_admin_result_object",
    "rtl_admin_action_label",
}

EXPECTED_TAGS = {
    "rtl_admin_direction",
    "rtl_admin_body_class",
    "rtl_admin_site_name_tag",
    "rtl_admin_styles",
    "rtl_admin_print_styles",
    "rtl_admin_scripts",
    "rtl_admin_calendar_week",
    "rtl_admin_language_switcher",
    "rtl_admin_language_links",
    "rtl_admin_isolated_join",
}


def render(template, **context):
    return Template("{% load rtl_admin %}" + template).render(Context(context))


def test_the_library_is_loadable_by_name():
    engine = engines["django"]
    try:
        library = engine.engine.template_libraries["rtl_admin"]
    except KeyError:  # pragma: no cover - only if discovery breaks
        raise AssertionError("rtl_admin template library is not discoverable") from None
    assert library is not None


def test_every_documented_filter_is_registered():
    assert EXPECTED_FILTERS <= set(tags.register.filters)


def test_every_documented_tag_is_registered():
    assert EXPECTED_TAGS <= set(tags.register.tags)


def test_loading_the_library_does_not_raise():
    try:
        Template("{% load rtl_admin %}")
    except InvalidTemplateLibrary as exc:  # pragma: no cover
        raise AssertionError(str(exc)) from exc


# -- bidi filters ----------------------------------------------------------


def test_bidi_isolate_filter_wraps_the_value():
    assert render("{{ v|bidi_isolate }}", v="abc") == FSI + "abc" + PDI


def test_bidi_isolate_filter_takes_a_direction():
    assert render('{{ v|bidi_isolate:"ltr" }}', v="abc") == LRI + "abc" + PDI
    assert render('{{ v|bidi_isolate:"rtl" }}', v="abc") == RLI + "abc" + PDI


def test_bidi_isolate_filter_escapes_html():
    output = render("{{ v|bidi_isolate }}", v="<script>x</script>")
    assert "<script>" not in output
    assert "&lt;script&gt;" in output


def test_bidi_isolate_filter_does_not_double_escape():
    output = render("{{ v|bidi_isolate }}", v="a & b")
    assert output.count("&amp;") == 1


def test_bidi_isolate_filter_respects_autoescape_off():
    output = render("{% autoescape off %}{{ v|bidi_isolate }}{% endautoescape %}", v="<b>")
    assert output == FSI + "<b>" + PDI


def test_bidi_runs_filter():
    output = render('{{ v|bidi_runs:"rtl" }}', v=f"{ARABIC} v1.0")
    assert LRI + "v1.0" + PDI in output


def test_bidi_runs_filter_escapes_html():
    output = render('{{ v|bidi_runs:"rtl" }}', v="<b>x</b>")
    assert "<b>" not in output


def test_bidi_strip_filter():
    assert render("{{ v|bidi_strip }}", v=FSI + "abc" + PDI) == "abc"
    assert render("{{ v|bidi_strip }}", v="\u061c\u202ea\u202cb\u202dc") == "abc"
    assert render("{{ v|bidi_isolate }}", v="a\u2069b\u202ec") == FSI + "abc" + PDI


@pytest.mark.parametrize(("value", "expected"), [("abc", "ltr"), (ARABIC, "rtl"), ("", "ltr")])
def test_bidi_dir_filter(value, expected):
    assert render("{{ v|bidi_dir }}", v=value) == expected


# -- filename filters ------------------------------------------------------


@pytest.mark.parametrize("as_text", [str, mark_safe])
def test_filename_filters_treat_filenames_as_text(as_text):
    name = as_text(r"a\b/" + "<مسودة>&x\u202e.pdf")
    assert render("{{ v|display_filename }}", v=name) == FSI + "&lt;مسودة&gt;&amp;x" + PDI + ".pdf"
    assert render("{{ v|safe_filename }}", v=name) == "_مسودة_&amp;x.pdf"
    raw = render("{% autoescape off %}{{ v|display_filename }}{% endautoescape %}", v=name)
    assert raw == FSI + "<مسودة>&x" + PDI + ".pdf"


@pytest.mark.parametrize("value", [None, ""])
def test_filename_filters_render_missing_values_as_empty(value):
    assert render("{{ v|safe_filename }}{{ v|display_filename }}", v=value) == ""


def test_safe_filename_filter_uses_default_limits_when_omitted():
    assert render("{{ v|safe_filename }}", v="م" * 150 + ".pdf") == "م" * 96 + ".pdf"
    assert render("{{ v|safe_filename }}", v="📸" * 110 + ".png") == "📸" * 62 + ".png"


def test_safe_filename_filter_accepts_a_character_limit_and_keeps_the_default_byte_limit():
    assert render("{{ v|safe_filename:6 }}", v="فاتورة.pdf") == "فا.pdf"
    assert render('{{ v|safe_filename:"300" }}', v="م" * 150 + ".pdf") == "م" * 125 + ".pdf"


@pytest.mark.parametrize(("limits", "expected"), [("6,40", "فا.pdf"), ("20, 10", "فات.pdf")])
def test_safe_filename_filter_applies_both_limits(limits, expected):
    assert render("{{ v|safe_filename:limits }}", v="فاتورة.pdf", limits=limits) == expected


@pytest.mark.parametrize(
    "limits", [None, True, 1.5, "", "bad", "-1", "0", "8,0", "8,", ",8", "8,8,8"]
)
def test_safe_filename_filter_renders_invalid_limits_as_empty(limits):
    assert render("{{ v|safe_filename:limits }}", v="a", limits=limits) == ""


def test_safe_filename_filter_renders_empty_if_a_suffix_cannot_fit():
    assert render('{{ v|safe_filename:"10,4" }}', v="x.pdf") == ""
    assert render("{{ v|safe_filename }}", v="x." + "p" * 100) == ""


# -- l10n filters ----------------------------------------------------------


def test_l10n_number_filter_uses_the_active_locale():
    with override_language("ar-eg"):
        output = render("{{ v|l10n_number }}", v=1234)
    assert any(char in output for char in DIGITS["arab"])


def test_l10n_number_filter_accepts_decimal_positions():
    with override_language("en"):
        assert render('{{ v|l10n_number:"2" }}', v=2.5) == "2.50"


def test_l10n_currency_filter():
    with override_language("en"):
        output = render('{{ v|l10n_currency:"USD" }}', v=10)
    assert "10" in output


def test_l10n_date_filter():
    with override_language("en"):
        output = render("{{ v|l10n_date }}", v=datetime.date(2024, 3, 5))
    assert "2024" in output


def test_l10n_datetime_and_time_filters():
    value = datetime.datetime(2024, 3, 5, 14, 30)
    with override_language("en"):
        assert "2024" in render("{{ v|l10n_datetime }}", v=value)
        assert render("{{ v|l10n_time }}", v=value.time()) != ""


@override_settings(RTL_ADMIN={"USE_BABEL": False})
@pytest.mark.parametrize(
    ("language", "style", "date", "time", "custom_time"),
    [
        ("ar-eg", "medium", "٥ مارس، ٢٠٢٤", "٢:٣٠ م", "١٤:٣٠:٠٩"),
        ("ar-eg", "short", "٠٥\u200f/٠٣\u200f/٢٠٢٤", "٢:٣٠ م", "١٤:٣٠:٠٩"),
        ("ur", "medium", "5 مارچ، 2024", "2:30 شام", "14:30:09"),
        ("ur", "short", "5/3/24", "2:30 شام", "14:30:09"),
    ],
)
def test_date_and_time_filters_without_babel(language, style, date, time, custom_time):
    value = datetime.datetime(2024, 3, 5, 14, 30, 9)
    with override_language(language):
        assert render("{{ v|l10n_date:style }}", v=value.date(), style=style) == date
        assert render("{{ v|l10n_datetime:style }}", v=value, style=style) == f"{date} {time}"
        assert render("{{ v|l10n_time:style }}", v=value.time(), style=style) == time
        assert render('{{ v|l10n_time:"H:i:s" }}', v=value.time()) == custom_time


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("language", ["en", "ar-eg"])
@pytest.mark.parametrize(
    ("filter_name", "value"),
    [
        ("l10n_number", "1234.5"),
        ("l10n_currency", "349.90"),
        ("l10n_percent", "0.256"),
    ],
)
def test_numeric_filters_accept_numeric_strings(
    monkeypatch, use_babel, language, filter_name, value
):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        output = render("{{ v|" + filter_name + " }}", v=value)
    assert output
    assert output != value


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("language", ["en", "ar-eg"])
@pytest.mark.parametrize(
    ("filter_name", "value", "normalized"),
    [
        ("l10n_number", "1e3", decimal.Decimal("1e3")),
        ("l10n_number", " 1234.5 ", decimal.Decimal("1234.5")),
        ("l10n_number", "-2.5E-2", decimal.Decimal("-2.5E-2")),
        ("l10n_currency", "1e3", decimal.Decimal("1e3")),
        ("l10n_currency", " 1234.5 ", decimal.Decimal("1234.5")),
        ("l10n_currency", "-2.5E-2", decimal.Decimal("-2.5E-2")),
    ],
)
def test_numeric_filters_normalize_numeric_strings(
    monkeypatch, use_babel, language, filter_name, value, normalized
):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        output = render("{{ v|" + filter_name + " }}", v=value)
        expected = render("{{ v|" + filter_name + " }}", v=normalized)
    assert output == expected


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("language", ["en", "ar-eg"])
@pytest.mark.parametrize("value", ["REF-2024", "1,234", "12abc"])
def test_l10n_number_returns_non_numeric_strings_unchanged(monkeypatch, use_babel, language, value):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        assert render("{{ v|l10n_number }}", v=value) == value


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("language", ["en", "ar-eg"])
@pytest.mark.parametrize("filter_name", ["l10n_number", "l10n_currency", "l10n_percent"])
@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        decimal.Decimal("NaN"),
        decimal.Decimal("Infinity"),
        "NaN",
        "Infinity",
        "-Infinity",
    ],
)
def test_numeric_filters_stringify_non_finite_values(
    monkeypatch, use_babel, language, filter_name, value
):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        assert render("{{ v|" + filter_name + " }}", v=value) == str(value)


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("language", ["en", "ar-eg"])
@pytest.mark.parametrize(
    "filter_name", ["l10n_number", "l10n_currency", "l10n_percent", "local_digits"]
)
def test_filters_return_non_numeric_values_unchanged(monkeypatch, use_babel, language, filter_name):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        assert render("{{ v|" + filter_name + " }}", v="abc") == "abc"


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("language", ["en", "ar-eg"])
def test_l10n_number_ignores_an_invalid_decimal_position_argument(monkeypatch, use_babel, language):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        default = render("{{ v|l10n_number }}", v=1234.5)
        invalid_argument = render('{{ v|l10n_number:"x" }}', v=1234.5)
    assert invalid_argument == default


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("language", ["en", "ar-eg"])
@pytest.mark.parametrize("filter_name", ["l10n_date", "l10n_datetime", "l10n_time"])
@pytest.mark.parametrize("value", ["abc", 1234567])
def test_date_and_time_filters_return_empty_for_invalid_values(
    monkeypatch, use_babel, language, filter_name, value
):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        assert render("{{ v|" + filter_name + " }}", v=value) == ""


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize(("language", "expected"), [("en", "REF-2024"), ("ar-eg", "REF-٢٠٢٤")])
def test_local_digits_accepts_strings_on_both_backends(monkeypatch, use_babel, language, expected):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        assert render("{{ v|local_digits }}", v="REF-2024") == expected


def test_l10n_datetime_and_time_filters_declare_expects_localtime():
    assert getattr(tags.register.filters["l10n_datetime"], "expects_localtime", False) is True
    assert getattr(tags.register.filters["l10n_time"], "expects_localtime", False) is True
    assert getattr(tags.register.filters["l10n_date"], "expects_localtime", False) is False


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize(
    ("language", "expected_day", "expected_time", "utc_time"),
    [
        ("en", "6", "12:30", "10:30"),
        ("ar-eg", "٦", "١٢:٣٠", "١٠:٣٠"),
    ],
)
def test_l10n_datetime_and_time_filters_respect_time_zone_and_timezone_override(
    monkeypatch, use_babel, language, expected_day, expected_time, utc_time
):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    value = datetime.datetime(2024, 3, 5, 22, 30, tzinfo=datetime.timezone.utc)
    with override_settings(USE_TZ=True, TIME_ZONE="Africa/Cairo"), override_language(language):
        dt_from_setting = render("{{ v|l10n_datetime }}", v=value)
        time_from_setting = render("{{ v|l10n_time }}", v=value)
    with timezone.override("Africa/Cairo"), override_language(language):
        dt_from_override = render("{{ v|l10n_datetime }}", v=value)
        time_from_override = render("{{ v|l10n_time }}", v=value)
    for dt_output in (dt_from_setting, dt_from_override):
        assert expected_day in dt_output
        assert expected_time in dt_output
        assert utc_time not in dt_output
    for time_output in (time_from_setting, time_from_override):
        assert expected_time in time_output
        assert utc_time not in time_output


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize(
    ("language", "expected_day", "expected_time", "cairo_time"),
    [
        ("en", "5", "10:30", "12:30"),
        ("ar-eg", "٥", "١٠:٣٠", "١٢:٣٠"),
    ],
)
def test_l10n_datetime_and_time_filters_respect_localtime_off_and_use_tz_false(
    monkeypatch, use_babel, language, expected_day, expected_time, cairo_time
):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    value = datetime.datetime(2024, 3, 5, 22, 30, tzinfo=datetime.timezone.utc)
    with (
        override_settings(USE_TZ=True, TIME_ZONE="Africa/Cairo"),
        override_language(language),
    ):
        dt_localtime_off = render(
            "{% load tz %}{% localtime off %}{{ v|l10n_datetime }}{% endlocaltime %}",
            v=value,
        )
        time_localtime_off = render(
            "{% load tz %}{% localtime off %}{{ v|l10n_time }}{% endlocaltime %}",
            v=value,
        )
    with (
        override_settings(USE_TZ=False, TIME_ZONE="Africa/Cairo"),
        override_language(language),
    ):
        dt_use_tz_false = render("{{ v|l10n_datetime }}", v=value)
        time_use_tz_false = render("{{ v|l10n_time }}", v=value)
    for dt_output in (dt_localtime_off, dt_use_tz_false):
        assert expected_day in dt_output
        assert expected_time in dt_output
        assert cairo_time not in dt_output
    for time_output in (time_localtime_off, time_use_tz_false):
        assert expected_time in time_output
        assert cairo_time not in time_output


@pytest.mark.parametrize("use_babel", [True, False])
def test_l10n_filters_leave_naive_values_and_plain_dates_untouched(monkeypatch, use_babel):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    naive_dt = datetime.datetime(2024, 3, 5, 22, 30)
    naive_time = datetime.time(22, 30)
    plain_date = datetime.date(2024, 3, 5)
    with (
        override_settings(USE_TZ=True, TIME_ZONE="Africa/Cairo"),
        timezone.override("Africa/Cairo"),
        override_language("en"),
    ):
        assert "5" in render("{{ v|l10n_datetime }}", v=naive_dt)
        assert "10:30" in render("{{ v|l10n_datetime }}", v=naive_dt)
        assert "10:30" in render("{{ v|l10n_time }}", v=naive_time)
        assert "5" in render("{{ v|l10n_date }}", v=plain_date)


def test_local_digits_filter():
    with override_language("ar-eg"):
        assert render("{{ v|local_digits }}", v="REF-2024") == "REF-٢٠٢٤"
    assert render("{{ v|local_digits }}", v=None) == ""


def test_iban_display_filter():
    from tests.iban_samples import synthetic_iban

    compact = synthetic_iban("SA")
    grouped = " ".join(compact[i : i + 4] for i in range(0, len(compact), 4))
    assert render("{{ v|iban_display }}", v=compact.lower()) == f"{LRI}{grouped}{PDI}"
    assert render("{{ v|iban_display }}", v=None) == ""
    assert render("{{ v|iban_display }}", v="") == ""


def test_accessible_viewport_filter_allows_zoom_without_changing_other_markup():
    html = '<meta name="viewport" content="user-scalable=no, width=device-width, initial-scale=1.0, maximum-scale=1.0"><link rel="stylesheet" href="responsive.css">'
    output = tags.rtl_admin_accessible_viewport(html)
    assert 'content="width=device-width, initial-scale=1.0"' in output
    assert "user-scalable" not in output
    assert '<link rel="stylesheet" href="responsive.css">' in output
    assert tags.rtl_admin_accessible_viewport(output) == output


def test_result_object_filter_selects_the_current_changelist_object():
    objects = ["first", "second"]
    assert tags.rtl_admin_result_object(objects, 1) == "second"


def test_action_label_filter_names_stock_checkboxes_and_escapes_object_text():
    cell = '<td class="action-checkbox"><input type="checkbox" name="_selected_action" value="1" class="action-select"></td>'
    with override_language("en"):
        output = tags.rtl_admin_action_label(mark_safe(cell), "<script>")
    assert 'aria-label="Select this object for an action - &lt;script&gt;"' in output
    assert tags.rtl_admin_action_label(output, "unused") == output
    assert tags.rtl_admin_action_label("<td>Title</td>", "unused") == "<td>Title</td>"


# -- Arabic wording filters ------------------------------------------------


@pytest.mark.parametrize("language", ["en", "ar-eg"])
def test_words_filters_render_invoices_regardless_of_active_language(language):
    with override_language(language):
        assert (
            render(
                '{{ count|arabic_words:"feminine" }} | {{ total|amount_in_words:"SAR" }}',
                count="۳",
                total="٢٫٠٥",
            )
            == "ثلاث | ريالان اثنان وخمس هللات فقط"
        )
        assert render("{{ 3|arabic_words }} | {{ total|amount_in_words }}", total=1) == (
            "ثلاثة | ريال واحد فقط"
        )


@pytest.mark.parametrize("value", [None, True, "<b>1</b>", "1.2.3", "1e100000"])
def test_words_filters_render_invalid_input_as_empty(value):
    assert render('{{ v|arabic_words }}{{ v|amount_in_words:"SAR" }}', v=value) == ""


def test_words_filters_render_invalid_arguments_as_empty():
    assert render('{{ 1|arabic_words:"invalid" }}{{ 1|amount_in_words:"EUR" }}') == ""
    assert render('{{ "1.5"|arabic_words }}') == ""


# -- tags ------------------------------------------------------------------


def test_direction_tag():
    with override_language("ar"):
        assert render("{% rtl_admin_direction %}") == "rtl"
    with override_language("en"):
        assert render("{% rtl_admin_direction %}") == "ltr"


def test_body_class_tag():
    with override_language("ar"):
        classes = render("{% rtl_admin_body_class %}").split()
    assert "rtl-admin" in classes
    assert "rtl-admin--rtl" in classes
    assert "rtl-admin--isolate-cells" in classes
    assert "rtl-admin--plaintext-fields" in classes


@pytest.mark.parametrize(
    ("version", "pre_6_0", "pre_6_1"),
    [
        ((4, 2, 0, "final", 0), True, True),
        ((5, 2, 0, "final", 0), True, True),
        ((6, 0, 0, "alpha", 1), False, True),
        ((6, 0, 0, "final", 0), False, True),
        ((6, 1, 0, "alpha", 1), False, False),
        ((6, 1, 0, "final", 0), False, False),
        ((7, 0, 0, "final", 0), False, False),
    ],
)
@pytest.mark.parametrize(("language", "direction"), [("en", "ltr"), ("ar-eg", "rtl")])
@pytest.mark.parametrize("isolate_cells", [True, False])
@pytest.mark.parametrize("plaintext_fields", [True, False])
def test_body_class_tag_gates_legacy_layouts_by_django_version(
    monkeypatch, version, pre_6_0, pre_6_1, language, direction, isolate_cells, plaintext_fields
):
    monkeypatch.setattr(tags.django, "VERSION", version)
    with (
        override_language(language),
        override_settings(
            RTL_ADMIN={
                "ISOLATE_TABLE_CELLS": isolate_cells,
                "PLAINTEXT_FORM_FIELDS": plaintext_fields,
            }
        ),
    ):
        classes = render("{% rtl_admin_body_class %}").split()
    assert "rtl-admin" in classes
    assert f"rtl-admin--{direction}" in classes
    assert ("rtl-admin--pre-6-0" in classes) is pre_6_0
    assert ("rtl-admin--pre-6-1" in classes) is pre_6_1
    assert ("rtl-admin--isolate-cells" in classes) is isolate_cells
    assert ("rtl-admin--plaintext-fields" in classes) is plaintext_fields


@override_settings(RTL_ADMIN={"ISOLATE_TABLE_CELLS": False, "PLAINTEXT_FORM_FIELDS": False})
def test_body_class_tag_drops_disabled_features():
    classes = render("{% rtl_admin_body_class %}").split()
    assert "rtl-admin--isolate-cells" not in classes
    assert "rtl-admin--plaintext-fields" not in classes


def test_styles_tag_links_the_stylesheet():
    output = render("{% rtl_admin_styles %}")
    assert "django_rtl_admin/css/rtl-admin.css" in output
    assert output.startswith("<link")


@override_settings(RTL_ADMIN={"ENABLE_CSS": False})
def test_styles_tag_can_be_turned_off():
    assert render("{% rtl_admin_styles %}") == ""


STYLE_OPEN = "<style>:root { --rtl-admin-font-stack: "
STYLE_CLOSE = "; }</style>"


@override_settings(RTL_ADMIN={"FONT_STACK": '"Noto Naskh Arabic", serif'})
def test_font_stack_setting_is_emitted_as_a_custom_property():
    output = render("{% rtl_admin_styles %}")
    assert output == (
        '<link rel="stylesheet" href="/static/django_rtl_admin/css/rtl-admin.css">'
        + STYLE_OPEN
        + '"Noto Naskh Arabic", serif'
        + STYLE_CLOSE
    )
    assert "&quot;" not in output


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('"Noto Naskh Arabic", serif', '"Noto Naskh Arabic", serif'),
        ("'Noto Naskh Arabic', serif", '"Noto Naskh Arabic", serif'),
        ("Noto  Naskh   Arabic, Tahoma, sans-serif", '"Noto Naskh Arabic", "Tahoma", sans-serif'),
        (
            ("Noto Naskh Arabic", "Tahoma", "sans-serif"),
            '"Noto Naskh Arabic", "Tahoma", sans-serif',
        ),
        (
            ["'Vazirmatn'", '"Noto Sans Arabic"', "system-ui"],
            '"Vazirmatn", "Noto Sans Arabic", system-ui',
        ),
        (("Noto Naskh Arabic, Tahoma",), '"Noto Naskh Arabic, Tahoma"'),
        (
            ("Rtl 'Admin' \"Test\"", "C:\\Fonts", " ", "serif"),
            '"Rtl \'Admin\' \\"Test\\"", "C:\\\\Fonts", serif',
        ),
        (('"Half quoted', "'serif'"), '"\\"Half quoted", "serif"'),
        ("-apple-system, BlinkMacSystemFont, Serif", "-apple-system, BlinkMacSystemFont, Serif"),
        ('"serif", ui-monospace', '"serif", ui-monospace'),
        ('"Font \\"Quoted\\" Name", "Back\\\\slash"', '"Font \\"Quoted\\" Name", "Back\\\\slash"'),
        ("'It\"s', 'A\\'B'", '"It\\"s", "A\'B"'),
        ('"\\41 rial"', '"Arial"'),
        ('"Noto, Comma", serif', '"Noto, Comma", serif'),
        ("Tahoma, , serif,", '"Tahoma", serif'),
        ("Vazirmatn & Co", '"Vazirmatn & Co"'),
        ('"", serif', "serif"),
    ],
)
def test_font_stack_is_serialized_as_css(value, expected):
    assert tags.css_font_stack(value) == expected
    with override_settings(RTL_ADMIN={"FONT_STACK": value}):
        output = render("{% rtl_admin_styles %}")
    assert output.endswith(STYLE_OPEN + expected + STYLE_CLOSE)


@pytest.mark.parametrize("value", [None, "", (), [], " , "])
def test_empty_font_stacks_emit_no_override(value, caplog):
    with override_settings(RTL_ADMIN={"FONT_STACK": value}):
        output = render("{% rtl_admin_styles %}")
    assert "<style" not in output
    assert caplog.records == []


@pytest.mark.parametrize(
    "value",
    [
        "Arial</style><script>alert(1)</script>",
        '"Arial</style>", serif',
        '"Arial; } body { color: red", serif',
        "Arial } body { color: red",
        '"Arial>", serif',
        ("Tahoma", "Evil;"),
        '"Line\nbreak", serif',
        '"Unterminated, serif',
        '"Quoted" trailing, serif',
        "Ari'al, serif",
        "Back\\slash",
        42,
        ("Tahoma", 1),
        b"Tahoma",
    ],
)
def test_unsafe_or_malformed_font_stacks_are_skipped_with_a_warning(value, caplog):
    with caplog.at_level("WARNING", logger="django_rtl_admin"):
        assert tags.css_font_stack(value) == ""
        with override_settings(RTL_ADMIN={"FONT_STACK": value}):
            output = render("{% rtl_admin_styles %}")
    assert output.startswith("<link")
    assert "<style" not in output
    assert "</style" not in output.split(">", 1)[1]
    warnings = [r for r in caplog.records if r.name == "django_rtl_admin"]
    assert len(warnings) == 2
    assert all(r.levelname == "WARNING" for r in warnings)
    assert "FONT_STACK" in warnings[0].getMessage()


@override_settings(RTL_ADMIN={"FONT_STACK": '"Noto Naskh Arabic", serif'})
def test_font_stack_style_carries_the_csp_nonce():
    output = render("{% rtl_admin_styles %}", csp_nonce="abc")
    assert output.endswith(
        '<style nonce="abc">:root { --rtl-admin-font-stack: "Noto Naskh Arabic", serif; }</style>'
    )


def test_print_styles_tag_links_the_print_stylesheet():
    output = render("{% rtl_admin_print_styles %}")
    assert output == (
        '<link rel="stylesheet" media="print" href="/static/django_rtl_admin/css/print.css">'
    )


@override_settings(RTL_ADMIN={"PRINT_STYLES": False})
def test_print_styles_tag_can_be_turned_off():
    assert render("{% rtl_admin_print_styles %}") == ""


def test_print_styles_tag_carries_csp_nonce():
    output = render("{% rtl_admin_print_styles %}", csp_nonce="abc123")
    assert output == (
        '<link rel="stylesheet" media="print" href="/static/django_rtl_admin/css/print.css"'
        ' nonce="abc123">'
    )


def test_scripts_tag():
    assert "language_switcher.js" in render("{% rtl_admin_scripts %}")


@override_settings(RTL_ADMIN={"LANGUAGE_SWITCHER": False})
def test_scripts_tag_is_silent_when_the_switcher_is_off():
    assert render("{% rtl_admin_scripts %}") == ""


def test_calendar_week_tag_renders_locale_defaults_and_csp_nonce():
    with override_language("en"):
        en_html = render("{% rtl_admin_calendar_week %}")
    assert en_html == (
        '<script id="rtl-admin-calendar-week"'
        ' src="/static/django_rtl_admin/js/calendar-week.js"'
        ' data-first-day-of-week="0" data-weekend-days="6,0" defer></script>'
    )
    with override_language("ar"):
        ar_html = render("{% rtl_admin_calendar_week %}", csp_nonce="nonce-42")
    assert ar_html == (
        '<script id="rtl-admin-calendar-week"'
        ' src="/static/django_rtl_admin/js/calendar-week.js"'
        ' data-first-day-of-week="6" data-weekend-days="5,6" defer nonce="nonce-42"></script>'
    )


def test_site_name_tag_matches_the_running_django():
    import django

    expected = "h1" if django.VERSION < (5, 0) else "div"
    assert render("{% rtl_admin_site_name_tag %}") == expected


def test_isolated_join_tag():
    output = render("{% rtl_admin_isolated_join values %}", values=["a", "<b>"])
    assert output == f"{FSI}a{PDI}, {FSI}&lt;b&gt;{PDI}"
    assert render("{% rtl_admin_isolated_join values %}", values=[]) == ""


def test_styles_and_scripts_carry_a_csp_nonce_when_one_is_available():
    # Django 6.0's CSP support puts a `csp_nonce` in the template context.
    context = Context({"csp_nonce": "abc123"})
    styles = Template("{% load rtl_admin %}{% rtl_admin_styles %}").render(context)
    scripts = Template("{% load rtl_admin %}{% rtl_admin_scripts %}").render(context)
    assert 'nonce="abc123"' in styles
    assert 'nonce="abc123"' in scripts


def test_styles_carry_no_nonce_attribute_without_csp():
    assert "nonce" not in render("{% rtl_admin_styles %}")
    assert "nonce" not in render("{% rtl_admin_scripts %}")


# -- duration, relative time and file size filters ------------------------


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize(
    ("language", "digits"),
    [
        ("en", "0123456789"),
        ("ar", "0123456789"),
        ("ar-eg", DIGITS["arab"]),
        ("fa", DIGITS["arabext"]),
    ],
)
def test_l10n_timedelta_and_filesize_filters_use_locale_digits(
    monkeypatch, use_babel, language, digits
):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language(language):
        duration = render("{{ v|l10n_timedelta }}", v=45)
        size = render("{{ v|l10n_filesize }}", v=1500)
    for output in (duration, size):
        assert any(char in output for char in digits)
        if digits != "0123456789":
            assert all(char not in output for char in "0123456789")


@pytest.mark.parametrize("use_babel", [True, False])
def test_l10n_timesince_filter_has_past_and_future_wording(monkeypatch, use_babel):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    now = timezone.now()
    with override_settings(USE_TZ=True, TIME_ZONE="Africa/Cairo"), override_language("en"):
        past = render("{{ v|l10n_timesince }}", v=now - datetime.timedelta(days=2))
        future = render("{{ v|l10n_timesince }}", v=now + datetime.timedelta(days=2))
    assert "2 days" in past
    assert "2 days" in future
    assert past != future


@pytest.mark.parametrize("use_babel", [True, False])
def test_l10n_timesince_filter_accepts_dates(monkeypatch, use_babel):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_settings(USE_TZ=True), override_language("en"):
        past = render("{{ v|l10n_timesince }}", v=timezone.localdate() - datetime.timedelta(days=1))
        future = render(
            "{{ v|l10n_timesince }}", v=timezone.localdate() + datetime.timedelta(days=1)
        )
    assert "1 day" in past
    assert "1 day" in future
    assert past != future


def test_l10n_filesize_filter_accepts_a_binary_argument():
    with override_language("en"):
        assert render('{{ v|l10n_filesize:"binary" }}', v=1000).startswith("1000")
        assert render("{{ v|l10n_filesize }}", v=1000).startswith("1")


@pytest.mark.parametrize(
    ("argument", "binary"),
    [
        (True, True),
        ("1", True),
        ("true", True),
        ("TRUE", True),
        ("yes", True),
        ("binary", True),
        ("Binary", True),
        ("false", False),
        ("FALSE", False),
        ("0", False),
        ("no", False),
        (1, False),
        (0, False),
    ],
)
def test_l10n_filesize_only_treats_documented_arguments_as_binary(argument, binary):
    with override_language("en"):
        output = render("{{ v|l10n_filesize:argument }}", v=1000, argument=argument)
    assert output.startswith("1000" if binary else "1")


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize(
    ("filter_name", "value", "expected"),
    [
        ("l10n_timedelta", "abc", "abc"),
        ("l10n_timedelta", [], "[]"),
        ("l10n_filesize", "abc", "abc"),
        ("l10n_filesize", [], "[]"),
        ("l10n_timesince", "abc", ""),
        ("l10n_timesince", 1234, ""),
    ],
)
def test_new_l10n_filters_fail_silently(monkeypatch, use_babel, filter_name, value, expected):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language("en"):
        assert render("{{ v|" + filter_name + " }}", v=value) == expected


@pytest.mark.parametrize("filter_name", ["l10n_timedelta", "l10n_timesince", "l10n_filesize"])
def test_new_l10n_filters_render_none_as_empty(filter_name):
    assert render("{{ v|" + filter_name + " }}", v=None) == ""


@pytest.mark.parametrize("use_babel", [True, False])
@pytest.mark.parametrize("filter_name", ["l10n_timedelta", "l10n_filesize"])
def test_new_l10n_filters_escape_passthrough_values(monkeypatch, use_babel, filter_name):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    payload = "<script>alert(1)</script>"
    with override_language("ar-eg"):
        output = render("{{ v|" + filter_name + " }}", v=payload)
        raw = render(
            "{% autoescape off %}{{ v|" + filter_name + " }}{% endautoescape %}",
            v=payload,
        )
    assert output == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert raw == payload


@pytest.mark.parametrize("use_babel", [True, False])
def test_l10n_timesince_filter_ignores_junk(monkeypatch, use_babel):
    if not use_babel:
        monkeypatch.setattr(formatting, "HAS_BABEL", False)
    with override_language("ar-eg"):
        assert render("{{ v|l10n_timesince }}", v="<script>alert(1)</script>") == ""


def test_l10n_timesince_filter_declares_expects_localtime():
    assert getattr(tags.register.filters["l10n_timesince"], "expects_localtime", False) is True
