"""Isolated admin site for exercising the opt-in DateField override."""

from django.contrib import admin
from django.db import models
from django.urls import include, path

from django_rtl_admin import hijri_date_formfield

from .models import Book


class HijriBookAdmin(admin.ModelAdmin):
    fields = ("published_on",)
    formfield_overrides = {models.DateField: {"form_class": hijri_date_formfield}}


site = admin.AdminSite(name="hijri_admin")
site.register(Book, HijriBookAdmin)

urlpatterns = [
    path("hijri-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
