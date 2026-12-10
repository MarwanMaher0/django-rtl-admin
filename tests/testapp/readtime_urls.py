"""Isolated admin site for reading-time integration and browser tests."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import ReadingTimeAdminMixin

from .models import Thing


class ReadingTimeThingAdmin(ReadingTimeAdminMixin, admin.ModelAdmin):
    list_display = ("name",)
    reading_time_fields = ("name", "note")
    readonly_fields = ("reference",)


site = admin.AdminSite(name="readtime_admin")
site.register(Thing, ReadingTimeThingAdmin)

urlpatterns = [
    path("readtime-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
