"""Counted nouns and real ModelAdmin action responses."""

from dataclasses import FrozenInstanceError
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.apps import apps
from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.checks import run_checks
from django.template import Context, Template
from django.utils.translation import gettext, override

from django_rtl_admin import (
    ArabicCountMessagesMixin,
    ArabicNoun,
    count_phrase,
    counting,
    register_noun,
)
from django_rtl_admin.checks import check_arabic_nouns
from tests.testapp.models import Category

MASC = ArabicNoun("كتاب", "كتابان", "كتب")
FEM = ArabicNoun("صفحة", "صفحتان", "صفحات", "feminine")

# Expected phrases for two genders, with the same grammatical boundaries in
# each table but independent spellings for the numerals and nouns.
INDIC = [
    (0, "٠ كتاب", "٠ صفحة"),
    (1, "كتاب", "صفحة"),
    (2, "كتابان", "صفحتان"),
    (3, "٣ كتب", "٣ صفحات"),
    (4, "٤ كتب", "٤ صفحات"),
    (5, "٥ كتب", "٥ صفحات"),
    (6, "٦ كتب", "٦ صفحات"),
    (7, "٧ كتب", "٧ صفحات"),
    (8, "٨ كتب", "٨ صفحات"),
    (9, "٩ كتب", "٩ صفحات"),
    (10, "١٠ كتب", "١٠ صفحات"),
    (11, "١١ كتابًا", "١١ صفحةً"),
    (12, "١٢ كتابًا", "١٢ صفحةً"),
    (13, "١٣ كتابًا", "١٣ صفحةً"),
    (18, "١٨ كتابًا", "١٨ صفحةً"),
    (19, "١٩ كتابًا", "١٩ صفحةً"),
    (20, "٢٠ كتابًا", "٢٠ صفحةً"),
    (21, "٢١ كتابًا", "٢١ صفحةً"),
    (22, "٢٢ كتابًا", "٢٢ صفحةً"),
    (30, "٣٠ كتابًا", "٣٠ صفحةً"),
    (98, "٩٨ كتابًا", "٩٨ صفحةً"),
    (99, "٩٩ كتابًا", "٩٩ صفحةً"),
    (100, "١٠٠ كتاب", "١٠٠ صفحة"),
    (101, "١٠١ كتاب", "١٠١ صفحة"),
    (102, "١٠٢ كتابان", "١٠٢ صفحتان"),
    (103, "١٠٣ كتب", "١٠٣ صفحات"),
    (110, "١١٠ كتب", "١١٠ صفحات"),
    (111, "١١١ كتابًا", "١١١ صفحةً"),
    (120, "١٢٠ كتابًا", "١٢٠ صفحةً"),
    (200, "٢٠٠ كتاب", "٢٠٠ صفحة"),
    (202, "٢٠٢ كتابان", "٢٠٢ صفحتان"),
    (999, "٩٩٩ كتابًا", "٩٩٩ صفحةً"),
    (1000, "١٠٠٠ كتاب", "١٠٠٠ صفحة"),
    (1003, "١٠٠٣ كتب", "١٠٠٣ صفحات"),
    (2000, "٢٠٠٠ كتاب", "٢٠٠٠ صفحة"),
    (3000, "٣٠٠٠ كتاب", "٣٠٠٠ صفحة"),
    (11000, "١١٠٠٠ كتاب", "١١٠٠٠ صفحة"),
    (102000, "١٠٢٠٠٠ كتاب", "١٠٢٠٠٠ صفحة"),
    (1000000, "١٠٠٠٠٠٠ كتاب", "١٠٠٠٠٠٠ صفحة"),
    (1000001, "١٠٠٠٠٠١ كتاب", "١٠٠٠٠٠١ صفحة"),
    (9876543217, "٩٨٧٦٥٤٣٢١٧ كتابًا", "٩٨٧٦٥٤٣٢١٧ صفحةً"),
    (-1, "سالب كتاب", "سالب صفحة"),
    (-2, "سالب كتابان", "سالب صفحتان"),
    (-3, "-٣ كتب", "-٣ صفحات"),
    (-201, "-٢٠١ كتاب", "-٢٠١ صفحة"),
    (Decimal("-0.00"), "٠ كتاب", "٠ صفحة"),
    (Decimal("0.05"), "٠٫٠٥ كتابًا", "٠٫٠٥ صفحةً"),
    (Decimal("1.10"), "١٫١٠ كتابًا", "١٫١٠ صفحةً"),
    (Decimal("3.50"), "٣٫٥٠ كتابًا", "٣٫٥٠ صفحةً"),
    (Decimal("1.250"), "١٫٢٥٠ كتابًا", "١٫٢٥٠ صفحةً"),
    ("−۲٫۵", "-٢٫٥ كتابًا", "-٢٫٥ صفحةً"),
    (2.0, "كتابان", "صفحتان"),
]
WORDS = [
    (0, "صفر كتاب", "صفر صفحة"),
    (1, "كتاب", "صفحة"),
    (2, "كتابان", "صفحتان"),
    (3, "ثلاثة كتب", "ثلاث صفحات"),
    (4, "أربعة كتب", "أربع صفحات"),
    (5, "خمسة كتب", "خمس صفحات"),
    (6, "ستة كتب", "ست صفحات"),
    (7, "سبعة كتب", "سبع صفحات"),
    (8, "ثمانية كتب", "ثماني صفحات"),
    (9, "تسعة كتب", "تسع صفحات"),
    (10, "عشرة كتب", "عشر صفحات"),
    (11, "أحد عشر كتابًا", "إحدى عشرة صفحةً"),
    (12, "اثنا عشر كتابًا", "اثنتا عشرة صفحةً"),
    (13, "ثلاثة عشر كتابًا", "ثلاث عشرة صفحةً"),
    (18, "ثمانية عشر كتابًا", "ثماني عشرة صفحةً"),
    (19, "تسعة عشر كتابًا", "تسع عشرة صفحةً"),
    (20, "عشرون كتابًا", "عشرون صفحةً"),
    (21, "واحد وعشرون كتابًا", "واحدة وعشرون صفحةً"),
    (22, "اثنان وعشرون كتابًا", "اثنتان وعشرون صفحةً"),
    (28, "ثمانية وعشرون كتابًا", "ثمانٍ وعشرون صفحةً"),
    (99, "تسعة وتسعون كتابًا", "تسع وتسعون صفحةً"),
    (100, "مائة كتاب", "مائة صفحة"),
    (101, "مائة وكتاب", "مائة وصفحة"),
    (102, "مائة وكتابان", "مائة وصفحتان"),
    (103, "مائة وثلاثة كتب", "مائة وثلاث صفحات"),
    (108, "مائة وثمانية كتب", "مائة وثماني صفحات"),
    (110, "مائة وعشرة كتب", "مائة وعشر صفحات"),
    (111, "مائة وأحد عشر كتابًا", "مائة وإحدى عشرة صفحةً"),
    (200, "مائتا كتاب", "مائتا صفحة"),
    (202, "مائتان وكتابان", "مائتان وصفحتان"),
    (1000, "ألف كتاب", "ألف صفحة"),
    (1002, "ألف وكتابان", "ألف وصفحتان"),
    (2000, "ألفا كتاب", "ألفا صفحة"),
    (2003, "ألفان وثلاثة كتب", "ألفان وثلاث صفحات"),
    (3000, "ثلاثة آلاف كتاب", "ثلاثة آلاف صفحة"),
    (11000, "أحد عشر ألف كتاب", "أحد عشر ألف صفحة"),
    (11003, "أحد عشر ألفًا وثلاثة كتب", "أحد عشر ألفًا وثلاث صفحات"),
    (102000, "مائة ألف وألفا كتاب", "مائة ألف وألفا صفحة"),
    (200000, "مائتا ألف كتاب", "مائتا ألف صفحة"),
    (1000000, "مليون كتاب", "مليون صفحة"),
    (2000000, "مليونا كتاب", "مليونا صفحة"),
    (3000000, "ثلاثة ملايين كتاب", "ثلاثة ملايين صفحة"),
    (1003000, "مليون وثلاثة آلاف كتاب", "مليون وثلاثة آلاف صفحة"),
    (1000102, "مليون ومائة وكتابان", "مليون ومائة وصفحتان"),
    (10**12, "تريليون كتاب", "تريليون صفحة"),
    (10**15 + 12, "١٠٠٠٠٠٠٠٠٠٠٠٠٠١٢ كتابًا", "١٠٠٠٠٠٠٠٠٠٠٠٠٠١٢ صفحةً"),
    (-19, "سالب تسعة عشر كتابًا", "سالب تسع عشرة صفحةً"),
    (Decimal("0.05"), "صفر فاصلة صفر خمسة كتابًا", "صفر فاصلة صفر خمسة صفحةً"),
    (Decimal("1.10"), "واحد فاصلة واحد كتابًا", "واحدة فاصلة واحد صفحةً"),
    (Decimal("3.50"), "ثلاثة فاصلة خمسة كتابًا", "ثلاث فاصلة خمسة صفحةً"),
    (Decimal("21.05"), "واحد وعشرون فاصلة صفر خمسة كتابًا", "واحدة وعشرون فاصلة صفر خمسة صفحةً"),
    (-0.5, "سالب صفر فاصلة خمسة كتابًا", "سالب صفر فاصلة خمسة صفحةً"),
]
WESTERN = [
    (0, "0 كتاب", "0 صفحة"),
    (1, "كتاب", "صفحة"),
    (2, "كتابان", "صفحتان"),
    (10, "10 كتب", "10 صفحات"),
    (11, "11 كتابًا", "11 صفحةً"),
    (100, "100 كتاب", "100 صفحة"),
    (102, "102 كتابان", "102 صفحتان"),
    ("١٬٠٠٠", "1000 كتاب", "1000 صفحة"),
    (-3, "-3 كتب", "-3 صفحات"),
    (Decimal("0.05"), "0.05 كتابًا", "0.05 صفحةً"),
    (Decimal("1.10"), "1.10 كتابًا", "1.10 صفحةً"),
    (Decimal("3.50"), "3.50 كتابًا", "3.50 صفحةً"),
    (Decimal("-2.30"), "-2.30 كتابًا", "-2.30 صفحةً"),
    ("3e2", "300 كتاب", "300 صفحة"),
]


