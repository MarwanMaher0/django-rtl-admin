"""Isolated admin site for the Arabic personal-name field and mixin."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import ArabicNameAdminMixin

from .names_models import Resident


class ResidentAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
    list_display = ("full_name", "city")
    search_fields = ("city",)
    arabic_name_fields = ("full_name",)


site = admin.AdminSite(name="names_admin")
site.register(Resident, ResidentAdmin)

urlpatterns = [
    path("names-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
