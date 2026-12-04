"""Tests for BilingualField, bilingual() helper, |bilingual filter, BilingualAdminMixin, and E007."""

from __future__ import annotations

import importlib
import sys
from io import StringIO

import pytest
from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.checks import Error, run_checks
from django.core.management import call_command
from django.db import models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ProjectState
from django.template import Context, Template
from django.test import RequestFactory, override_settings
from django.test.utils import isolate_apps
from django.urls import reverse
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import BidiSafeAdminMixin, BilingualAdminMixin, BilingualField, bilingual
from django_rtl_admin.bilingual import (
    BilingualDescriptor,
    check_bilingual_model,
    check_bilingual_models,
    get_bilingual_fields,
)
from tests.testapp.models import BilingualCategory, BilingualProduct, Category

User = get_user_model()


# ---------------------------------------------------------------------------
# Public API & column creation
# ---------------------------------------------------------------------------


def test_public_exports_and_lazy_mixin():
    assert django_rtl_admin.BilingualField is BilingualField
    assert django_rtl_admin.bilingual is bilingual
    assert django_rtl_admin.BilingualAdminMixin is BilingualAdminMixin
    assert "BilingualField" in django_rtl_admin.__all__
    assert "BilingualAdminMixin" in django_rtl_admin.__all__
    assert "bilingual" in django_rtl_admin.__all__
    assert "BilingualAdminMixin" in django_rtl_admin._LAZY


def test_contributes_charfield_and_textfield_columns():
    title_ar = BilingualProduct._meta.get_field("title_ar")
    title_en = BilingualProduct._meta.get_field("title_en")
    desc_ar = BilingualProduct._meta.get_field("description_ar")
    desc_en = BilingualProduct._meta.get_field("description_en")

    assert isinstance(title_ar, models.CharField)
    assert isinstance(title_en, models.CharField)
    assert title_ar.max_length == 200
    assert title_en.max_length == 200
    assert title_ar.blank is False
    assert title_en.blank is True
    assert title_ar.default == ""
    assert title_en.default == ""

    assert isinstance(desc_ar, models.TextField)
    assert isinstance(desc_en, models.TextField)
    assert desc_ar.blank is True
    assert desc_en.blank is True

    cat_ar = BilingualCategory._meta.get_field("name_ar")
    cat_en = BilingualCategory._meta.get_field("name_en")
    assert cat_ar.blank is True
    assert cat_en.blank is False

    # The logical names are descriptors, not columns in _meta.local_fields.
    local_names = {f.name for f in BilingualProduct._meta.local_fields}
    assert {"title_ar", "title_en", "description_ar", "description_en"} <= local_names
    assert "title" not in local_names
    assert "description" not in local_names
    assert isinstance(BilingualProduct.title, BilingualDescriptor)
    assert isinstance(BilingualProduct.description, BilingualDescriptor)


def test_invalid_field_class_raises_type_error():
    with pytest.raises(TypeError, match=r"CharField or models\.TextField"):
        BilingualField(field_class=models.IntegerField)
    with pytest.raises(TypeError, match=r"CharField or models\.TextField"):
        BilingualField(field_class="CharField")  # type: ignore[arg-type]


@isolate_apps("tests.testapp")
def test_db_index_default_and_editable_forwarded():
    class IndexedModel(models.Model):
        label = BilingualField(
            max_length=50,
            db_index=True,
            default="n/a",
            editable=False,
        )

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.label

    ar = IndexedModel._meta.get_field("label_ar")
    en = IndexedModel._meta.get_field("label_en")
    assert ar.db_index is True
    assert en.db_index is True
    assert ar.default == "n/a"
    assert en.default == "n/a"
    assert ar.editable is False
    assert en.editable is False


@isolate_apps("tests.testapp")
def test_abstract_model_inheritance_preserves_bilingual_specs_and_columns():
    class BaseNamed(models.Model):
        title = BilingualField(max_length=120, required="ar")

        class Meta:
            abstract = True
            app_label = "testapp"

    class ConcreteNamed(BaseNamed):
        code = models.CharField(max_length=20)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    specs = get_bilingual_fields(ConcreteNamed)
    assert "title" in specs
    assert ConcreteNamed._meta.get_field("title_ar").max_length == 120
    assert ConcreteNamed._meta.get_field("title_en").max_length == 120
    assert check_bilingual_model(ConcreteNamed) == []