@pytest.mark.parametrize(
    ("digits", "n", "noun", "expected"),
    [
        (mode, n, noun, expected)
        for mode, table in (("arabic-indic", INDIC), ("western", WESTERN), ("words", WORDS))
        for n, masc, fem in table
        for noun, expected in ((MASC, masc), (FEM, fem))
    ]
    + [("words", 8, ArabicNoun("رسالة", "رسالتان", "رسائل", "feminine"), "ثماني رسائل")],
)
def test_counted_nouns(digits, n, noun, expected):
    assert count_phrase(n, noun, digits=digits) == expected


@pytest.mark.parametrize(
    ("singular", "expected"),
    [
        ("شيء", "شيئًا"),
        ("جزء", "جزءًا"),
        ("ملجأ", "ملجأً"),
        ("سماء", "سماءً"),
        ("صفحة", "صفحةً"),
        ("عصا", "عصًا"),
        ("فتى", "فتًى"),
    ],
)
def test_regular_accusatives(singular, expected):
    assert ArabicNoun(singular, "مثالان", "أمثلة").singular_accusative() == expected


def test_frozen_custom_noun():
    noun = ArabicNoun("فتى", "فتيان", "فتية", accusative="فتًى")
    with pytest.raises(FrozenInstanceError):
        noun.gender = "feminine"
    assert count_phrase(13, noun) == "١٣ فتًى"
    assert count_phrase(13, noun, digits="words") == "ثلاثة عشر فتًى"


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        None,
        "4,2",
        "١_٢",
        "1e999999999999999999999",
        "1e999999999",
        "1e-999999999",
        float("inf"),
        Decimal("NaN"),
    ],
)
def test_invalid_counts(invalid):
    with pytest.raises(ValueError):
        count_phrase(invalid, MASC)


