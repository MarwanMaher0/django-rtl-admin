"""Exercise the stock delete-confirmation flow with Arabic counted messages."""

import pytest

from django_rtl_admin import ArabicNoun
from tests.testapp.models import Category

pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.e2e


def test_delete_three_categories_in_arabic(open_admin, settings, monkeypatch):
    from playwright.sync_api import expect

    settings.ROOT_URLCONF = "tests.counting_urls"
    monkeypatch.setattr(
        Category, "arabic_noun", ArabicNoun("فئة", "فئتان", "فئات", "feminine"), raising=False
    )
    page = open_admin("/counting/testapp/category/", lang="ar")
    expect(page.locator("html")).to_have_attribute("lang", "ar")
    boxes = page.locator("#result_list input.action-select")
    expect(boxes).to_have_count(3)
    for box in boxes.all():
        box.check()
    page.locator("select[name=action]").select_option("delete_selected")
    page.locator("button[name=index]").click()
    page.locator("form:has(input[name=post]) input[type=submit]").click()
    expect(page.locator(".messagelist .success")).to_have_text("اكتمل الحذف: ٣ فئات.")
    expect(boxes).to_have_count(0)
    assert not page.js_errors
