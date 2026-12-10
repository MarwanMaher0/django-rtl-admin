"""The reading-time column on a real Arabic change list."""

import pytest
from django.urls import reverse

from tests.testapp.models import Thing

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.readtime_urls")]


def test_arabic_change_list_shows_localized_reading_time(open_admin):
    from playwright.sync_api import expect

    Thing.objects.create(
        name="مقدمة الكتاب",
        note="<p>" + "كَلِمَة " * 398 + "</p><script>hidden text</script>",
    )
    Thing.objects.create(name="موجز")

    page = open_admin(reverse("readtime_admin:testapp_thing_changelist"), lang="ar", width=360)
    expect(page.locator("html")).to_have_attribute("lang", "ar")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    heading = page.locator("#result_list thead th.column-reading_time_display")
    expect(heading).to_have_count(1)
    expect(heading).to_have_text("مدة القراءة")

    rows = page.locator("#result_list tbody tr")
    for title, expected in [
        ("مقدمة الكتاب", "دقيقتان (٤٠٠ كلمة)"),
        ("موجز", "أقل من دقيقة (كلمة)"),
    ]:
        row = rows.filter(has=page.get_by_role("link", name=title, exact=True))
        cell = row.locator(".field-reading_time_display")
        expect(cell).to_be_visible()
        expect(cell).to_have_text(expected)
    assert not page.js_errors