def test_invalid_options():
    with pytest.raises(ValueError, match="digits"):
        count_phrase(3, MASC, digits="hex")
    with pytest.raises(ValueError, match="registered noun"):
        count_phrase(3, None)
    with pytest.raises(ValueError, match="gender"):
        ArabicNoun("كتاب", "كتابان", "كتب", "m")
    with pytest.raises(ValueError, match="nonempty"):
        ArabicNoun("كتاب", "", "كتب")


def test_builtin_and_custom_registration(monkeypatch):
    for key, expected in (
        ("user", "مستخدمين"),
        ("item", "عناصر"),
        ("record", "سجلات"),
        ("file", "ملفات"),
        ("order", "طلبات"),
    ):
        assert count_phrase(3, key) == f"٣ {expected}"
    monkeypatch.setattr(counting, "_NOUNS", counting._NOUNS.copy())
    register_noun(" Reading Page ", FEM)
    assert count_phrase(8, "READING PAGE", digits="words") == "ثماني صفحات"
    register_noun("Reading Page", MASC)
    assert count_phrase(8, "reading page", digits="words") == "ثمانية كتب"
    with pytest.raises(ValueError, match="key"):
        register_noun(" ", FEM)
    with pytest.raises(TypeError, match="ArabicNoun"):
        register_noun("invalid", {})


