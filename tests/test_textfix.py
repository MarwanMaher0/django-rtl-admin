from urllib.parse import urlencode

import pytest
from django import forms
from django.apps import apps
from django.contrib.admin import AdminSite, ModelAdmin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Permission
from django.core.checks import run_checks
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, models
from django.db.models.signals import pre_save
from django.test import Client
from django.test.utils import CaptureQueriesContext, isolate_apps
from django.urls import reverse
from django.utils.translation import override

from django_rtl_admin import (
    ArabicCleanFormFieldMixin,
    ArabicCleanTextField,
    TextFixAdminMixin,
    TextIssue,
    find_text_issues,
    fix_arabic_text,
)
from django_rtl_admin.checks import check_textfix_fields
from tests.testapp.models import Article, Thing
from tests.textfix_urls import site

ACTION = "review_text_issues"


@pytest.mark.parametrize(
    ("text", "code", "found", "replacement", "clean"),
    [
        ("مكتبة کريم", "letter_variant", "ک", "ك", "مكتبة كريم"),
        ("علی رضا", "letter_variant", "ی", "ي", "علي رضا"),
        ("شاہ علی", "letter_variant", "ہ", "ه", "شاه علي"),
        ("إدرlك", "confusable", "l", "ا", "إدراك"),
        ("القاهِرІت", "confusable", "І", "ا", "القاهِرات"),
        ("محمــد", "tatweel", "ـ", "", "محمد"),
        ("بيت  الحكمة", "whitespace", "  ", " ", "بيت الحكمة"),
        ("كتاب\u00a0مفيد", "whitespace", "\u00a0", " ", "كتاب مفيد"),
        ("سورة ﷲ", "presentation_form", "ﷲ", "الله", "سورة الله"),
        ("السّﻼم", "presentation_form", "ﻼ", "لا", "السّلام"),
        ("مـحمد\u202e", "bidi_control", "\u202e", "", "محمد"),
        ("ال\u200bبصرة", "zero_width", "\u200b", "", "البصرة"),
        ("شاہ\ufeff فیصل", "zero_width", "\ufeff", "", "شاه فيصل"),
    ],
)
def test_issue_records_use_original_code_point_offsets(text, code, found, replacement, clean):
    issues = find_text_issues(text)
    start = text.index(found)
    assert TextIssue(code, start, start + len(found), found, replacement) in issues
    assert all(text[issue.start : issue.end] == issue.found for issue in issues)
    assert issues == sorted(issues, key=lambda issue: issue.start)
    assert fix_arabic_text(text) == clean
    assert fix_arabic_text(clean) == clean
    assert find_text_issues(clean) == []


def test_locale_and_independent_rule_overrides():
    persian = "علی کتاب‌ها را می‌خواند"
    urdu = "شاہ فیصل نے کتاب پڑھی"
    assert fix_arabic_text(persian, rules={"locale": "FA_ir"}) == persian
    assert find_text_issues(persian, locale="fa-IR") == []
    assert fix_arabic_text(urdu, rules={"locale": "ur-PK"}) == urdu
    assert find_text_issues(urdu, locale="ur") == []
    assert fix_arabic_text("شاہ\u200c فیصل", rules={"locale": "ur"}) == "شاہ فیصل"
    assert fix_arabic_text("إدرlك  ـعلی", rules={"whitespace": False, "confusable": False}) == (
        "إدرlك  علي"
    )
    assert fix_arabic_text(
        "علی\u202e\u200b", rules={"letter_variant": False, "bidi_control": False}
    ) == ("علی\u202e")
    assert fix_arabic_text("ﷲـ", rules={"presentation_form": False, "tatweel": False}) == "ﷲـ"
    assert fix_arabic_text("غزة\u200d", rules={"zero_width": False}) == "غزة\u200d"


def test_cleanup_keeps_normal_letters_numbers_ligatures_and_multiline_text():
    # Ideographic/Latin compatibility characters and Arabic symbols without a
    # Unicode decomposition are not reformatted. Foreign words are not transliterated.
    clean = "أُسامة في قرية موسى ١٢۳\n\nABC Ⅲ O Москва القاهرةIBM القاهرةXl ﷽"
    assert fix_arabic_text(clean) == clean
    assert find_text_issues(clean) == []
    assert fix_arabic_text("مﺤــمﺪ  \u200f  علي") == "محمد علي"
    assert fix_arabic_text("ب\ufe76يت") == "بَيت"
    assert fix_arabic_text("ﻛتاب\nأهلاً") == "كتاب\nأهلاً"
    assert fix_arabic_text("  \u200b\t") == ""
    assert fix_arabic_text("کریم\u0001") == "كريم\u0001"


