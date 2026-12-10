"""Render the reading-time column and read-only row through actual admin views."""

import re

import pytest
from django.apps import apps
from django.contrib import admin
from django.core.checks import Error, run_checks
from django.test import RequestFactory
from django.urls import reverse
from django.utils.translation import override

from django_rtl_admin import ReadingTimeAdminMixin
from django_rtl_admin.readtime import check_reading_time_admin

from .testapp.models import Thing
from .testapp.readtime_urls import ReadingTimeThingAdmin, site

pytestmark = pytest.mark.urls("tests.testapp.readtime_urls")
DISPLAY = "reading_time_display"


def get_reading_time_row(response):
    admin_form = response.context["adminform"]
    [row] = [
        field
        for fieldset in admin_form
        for line in fieldset
        for field in line
        if field.is_readonly and field.field["name"] == DISPLAY
    ]
    assert DISPLAY not in admin_form.form.fields
    return row


@pytest.mark.parametrize(
    ("language", "heading", "label"),
    [
        ("en", "Reading time", "2 minutes (400 words)"),
        ("ar", "مدة القراءة", "دقيقتان (٤٠٠ كلمة)"),
    ],
)
def test_admin_renders_reading_time_in_changelist_and_change_form(
    admin_client, language, heading, label
):
    thing = Thing.objects.create(
        name="مقدمة الكتاب",
        note="<p>" + "كَلِمَة " * 398 + "</p><script>these are not visible</script>",
        reference="this field is not included in the count",
    )
    headers = {"accept-language": language}

    changelist = admin_client.get(
        reverse("readtime_admin:testapp_thing_changelist"), headers=headers
    )
    assert changelist.status_code == 200
    assert tuple(changelist.context["cl"].list_display[-2:]) == ("name", DISPLAY)
    assert changelist.content.count(f"column-{DISPLAY}".encode()) == 1
    assert re.search(
        rf'<th[^>]*class="[^"]*column-{DISPLAY}[^"]*"[^>]*>\s*<div class="text">\s*<span>{heading}</span>',
        changelist.content.decode(),
    )
    assert f'<td class="field-{DISPLAY}">{label}</td>' in changelist.content.decode()

    change = admin_client.get(
        reverse("readtime_admin:testapp_thing_change", args=[thing.pk]), headers=headers
    )
    assert change.status_code == 200
    assert f"field-{DISPLAY}" in change.content.decode()
    assert f'<div class="readonly">{label}</div>' in change.content.decode()
    with override(language):
        row = get_reading_time_row(change)
        assert str(row.field["label"]) == heading
        assert row.contents() == label


@pytest.mark.parametrize("language", ["en", "ar"])
def test_saved_content_without_words_has_no_reading_time(admin_client, language):
    blank = Thing.objects.create(name="", note="<p>&nbsp;ـ،</p><style>.x { color: red }</style>")
    headers = {"accept-language": language}
    changelist = admin_client.get(
        reverse("readtime_admin:testapp_thing_changelist"), headers=headers
    )
    assert changelist.status_code == 200
    # Django's newer versions substitute the standard empty-value dash.
    assert re.search(rf'<td class="field-{DISPLAY}">-?</td>', changelist.content.decode())

    change = admin_client.get(
        reverse("readtime_admin:testapp_thing_change", args=[blank.pk]), headers=headers
    )
    assert change.status_code == 200
    with override(language):
        assert get_reading_time_row(change).contents() == ""
        assert site._registry[Thing].reading_time_display(blank) == ""


def test_add_form_has_no_reading_time_for_initial_content(admin_client):
    add = admin_client.get(
        reverse("readtime_admin:testapp_thing_add"), {"name": "default initial text"}
    )
    assert add.status_code == 200
    assert get_reading_time_row(add).contents() == ""


