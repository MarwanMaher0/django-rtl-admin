"""Isolated admin site for the Hijri date list filter."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import HijriDateListFilter, hijri_date_filter

from .models import Book, Review


class HijriFilterBookAdmin(admin.ModelAdmin):
    list_display = ("title", "published_on", "available_from")
    list_filter = (
        ("published_on", HijriDateListFilter),
        hijri_date_filter("available_from", title="Availability", years=2),
        "status",
    )


class HijriFilterReviewAdmin(admin.ModelAdmin):
    list_display = ("reviewer", "book")
    list_filter = (hijri_date_filter("book__published_on"),)


site = admin.AdminSite(name="hijri_filter_admin")
site.register(Book, HijriFilterBookAdmin)
site.register(Review, HijriFilterReviewAdmin)

urlpatterns = [
    path("hijri-filter-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
