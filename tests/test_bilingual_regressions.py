"""Regression tests: declaration order of bilingual columns and overridden admin hooks."""

from __future__ import annotations

import inspect

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.checks import run_checks
from django.db import models
from django.db.migrations.state import ModelState
from django.test import RequestFactory
from django.test.utils import isolate_apps
from django.urls import reverse
from django.utils.translation import override

from django_rtl_admin import BilingualAdminMixin, BilingualField
from tests.testapp.models import BilingualProduct

User = get_user_model()


# ---------------------------------------------------------------------------
# Column order follows the declaration order
# ---------------------------------------------------------------------------


@isolate_apps("tests.testapp")
def test_columns_keep_declaration_position_in_meta_migrations_and_admin_form():
    class Ordered(models.Model):
        first = models.CharField(max_length=10)
        name = BilingualField(max_length=50)
        middle = models.CharField(max_length=10)
        desc = BilingualField(field_class=models.TextField)
        last = models.CharField(max_length=10)

        class Meta:
            app_label = "testapp"

        def __str__(self) -> str:
            return self.first

    expected = [
        "id",
        "first",
        "name_ar",
        "name_en",
        "middle",
        "desc_ar",
        "desc_en",
        "last",
    ]
    assert [f.name for f in Ordered._meta.fields] == expected
    assert list(ModelState.from_model(Ordered).fields) == expected

    class OrderedAdmin(BilingualAdminMixin, admin.ModelAdmin):
        pass

    ma = OrderedAdmin(Ordered, admin.AdminSite())
    assert ma.get_fields(RequestFactory().get("/")) == [
        "first",
        ("name_ar", "name_en"),
        "middle",
        ("desc_ar", "desc_en"),
        "last",
    ]


@isolate_apps("tests.testapp")
def test_columns_keep_declaration_position_in_abstract_bases():
    class OBase(models.Model):
        a0 = models.CharField(max_length=10)
        label = BilingualField(max_length=50)
        a1 = models.CharField(max_length=10)

        class Meta:
            abstract = True
            app_label = "testapp"

    class Child(OBase):
        c1 = models.CharField(max_length=10)

        class Meta:
            app_label = "testapp"

        def __str__(self) -> str:
            return self.c1

    assert [f.name for f in Child._meta.fields] == [
        "id",
        "a0",
        "label_ar",
        "label_en",
        "a1",
        "c1",
    ]


# ---------------------------------------------------------------------------
# Overridden admin hooks that return logical names
# ---------------------------------------------------------------------------

REQUEST = RequestFactory().get("/")


class _HookAdmin(BilingualAdminMixin, admin.ModelAdmin):
    def get_ordering(self, request):
        return ["-title"]

    def get_exclude(self, request, obj=None):
        return ["description"]

    def get_readonly_fields(self, request, obj=None):
        return ["title"]

    def get_search_fields(self, request):
        return ["title"]

    def get_list_display(self, request):
        return ["title", "sku"]


def test_overridden_hooks_are_expanded_and_stay_bound_methods():
    ma = _HookAdmin(BilingualProduct, admin.AdminSite())
    with override("ar"):
        assert ma.get_ordering(REQUEST) == ("-title_ar", "-title_en")
    with override("en"):
        assert ma.get_ordering(REQUEST) == ("-title_en", "-title_ar")
    assert ma.get_exclude(REQUEST) == ("description_ar", "description_en")
    assert ma.get_readonly_fields(REQUEST) == ("title_ar", "title_en")
    assert ma.get_search_fields(REQUEST) == ("title_ar", "title_en")
    assert ma.get_list_display(REQUEST) == ("title_ar", "title_en", "sku")

    # Django's admin checks read ``__func__``; the hooks must stay bound methods.
    assert inspect.ismethod(ma.get_list_display)
    assert ma.get_list_display.__func__ is not admin.ModelAdmin.get_list_display
    assert ma.check() == []