def test_template_filter():
    template = Template(
        '{% load arabic_count %}{{ n|arabic_count:"user" }} / {{ n|arabic_count:noun }}'
    )
    assert template.render(Context({"n": "٣", "noun": FEM})) == "٣ مستخدمين / ٣ صفحات"
    assert template.render(Context({"n": "bad", "noun": FEM})) == " / "
    assert template.render(Context({"n": 2, "noun": "unknown"})) == "مستخدمان / "
    unsafe = ArabicNoun("<b>كتاب</b>", "كتابان", "كتب")
    assert template.render(Context({"n": 1, "noun": unsafe})) == "مستخدم / &lt;b&gt;كتاب&lt;/b&gt;"


def test_system_check_is_registered_and_can_scope_apps(monkeypatch):
    monkeypatch.setattr(Category, "arabic_noun", FEM, raising=False)
    assert not check_arabic_nouns([apps.get_app_config("testapp")])
    monkeypatch.setattr(Category, "arabic_noun", None)
    assert not check_arabic_nouns([apps.get_app_config("auth")])
    errors = [issue for issue in run_checks() if issue.id == "rtl_admin.E015"]
    assert len(errors) == 1
    assert errors[0].obj is Category
    assert errors[0].level >= 40


@pytest.fixture
def action_page(admin_client, settings):
    settings.ROOT_URLCONF = "tests.counting_urls"
    return "/counting/testapp/category/"


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("ar", "اكتمل الحذف: ٣ صفحات."),
        ("ar-eg", "اكتمل الحذف: ٣ صفحات."),
        ("en", "Successfully deleted 3 categories."),
    ],
)
def test_delete_keeps_django_confirmation_and_logging(
    admin_client, settings, action_page, monkeypatch, language, expected
):
    from django.contrib.admin.models import DELETION, LogEntry

    monkeypatch.setattr(Category, "arabic_noun", FEM, raising=False)
    admin_client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
    selected = [Category.objects.create(name=str(n)).pk for n in range(3)]
    keep = Category.objects.create(name="Keep")
    data = {"action": "delete_selected", ACTION_CHECKBOX_NAME: selected}
    confirmation = admin_client.post(action_page, {**data, "index": "0"})
    assert confirmation.status_code == 200
    assert "admin/delete_selected_confirmation.html" in [t.name for t in confirmation.templates]
    assert Category.objects.count() == 4
    assert list(messages.get_messages(confirmation.wsgi_request)) == []
    result = admin_client.post(action_page, {**data, "post": "yes"}, follow=True)
    assert result.redirect_chain
    assert [(m.level, str(m)) for m in messages.get_messages(result.wsgi_request)] == [
        (messages.SUCCESS, expected)
    ]
    assert list(Category.objects.values_list("pk", flat=True)) == [keep.pk]
    assert set(
        LogEntry.objects.filter(action_flag=DELETION).values_list("object_id", flat=True)
    ) == set(map(str, selected))


