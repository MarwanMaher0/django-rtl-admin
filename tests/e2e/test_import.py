"""Two-step CSV import from an Arabic admin changelist in a real browser."""

from __future__ import annotations

import pytest

from tests.testapp.models import Thing

pytest.importorskip("playwright.sync_api")

pytestmark = pytest.mark.e2e

CHANGELIST = "/admin/testapp/thing/"


def test_csv_import_previews_windows_1256_then_saves_only_valid_rows(
    open_admin, settings, tmp_path
):
    settings.ROOT_URLCONF = "tests.testapp.csv_import_urls"
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}
    path = tmp_path / "things.csv"
    # Arabic commas separate the columns and also appear inside the quoted name.
    csv_text = "\r\n".join(
        ["\u200fالاسم،الكمية،المرجع", '"دفتر، أزرق"،12،\u200fINV-042', "صف تالف،خطأ،INV-043", ""]
    )
    path.write_bytes(csv_text.encode("windows-1256"))

    page = open_admin(CHANGELIST, lang="ar")
    page.get_by_role("link", name="استيراد CSV", exact=True).click()
    assert page.locator("html").get_attribute("lang") == "ar"
    assert page.locator("html").get_attribute("dir") == "rtl"
    page.get_by_label("ملف CSV").set_input_files(str(path))
    page.get_by_role("button", name="معاينة الملف", exact=True).click()

    preview = page.get_by_role("region", name="معاينة استيراد CSV", exact=True)
    assert preview.locator("thead th bdi").all_text_contents() == ["الاسم", "الكمية", "المرجع"]
    rows = preview.locator("tbody tr")
    assert rows.count() == 2
    valid = rows.filter(has_text="دفتر، أزرق")
    assert valid.locator("td > bdi").all_text_contents() == ["دفتر، أزرق", "12", "INV-042"]
    assert valid.get_by_role("cell", name="جاهز للاستيراد", exact=True).is_visible()
    invalid = rows.filter(has_text="صف تالف")
    assert invalid.locator("td > bdi").all_text_contents() == ["صف تالف", "خطأ", "INV-043"]
    assert invalid.locator(".errorlist li").is_visible()
    assert not Thing.objects.exists()
    assert page.locator('input[type="hidden"][name="confirm"]').input_value()

    page.get_by_role("button", name="تأكيد الاستيراد", exact=True).click()
    page.wait_for_url(f"**{CHANGELIST}")
    assert page.locator(".messagelist .success").inner_text() == (
        "اكتمل استيراد CSV. الصفوف المضافة: 1. الصفوف المتخطاة: 1."
    )
    assert list(Thing.objects.values_list("name", "quantity", "reference")) == [
        ("دفتر، أزرق", 12, "INV-042")
    ]
    assert not page.js_errors
