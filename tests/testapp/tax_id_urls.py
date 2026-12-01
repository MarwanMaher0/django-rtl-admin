"""Isolated admin site for the opt-in tax ID form field."""

from django import forms
from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import TaxIDField

from .models import Taxpayer


class TaxpayerAdminForm(forms.ModelForm):
    tax_id = TaxIDField(country="EG", max_length=9)

    class Meta:
        model = Taxpayer
        fields = ("tax_id",)


class TaxpayerAdmin(admin.ModelAdmin):
    form = TaxpayerAdminForm


site = admin.AdminSite(name="tax_id_admin")
site.register(Taxpayer, TaxpayerAdmin)

urlpatterns = [
    path("tax-id-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