@pytest.mark.django_db
def test_migration_stability_across_runs_and_languages(tmp_path, monkeypatch):
    """makemigrations writes only plain _ar/_en columns and stays stable across languages."""
    migrations_pkg = tmp_path / "bilingual_mig_pkg"
    migrations_pkg.mkdir()
    (migrations_pkg / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))

    with override_settings(MIGRATION_MODULES={"testapp": "bilingual_mig_pkg"}):
        with override("en"):
            stdout = StringIO()
            call_command("makemigrations", "testapp", verbosity=0, stdout=stdout)

        migration_files = sorted(p for p in migrations_pkg.glob("*.py") if p.name != "__init__.py")
        assert len(migration_files) == 1
        source = migration_files[0].read_text(encoding="utf-8")
        assert "'title_ar'" in source
        assert "'title_en'" in source
        assert "'description_ar'" in source
        assert "'description_en'" in source
        assert "BilingualField" not in source

        importlib.invalidate_caches()
        for lang in ("en", "ar", "ar-eg"):
            with override(lang):
                call_command("makemigrations", "testapp", "--check", "--dry-run", verbosity=0)

        # Verify autodetector produces zero changes from the loaded migration graph.
        loader = MigrationLoader(None, ignore_no_migrations=True)
        autodetector = MigrationAutodetector(
            loader.project_state(),
            ProjectState.from_apps(apps),
        )
        assert autodetector.changes(graph=loader.graph) == {}

    # Clean up dynamically imported package from sys.modules.
    for mod_name in [
        m for m in sys.modules if m == "bilingual_mig_pkg" or m.startswith("bilingual_mig_pkg.")
    ]:
        sys.modules.pop(mod_name, None)


# ---------------------------------------------------------------------------
# Descriptor & bilingual() helper fallback
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lang", "ar", "en", "expected"),
    [
        ("ar", "كتاب", "Book", "كتاب"),
        ("ar-eg", "كتاب", "Book", "كتاب"),
        ("ar", "", "Book", "Book"),
        ("ar", "   ", "Book", "Book"),
        ("ar", "", "", ""),
        ("en", "كتاب", "Book", "Book"),
        ("en-us", "كتاب", "Book", "Book"),
        ("en", "كتاب", "", "كتاب"),
        ("en", "كتاب", "  \t ", "كتاب"),
        ("en", "", "", ""),
        # Third language falls back to LANGUAGE_CODE ("en" in tests/settings.py), then other side.
        ("fr", "كتاب", "Book", "Book"),
        ("he", "كتاب", "Book", "Book"),
        ("fr", "كتاب", "", "كتاب"),
        ("fr", "", "Book", "Book"),
        ("fr", "", "", ""),
    ],
)
def test_descriptor_fallback_in_ar_en_and_third_language(lang, ar, en, expected):
    product = BilingualProduct(title_ar=ar, title_en=en)
    with override(lang):
        assert product.title == expected


def test_descriptor_third_language_respects_arabic_language_code():
    product = BilingualProduct(title_ar="كتاب", title_en="Book")
    with override_settings(LANGUAGE_CODE="ar-sa"):
        with override("fr"):
            assert product.title == "كتاب"
        with override(None):
            assert product.title == "كتاب"
        product_en_only = BilingualProduct(title_ar="", title_en="Book")
        with override("fr"):
            assert product_en_only.title == "Book"


def test_descriptor_third_language_non_ar_en_language_code_defaults_to_en():
    product = BilingualProduct(title_ar="كتاب", title_en="Book")
    with override_settings(LANGUAGE_CODE="fr"):
        with override("de"):
            assert product.title == "Book"


def test_descriptor_is_read_only():
    product = BilingualProduct(title_ar="كتاب", title_en="Book")
    with pytest.raises(AttributeError, match="read-only"):
        product.title = "Other"  # type: ignore[misc]
    with pytest.raises(AttributeError, match="read-only"):
        del product.title


def test_bilingual_helper_explicit_language_and_types():
    assert bilingual("كتاب", "Book", language="ar") == "كتاب"
    assert bilingual("كتاب", "Book", language="ar_EG") == "كتاب"
    assert bilingual("كتاب", "Book", language="en") == "Book"
    assert bilingual(None, "Book", language="ar") == "Book"
    assert bilingual("كتاب", None, language="en") == "كتاب"
    assert bilingual(None, None, language="ar") == ""
    assert bilingual(123, 456, language="ar") == "123"
    assert bilingual(123, 456, language="en") == "456"

    safe_ar = mark_safe("<b>كتاب</b>")
    result = bilingual(safe_ar, "<b>Book</b>", language="ar")
    assert isinstance(result, SafeString)
    assert result == "<b>كتاب</b>"