def test_presentation_forms_can_expose_another_issue_at_the_same_offset():
    assert find_text_issues("📚ﮎتاب") == [
        TextIssue("presentation_form", 1, 2, "ﮎ", "ک"),
        TextIssue("letter_variant", 1, 2, "ﮎ", "ك"),
    ]
    assert fix_arabic_text("📚ﮎتاب", rules={"locale": "fa"}) == "📚کتاب"


def test_non_text_and_unusual_unicode_never_raise():
    class Unprintable:
        @property
        def __class__(self):
            raise RuntimeError

        def __str__(self):
            raise RuntimeError

    class StringSubclass(str):
        def __str__(self):
            raise RuntimeError

    for value in (None, 12, b"name", [], Unprintable(), "", "\ud800"):
        assert find_text_issues(value) == []
    assert fix_arabic_text(None) == ""
    assert find_text_issues("علی", locale=Unprintable())[0].code == "letter_variant"
    assert fix_arabic_text(StringSubclass("علی")) == "علي"


@pytest.mark.parametrize(
    ("language", "message"),
    [
        ("en", "Text contains tatweel (elongation mark)."),
        ("ar", "يحتوي النص على تطويل (علامة المدّ)."),
    ],
)
def test_strict_errors_name_the_issue_in_form_and_model(language, message):
    model_field = ArabicCleanTextField(strict=True)
    with override(language):
        for clean in (
            model_field.formfield().clean,
            lambda value: model_field.clean(value, Thing()),
        ):
            with pytest.raises(ValidationError) as exc:
                clean("محمـد")
            assert exc.value.error_list[0].code == "tatweel"
            assert exc.value.messages == [message]


def test_form_mixin_cleans_before_validation_and_preserves_empty_value():
    class CleanInput(ArabicCleanFormFieldMixin, forms.CharField):
        pass

    field = CleanInput(max_length=4)
    assert field.clean("  عــلي ") == "علي"
    with pytest.raises(ValidationError):
        field.clean("ـ")
    assert CleanInput(required=False, empty_value=None).clean("ـ") is None
    assert CleanInput(rules={"whitespace": False}).clean(" علي  ") == " علي  "
    with pytest.raises(ValidationError) as exc:
        CleanInput(strict=True).clean(" کتـاب")
    assert [error.code for error in exc.value.error_list] == [
        "whitespace",
        "letter_variant",
        "tatweel",
    ]


def test_model_field_formfield_choices_and_migration_roundtrip():
    field = ArabicCleanTextField(rules={"locale": "fa"}, strict=True, null=True)
    assert field.clone().deconstruct() == field.deconstruct()
    form = field.formfield(required=False)
    assert isinstance(form, ArabicCleanFormFieldMixin)
    assert isinstance(form.widget, forms.Textarea)
    assert form.clean("علی کتاب‌ها") == "علی کتاب‌ها"
    assert form.clean("") is None
    assert ArabicCleanTextField().deconstruct()[3] == {}
    assert isinstance(ArabicCleanTextField().formfield(form_class=forms.CharField), forms.CharField)
    assert ArabicCleanTextField(choices=[("علي", "علي")]).formfield().clean("علي") == "علي"