@pytest.mark.parametrize(
    ("name", "arabic", "english"),
    [
        ("كَلِمَة", "أقل من دقيقة (كلمة)", "less than a minute (1 word)"),
        ("كَلِمَة ثانية", "أقل من دقيقة (كلمتان)", "less than a minute (2 words)"),
        ("كَلِمَة ثانية ثالثة", "أقل من دقيقة (٣ كلمات)", "less than a minute (3 words)"),
    ],
)
def test_admin_localizes_short_reading_time_and_word_count(db, name, arabic, english):
    model_admin = site._registry[Thing]
    obj = Thing.objects.create(name=name)
    with override("ar"):
        assert model_admin.reading_time_display(obj) == arabic
    with override("en"):
        assert model_admin.reading_time_display(obj) == english


def test_mixin_aggregates_distinct_text_fields_before_applying_project_wpm(db, settings):
    class MultiFieldAdmin(ReadingTimeThingAdmin):
        reading_time_fields = ("name", "note", "name", "name_ar")

    settings.RTL_ADMIN_READING_WPM = 2
    model_admin = MultiFieldAdmin(Thing, site)
    obj = Thing.objects.create(name="one", note="two")
    obj.name_ar = None
    with override("en"):
        assert model_admin.reading_time_display(obj) == "1 minute (2 words)"


def test_mixin_preserves_existing_display_and_readonly_fields_without_duplicates():
    class ExplicitAdmin(ReadingTimeThingAdmin):
        list_display = (DISPLAY, "name")
        readonly_fields = ("reference", DISPLAY)

    request = RequestFactory().get("/")
    model_admin = ExplicitAdmin(Thing, site)
    assert tuple(model_admin.get_list_display(request)) == (DISPLAY, "name")
    assert tuple(model_admin.get_readonly_fields(request)) == ("reference", DISPLAY)


def test_mixin_leaves_the_admin_alone_if_no_fields_are_configured():
    class UnconfiguredAdmin(ReadingTimeAdminMixin, admin.ModelAdmin):
        list_display = ("name",)
        readonly_fields = ("reference",)

    request = RequestFactory().get("/")
    model_admin = UnconfiguredAdmin(Thing, site)
    assert tuple(model_admin.get_list_display(request)) == ("name",)
    assert tuple(model_admin.get_readonly_fields(request)) == ("reference",)
    assert check_reading_time_admin(model_admin) == []


def test_reading_time_field_check_accepts_char_and_text_fields():
    assert check_reading_time_admin(site._registry[Thing]) == []
    assert check_reading_time_admin(admin.ModelAdmin(Thing, site)) == []


@pytest.mark.parametrize("bad_fields", ["name", b"name", None, {"name"}])
def test_reading_time_field_check_requires_a_sequence_of_field_names(monkeypatch, bad_fields):
    model_admin = site._registry[Thing]
    monkeypatch.setattr(model_admin, "reading_time_fields", bad_fields)
    [issue] = check_reading_time_admin(model_admin)
    assert isinstance(issue, Error)
    assert issue.id == "rtl_admin.E016"
    assert "reading_time_fields" in issue.msg


@pytest.mark.parametrize("bad_field", ["missing", "quantity", "slug", "note__value", 7])
def test_reading_time_field_check_rejects_invalid_model_fields(monkeypatch, bad_field):
    model_admin = site._registry[Thing]
    monkeypatch.setattr(model_admin, "reading_time_fields", ("name", bad_field))
    [issue] = check_reading_time_admin(model_admin)
    assert isinstance(issue, Error)
    assert issue.id == "rtl_admin.E016"
    assert str(bad_field) in issue.msg


def test_reading_time_field_check_runs_on_registered_admins(monkeypatch):
    monkeypatch.setattr(site._registry[Thing], "reading_time_fields", ("quantity",))
    [issue] = [issue for issue in run_checks() if issue.id == "rtl_admin.E016"]
    assert "quantity" in issue.msg
    assert not any(
        issue.id == "rtl_admin.E016"
        for issue in run_checks(app_configs=[apps.get_app_config("auth")])
    )
