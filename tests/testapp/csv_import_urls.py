from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import CsvImportAdminMixin

from .models import Thing

site = admin.AdminSite("csv_import_admin")


@admin.register(Thing, site=site)
class CsvThingAdmin(CsvImportAdminMixin, admin.ModelAdmin):
    csv_import_fields = {
        "name": ("Name", "الاسم"),
        "quantity": ("Quantity", "الكمية"),
        "reference": ("Reference", "المرجع"),
    }
    list_display = ("name", "quantity", "reference")


custom_site = admin.AdminSite("custom_csv_import_admin")


@admin.register(Thing, site=custom_site)
class CustomCsvThingAdmin(CsvThingAdmin):
    csv_import_fields = CsvThingAdmin.csv_import_fields
    change_list_template = "admin/thing_csv_changelist.html"


urlpatterns = [
    path("admin/", site.urls),
    path("custom-admin/", custom_site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