@pytest.mark.parametrize("action", ["delete_selected", "delete_featured_categories"])
def test_unknown_noun_leaves_stock_message_unchanged(
    admin_client, settings, action_page, monkeypatch, action
):
    admin_client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"
    monkeypatch.setattr(Category._meta, "verbose_name", "widget")
    monkeypatch.setattr(Category._meta, "verbose_name_plural", "widgets")
    selected = [Category.objects.create(name=str(n), is_featured=True).pk for n in range(3)]
    data = {"action": action, ACTION_CHECKBOX_NAME: selected}
    data.update({"post": "yes"} if action == "delete_selected" else {"index": "0"})
    result = admin_client.post(action_page, data, follow=True)
    with override("ar"):
        stock = gettext("Successfully deleted %(count)d %(items)s.") % {
            "count": 3,
            "items": "widgets",
        }
    assert [(m.level, str(m)) for m in messages.get_messages(result.wsgi_request)] == [
        (messages.SUCCESS, stock)
    ]
    assert not Category.objects.exists()


@pytest.mark.parametrize(
    ("language", "expected"),
    [("ar", "اكتمل الحذف: ٣ صفحات."), ("en", "Successfully deleted 3 categories.")],
)
def test_custom_delete_action_uses_stock_wording_and_actual_count(
    admin_client, settings, action_page, monkeypatch, language, expected
):
    admin_client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
    monkeypatch.setattr(Category, "arabic_noun", FEM, raising=False)
    keep = Category.objects.create(name="Keep")
    removed = [Category.objects.create(name=str(n), is_featured=True).pk for n in range(3)]
    result = admin_client.post(
        action_page,
        {
            "action": "delete_featured_categories",
            ACTION_CHECKBOX_NAME: [keep.pk, *removed],
            "index": "0",
        },
        follow=True,
    )
    assert [
        (m.level, str(m), m.extra_tags) for m in messages.get_messages(result.wsgi_request)
    ] == [(messages.SUCCESS, expected, "featured")]
    assert list(Category.objects.values_list("pk", flat=True)) == [keep.pk]


def test_only_exact_success_wording_for_this_model_is_rewritten(monkeypatch, rf):
    class CountAdmin(ArabicCountMessagesMixin, admin.ModelAdmin):
        pass

    notify = Mock()
    monkeypatch.setattr(admin.ModelAdmin, "message_user", notify)
    monkeypatch.setattr(Category, "arabic_noun", FEM, raising=False)
    request = rf.get("/")
    model_admin = CountAdmin(Category, admin.AdminSite())
    with override("ar"):
        template = gettext("Successfully deleted %(count)d %(items)s.")
        for notice, level in (
            (template % {"count": 3, "items": "widgets"}, messages.SUCCESS),
            (template % {"count": 3, "items": "category"}, messages.SUCCESS),
            (template % {"count": 3, "items": "categories"}, messages.WARNING),
            ("Deleted 3 categories in a different way.", messages.SUCCESS),
        ):
            model_admin.message_user(request, notice, level)
            notify.assert_called_once_with(request, notice, level, "", False)
            notify.reset_mock()


