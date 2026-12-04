"""Add a bilingual record in the admin and verify dir, lang, and saved values."""

import pytest
from django.urls import reverse

from tests.testapp.models import BilingualProduct

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.bilingual_urls")]


def test_bilingual_admin_add_form_dir_lang_and_save(open_admin, live_server_app):
    add_url = reverse("bilingual_admin:testapp_bilingualproduct_add")
    page = open_admin(add_url, lang="ar-eg")
    assert page.locator("html").get_attribute("dir") == "rtl"

    # Both inputs share a single form row and carry explicit dir/lang attributes.
    row = page.locator(".form-row.field-title_ar.field-title_en")
    assert row.count() == 1

    title_ar = page.locator("#id_title_ar")
    title_en = page.locator("#id_title_en")
    assert title_ar.get_attribute("dir") == "rtl"
    assert title_ar.get_attribute("lang") == "ar"
    assert title_en.get_attribute("dir") == "ltr"
    assert title_en.get_attribute("lang") == "en"

    desc_ar = page.locator("#id_description_ar")
    desc_en = page.locator("#id_description_en")
    assert desc_ar.get_attribute("dir") == "rtl"
    assert desc_ar.get_attribute("lang") == "ar"
    assert desc_en.get_attribute("dir") == "ltr"
    assert desc_en.get_attribute("lang") == "en"

    title_ar.fill("قهوة عربية مختصة")
    title_en.fill("Specialty Arabic Coffee")
    desc_ar.fill("تحميص خفيف بالهيل")
    desc_en.fill("Light roast with cardamom")
    page.locator("#id_sku").fill("CAF-001")

    page.locator('input[name="_save"]').click()
    page.wait_for_url("**" + reverse("bilingual_admin:testapp_bilingualproduct_changelist") + "**")

    with live_server_app.lock:
        saved = BilingualProduct.objects.get()
        assert saved.title_ar == "قهوة عربية مختصة"
        assert saved.title_en == "Specialty Arabic Coffee"
        assert saved.description_ar == "تحميص خفيف بالهيل"
        assert saved.description_en == "Light roast with cardamom"
        assert saved.sku == "CAF-001"
