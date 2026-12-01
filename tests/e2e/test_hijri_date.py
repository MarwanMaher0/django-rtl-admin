"""Edit a Gregorian model date through the opt-in Arabic Hijri change form."""

from datetime import date

import pytest
from django.urls import reverse

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.hijri_urls")]


def test_change_date_using_arabic_indic_hijri_input(open_admin, e2e_data, live_server_app):
    book = e2e_data["book"]
    change_url = reverse("hijri_admin:testapp_book_change", args=[book.pk])
    page = open_admin(change_url, lang="ar-eg")
    assert page.locator("html").get_attribute("dir") == "rtl"
    field = page.locator("#id_published_on")
    assert field.get_attribute("dir") == "ltr"
    field.fill("١٤٤٥-٩-١")  # 1 Ramadan 1445 AH
    page.locator('input[name="_save"]').click()
    page.wait_for_url("**" + reverse("hijri_admin:testapp_book_changelist"))

    with live_server_app.lock:
        book.refresh_from_db()
    assert book.published_on == date(2024, 3, 11)

    page.goto(change_url)
    assert field.input_value() == "١٤٤٥/٠٩/٠١"
    assert not page.js_errors