@pytest.mark.parametrize(
    ("language", "expected"),
    [("ar", "اكتمل التحديث: فئتان."), ("en", "2 categories updated successfully.")],
)
def test_bulk_action_counts_only_rows_changed(
    admin_client, settings, action_page, monkeypatch, language, expected
):
    admin_client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
    monkeypatch.setattr(Category._meta, "verbose_name", "فئة" if language == "ar" else "category")
    monkeypatch.setattr(
        Category._meta, "verbose_name_plural", "فئات" if language == "ar" else "categories"
    )
    selected = [Category.objects.create(name=str(n), is_featured=n == 0).pk for n in range(3)]
    keep = Category.objects.create(name="Keep", is_featured=False)
    result = admin_client.post(
        action_page,
        {"action": "feature_categories", ACTION_CHECKBOX_NAME: selected, "index": "0"},
        follow=True,
    )
    assert [(m.level, str(m)) for m in messages.get_messages(result.wsgi_request)] == [
        (messages.SUCCESS, expected)
    ]
    assert Category.objects.filter(is_featured=True).count() == 3
    keep.refresh_from_db()
    assert not keep.is_featured


def test_admin_can_supply_its_own_message_and_uses_the_registered_verbose_name(monkeypatch, rf):
    class CountAdmin(ArabicCountMessagesMixin, admin.ModelAdmin):
        message_user = Mock()

    request = rf.get("/")
    model_admin = CountAdmin(Category, admin.AdminSite())
    monkeypatch.setattr(Category._meta, "verbose_name", "file")
    with override("ar"):
        model_admin.message_count(request, 10, "نُشر: %(count)s.")
        model_admin.message_user.assert_called_once_with(
            request, "نُشر: ١٠ ملفات.", messages.SUCCESS
        )
        model_admin.message_user.reset_mock()
        monkeypatch.setattr(Category._meta, "verbose_name", "category")
        model_admin.message_count(request, 0)
        model_admin.message_user.assert_called_once_with(
            request, "اكتمل التحديث: 0 categories.", messages.SUCCESS
        )


def test_admin_respects_action_permissions_and_custom_delete(rf):
    class DeniedAdmin(ArabicCountMessagesMixin, admin.ModelAdmin):
        def has_delete_permission(self, request, obj=None):
            return False

    class CustomAdmin(ArabicCountMessagesMixin, admin.ModelAdmin):
        actions = ("delete_selected",)

        @admin.action(description="Custom delete")
        def delete_selected(self, request, queryset):
            return None

    def action_fn(entry):
        return entry[0] if isinstance(entry, tuple) else entry.func

    request = rf.get("/")
    site = admin.AdminSite()
    with override("ar"):
        assert "delete_selected" not in DeniedAdmin(Category, site).get_actions(request)
        assert (
            action_fn(CustomAdmin(Category, site).get_actions(request)["delete_selected"])
            is CustomAdmin.delete_selected
        )
    with override("en"):
        granted = DeniedAdmin(Category, site)
        granted.has_delete_permission = lambda request: True
        assert action_fn(granted.get_actions(request)["delete_selected"]) is delete_selected


@pytest.mark.parametrize(
    ("singular", "plural", "expected"),
    [("مهندس", "مهندسون", "٣ مهندسين"), ("عين", "عيون", "٣ عيون")],
)
def test_verbose_names_handle_regular_and_broken_plurals(monkeypatch, singular, plural, expected):
    monkeypatch.setattr(Category._meta, "verbose_name", singular)
    monkeypatch.setattr(Category._meta, "verbose_name_plural", plural)
    with override("ar"):
        assert count_phrase(3, counting._model_noun(Category)) == expected


def test_legacy_action_override_still_accepts_list_actions(rf):
    class LegacyAdmin(admin.ModelAdmin):
        def get_actions(self, request):
            return {"legacy": (None, "legacy", "Legacy action")}

    class CountAdmin(ArabicCountMessagesMixin, LegacyAdmin):
        pass

    model_admin = CountAdmin(Category, admin.AdminSite())
    request = rf.get("/")
    with override("ar"):
        assert "legacy" in model_admin.get_actions(request, SimpleNamespace(name="CHANGE_LIST"))
        assert model_admin.get_actions(request, SimpleNamespace(name="CHANGE_FORM")) == {}