@pytest.mark.django_db(transaction=True)
@isolate_apps("tests.testapp")
def test_model_save_bulk_create_strict_and_uniqueness():
    class Entry(models.Model):
        name = ArabicCleanTextField(unique=True)
        note = ArabicCleanTextField(strict=True, null=True, blank=True)

        class Meta:
            app_label = "testapp"

        def __str__(self):
            return self.name

    with connection.schema_editor() as editor:
        editor.create_model(Entry)
    try:
        row = Entry.objects.create(name=" کريمـ", note=None)
        assert row.name == "كريم"
        row.refresh_from_db()
        assert row.name == "كريم" and row.note is None
        bad = Entry(name="نبيل", note="كـتاب")
        with pytest.raises(ValidationError):
            bad.save()
        assert not Entry.objects.filter(name="نبيل").exists()
        with pytest.raises(IntegrityError):
            Entry.objects.create(name="کريم")
        row.name = "محمـد"
        row.full_clean()
        assert row.name == "محمد"
        saved = Entry.objects.bulk_create([Entry(name=" شاهـد")])[0]
        assert saved.name == "شاهد"
        row.name = models.F("name")
        row.save(update_fields=["name"])
        row.refresh_from_db()
        assert row.name == "كريم"
    finally:
        with connection.schema_editor() as editor:
            editor.delete_model(Entry)


@pytest.fixture
def changelist(settings):
    settings.ROOT_URLCONF = "tests.textfix_urls"
    return reverse("textfix:testapp_thing_changelist")


def preview(client, url, *rows, across=False):
    return client.post(
        url,
        {
            "action": ACTION,
            "index": "0",
            "_selected_action": [row.pk for row in rows],
            "select_across": "1" if across else "0",
        },
    )


def confirm(client, url, response, **overrides):
    return client.post(
        url,
        {
            "action": ACTION,
            "_selected_action": response.context_data["ids"],
            "textfix_preview": response.context_data["preview_token"],
            **overrides,
        },
        follow=True,
    )


@pytest.mark.django_db
def test_preview_and_confirm_are_separate_and_logged_once_per_object(admin_client, changelist):
    first = Thing.objects.create(name="<em>کريم</em>\u202e", note="ســلام  عليكم")
    second = Thing.objects.create(name="عل\u200bي", note="مرحبا")
    clean = Thing.objects.create(name="القاهرة")
    unselected = Thing.objects.create(name="شاهـد")
    response = preview(admin_client, changelist, first, second, clean)
    assert response.status_code == 200
    assert response.template_name == "django_rtl_admin/textfix_preview.html"
    html = response.content.decode()
    assert "&lt;em&gt;کريم&lt;/em&gt;[U+202E]" in html
    assert "letter_variant, bidi_control" in html
    assert "Confirm text fixes" in html
    assert [row["after"] for row in response.context_data["rows"]] == [
        "<em>كريم</em>",
        "سلام عليكم",
        "علي",
    ]
    assert reverse("textfix:testapp_thing_change", args=[first.pk]) in html
    first.refresh_from_db()
    assert first.name == "<em>کريم</em>\u202e"
    assert not LogEntry.objects.exists()

    confirmed = confirm(admin_client, changelist, response)
    assert confirmed.redirect_chain == [(changelist, 302)]
    assert "Records changed: 2" in confirmed.content.decode()
    first.refresh_from_db()
    second.refresh_from_db()
    unselected.refresh_from_db()
    assert (first.name, first.note, second.name, unselected.name) == (
        "<em>كريم</em>",
        "سلام عليكم",
        "علي",
        "شاهـد",
    )
    logs = list(LogEntry.objects.order_by("pk"))
    assert [log.object_id for log in logs] == [str(first.pk), str(second.pk)]
    assert all(log.action_flag == CHANGE and log.user.username == "admin" for log in logs)
    assert all(log.content_type.model_class() is Thing for log in logs)
    assert logs[0].get_change_message() == "Changed name and note."
    assert "no longer valid" in confirm(admin_client, changelist, response).content.decode()
    assert LogEntry.objects.count() == 2
    empty = preview(admin_client, changelist, first, clean)
    assert "No text issues" in empty.content.decode()
    assert "Confirm text fixes" not in empty.content.decode()


@pytest.mark.django_db
def test_preview_cap_limits_records_and_visible_field_rows(admin_client, changelist):
    rows = Thing.objects.bulk_create(Thing(name=f"محمـد {i}") for i in range(503))
    with CaptureQueriesContext(connection) as captured:
        response = preview(admin_client, changelist, rows[0], across=True)
    assert response.context_data["truncated"]
    assert len(response.context_data["rows"]) == 500
    assert any("LIMIT 501" in query["sql"].upper() for query in captured.captured_queries)
    assert response.context_data["ids"] == [str(row.pk) for row in rows[:500]]
    # Force the field-row cap to be exceeded before the record scan cap.
    Thing.objects.filter(pk__in=[row.pk for row in rows[:2]]).update(note="محمـد")
    response = preview(admin_client, changelist, rows[0], across=True)
    assert response.context_data["truncated"]
    assert len(response.context_data["rows"]) == 500
    assert len(response.context_data["ids"]) == 498
    assert "Records changed: 498" in confirm(admin_client, changelist, response).content.decode()
    assert Thing.objects.filter(name__contains="ـ").count() == 5
    assert LogEntry.objects.count() == 498


