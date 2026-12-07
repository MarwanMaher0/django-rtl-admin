"""Isolated admin site for SMS segment counting."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import SmsAdminMixin

from .models import SmsMessage


class SmsMessageAdmin(SmsAdminMixin, admin.ModelAdmin):
    list_display = ("name", "body")
    sms_fields = ("body", "note")
    sms_max_segments = 3


site = admin.AdminSite(name="sms_admin")
site.register(SmsMessage, SmsMessageAdmin)

urlpatterns = [
    path("sms-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
