"""Isolated admin site for Arabic collation: letter index and changelist ordering."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import ArabicLetterListFilter, ArabicOrderingAdminMixin

from .models import Book


class TitleLetterFilter(ArabicLetterListFilter):
    field_name = "title"


class CollationBookAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
    arabic_ordering_fields = ("title",)
    list_display = ("title", "isbn")
    list_filter = (TitleLetterFilter,)
    list_per_page = 50


site = admin.AdminSite(name="collation_admin")
site.register(Book, CollationBookAdmin)

urlpatterns = [
    path("collation-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