@pytest.mark.django_db
def test_view_only_has_no_action_and_direct_call_is_denied(
    client, changelist, rf, django_user_model
):
    viewer = django_user_model.objects.create_user(username="viewer", is_staff=True)
    viewer.user_permissions.add(Permission.objects.get(codename="view_thing"))
    client.force_login(viewer)
    row = Thing.objects.create(name="علـي")
    html = client.get(changelist).content.decode()
    assert ACTION not in html
    assert "Review text issues" not in html
    rejected = preview(client, changelist, row)
    assert all(t.name != "django_rtl_admin/textfix_preview.html" for t in rejected.templates)
    request = rf.post(changelist)
    request.user = viewer
    with pytest.raises(PermissionDenied):
        site._registry[Thing].review_text_issues(request, Thing.objects.all())


@pytest.mark.django_db
def test_object_permissions_are_checked_again_at_confirm(admin_client, changelist, monkeypatch):
    allowed = Thing.objects.create(name="علـي")
    denied = Thing.objects.create(name="فارسـ")
    hidden = {denied.pk}
    monkeypatch.setattr(
        site._registry[Thing],
        "has_change_permission",
        lambda request, obj=None: not obj or obj.pk not in hidden,
    )
    response = preview(admin_client, changelist, allowed, denied)
    assert response.context_data["ids"] == [str(allowed.pk)]
    assert denied.name not in response.content.decode()
    hidden.add(allowed.pk)
    assert "no longer valid" in confirm(admin_client, changelist, response).content.decode()
    allowed.refresh_from_db()
    assert allowed.name == "علـي"
    assert not LogEntry.objects.exists()


@pytest.mark.django_db
def test_confirmation_rejects_stale_values_tampered_token_and_wrong_user(
    admin_client,
    changelist,
    django_user_model,
):
    first = Thing.objects.create(name="علـي")
    second = Thing.objects.create(name="أحمـد")
    url = f"{changelist}?{urlencode({'q': 'ـ'})}"
    response = preview(admin_client, url, first, second)
    assert response.context_data["changelist_url"] == url
    assert (
        "no longer valid"
        in confirm(admin_client, url, response, textfix_preview="tampered").content.decode()
    )
    outsider = django_user_model.objects.create_superuser("other", "other@example.com", "test123")
    client = Client()
    client.force_login(outsider)
    assert "no longer valid" in confirm(client, url, response).content.decode()
    assert (
        "no longer valid"
        in confirm(admin_client, url, response, _selected_action=[first.pk]).content.decode()
    )
    Thing.objects.filter(pk=second.pk).update(name="أحمــد")
    assert "no longer valid" in confirm(admin_client, url, response).content.decode()
    first.refresh_from_db()
    assert first.name == "علـي"
    assert not LogEntry.objects.exists()


@pytest.mark.django_db
def test_admin_rules_follow_data_locale_not_interface(admin_client, changelist, monkeypatch):
    model_admin = site._registry[Thing]
    monkeypatch.setattr(model_admin, "textfix_rules", {"locale": "fa"})
    original_queryset = model_admin.get_queryset
    monkeypatch.setattr(
        model_admin,
        "get_queryset",
        lambda request: original_queryset(request).annotate(can_fix=models.Value(True)),
    )
    monkeypatch.setattr(
        model_admin, "has_change_permission", lambda request, obj=None: obj is None or obj.can_fix
    )
    row = Thing.objects.create(name="علی کتاب‌ها  را می‌خواند")
    response = preview(admin_client, changelist, row)
    (proposed,) = response.context_data["rows"]
    assert proposed["codes"] == "whitespace"
    assert proposed["after"] == "علی کتاب[U+200C]ها را می[U+200C]خواند"
    assert "Records changed: 1" in confirm(admin_client, changelist, response).content.decode()
    row.refresh_from_db()
    assert row.name == "علی کتاب‌ها را می‌خواند"


