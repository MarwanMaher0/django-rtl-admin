"""Two isolated admin sites exercise ArabicSlugField with and without the mixin."""

from django import forms
from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import ArabicSlugField, BidiSafeAdminMixin

from .models import SlugPreview


class PreviewAdmin(admin.ModelAdmin):
    prepopulated_fields = dict.fromkeys(("unicode_slug", "latin_slug", "legacy_slug"), ("title",))


class MixinPreviewAdmin(BidiSafeAdminMixin, PreviewAdmin):
    # Neither widget contributes slug media; the mixin must register it.
    formfield_overrides = {ArabicSlugField: {"widget": forms.TextInput}}


plain = admin.AdminSite(name="plain_preview")
plain.register(SlugPreview, PreviewAdmin)
mixin = admin.AdminSite(name="mixin_preview")
mixin.register(SlugPreview, MixinPreviewAdmin)

urlpatterns = [
    path("preview/", plain.urls),
    path("mixin-preview/", mixin.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
