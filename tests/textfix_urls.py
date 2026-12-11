from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import TextFixAdminMixin
from tests.testapp.models import Article, Thing

site = admin.AdminSite("textfix")


@admin.register(Thing, site=site)
class ThingAdmin(TextFixAdminMixin, admin.ModelAdmin):
    textfix_fields = ("name", "note")
    ordering = ("pk",)
    search_fields = ("name",)


@admin.register(Article, site=site)
class ArticleAdmin(TextFixAdminMixin, admin.ModelAdmin):
    textfix_fields = ("title", "slug")
    ordering = ("pk",)


urlpatterns = [
    path("admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