def test_hook_wrapping_is_idempotent_through_super_and_subclasses():
    class Sub(_HookAdmin):
        def get_ordering(self, request):
            return super().get_ordering(request)

    class Sub2(Sub):
        pass

    for cls in (Sub, Sub2):
        ma = cls(BilingualProduct, admin.AdminSite())
        with override("en"):
            assert ma.get_ordering(REQUEST) == ("-title_en", "-title_ar")
        assert ma.get_exclude(REQUEST) == ("description_ar", "description_en")


def test_hook_defined_on_a_base_before_the_mixin_is_expanded():
    class Hooks:
        def get_ordering(self, request):
            return ["title"]

    class Combined(Hooks, BilingualAdminMixin, admin.ModelAdmin):
        pass

    with override("en"):
        assert Combined(BilingualProduct, admin.AdminSite()).get_ordering(REQUEST) == (
            "title_en",
            "title_ar",
        )


def test_readonly_fields_attribute_with_logical_name_makes_both_columns_readonly():
    class ReadonlyAdmin(BilingualAdminMixin, admin.ModelAdmin):
        readonly_fields = ("title", "sku")

    ma = ReadonlyAdmin(BilingualProduct, admin.AdminSite())
    assert ma.get_readonly_fields(REQUEST) == ("title_ar", "title_en", "sku")
    form = ma.get_form(REQUEST)
    assert "title_ar" not in form.base_fields
    assert "title_en" not in form.base_fields
    assert ma.check() == []


def test_hook_admins_pass_system_checks_for_all_registered_sites():
    from tests.testapp.bilingual_urls import hooks_site, readonly_site

    for site in (hooks_site, readonly_site):
        for model_admin in site._registry.values():
            assert model_admin.check() == []
    assert not [i for i in run_checks() if i.id.startswith("admin.")]


@pytest.fixture
def staff_client(client, db):
    user = User.objects.create_superuser("hooks_admin", "h@example.com", "secret")
    client.force_login(user)
    return client


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_overridden_get_ordering_with_logical_name_does_not_500(staff_client):
    first = BilingualProduct.objects.create(title_ar="ألف", title_en="Apple", sku="A")
    second = BilingualProduct.objects.create(title_ar="باء", title_en="Banana", sku="B")
    url = reverse("bilingual_hooks_admin:testapp_bilingualproduct_changelist")
    response = staff_client.get(url, {"q": "Apple"}, HTTP_ACCEPT_LANGUAGE="en")
    assert response.status_code == 200
    assert list(response.context["cl"].result_list) == [first]
    response = staff_client.get(url, HTTP_ACCEPT_LANGUAGE="en")
    assert response.status_code == 200
    assert list(response.context["cl"].result_list) == [second, first]


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
def test_overridden_get_exclude_removes_the_pair_from_the_form(staff_client):
    url = reverse("bilingual_hooks_admin:testapp_bilingualproduct_add")
    html = staff_client.get(url).content.decode()
    assert 'name="title_ar"' in html
    assert 'name="description_ar"' not in html
    assert 'name="description_en"' not in html


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.bilingual_urls")
@pytest.mark.parametrize("site_name", ["bilingual_hooks_admin", "bilingual_readonly_admin"])
def test_readonly_logical_name_renders_pair_readonly_and_post_cannot_change_it(
    staff_client, site_name
):
    product = BilingualProduct.objects.create(title_ar="أصل", title_en="Original", sku="S1")
    url = reverse(f"{site_name}:testapp_bilingualproduct_change", args=[product.pk])
    html = staff_client.get(url).content.decode()
    assert 'name="title_ar"' not in html
    assert 'name="title_en"' not in html
    assert "أصل" in html
    assert "Original" in html

    response = staff_client.post(
        url,
        {
            "title_ar": "HACK",
            "title_en": "HACK",
            "description_ar": "",
            "description_en": "",
            "sku": "S2",
            "category": "",
        },
    )
    assert response.status_code == 302
    product.refresh_from_db()
    assert (product.title_ar, product.title_en, product.sku) == ("أصل", "Original", "S2")