# ---------------------------------------------------------------------------
# |bilingual template filter with autoescape on and off
# ---------------------------------------------------------------------------


def _render(template_source: str, context: dict[str, object]) -> str:
    return Template("{% load rtl_admin %}" + template_source).render(Context(context))


def test_bilingual_filter_active_languages_and_formats():
    ctx = {
        "ar": "المنتج",
        "en": "Product",
        "pair": ("المنتج", "Product"),
        "mapping": {"ar": "المنتج", "en": "Product"},
    }
    with override("ar"):
        assert _render("{{ ar|bilingual:en }}", ctx) == "المنتج"
        assert _render("{{ pair|bilingual }}", ctx) == "المنتج"
        assert _render("{{ mapping|bilingual }}", ctx) == "المنتج"
        assert _render("{{ ''|bilingual:en }}", ctx) == "Product"
    with override("en"):
        assert _render("{{ ar|bilingual:en }}", ctx) == "Product"
        assert _render("{{ pair|bilingual }}", ctx) == "Product"
        assert _render("{{ mapping|bilingual }}", ctx) == "Product"
        assert _render("{{ ar|bilingual:'' }}", ctx) == "المنتج"
    with override("fr"):
        assert _render("{{ ar|bilingual:en }}", ctx) == "Product"
        assert _render("{{ ar|bilingual:'' }}", ctx) == "المنتج"


def test_bilingual_filter_autoescape_on_and_off():
    unsafe_ar = "<script>alert('ar')</script>"
    unsafe_en = "<b>A & B</b>"
    safe_ar = mark_safe("<em>مرحبا</em>")

    with override("ar"):
        # Autoescape on (default): escapes unsafe text.
        assert _render("{{ ar|bilingual:en }}", {"ar": unsafe_ar, "en": unsafe_en}) == (
            "&lt;script&gt;alert(&#x27;ar&#x27;)&lt;/script&gt;"
        )
        # SafeString stays safe when chosen.
        assert _render("{{ ar|bilingual:en }}", {"ar": safe_ar, "en": unsafe_en}) == (
            "<em>مرحبا</em>"
        )
        # Autoescape off: leaves raw HTML unescaped.
        assert (
            _render(
                "{% autoescape off %}{{ ar|bilingual:en }}{% endautoescape %}",
                {"ar": unsafe_ar, "en": unsafe_en},
            )
            == unsafe_ar
        )

    with override("en"):
        # Critical security test: a safe first argument must NOT mark an unsafe fallback safe.
        assert _render("{{ ar|bilingual:en }}", {"ar": safe_ar, "en": unsafe_en}) == (
            "&lt;b&gt;A &amp; B&lt;/b&gt;"
        )
        # Autoescape off outputs raw fallback.
        assert (
            _render(
                "{% autoescape off %}{{ ar|bilingual:en }}{% endautoescape %}",
                {"ar": safe_ar, "en": unsafe_en},
            )
            == unsafe_en
        )


# ---------------------------------------------------------------------------
# System check rtl_admin.E007
# ---------------------------------------------------------------------------


@isolate_apps("tests.testapp")
@pytest.mark.parametrize("bad_required", ["fr", "both", "", True, False, 1, ["ar"]])
def test_system_check_e007_invalid_required(bad_required):
    class BadRequiredModel(models.Model):
        title = BilingualField(max_length=100, required=bad_required)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    errors = check_bilingual_model(BadRequiredModel)
    assert len(errors) == 1
    assert isinstance(errors[0], Error)
    assert errors[0].id == "rtl_admin.E007"
    assert errors[0].obj is BadRequiredModel
    assert "required" in errors[0].msg


@isolate_apps("tests.testapp")
@pytest.mark.parametrize("valid_required", ["ar", "en", None])
def test_system_check_e007_valid_required_passes(valid_required):
    class ValidRequiredModel(models.Model):
        title = BilingualField(max_length=100, required=valid_required)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    assert check_bilingual_model(ValidRequiredModel) == []


