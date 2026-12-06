"""Isolated admin site to exercise opt-in duplicate reporting."""

from django.contrib.admin import AdminSite, ModelAdmin
from django.urls import include, path

from django_rtl_admin import DuplicateFinderAdminMixin

from .testapp.models import Contact


class DuplicateContactAdmin(DuplicateFinderAdminMixin, ModelAdmin):
    duplicate_fields = ("name",)


site = AdminSite("duplicate_admin")
site.register(Contact, DuplicateContactAdmin)

urlpatterns = [
    path("admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
