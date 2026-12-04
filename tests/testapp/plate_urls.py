"""Isolated admin site for vehicle registration plates."""

from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import BidiSafeAdminMixin

from .models import Vehicle


class VehicleAdmin(BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("label", "plate", "egypt_plate")
    search_fields = ("plate", "egypt_plate", "label")


site = admin.AdminSite(name="plate_admin")
site.register(Vehicle, VehicleAdmin)

urlpatterns = [
    path("plate-admin/", site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
