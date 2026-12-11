"""XLSX export from an Arabic changelist, end to end in a real browser."""

from __future__ import annotations

import datetime

import pytest
from django.urls import reverse

from tests.xlsx_reader import NS, read_xlsx

pytest.importorskip("playwright.sync_api")

pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.xlsx_urls")]

ISOLATES = "\u2066\u2067\u2068\u2069\u200e\u200f\u061c"
SERIAL_EPOCH = datetime.date(1899, 12, 30)


def test_xlsx_export_downloads_the_selected_rows_in_arabic(open_admin, snapshot, tmp_path):
    page = open_admin(reverse("xlsx_admin:testapp_book_changelist"), lang="ar")
    assert page.locator("html").get_attribute("dir") == "rtl"

    rows = page.locator("#result_list tbody tr")
    for title in ("Guns, Germs, and Steel", "مقدمة ابن خلدون"):
        rows.filter(has_text=title).locator("input.action-select").check()
    counter = page.locator("#changelist-form .actions .action-counter")
    assert "٢" in counter.inner_text() or "2" in counter.inner_text()

    actions = page.locator("#changelist-form .actions")
    option = actions.locator("select[name=action] option[value=export_as_xlsx]")
    assert option.inner_text().strip() == "تصدير الصفوف المحددة بصيغة XLSX"
    actions.locator("select[name=action]").select_option("export_as_xlsx")
    snapshot(page, "xlsx-export-selected")
    with page.expect_download() as download_info:
        actions.locator("button[type=submit], input[type=submit]").first.click()
    download = download_info.value
    assert download.suggested_filename == "books.xlsx"

    path = tmp_path / "export.xlsx"
    download.save_as(str(path))
    workbook = read_xlsx(path.read_bytes())

    # The sheet opens right-to-left, with the header frozen and filterable.
    assert workbook.sheet_view.get("rightToLeft") == "1"
    assert workbook.sheet_view.find("m:pane", NS).get("state") == "frozen"
    assert workbook.sheet.find("m:autoFilter", NS).get("ref") == "A1:I3"
    assert workbook.sheet_name == "books"
    for content in workbook.parts.values():
        assert not any(char in content.decode("utf-8") for char in ISOLATES)

    header = workbook.rows[0]
    assert [cell.value for cell in header.values()] == [
        "العنوان",
        "ISBN",
        "category",
        "status",
        "published on",
        "available from",
        "launch time",
        "price",
        "عدد الفصول",
    ]
    assert all(cell.kind == "s" and cell.bold for cell in header.values())

    assert len(workbook.rows) == 3  # header + the two selected rows only
    by_title = {}
    for row in workbook.rows[1:]:
        cells = {ref.rstrip("0123456789"): cell for ref, cell in row.items()}
        by_title[cells["A"].value] = cells
    assert set(by_title) == {"Guns, Germs, and Steel", "مقدمة ابن خلدون"}

    guns = by_title["Guns, Germs, and Steel"]
    assert [guns[column].value for column in "BCD"] == ["978-0-393-31755-8", "تاريخ", "Draft"]
    assert [guns[column].kind for column in "ABCD"] == ["s", "s", "s", "s"]
    # Dates, times, prices and counts are numeric cells, not text.
    assert [guns[column].kind for column in "EFGHI"] == ["n", "n", "n", "n", "n"]
    assert int(guns["E"].raw) == (datetime.date(2025, 8, 10) - SERIAL_EPOCH).days
    assert guns["E"].number_format == "yyyy\\-mm\\-dd"
    # 2025-01-01 09:30 UTC, the test project's time zone.
    assert float(guns["F"].raw) == pytest.approx(45658 + 9.5 / 24, abs=1e-9)
    assert guns["F"].number_format == "yyyy\\-mm\\-dd\\ hh:mm:ss"
    assert float(guns["G"].raw) == pytest.approx(18.75 / 24, abs=1e-9)
    assert float(guns["H"].raw) == 127.5
    assert (guns["I"].raw, guns["I"].number_format) == ("0", "General")

    khaldun = by_title["مقدمة ابن خلدون"]
    assert int(khaldun["E"].raw) == (datetime.date(2024, 1, 10) - SERIAL_EPOCH).days
    assert float(khaldun["H"].raw) == 120.5
    assert khaldun["I"].raw == "2"
    assert not any(cell.has_formula for row in workbook.rows for cell in row.values())
    assert not page.js_errors