@isolate_apps("tests.testapp")
def test_system_check_e007_clashes_with_preexisting_ar_column():
    class PreClashArModel(models.Model):
        title_ar = models.CharField(max_length=50)
        title = BilingualField(max_length=100)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    errors = check_bilingual_model(PreClashArModel)
    assert [e.id for e in errors] == ["rtl_admin.E007"]
    assert "'title_ar'" in errors[0].msg


@isolate_apps("tests.testapp")
def test_system_check_e007_clashes_with_preexisting_en_column():
    class PreClashEnModel(models.Model):
        title_en = models.CharField(max_length=50)
        title = BilingualField(max_length=100)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    errors = check_bilingual_model(PreClashEnModel)
    assert [e.id for e in errors] == ["rtl_admin.E007"]
    assert "'title_en'" in errors[0].msg


@isolate_apps("tests.testapp")
def test_system_check_e007_clashes_with_postdeclared_column():
    class PostClashModel(models.Model):
        title = BilingualField(max_length=100)
        title_en = models.CharField(max_length=50)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    errors = check_bilingual_model(PostClashModel)
    assert [e.id for e in errors] == ["rtl_admin.E007"]
    assert "'title_en'" in errors[0].msg


@isolate_apps("tests.testapp")
def test_system_check_e007_clashes_with_inherited_field():
    class ParentModel(models.Model):
        title_ar = models.CharField(max_length=50)

        class Meta:
            abstract = True
            app_label = "testapp"

    class ChildClashModel(ParentModel):
        title = BilingualField(max_length=100)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    errors = check_bilingual_model(ChildClashModel)
    assert [e.id for e in errors] == ["rtl_admin.E007"]
    assert "'title_ar'" in errors[0].msg


@isolate_apps("tests.testapp")
def test_system_check_e007_clashes_with_logical_name_field():
    class ParentLogicalModel(models.Model):
        title = models.CharField(max_length=50)

        class Meta:
            abstract = True
            app_label = "testapp"

    class ChildLogicalClash(ParentLogicalModel):
        title = BilingualField(max_length=100)  # type: ignore[assignment]

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self) -> str:
            return self.title

    errors = check_bilingual_model(ChildLogicalClash)
    assert [e.id for e in errors] == ["rtl_admin.E007"]
    assert "'title'" in errors[0].msg


def test_system_check_registered_in_django_checks():
    assert check_bilingual_models() == []
    testapp_config = apps.get_app_config("testapp")
    assert check_bilingual_models([testapp_config]) == []
    assert [issue for issue in run_checks() if issue.id == "rtl_admin.E007"] == []


# ---------------------------------------------------------------------------
# BilingualAdminMixin: form layout, attributes, labels, and validation
# ---------------------------------------------------------------------------