@pytest.mark.django_db
def test_confirmation_requires_csrf(admin_client, admin_user, changelist):
    row = Thing.objects.create(name="علـي")
    response = preview(admin_client, changelist, row)
    client = Client(enforce_csrf_checks=True)
    client.force_login(admin_user)
    assert confirm(client, changelist, response).status_code == 403
    assert not LogEntry.objects.exists()


@pytest.mark.django_db
def test_unique_collision_rolls_back_the_whole_batch(admin_client, changelist):
    url = reverse("textfix:testapp_article_changelist")
    first = Article.objects.create(title="بهـاء", slug="one")
    Article.objects.create(title="كتاب", slug="kitab")
    last = Article.objects.create(title="کتاب", slug="kitـab")
    response = preview(admin_client, url, first, last)
    assert "No records were changed" in confirm(admin_client, url, response).content.decode()
    first.refresh_from_db()
    last.refresh_from_db()
    assert (first.title, last.title, last.slug) == ("بهـاء", "کتاب", "kitـab")
    assert not LogEntry.objects.exists()


@pytest.mark.django_db
def test_audit_error_also_rolls_back_changes(admin_client, changelist):
    first = Thing.objects.create(name="علـي")
    second = Thing.objects.create(name="أحمـد")
    response = preview(admin_client, changelist, first, second)

    def fail_on_second(sender, instance, **kwargs):
        if instance.object_id == str(second.pk):
            raise IntegrityError("log write failed")

    pre_save.connect(fail_on_second, sender=LogEntry)
    try:
        assert (
            "No records were changed"
            in confirm(admin_client, changelist, response).content.decode()
        )
    finally:
        pre_save.disconnect(fail_on_second, sender=LogEntry)
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.name, second.name) == ("علـي", "أحمـد")
    assert not LogEntry.objects.exists()


@pytest.mark.django_db
def test_unpreviewed_save_rewrite_rolls_back_changes(admin_client, changelist):
    first = Thing.objects.create(name="علـي")
    second = Thing.objects.create(name="أحمـد")
    response = preview(admin_client, changelist, first, second)

    def rewrite_on_save(sender, instance, **kwargs):
        if instance.pk == second.pk:
            instance.name = "خالد"

    pre_save.connect(rewrite_on_save, sender=Thing)
    try:
        assert (
            "No records were changed"
            in confirm(admin_client, changelist, response).content.decode()
        )
    finally:
        pre_save.disconnect(rewrite_on_save, sender=Thing)
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.name, second.name) == ("علـي", "أحمـد")
    assert not LogEntry.objects.exists()


def test_system_check_reports_bad_fields_and_bare_string(monkeypatch):
    class Invalid(TextFixAdminMixin, ModelAdmin):
        textfix_fields = ("quantity", "missing", "related__name", None, "name", "note")

    class Bare(ModelAdmin):
        textfix_fields = "name"

    invalid_site = AdminSite("invalid-textfix")
    invalid_site.register(Thing, Invalid)
    invalid_site.register(Article, Bare)
    errors = [error for error in run_checks() if error.id == "rtl_admin.E011"]
    assert len(errors) == 5
    assert [error.obj for error in errors].count(Invalid) == 4
    assert [error.obj for error in errors].count(Bare) == 1
    assert all(any(repr(name) in err.msg for err in errors) for name in Invalid.textfix_fields[:4])
    assert check_textfix_fields([apps.get_app_config("auth")]) == []
    monkeypatch.setattr(apps, "is_installed", lambda name: False)
    assert check_textfix_fields(None) == []


def test_actions_remain_opt_in_and_respect_disabled_actions():
    class Disabled(TextFixAdminMixin, ModelAdmin):
        textfix_fields = ("name",)
        actions = None

    class Empty(TextFixAdminMixin, ModelAdmin):
        pass

    class Explicit(TextFixAdminMixin, ModelAdmin):
        textfix_fields = ("name",)
        actions = (ACTION,)

    assert Empty(Thing, site).actions == ()
    assert Disabled(Thing, site).actions is None
    assert Explicit(Thing, site).actions == (ACTION,)
