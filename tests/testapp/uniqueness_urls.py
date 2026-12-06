"""Isolated admin site for the Arabic uniqueness tests."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import ArabicUniqueAdminMixin

from .models import Imprint, Member, Publisher, Tenant


class PublisherAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    list_display = ("name", "city")


class ImprintAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    list_display = ("id", "name", "is_active")
    list_editable = ("name",)


class MemberAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    list_display = ("name", "tenant")


class MemberInline(admin.TabularInline):
    model = Member
    extra = 0


class TenantAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    inlines = (MemberInline,)


class PlainImprintAdmin(admin.ModelAdmin):
    """Without the mixin, to show the 500 it prevents."""


site = admin.AdminSite(name="uniqueness_admin")
site.register(Publisher, PublisherAdmin)
site.register(Imprint, ImprintAdmin)
site.register(Member, MemberAdmin)
site.register(Tenant, TenantAdmin)

plain_site = admin.AdminSite(name="uniqueness_plain_admin")
plain_site.register(Imprint, PlainImprintAdmin)

urlpatterns = [
    path("uniqueness-admin/", site.urls),
    path("uniqueness-plain-admin/", plain_site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
