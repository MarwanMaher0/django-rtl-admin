"""A separate admin site for the counted-message integration tests."""

from django.contrib import admin
from django.contrib.admin.utils import model_ngettext
from django.urls import path
from django.utils.translation import gettext

from django_rtl_admin import ArabicCountMessagesMixin
from tests.testapp.models import Category
from tests.urls import urlpatterns as base_patterns


class CountAdmin(ArabicCountMessagesMixin, admin.ModelAdmin):
    actions = ("feature_categories", "delete_featured_categories")

    @admin.action(description="Feature selected categories")
    def feature_categories(self, request, queryset):
        updated = queryset.filter(is_featured=False).update(is_featured=True)
        self.message_count(request, updated)

    @admin.action(description="Delete featured categories", permissions=["delete"])
    def delete_featured_categories(self, request, queryset):
        _, deleted_by_model = queryset.filter(is_featured=True).delete()
        count = deleted_by_model.get(self.opts.label, 0)
        self.message_user(
            request,
            gettext("Successfully deleted %(count)d %(items)s.")
            % {"count": count, "items": model_ngettext(self.opts, count)},
            "success",
            extra_tags="featured",
        )


site = admin.AdminSite("counts")
site.register(Category, CountAdmin)
urlpatterns = [path("counting/", site.urls), *base_patterns]
