"""Isolated admin site for filename integration tests."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin.filenames import SafeFileNameAdminMixin

from .filename_models import Attachment


class AttachmentAdmin(SafeFileNameAdminMixin, admin.ModelAdmin):
    safe_filename_fields = ("document",)
    list_display = ("title", "document", "other")
    list_display_links = ("document",)
    sortable_by = ("document",)


site = admin.AdminSite(name="filename_admin")
site.register(Attachment, AttachmentAdmin)
urlpatterns = [
    path("filename-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
