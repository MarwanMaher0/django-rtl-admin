"""Save a Latin-typed plate in admin and find it by searching the Arabic form."""

import pytest
from django.urls import reverse

from tests.testapp.models import Vehicle

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.plate_urls")]


def test_save_latin_plate_and_find_by_arabic_search(open_admin, live_server_app):
    with live_server_app.lock:
        Vehicle.objects.create(label="Other", plate="ه و ى 9876")

    add_url = reverse("plate_admin:testapp_vehicle_add")
    page = open_admin(add_url, lang="ar")
    assert page.locator("html").get_attribute("dir") == "rtl"

    page.locator("#id_label").fill("Riyadh fleet")
    plate_input = page.locator("#id_plate")
    plate_input.fill("1234-abj")

    page.locator('input[name="_save"]').click()
    changelist_url = reverse("plate_admin:testapp_vehicle_changelist")
    page.wait_for_url("**" + changelist_url)

    with live_server_app.lock:
        saved = Vehicle.objects.get(label="Riyadh fleet")
    assert saved.plate == "ا ب ح 1234"

    # Search using the Arabic form with Arabic-Indic digits.
    search_box = page.locator("#searchbar")
    search_box.fill("ا ب ح ١٢٣٤")
    search_box.press("Enter")
    page.wait_for_load_state("networkidle")

    rows = page.locator("#result_list tbody tr")
    assert rows.count() == 1
    assert "Riyadh fleet" in rows.first.inner_text()
    assert "ا ب ح 1234" in rows.first.inner_text()
    assert not page.js_errors
