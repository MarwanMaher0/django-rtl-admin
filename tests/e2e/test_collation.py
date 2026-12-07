"""Browse an Arabic changelist by letter in a real browser."""

import pytest
from django.urls import reverse

from django_rtl_admin.collation import arabic_sort_key

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.collation_urls")]

TITLES = [
    "مقدمة ابن خلدون",
    "Pride and Prejudice",
    "ألف ليلة وليلة",
    "A Brief History of Time",
    "رجال في الشمس",
    "The Cairo Trilogy: Palace Walk",
    "موسم الهجرة إلى الشمال",
    "Guns, Germs, and Steel",
    "الأيام",
    "Dune",
    "تاريخ الطبري، المجلد الأول",
    "Sapiens",
]


def test_letter_index_and_arabic_ordering_in_arabic(open_admin, snapshot):
    page = open_admin(reverse("collation_admin:testapp_book_changelist"), lang="ar")
    assert page.locator("html").get_attribute("dir") == "rtl"
    rows = page.locator("#result_list tbody th a")
    # The changelist is ordered by the Arabic key, not by code point: the
    # alef forms lead, the Persian-less Arabic titles follow, Latin is last.
    assert rows.all_inner_texts() == sorted(TITLES, key=arabic_sort_key)

    sidebar = page.locator('#changelist-filter details[data-filter-title="title"]')
    texts = sidebar.locator("li a").all_inner_texts()
    assert any("ا (2)" in text for text in texts)
    assert any("م (2)" in text for text in texts)
    assert any("لاتينية (6)" in text for text in texts)
    snapshot(page, "letter-index")

    # Click م: only the two meem titles remain, in dictionary order.
    sidebar.locator('a[href*="title__letter=%D9%85"]').click()
    page.wait_for_url(lambda url: "title__letter=%D9%85" in url)
    assert rows.all_inner_texts() == ["مقدمة ابن خلدون", "موسم الهجرة إلى الشمال"]
    assert sidebar.locator("li.selected a").count() == 1
    snapshot(page, "letter-meem")

    # The Latin group gathers every Latin title, whatever its case.
    sidebar.locator('a[href*="title__letter=latin"]').click()
    page.wait_for_url(lambda url: "title__letter=latin" in url)
    assert rows.all_inner_texts() == sorted(
        [title for title in TITLES if title.isascii()], key=arabic_sort_key
    )
    assert not page.js_errors