@pytest.fixture
def staff_client(client, db):
    user = User.objects.create_superuser("bilingual_admin", "a@example.com", "secret")
    client.force_login(user)
    return client


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_admin_form_groups_pair_and_sets_dir_lang_and_labels(staff_client):
    add_url = reverse("bilingual_admin:testapp_bilingualproduct_add")

    with override("en"):
        response = staff_client.get(add_url)
    assert response.status_code == 200
    html = response.content.decode("utf-8")

    # Grouped into one form-row carrying both fields.
    assert "field-title_ar field-title_en" in html
    assert "field-description_ar field-description_en" in html

    # Explicit dir and lang attributes on both inputs.
    assert 'name="title_ar"' in html
    assert 'dir="rtl"' in html
    assert 'lang="ar"' in html
    assert 'name="title_en"' in html
    assert 'dir="ltr"' in html
    assert 'lang="en"' in html

    # Translated labels in English.
    assert "Title (Arabic):" in html
    assert "Title (English):" in html
    assert "Description (Arabic):" in html
    assert "Description (English):" in html
    assert "Product title in Arabic and English." in html

    # Translated labels in Arabic.
    ar_response = staff_client.get(add_url, HTTP_ACCEPT_LANGUAGE="ar")
    assert ar_response.status_code == 200
    ar_html = ar_response.content.decode("utf-8")
    assert "Title (العربية):" in ar_html
    assert "Title (الإنجليزية):" in ar_html


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_admin_form_enforces_required_ar_side_with_translated_message(staff_client):
    add_url = reverse("bilingual_admin:testapp_bilingualproduct_add")

    # Missing Arabic fails in English with translated message.
    resp = staff_client.post(
        add_url, {"title_ar": "", "title_en": "Coffee"}, HTTP_ACCEPT_LANGUAGE="en"
    )
    assert resp.status_code == 200
    assert "The Arabic value is required." in resp.content.decode("utf-8")
    assert BilingualProduct.objects.count() == 0

    # Missing Arabic fails in Arabic with translated message.
    resp_ar = staff_client.post(
        add_url, {"title_ar": "", "title_en": "Coffee"}, HTTP_ACCEPT_LANGUAGE="ar"
    )
    assert resp_ar.status_code == 200
    assert "القيمة العربية مطلوبة." in resp_ar.content.decode("utf-8")
    assert BilingualProduct.objects.count() == 0

    # Supplying Arabic alone succeeds because English is optional.
    ok_resp = staff_client.post(
        add_url, {"title_ar": "قهوة", "title_en": ""}, HTTP_ACCEPT_LANGUAGE="en"
    )
    assert ok_resp.status_code == 302
    created = BilingualProduct.objects.get()
    assert created.title_ar == "قهوة"
    assert created.title_en == ""


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_admin_form_enforces_required_en_side_with_translated_message(staff_client):
    add_url = reverse("bilingual_admin:testapp_bilingualcategory_add")

    resp = staff_client.post(
        add_url, {"name_ar": "مشروبات", "name_en": ""}, HTTP_ACCEPT_LANGUAGE="en"
    )
    assert resp.status_code == 200
    assert "The English value is required." in resp.content.decode("utf-8")
    assert BilingualCategory.objects.count() == 0

    resp_ar = staff_client.post(
        add_url, {"name_ar": "مشروبات", "name_en": ""}, HTTP_ACCEPT_LANGUAGE="ar"
    )
    assert resp_ar.status_code == 200
    assert "القيمة الإنجليزية مطلوبة." in resp_ar.content.decode("utf-8")

    ok_resp = staff_client.post(
        add_url, {"name_ar": "", "name_en": "Beverages"}, HTTP_ACCEPT_LANGUAGE="en"
    )
    assert ok_resp.status_code == 302
    created = BilingualCategory.objects.get()
    assert created.name_ar == ""
    assert created.name_en == "Beverages"


def test_admin_mixin_grouping_fieldsets_exclude_and_readonly():
    rf = RequestFactory()
    request = rf.get("/")

    class ExplicitFieldsAdmin(BilingualAdminMixin, admin.ModelAdmin):
        fields = ("title", ("description", "sku"))

    class ExplicitFieldsetsAdmin(BilingualAdminMixin, admin.ModelAdmin):
        fieldsets = (
            ("Names", {"fields": ("title",)}),
            ("Details", {"fields": ("description", "sku")}),
        )

    class ExcludeLogicalAdmin(BilingualAdminMixin, admin.ModelAdmin):
        exclude = ("description",)

    class ExcludeHalfAdmin(BilingualAdminMixin, admin.ModelAdmin):
        fields = ("title", "sku")
        exclude = ("title_en",)

    class ReadonlyLogicalAdmin(BilingualAdminMixin, admin.ModelAdmin):
        fields = ("title", "sku")
        readonly_fields = ("title",)

    site = admin.AdminSite()
    ma_fields = ExplicitFieldsAdmin(BilingualProduct, site)
    assert ma_fields.get_fields(request) == [
        ("title_ar", "title_en"),
        ("description_ar", "description_en", "sku"),
    ]
    assert ma_fields.check() == []

    ma_fieldsets = ExplicitFieldsetsAdmin(BilingualProduct, site)
    assert ma_fieldsets.get_fieldsets(request) == [
        ("Names", {"fields": [("title_ar", "title_en")]}),
        ("Details", {"fields": [("description_ar", "description_en"), "sku"]}),
    ]
    assert ma_fieldsets.check() == []

    ma_exclude = ExcludeLogicalAdmin(BilingualProduct, site)
    assert ma_exclude.get_exclude(request) == ("description_ar", "description_en")
    assert ("description_ar", "description_en") not in ma_exclude.get_fields(request)

    ma_half = ExcludeHalfAdmin(BilingualProduct, site)
    assert ma_half.get_fields(request) == ["title_ar", "sku"]

    ma_ro = ReadonlyLogicalAdmin(BilingualProduct, site)
    assert ma_ro.get_readonly_fields(request) == ("title_ar", "title_en")
    assert ma_ro.get_fields(request) == [("title_ar", "title_en"), "sku"]


