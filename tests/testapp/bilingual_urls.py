"""Isolated admin site for bilingual field and mixin tests."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import BidiSafeAdminMixin, BilingualAdminMixin

from .models import BilingualCategory, BilingualProduct


class BilingualCategoryAdmin(BilingualAdminMixin, admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)
    ordering = ("name",)


class BilingualProductAdmin(BilingualAdminMixin, admin.ModelAdmin):
    list_display = ("title", "sku")
    search_fields = ("title", "category__name", "sku")
    ordering = ("title",)


class CombinedProductAdmin(BilingualAdminMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("title", "sku")
    search_fields = ("title", "sku")
    ordering = ("title",)


site = admin.AdminSite(name="bilingual_admin")
site.register(BilingualCategory, BilingualCategoryAdmin)
site.register(BilingualProduct, BilingualProductAdmin)

combined_site = admin.AdminSite(name="bilingual_combined_admin")
combined_site.register(BilingualProduct, CombinedProductAdmin)

urlpatterns = [
    path("bilingual-admin/", site.urls),
    path("bilingual-combined-admin/", combined_site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
