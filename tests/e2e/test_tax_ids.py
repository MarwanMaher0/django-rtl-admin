"""Save a synthetic Egyptian tax ID entered in the Arabic admin."""

import pytest
from django.urls import reverse

from tests.testapp.models import Taxpayer

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.tax_id_urls")]


def test_save_arabic_indic_tax_id_with_spaces_in_admin_change_form(open_admin, live_server_app):
    with live_server_app.lock:
        taxpayer = Taxpayer.objects.create(tax_id="987654321")

    change_url = reverse("tax_id_admin:testapp_taxpayer_change", args=[taxpayer.pk])
    page = open_admin(change_url, lang="ar-eg")
    assert page.locator("html").get_attribute("dir") == "rtl"

    field = page.locator("#id_tax_id")
    assert field.get_attribute("dir") == "ltr"
    typed = "٠١٢ ٣٤٥ ٦٧٨"
    field.clear()
    field.press_sequentially(typed)
    assert field.input_value() == typed

    page.locator('input[name="_save"]').click()
    page.wait_for_url("**" + reverse("tax_id_admin:testapp_taxpayer_changelist"))

    with live_server_app.lock:
        taxpayer.refresh_from_db()
    assert taxpayer.tax_id == "012345678"
    assert not page.js_errors
