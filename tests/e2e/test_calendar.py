"""Playwright e2e checks for locale-aware calendar week start and weekend shading."""

from __future__ import annotations

import pytest

from .conftest import WIDTHS
from .layout import assert_precedes, box, colours, contrast, luminance, side_of, start_side
from .test_admin_e2e import check_page

pytest.importorskip("playwright.sync_api")
axe_playwright = pytest.importorskip("axe_playwright_python.sync_playwright")

pytestmark = pytest.mark.e2e

AXE = axe_playwright.Axe()
AXE_OPTIONS = {
    "runOnly": {
        "type": "tag",
        "values": ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"],
    },
    "resultTypes": ["violations"],
}


def _change_form(book) -> str:
    return f"/admin/testapp/book/{book.pk}/change/"


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_calendar_first_day_and_weekend_shading_in_ar_and_en(
    open_admin, e2e_data, snapshot, lang, scheme
):
    """e2e_data['book'].published_on is 2024-01-10 (Jan 1, 2024 is Monday)."""
    expected_first_day = 6 if lang == "ar" else 0
    expected_first_header = "سبت" if lang == "ar" else "S"
    # Jan 2024: Fri={5,12,19,26}, Sat={6,13,20,27}, Sun={7,14,21,28}
    expected_jan_weekends = (
        {5, 6, 12, 13, 19, 20, 26, 27} if lang == "ar" else {6, 7, 13, 14, 20, 21, 27, 28}
    )
    # Feb 2024 (2024 is a leap year; Feb 1 is Thursday):
    # Fri={2,9,16,23}, Sat={3,10,17,24}, Sun={4,11,18,25}
    expected_feb_weekends = (
        {2, 3, 9, 10, 16, 17, 23, 24} if lang == "ar" else {3, 4, 10, 11, 17, 18, 24, 25}
    )

    for width in WIDTHS:
        page = open_admin(_change_form(e2e_data["book"]), lang=lang, scheme=scheme, width=width)
        page.locator("#calendarlink0").click()
        calendar = page.locator("#calendarbox0")
        assert calendar.is_visible()
        check_page(page, lang, scheme, "calendar week popup")

        # Verify CalendarNamespace.firstDayOfWeek and header column order/direction.
        js_first_day = page.evaluate("() => window.CalendarNamespace.firstDayOfWeek")
        assert js_first_day == expected_first_day

        headers = calendar.locator("table tr").first.locator("th")
        assert headers.count() == 7
        assert headers.nth(0).inner_text().strip() == expected_first_header
        assert_precedes(box(headers.nth(0)), box(headers.nth(6)), lang, "first weekday column")
        cal_table_box = box(calendar.locator("table"))
        assert side_of(box(headers.nth(0)), cal_table_box) == start_side(lang)

        # Verify exact weekend cells and absence of .rtl-admin-weekend on .nonday / th.
        assert calendar.locator("th.rtl-admin-weekend").count() == 0
        assert calendar.locator("td.nonday.rtl-admin-weekend").count() == 0

        weekend_cells = calendar.locator("td.rtl-admin-weekend")
        weekend_days = {int(text.strip()) for text in weekend_cells.all_inner_texts()}
        assert weekend_days == expected_jan_weekends

        # Verify visual shading differs from weekday cells on both odd and even rows,
        # matches the active colour scheme, and meets WCAG AA 4.5:1 contrast.
        row_bgs = calendar.evaluate(
            """cal => {
                const rows = Array.from(cal.querySelectorAll('table tr')).slice(1);
                return rows.map(row => {
                    const wknd = row.querySelector('td.rtl-admin-weekend');
                    const wkdy = row.querySelector('td:not(.nonday):not(.rtl-admin-weekend)');
                    return {
                        wkndBg: wknd ? getComputedStyle(wknd).backgroundColor : null,
                        wkdyBg: wkdy ? getComputedStyle(wkdy).backgroundColor : null,
                    };
                });
            }"""
        )
        comparable_rows = [r for r in row_bgs if r["wkndBg"] and r["wkdyBg"]]
        assert len(comparable_rows) >= 4
        for row_pair in comparable_rows:
            assert row_pair["wkndBg"] != row_pair["wkdyBg"], row_pair

        weekend_links = calendar.locator("td.rtl-admin-weekend > a")
        assert weekend_links.count() == len(expected_jan_weekends)
        for idx in range(weekend_links.count()):
            fg, bg = colours(weekend_links.nth(idx))
            ratio = contrast(fg, bg)
            assert ratio >= 4.5, f"weekend link {idx} contrast {ratio:.2f} ({fg} on {bg})"

        _, sample_cell_bg = colours(weekend_cells.first)
        if scheme == "dark":
            assert luminance(sample_cell_bg) < 0.1, sample_cell_bg
        else:
            assert luminance(sample_cell_bg) > 0.7, sample_cell_bg

        if width == 1280:
            results = AXE.run(
                page,
                context={"include": ["#calendarbox0 td.rtl-admin-weekend"]},
                options=AXE_OPTIONS,
            )
            assert results.violations_count == 0, results.generate_report()
            snapshot(page, "calendar-week")

        # Navigating to February 2024 preserves first-day-of-week and updates weekend cells.
        calendar.locator(".calendarnav-next").click()
        feb_days = {
            int(text.strip()) for text in calendar.locator("td.rtl-admin-weekend").all_inner_texts()
        }
        assert feb_days == expected_feb_weekends

        # Hovering, focusing, and selecting a weekend date all keep WCAG AA contrast.
        first_weekend_link = calendar.locator("td.rtl-admin-weekend > a").first
        first_weekend_link.hover()
        page.evaluate("() => document.getAnimations().forEach(a => a.finish())")
        hover_fg, hover_bg = colours(first_weekend_link)
        assert contrast(hover_fg, hover_bg) >= 4.5

        first_weekend_link.focus()
        page.evaluate("() => document.getAnimations().forEach(a => a.finish())")
        focus_fg, focus_bg = colours(first_weekend_link)
        assert contrast(focus_fg, focus_bg) >= 4.5

        if width == 1280:
            # Close, set input to Saturday 2024-01-06 (a weekend in both en and ar),
            # reopen, and verify .selected.rtl-admin-weekend contrast + manual data-theme flip.
            calendar.locator(".calendar-cancel a").click()
            page.locator("#id_published_on").fill("2024-01-06")
            page.locator("#calendarlink0").click()
            page.evaluate("() => document.getAnimations().forEach(a => a.finish())")
            selected_weekend = calendar.locator("td.rtl-admin-weekend.selected > a")
            assert selected_weekend.count() == 1
            sel_fg, sel_bg = colours(selected_weekend)
            assert contrast(sel_fg, sel_bg) >= 4.5

            flipped = "dark" if scheme == "light" else "light"
            page.evaluate(
                "mode => { document.documentElement.dataset.theme = mode;"
                " document.getAnimations().forEach(a => a.finish()); }",
                flipped,
            )
            unselected_weekend = calendar.locator("td.rtl-admin-weekend:not(.selected) > a").first
            flip_fg, flip_bg = colours(unselected_weekend)
            assert contrast(flip_fg, flip_bg) >= 4.5
            if flipped == "dark":
                assert luminance(flip_bg) < 0.1
            else:
                assert luminance(flip_bg) > 0.7


def test_calendar_respects_custom_rtl_admin_week_and_weekend_settings(
    open_admin, e2e_data, settings
):
    """Explicit FIRST_DAY_OF_WEEK=1 (Mon) and WEEKEND_DAYS=[4, 5] (Thu, Fri) apply."""
    settings.RTL_ADMIN = {"FIRST_DAY_OF_WEEK": 1, "WEEKEND_DAYS": [4, 5]}
    # Jan 2024: Thu={4,11,18,25}, Fri={5,12,19,26}
    expected_weekends = {4, 5, 11, 12, 18, 19, 25, 26}

    for lang, expected_header in (("en", "M"), ("ar", "إثنين")):
        page = open_admin(_change_form(e2e_data["book"]), lang=lang, scheme="light")
        page.locator("#calendarlink0").click()
        calendar = page.locator("#calendarbox0")
        assert calendar.is_visible()
        headers = calendar.locator("table tr").first.locator("th")
        assert headers.nth(0).inner_text().strip() == expected_header
        weekend_days = {
            int(text.strip()) for text in calendar.locator("td.rtl-admin-weekend").all_inner_texts()
        }
        assert weekend_days == expected_weekends