def test_admin_mixin_check_allows_logical_ordering_and_rejects_unknown():
    site = admin.AdminSite()

    class GoodOrderingAdmin(BilingualAdminMixin, admin.ModelAdmin):
        ordering = ("-title", "sku")

    class BadOrderingAdmin(BilingualAdminMixin, admin.ModelAdmin):
        ordering = ("nonexistent",)

    assert GoodOrderingAdmin(BilingualProduct, site).check() == []
    bad_errors = BadOrderingAdmin(BilingualProduct, site).check()
    assert [e.id for e in bad_errors] == ["admin.E033"]


# ---------------------------------------------------------------------------
# Changelist: search_fields, list_display, and ordering
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_changelist_search_over_both_columns_and_related(staff_client):
    drinks = BilingualCategory.objects.create(name_ar="مشروبات ساخنة", name_en="Hot Drinks")
    sweets = BilingualCategory.objects.create(name_ar="حلويات", name_en="Desserts")
    p_coffee = BilingualProduct.objects.create(
        title_ar="قهوة عربية", title_en="Arabic Coffee", sku="SKU-1", category=drinks
    )
    p_tea = BilingualProduct.objects.create(
        title_ar="شاي أخضر", title_en="Green Tea", sku="SKU-2", category=drinks
    )
    p_cake = BilingualProduct.objects.create(
        title_ar="كعكة التمر", title_en="Date Cake", sku="SKU-3", category=sweets
    )

    changelist_url = reverse("bilingual_admin:testapp_bilingualproduct_changelist")

    # Search Arabic title column.
    resp_ar = staff_client.get(changelist_url, {"q": "قهوة"})
    assert list(resp_ar.context["cl"].result_list) == [p_coffee]

    # Search English title column.
    resp_en = staff_client.get(changelist_url, {"q": "Green"})
    assert list(resp_en.context["cl"].result_list) == [p_tea]

    # Search related bilingual field in Arabic and English.
    resp_rel_ar = staff_client.get(changelist_url, {"q": "حلويات"})
    assert list(resp_rel_ar.context["cl"].result_list) == [p_cake]

    resp_rel_en = staff_client.get(changelist_url, {"q": "Hot Drinks"})
    assert set(resp_rel_en.context["cl"].result_list) == {p_coffee, p_tea}


def test_search_fields_preserves_lookup_prefixes():
    rf = RequestFactory()
    request = rf.get("/")
    site = admin.AdminSite()

    class PrefixedSearchAdmin(BilingualAdminMixin, admin.ModelAdmin):
        search_fields = ("^title", "=category__name", "sku")

    ma = PrefixedSearchAdmin(BilingualProduct, site)
    assert ma.get_search_fields(request) == (
        "^title_ar",
        "^title_en",
        "=category__name_ar",
        "=category__name_en",
        "sku",
    )


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_changelist_list_display_and_logical_ordering(staff_client):
    # Arabic order: أ < ب < ج ; English order: Zebra > Mango > Apple (intentionally opposite!)
    p1 = BilingualProduct.objects.create(title_ar="ألف", title_en="Zebra", sku="S1")
    p2 = BilingualProduct.objects.create(title_ar="باء", title_en="Mango", sku="S2")
    p3 = BilingualProduct.objects.create(title_ar="جيم", title_en="Apple", sku="S3")

    changelist_url = reverse("bilingual_admin:testapp_bilingualproduct_changelist")

    # In English, ordering=("title",) sorts by title_en -> Apple, Mango, Zebra.
    resp_en = staff_client.get(changelist_url, HTTP_ACCEPT_LANGUAGE="en")
    assert resp_en.status_code == 200
    cl_en = resp_en.context["cl"]
    assert list(cl_en.list_display) == ["action_checkbox", "title_ar", "title_en", "sku"]
    assert list(cl_en.result_list) == [p3, p2, p1]

    # In Arabic, ordering=("title",) sorts by title_ar -> ألف, باء, جيم.
    resp_ar = staff_client.get(changelist_url, HTTP_ACCEPT_LANGUAGE="ar")
    assert resp_ar.status_code == 200
    cl_ar = resp_ar.context["cl"]
    assert list(cl_ar.list_display) == ["action_checkbox", "title_ar", "title_en", "sku"]
    assert list(cl_ar.result_list) == [p1, p2, p3]

    # Clicking column headers sorts explicitly by title_ar (o=1) or title_en (o=2).
    resp_by_ar = staff_client.get(changelist_url, {"o": "1"}, HTTP_ACCEPT_LANGUAGE="en")
    assert list(resp_by_ar.context["cl"].result_list) == [p1, p2, p3]
    resp_by_en_desc = staff_client.get(changelist_url, {"o": "-2"}, HTTP_ACCEPT_LANGUAGE="en")
    assert list(resp_by_en_desc.context["cl"].result_list) == [p1, p2, p3]


