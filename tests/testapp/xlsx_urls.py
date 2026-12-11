"""Isolated admin site for XLSX export integration and browser tests."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import XlsxExportAdminMixin

from .models import Book


class XlsxBookAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
    list_display = ("title", "isbn", "status")
    xlsx_export_fields = (
        "book_title",
        "isbn",
        "category",
        "status",
        "published_on",
        "available_from",
        "launch_time",
        "price",
        "chapter_count",
    )

    @admin.display(description="العنوان")
    def book_title(self, obj):
        return obj.title

    @admin.display(description="عدد الفصول")
    def chapter_count(self, obj):
        return obj.chapter_set.count()


site = admin.AdminSite(name="xlsx_admin")
site.register(Book, XlsxBookAdmin)

urlpatterns = [
    path("xlsx-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
