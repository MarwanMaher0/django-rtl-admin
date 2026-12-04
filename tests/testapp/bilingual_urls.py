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


class HookedProductAdmin(BilingualAdminMixin, admin.ModelAdmin):
    """Overrides hooks and returns logical names without calling ``super()``."""

    def get_list_display(self, request):
        return ["title", "sku"]

    def get_search_fields(self, request):
        return ["title", "sku"]

    def get_ordering(self, request):
        return ["-title"]

    def get_exclude(self, request, obj=None):
        return ["description"]

    def get_readonly_fields(self, request, obj=None):
        return ["title"] if obj is not None else []


class ReadonlyProductAdmin(BilingualAdminMixin, admin.ModelAdmin):
    readonly_fields = ("title",)


site = admin.AdminSite(name="bilingual_admin")
site.register(BilingualCategory, BilingualCategoryAdmin)
site.register(BilingualProduct, BilingualProductAdmin)

combined_site = admin.AdminSite(name="bilingual_combined_admin")
combined_site.register(BilingualProduct, CombinedProductAdmin)

hooks_site = admin.AdminSite(name="bilingual_hooks_admin")
hooks_site.register(BilingualProduct, HookedProductAdmin)

readonly_site = admin.AdminSite(name="bilingual_readonly_admin")
readonly_site.register(BilingualProduct, ReadonlyProductAdmin)

urlpatterns = [
    path("bilingual-hooks-admin/", hooks_site.urls),
    path("bilingual-readonly-admin/", readonly_site.urls),
    path("bilingual-admin/", site.urls),
    path("bilingual-combined-admin/", combined_site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
