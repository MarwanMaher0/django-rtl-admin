"""Browse an Arabic changelist by Hijri year and month in a real browser."""

import pytest
from django.urls import reverse

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.hijri_filter_urls")]


def test_filter_changelist_by_hijri_month_in_arabic(open_admin, snapshot):
    page = open_admin(reverse("hijri_filter_admin:testapp_book_changelist"), lang="ar-eg")
    assert page.locator("html").get_attribute("dir") == "rtl"
    rows = page.locator("#result_list tbody tr")
    assert rows.count() == 12

    hijri = page.locator('#changelist-filter details[data-filter-title="published on"]')
    links = hijri.locator("li a")
    assert links.all_inner_texts() == [
        "أي تاريخ",
        "اليوم",
        "الشهر الهجري الحالي",
        "الشهر الهجري الماضي",
        "السنة الهجرية الحالية",
        # The twelve books were published between Jumada al-Akhirah 1445 and Rajab 1448.
        "١٤٤٨",
        "١٤٤٧",
        "١٤٤٦",
        "١٤٤٥",
    ]
    assert hijri.locator("li.selected a").all_inner_texts() == ["أي تاريخ"]

    hijri.get_by_role("link", name="١٤٤٥", exact=True).click()
    page.wait_for_url("**/?published_on__hijri_year=1445")
    assert rows.count() == 2
    months = links.all_inner_texts()[9:]
    assert len(months) == 12
    assert months[0] == "محرم ١٤٤٥" and months[9] == "شوال ١٤٤٥" and months[11] == "ذو الحجة ١٤٤٥"

    # 10 April 2024 is 1 Shawwal 1445: the first day of the month is inside it.
    hijri.get_by_role("link", name="شوال ١٤٤٥", exact=True).click()
    page.wait_for_url("**/?published_on__hijri_month=10&published_on__hijri_year=1445")
    assert page.locator("#result_list tbody th a").all_inner_texts() == ["A Brief History of Time"]
    assert page.locator("#result_list tbody td.field-published_on").count() == 1
    assert hijri.locator("li.selected a").all_inner_texts() == ["شوال ١٤٤٥"]
    snapshot(page, "hijri-month")

    hijri.get_by_role("link", name="جمادى الآخرة ١٤٤٥", exact=True).click()
    page.wait_for_url("**/?published_on__hijri_month=6&published_on__hijri_year=1445")
    assert page.locator("#result_list tbody th a").all_inner_texts() == ["مقدمة ابن خلدون"]

    # A choice that follows the calendar links to a reserved word, not to
    # numbers, and closes the list of months. Its rows depend on the clock.
    hijri.get_by_role("link", name="السنة الهجرية الحالية", exact=True).click()
    page.wait_for_url("**/?published_on__hijri_year=this-year")
    assert hijri.locator("li.selected a").all_inner_texts() == ["السنة الهجرية الحالية"]
    assert links.count() == 9

    hijri.get_by_role("link", name="أي تاريخ", exact=True).click()
    page.wait_for_url(lambda url: "hijri_year" not in url)
    assert rows.count() == 12
    assert not page.js_errors