def test_ordering_descending_and_list_display_links_and_sortable_by():
    rf = RequestFactory()
    request = rf.get("/")
    site = admin.AdminSite()

    class DetailedAdmin(BilingualAdminMixin, admin.ModelAdmin):
        list_display = ("title", "sku")
        list_display_links = ("title",)
        sortable_by = ("title",)
        ordering = ("-title",)

    ma = DetailedAdmin(BilingualProduct, site)
    assert ma.check() == []
    list_display = ma.get_list_display(request)
    assert list_display == ("title_ar", "title_en", "sku")
    assert ma.get_list_display_links(request, list_display) == ("title_ar", "title_en")
    assert ma.get_sortable_by(request) == ("title_ar", "title_en")

    with override("ar"):
        assert ma.get_ordering(request) == ("-title_ar", "-title_en")
    with override("en"):
        assert ma.get_ordering(request) == ("-title_en", "-title_ar")


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_combined_with_bidi_safe_admin_mixin_in_both_mro_orders(staff_client):
    p = BilingualProduct.objects.create(title_ar="أحمد", title_en="Ahmad", sku="SKU-9")

    # Combined site uses (BilingualAdminMixin, BidiSafeAdminMixin, ModelAdmin)
    url = reverse("bilingual_combined_admin:testapp_bilingualproduct_changelist")
    with override("ar"):
        resp = staff_client.get(url)
    assert resp.status_code == 200
    cl = resp.context["cl"]
    col_names = [getattr(col, "__name__", col) for col in cl.list_display]
    assert col_names == ["action_checkbox", "title_ar", "title_en", "sku"]
    assert list(cl.result_list) == [p]

    # Also test reverse MRO: (BidiSafeAdminMixin, BilingualAdminMixin, ModelAdmin)
    rf = RequestFactory()
    request = rf.get("/")
    site = admin.AdminSite()

    class ReverseCombinedAdmin(BidiSafeAdminMixin, BilingualAdminMixin, admin.ModelAdmin):
        list_display = ("title", "sku")

    ma = ReverseCombinedAdmin(BilingualProduct, site)
    entries = ma.get_list_display(request)
    assert [getattr(e, "__name__", e) for e in entries] == ["title_ar", "title_en", "sku"]


def test_admin_mixin_edge_cases_plain_model_and_partial_configs():
    rf = RequestFactory()
    request = rf.get("/")
    site = admin.AdminSite()

    # Model without any BilingualField passes through untouched.
    class PlainCategoryAdmin(BilingualAdminMixin, admin.ModelAdmin):
        exclude = ("is_featured",)
        list_display = ("name",)
        list_display_links = None
        sortable_by = None

    plain_ma = PlainCategoryAdmin(Category, site)
    assert plain_ma.check() == []
    assert plain_ma.get_exclude(request) == ("is_featured",)
    assert plain_ma.get_fields(request) == ["name"]
    assert plain_ma.get_fieldsets(request) == [(None, {"fields": ["name"]})]
    assert plain_ma.get_search_fields(request) == ()
    assert plain_ma.get_list_display(request) == ("name",)
    assert plain_ma.get_list_display_links(request, ("name",)) is None
    assert plain_ma.get_sortable_by(request) == ("name",)
    assert plain_ma.get_ordering(request) == ()

    # Partial pair, fully excluded logical field, and non-bilingual search/ordering terms.
    class EdgeProductAdmin(BilingualAdminMixin, admin.ModelAdmin):
        fields = ("title_ar", "description", "sku")
        exclude = ("description",)
        search_fields = ("missing__title", "sku__title", "category__id", "title")
        ordering = ("title", "sku")

    edge_ma = EdgeProductAdmin(BilingualProduct, site)
    assert edge_ma.get_fields(request) == ["title_ar", "sku"]
    assert edge_ma.get_search_fields(request) == (
        "missing__title",
        "sku__title",
        "category__id",
        "title_ar",
        "title_en",
    )
    with override("ar"):
        assert edge_ma.get_ordering(request) == ("title_ar", "title_en", "sku")
