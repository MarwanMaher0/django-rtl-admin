"""XLSX export: the workbook writer, the admin actions, the mixin and the check."""

import io
import pathlib
import zipfile
from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from urllib.parse import quote
from xml.etree import ElementTree

import pytest
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import AnonymousUser, Permission
from django.contrib.messages import ERROR, get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.checks import Error, run_checks
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import format_html
from django.utils.translation import gettext_lazy

import django_rtl_admin
from django_rtl_admin import (
    BidiSafeAdminMixin,
    XlsxExportAdminMixin,
    build_xlsx,
    export_as_xlsx,
    make_xlsx_export_action,
)
from django_rtl_admin import xlsx as xlsx_module
from django_rtl_admin.bidi import BIDI_CONTROL_CHARS
from django_rtl_admin.xlsx import (
    MAX_CELL_CHARS,
    MAX_COLUMNS,
    MAX_ROWS,
    XLSX_CONTENT_TYPE,
    check_xlsx_export_admin,
)

from .testapp.models import Book, Category, Chapter, Thing
from .testapp.xlsx_urls import XlsxBookAdmin, site
from .xlsx_reader import CONTENT_TYPES, NS, read_xlsx, relationships

URL = "/admin/testapp/thing/"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def one_row(*values, **kwargs):
    """The cells of a single data row, keyed by column letter."""
    headers = [f"h{index}" for index in range(len(values))]
    workbook = read_xlsx(build_xlsx([values], headers=headers, **kwargs))
    return {ref.rstrip("0123456789"): cell for ref, cell in workbook.rows[1].items()}


def one_cell(value):
    return one_row(value).get("A")


def plain_admin(model=Thing, **attrs):
    cls = type("ExportAdmin", (admin.ModelAdmin,), attrs)
    return cls(model, AdminSite())


def post(user):
    request = RequestFactory().post(URL)
    request.user = user
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def run(action, modeladmin, user, queryset=None):
    if queryset is None:
        queryset = modeladmin.model.objects.all()
    return action(modeladmin, post(user), queryset)


def export(action, modeladmin, user, queryset=None):
    response = run(action, modeladmin, user, queryset)
    assert response.status_code == 200
    return read_xlsx(response.content)


def shout(obj):
    return obj.name.upper()


shout.short_description = "صوت عالٍ"


# -- the package ---------------------------------------------------------------


def test_every_part_is_well_formed_xml_and_every_relationship_resolves():
    data = build_xlsx(
        [["نص", 1, date(2024, 2, 29), None, True]],
        headers=["أ", "ب", "ج", "د", "هـ"],
        sheet_name="كتب",
    )
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        parts = {name: archive.read(name) for name in archive.namelist()}
    assert list(parts) == [
        "[Content_Types].xml",
        "_rels/.rels",
        "xl/workbook.xml",
        "xl/_rels/workbook.xml.rels",
        "xl/worksheets/sheet1.xml",
        "xl/styles.xml",
        "xl/sharedStrings.xml",
    ]
    roots = {}
    for name, content in parts.items():
        assert content.startswith(b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>')
        roots[name] = ElementTree.fromstring(content)

    # Every relationship target is a part of the package.
    targets = dict(relationships(parts, "").values())
    targets.update(relationships(parts, "xl/workbook.xml").values())
    assert {kind.rsplit("/", 1)[1]: target for kind, target in targets.items()} == {
        "officeDocument": "xl/workbook.xml",
        "worksheet": "xl/worksheets/sheet1.xml",
        "styles": "xl/styles.xml",
        "sharedStrings": "xl/sharedStrings.xml",
    }
    assert set(targets.values()) <= set(parts)

    # Every part has a content type, by override or by extension default.
    types = roots["[Content_Types].xml"]
    overrides = {
        item.get("PartName"): item.get("ContentType") for item in types.findall("ct:Override", NS)
    }
    defaults = {item.get("Extension") for item in types.findall("ct:Default", NS)}
    assert all(name.lstrip("/") in parts for name in overrides)
    assert overrides["/xl/workbook.xml"] == f"{XLSX_CONTENT_TYPE}.main+xml"
    for name in parts:
        if name != "[Content_Types].xml":
            assert f"/{name}" in overrides or name.rsplit(".", 1)[1] in defaults
    assert types.tag == f"{{{CONTENT_TYPES}}}Types"

    # The workbook's only sheet points at the worksheet part.
    workbook = read_xlsx(data)
    assert workbook.sheet_name == "كتب"
    assert workbook.values() == [["أ", "ب", "ج", "د", "هـ"], ["نص", "1", "45351", True]]


def test_identical_input_gives_byte_identical_files():
    def build():
        return build_xlsx(
            [["نص", 1.5, Decimal("2.50"), datetime(2024, 2, 29, 12, 30), None, True]] * 50,
            headers=["أ", "ب", "ج", "د", "هـ", "و"],
            sheet_name="تقرير",
        )

    first = build()
    assert build() == first
    assert build_xlsx([[1]], headers=["a"]) != build_xlsx([[2]], headers=["a"])
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        for info in archive.infolist():
            # No wall-clock time, platform or permission bits leak into the archive.
            assert info.date_time == (1980, 1, 1, 0, 0, 0)
            assert info.create_system == 3
            assert info.external_attr == 0o644 << 16
            assert info.compress_type == zipfile.ZIP_DEFLATED
        assert not any(name.startswith("docProps/") for name in archive.namelist())


def test_rows_are_consumed_lazily_from_any_iterable():
    workbook = read_xlsx(build_xlsx(([index, str(index)] for index in range(3)), headers=[]))
    assert workbook.values() == [[], ["0", "0"], ["1", "1"], ["2", "2"]]
    with pytest.raises(TypeError, match="not a string"):
        build_xlsx([], headers="ab")


# -- direction, frozen header and autofilter --------------------------------------


def test_rtl_option_sets_the_sheet_direction():
    assert read_xlsx(build_xlsx([], headers=["a"])).sheet_view.get("rightToLeft") == "1"
    assert read_xlsx(build_xlsx([], headers=["a"], rtl=True)).sheet_view.get("rightToLeft") == "1"
    ltr = read_xlsx(build_xlsx([], headers=["a"], rtl=False))
    assert ltr.sheet_view.get("rightToLeft") is None
    assert b"rightToLeft" not in ltr.parts["xl/worksheets/sheet1.xml"]


@pytest.mark.parametrize(
    ("language", "expected"),
    [("ar", "1"), ("ar-eg", "1"), ("he", "1"), ("ps", "1"), ("en", None)],
)
def test_rtl_none_follows_the_active_language(language, expected):
    with translation.override(language):
        workbook = read_xlsx(build_xlsx([], headers=["a"], rtl=None))
    assert workbook.sheet_view.get("rightToLeft") == expected


def test_the_header_row_is_bold_frozen_and_filtered():
    workbook = read_xlsx(build_xlsx([["x", 1], ["y", 2]], headers=["الاسم", "الكمية"]))
    assert [cell.bold for cell in workbook.rows[0].values()] == [True, True]
    assert not any(cell.bold for row in workbook.rows[1:] for cell in row.values())
    pane = workbook.sheet_view.find("m:pane", NS)
    assert pane.attrib == {
        "ySplit": "1",
        "topLeftCell": "A2",
        "activePane": "bottomLeft",
        "state": "frozen",
    }
    assert workbook.sheet.find("m:autoFilter", NS).get("ref") == "A1:B3"
    assert workbook.sheet.find("m:dimension", NS).get("ref") == "A1:B3"
    # Excel pairs the autofilter with a hidden defined name over the same range.
    name = ElementTree.fromstring(workbook.parts["xl/workbook.xml"]).find(
        "m:definedNames/m:definedName", NS
    )
    assert name.get("name") == "_xlnm._FilterDatabase"
    assert name.text == "'Sheet1'!$A$1:$B$3"


def test_the_autofilter_covers_the_header_columns_of_an_empty_sheet():
    workbook = read_xlsx(build_xlsx([], headers=["a", "b", "c"]))
    assert workbook.sheet.find("m:autoFilter", NS).get("ref") == "A1:C1"
    without_headers = read_xlsx(build_xlsx([[1]], headers=[]))
    assert without_headers.sheet.find("m:autoFilter", NS) is None
    assert without_headers.sheet.find("m:dimension", NS).get("ref") == "A1:A2"
    empty = read_xlsx(build_xlsx([], headers=[]))
    assert empty.sheet.find("m:cols", NS) is None
    assert empty.sheet.find("m:dimension", NS).get("ref") == "A1:A1"


def test_columns_are_sized_to_their_content():
    workbook = read_xlsx(
        build_xlsx(
            [["x" * 200, date(2024, 2, 29), 1, "سطر\nسطر أطول"]], headers=["a", "b", "c", "d"]
        )
    )
    widths = [
        (column.get("min"), column.get("max"), column.get("width"), column.get("customWidth"))
        for column in workbook.sheet.findall("m:cols/m:col", NS)
    ]
    # Capped, wide enough for a date (a narrow date column shows ####), floored,
    # and measured on the longest line of a multi-line cell.
    assert widths == [
        ("1", "1", "60", "1"),
        ("2", "2", "12", "1"),
        ("3", "3", "8", "1"),
        ("4", "4", "10", "1"),
    ]


# -- cell types ---------------------------------------------------------------------


def test_text_is_stored_as_shared_strings():
    workbook = read_xlsx(
        build_xlsx([["مرحبا", "مرحبا"], ["مرحبا\u200f", "Dune"], ["\x00Dune"]], headers=["a", "b"])
    )
    # Each distinct text is stored once, compared after cleaning.
    assert workbook.strings == ["a", "b", "مرحبا", "Dune"]
    assert [cell.kind for row in workbook.rows for cell in row.values()] == ["s"] * 7
    assert [cell.raw for cell in workbook.rows[2].values()] == ["2", "3"]
    assert workbook.cell("A4").raw == "3"
    table = ElementTree.fromstring(workbook.parts["xl/sharedStrings.xml"])
    assert (table.get("count"), table.get("uniqueCount")) == ("7", "4")


@pytest.mark.parametrize(
    "text",
    ["=SUM(A1:A2)", "=1+1", "+cmd", "-3", "@cmd", '=HYPERLINK("http://x")', "\t=1", "'quoted"],
)
def test_text_never_becomes_a_formula(text):
    cell = one_cell(text)
    assert (cell.kind, cell.value, cell.has_formula) == ("s", text, False)
    assert (
        b"<f"
        not in read_xlsx(build_xlsx([[text]], headers=["a"])).parts["xl/worksheets/sheet1.xml"]
    )


@pytest.mark.parametrize(
    "text", ["0123", "123", "1e5", "2024-02-29", "12:30", "TRUE", "١٢٣", "1/2", " 42 "]
)
def test_text_that_looks_typed_stays_text(text):
    cell = one_cell(text)
    assert (cell.kind, cell.value, cell.number_format) == ("s", text, "General")


@pytest.mark.parametrize(
    ("value", "raw"),
    [
        (0, "0"),
        (7, "7"),
        (-12, "-12"),
        (999_999_999_999_999, "999999999999999"),
        (-123_456_789_012_345, "-123456789012345"),
        (1_234_567_890_123_450_000, "1234567890123450000"),
        (10**20, "100000000000000000000"),
        (1.5, "1.5"),
        (-0.25, "-0.25"),
        (0.0, "0"),
        (-0.0, "0"),
        (100.0, "100"),
        (1e20, "1e+20"),
        (1.5e-7, "1.5e-07"),
        (123456789012345.0, "123456789012345"),
        (0.123456789012345, "0.123456789012345"),
        (Decimal("349.90"), "349.90"),
        (Decimal("-5.00"), "-5.00"),
        (Decimal("0"), "0"),
        (Decimal("0E-10"), "0"),
        (Decimal("1E+5"), "100000"),
        (Decimal("1234567890.12345"), "1234567890.12345"),
        (Decimal("1.5E+25"), "1.5e+25"),
        (Decimal("1.50E-25"), "1.5e-25"),
        (Decimal("9.99999999999999E+307"), "9.99999999999999e+307"),
    ],
)
def test_numbers_up_to_15_significant_digits_are_numeric_cells(value, raw):
    cell = one_cell(value)
    assert (cell.kind, cell.raw) == ("n", raw)
    # What Excel reads back is the value that went in.
    assert float(cell.raw) == float(value)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (1_234_567_890_123_456, "1234567890123456"),
        (12345678901234567890, "12345678901234567890"),
        (-9_007_199_254_740_993, "-9007199254740993"),
        (10**308, "1" + "0" * 308),
        (0.1 + 0.2, "0.30000000000000004"),
        (1234567890123456.0, "1234567890123456.0"),
        (1e308, "1e+308"),
        (5e-324, "5e-324"),
        (float("nan"), "NaN"),
        (float("inf"), "Infinity"),
        (float("-inf"), "-Infinity"),
        (Decimal("1234567890.1234567"), "1234567890.1234567"),
        (Decimal("12345678901234567890"), "12345678901234567890"),
        (Decimal("0.1234567890123456"), "0.1234567890123456"),
        (Decimal("1E+308"), "1E+308"),
        (Decimal("1E-308"), "1E-308"),
        (Decimal("NaN"), "NaN"),
        (Decimal("sNaN"), "sNaN"),
        (Decimal("Infinity"), "Infinity"),
        (Decimal("-Infinity"), "-Infinity"),
    ],
)
def test_longer_numbers_nan_and_infinity_are_text(value, text):
    cell = one_cell(value)
    assert (cell.kind, cell.value, cell.number_format) == ("s", text, "General")


def test_wide_integers_get_a_plain_number_format():
    # Excel's General format would show 12 digits or more as 1.23457E+11.
    cells = one_row(99_999_999_999, 100_000_000_000, -29_001_011_234_567, 1e11)
    assert [cells[column].number_format for column in "ABCD"] == ["General", "0", "0", "General"]
    assert [cells[column].kind for column in "ABCD"] == ["n"] * 4


def test_booleans_none_and_other_objects():
    class Label:
        def __str__(self):
            return "وسم"

    cells = one_row(True, False, None, "", Label(), gettext_lazy("Search"), timedelta(hours=26))
    assert (cells["A"].kind, cells["A"].raw, cells["A"].value) == ("b", "1", True)
    assert (cells["B"].kind, cells["B"].raw, cells["B"].value) == ("b", "0", False)
    # None and empty text leave the cell out of the sheet.
    assert "C" not in cells
    assert "D" not in cells
    assert (cells["E"].kind, cells["E"].value) == ("s", "وسم")
    assert (cells["F"].kind, cells["F"].value) == ("s", "Search")
    assert (cells["G"].kind, cells["G"].value) == ("s", "1 day, 2:00:00")


def test_headers_are_always_text():
    workbook = read_xlsx(build_xlsx([], headers=["=1+1", 2024, None, gettext_lazy("Search")]))
    assert workbook.values() == [["=1+1", "2024", "Search"]]
    assert [cell.kind for cell in workbook.rows[0].values()] == ["s", "s", "s"]
    assert list(workbook.rows[0]) == ["A1", "B1", "D1"]


def test_ragged_rows_are_allowed():
    workbook = read_xlsx(build_xlsx([[1], [1, 2, 3], []], headers=["a", "b"]))
    assert [list(row) for row in workbook.rows] == [["A1", "B1"], ["A2"], ["A3", "B3", "C3"], []]
    assert workbook.sheet.find("m:dimension", NS).get("ref") == "A1:C4"
    assert workbook.sheet.find("m:autoFilter", NS).get("ref") == "A1:B4"


# -- dates and times ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "serial"),
    [
        (date(1900, 3, 1), "61"),
        (date(1900, 3, 2), "62"),
        (date(1970, 1, 1), "25569"),
        (date(2024, 2, 29), "45351"),
        (date(2024, 3, 1), "45352"),
        (date(9999, 12, 31), "2958465"),
    ],
)
def test_dates_are_excel_serials_with_a_date_format(value, serial):
    cell = one_cell(value)
    assert (cell.kind, cell.raw, cell.number_format) == ("n", serial, "yyyy\\-mm\\-dd")


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (date(1900, 2, 28), "1900-02-28"),
        (date(1900, 1, 1), "1900-01-01"),
        (date(1899, 12, 31), "1899-12-31"),
        (date(622, 7, 16), "0622-07-16"),
        (datetime(1900, 2, 28, 23, 59, 59), "1900-02-28T23:59:59"),
    ],
)
def test_dates_before_march_1900_are_iso_text(value, text):
    # Excel counts a 29 February 1900 that never existed, so earlier serials are off by one.
    cell = one_cell(value)
    assert (cell.kind, cell.value, cell.number_format) == ("s", text, "General")


def test_naive_datetimes_and_times():
    cells = one_row(
        datetime(2024, 2, 29, 12, 0),
        datetime(2024, 2, 29),
        datetime(1900, 3, 1, 6, 0),
        time(18, 45),
        time(0, 0),
        time(23, 59, 59, 500000),
    )
    assert (cells["A"].raw, cells["A"].number_format) == ("45351.5", "yyyy\\-mm\\-dd\\ hh:mm:ss")
    assert (cells["B"].raw, cells["B"].number_format) == ("45351", "yyyy\\-mm\\-dd\\ hh:mm:ss")
    assert cells["C"].raw == "61.25"
    assert (cells["D"].raw, cells["D"].number_format) == ("0.78125", "hh:mm:ss")
    assert cells["E"].raw == "0"
    assert float(cells["F"].raw) == pytest.approx((86399.5) / 86400, abs=1e-12)
    assert all(cell.kind == "n" for cell in cells.values())


def test_aware_datetimes_use_the_current_time_zone():
    moment = datetime(2025, 1, 1, 22, 30, tzinfo=dt_timezone.utc)
    with timezone.override("Asia/Riyadh"):
        riyadh = one_cell(moment)
    with timezone.override("UTC"):
        utc = one_cell(moment)
    # 22:30 UTC on 1 January is 01:30 on 2 January in Riyadh (UTC+3).
    assert float(riyadh.raw) == pytest.approx(45659 + 1.5 / 24, abs=1e-9)
    assert float(utc.raw) == pytest.approx(45658 + 22.5 / 24, abs=1e-9)
    assert riyadh.raw.startswith("45659.0625")
    assert riyadh.number_format == "yyyy\\-mm\\-dd\\ hh:mm:ss"


def test_aware_datetimes_keep_their_offset_only_as_pre_1900_text():
    moment = datetime(1900, 2, 28, 22, 0, tzinfo=dt_timezone.utc)
    with timezone.override("UTC"):
        assert one_cell(moment).value == "1900-02-28T22:00:00+00:00"
    # Three hours later in Riyadh is 1 March: representable again.
    with timezone.override(dt_timezone(timedelta(hours=3))):
        cell = one_cell(moment)
    assert (cell.kind, cell.raw) == ("n", repr(61 + 1 / 24))


@override_settings(USE_TZ=False, TIME_ZONE="Asia/Riyadh")
def test_aware_datetimes_are_converted_without_use_tz():
    cell = one_cell(datetime(2025, 1, 1, 9, 30, tzinfo=dt_timezone.utc))
    assert float(cell.raw) == pytest.approx(45658 + 12.5 / 24, abs=1e-9)


# -- columns and limits ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("index", "letters"),
    [
        (0, "A"),
        (25, "Z"),
        (26, "AA"),
        (27, "AB"),
        (51, "AZ"),
        (52, "BA"),
        (701, "ZZ"),
        (702, "AAA"),
        (703, "AAB"),
        (MAX_COLUMNS - 1, "XFD"),
    ],
)
def test_column_letters(index, letters):
    assert xlsx_module._column_letters(index) == letters


def test_30_columns_run_past_z():
    workbook = read_xlsx(
        build_xlsx([list(range(30))], headers=[f"عمود {index}" for index in range(30)])
    )
    letters = [*"ABCDEFGHIJKLMNOPQRSTUVWXYZ", "AA", "AB", "AC", "AD"]
    assert list(workbook.rows[0]) == [f"{column}1" for column in letters]
    assert list(workbook.rows[1]) == [f"{column}2" for column in letters]
    assert workbook.cell("AD2").raw == "29"
    assert workbook.sheet.find("m:autoFilter", NS).get("ref") == "A1:AD2"
    assert workbook.sheet.find("m:dimension", NS).get("ref") == "A1:AD2"
    assert len(workbook.sheet.findall("m:cols/m:col", NS)) == 30


def test_703_columns_reach_three_letters():
    workbook = read_xlsx(build_xlsx([], headers=[str(index) for index in range(703)]))
    assert list(workbook.rows[0])[-2:] == ["ZZ1", "AAA1"]
    assert workbook.sheet.find("m:autoFilter", NS).get("ref") == "A1:AAA1"


def test_the_column_limit_is_enforced():
    workbook = read_xlsx(build_xlsx([], headers=[""] * (MAX_COLUMNS - 1) + ["last"]))
    assert list(workbook.rows[0]) == ["XFD1"]
    with pytest.raises(ValueError, match="16384 columns"):
        build_xlsx([], headers=["x"] * (MAX_COLUMNS + 1))
    with pytest.raises(ValueError, match="16384 columns"):
        build_xlsx([[None] * (MAX_COLUMNS + 1)], headers=["x"])


def test_the_row_limit_is_enforced(monkeypatch):
    assert MAX_ROWS == 1_048_575
    monkeypatch.setattr(xlsx_module, "MAX_ROWS", 3)
    assert len(read_xlsx(build_xlsx([[1]] * 3, headers=["a"])).rows) == 4
    with pytest.raises(ValueError, match="at most 3 rows"):
        build_xlsx([[1]] * 4, headers=["a"])


def test_cells_are_capped_at_32767_characters():
    assert MAX_CELL_CHARS == 32_767
    assert len(one_cell("م" * 32_767).value) == 32_767
    assert one_cell("م" * 40_000).value == "م" * 32_767
    # Excel counts UTF-16 code units; a character outside the BMP takes two
    # and is never cut in half.
    astral = one_cell("😀" * 20_000).value
    assert astral == "😀" * 16_383
    assert len(astral.encode("utf-16-le")) // 2 == 32_766
    assert one_cell("😀" * 16_383 + "م").value == "😀" * 16_383 + "م"
    # The cap applies after the stripped characters are gone.
    assert one_cell("\u200f" * 100 + "م" * 32_767).value == "م" * 32_767


def test_xml_illegal_characters_are_stripped():
    illegal = "".join(chr(code) for code in (*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20)))
    text = f"قبل{illegal}\ufffe\uffff\ud800\udfffبعد"
    cell = one_cell(text)
    assert cell.value == "قبلبعد"
    # Legal neighbours of the removed ranges survive, as do tabs and newlines.
    kept = "\t\n \u007f\u0085\ud7ff\ue000\ufffd\U00010000\U0010ffff"
    assert one_cell(f"a{kept}b").value == f"a{kept}b"
    assert one_cell("a\r\nb\rc").value == "a\nb\nc"
    assert one_cell(illegal) is None


def test_bidi_control_characters_are_stripped():
    controls = "".join(sorted(BIDI_CONTROL_CHARS))
    workbook = read_xlsx(
        build_xlsx([[f"مرحبا{controls}v1.2.3"]], headers=[f"{controls}عنوان"], sheet_name="ورقة")
    )
    assert workbook.values() == [["عنوان"], ["مرحباv1.2.3"]]
    for content in workbook.parts.values():
        assert not any(char in content.decode("utf-8") for char in BIDI_CONTROL_CHARS)


def test_markup_whitespace_and_escape_lookalikes_survive_a_round_trip():
    values = [
        "<b>نص</b> & \"quoted\" 'single'",
        "  leading and trailing  ",
        "سطر أول\nسطر ثانٍ\tجدولة",
        "literal _x000D_ and _xABCD_ stay literal",
        "]]> &amp; &#10;",
    ]
    workbook = read_xlsx(build_xlsx([values], headers=["a"] * len(values)))
    assert workbook.values()[1] == values
    table = workbook.parts["xl/sharedStrings.xml"].decode("utf-8")
    assert "_x005F_x000D_" in table
    assert table.count('xml:space="preserve"') == 2


# -- sheet names ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Sheet1", "Sheet1"),
        ("الكتب", "الكتب"),
        ("تقرير المبيعات الشهري", "تقرير المبيعات الشهري"),
        ("كتب/[2024]: *مسودة*?\\", "كتب2024 مسودة"),
        ("أ" * 40, "أ" * 31),
        ("😀" * 20, "😀" * 15),
        ("'اقتباس'", "اقتباس"),
        ("it's", "it's"),
        ("  مسافات  ", "مسافات"),
        ("سطر\nجديد\u200f", "سطر جديد"),
        ("", "Sheet1"),
        ("[]:*?/\\", "Sheet1"),
        ("History", "History_"),
        ("history", "history_"),
        (gettext_lazy("Search"), "Search"),
    ],
)
def test_sheet_names_are_made_valid(name, expected):
    workbook = read_xlsx(build_xlsx([], headers=["a"], sheet_name=name))
    assert workbook.sheet_name == expected
    assert len(workbook.sheet_name.encode("utf-16-le")) // 2 <= 31


def test_a_cut_sheet_name_does_not_end_in_an_apostrophe_or_space():
    name = "أ" * 29 + " 'ب"
    assert read_xlsx(build_xlsx([], headers=["a"], sheet_name=name)).sheet_name == "أ" * 29


def test_the_filter_name_quotes_the_sheet_name():
    workbook = read_xlsx(build_xlsx([], headers=["a"], sheet_name="كتب & it's <x>"))
    assert workbook.sheet_name == "كتب & it's <x>"
    name = ElementTree.fromstring(workbook.parts["xl/workbook.xml"]).find(
        "m:definedNames/m:definedName", NS
    )
    assert name.text == "'كتب & it''s <x>'!$A$1:$A$1"


# -- the action: columns, headers, filenames ---------------------------------------------------


@pytest.mark.django_db
def test_default_export_follows_list_display(admin_user, thing, thing_admin):
    response = run(export_as_xlsx, thing_admin, admin_user)
    assert response["Content-Type"] == XLSX_CONTENT_TYPE
    assert response["Content-Disposition"] == (
        "attachment; filename=\"things.xlsx\"; filename*=UTF-8''things.xlsx"
    )
    assert response.content.startswith(b"PK")
    workbook = read_xlsx(response.content)
    assert workbook.sheet_name == "things"
    assert workbook.values() == [
        ["name", "name ar", "reference", "quantity", "is active", "Upper"],
        ["Deep Learning", "التعلم العميق", "978-0-262-03561-3", "1234", True, "DEEP LEARNING"],
    ]
    # BidiSafeAdminMixin wraps changelist cells in isolates and HTML; the
    # export reads the raw values, so the quantity is a number and the flag a boolean.
    assert [cell.kind for cell in workbook.rows[1].values()] == ["s", "s", "s", "n", "b", "s"]
    assert issubclass(type(thing_admin), BidiSafeAdminMixin)


@pytest.mark.django_db
def test_typed_values_come_from_the_model_fields(admin_user):
    history = Category.objects.create(name="تاريخ")
    book = Book.objects.create(
        title="مقدمة ابن خلدون",
        isbn="978-9953-0-0001-1",
        category=history,
        status="published",
        published_on=date(2024, 2, 29),
        available_from=datetime(2025, 1, 1, 9, 30, tzinfo=dt_timezone.utc),
        launch_time=time(18, 45),
        price=Decimal("120.50"),
    )
    action = make_xlsx_export_action(
        fields=(
            "pk",
            "title",
            "isbn",
            "category",
            "category__name",
            "status",
            "published_on",
            "available_from",
            "launch_time",
            "price",
        )
    )
    with timezone.override("Asia/Riyadh"):
        workbook = export(action, plain_admin(Book), admin_user)
    cells = list(workbook.rows[1].values())
    assert [cell.kind for cell in cells] == ["n", "s", "s", "s", "s", "s", "n", "n", "n", "n"]
    assert [cell.value for cell in cells[:6]] == [
        str(book.pk),
        "مقدمة ابن خلدون",
        "978-9953-0-0001-1",
        "تاريخ",
        "تاريخ",
        "Published",
    ]
    assert (cells[6].raw, cells[6].number_format) == ("45351", "yyyy\\-mm\\-dd")
    # 09:30 UTC is 12:30 in Riyadh.
    assert float(cells[7].raw) == pytest.approx(45658 + 12.5 / 24, abs=1e-9)
    assert cells[7].number_format == "yyyy\\-mm\\-dd\\ hh:mm:ss"
    assert (cells[8].raw, cells[8].number_format) == ("0.78125", "hh:mm:ss")
    assert (cells[9].raw, cells[9].number_format) == ("120.50", "General")


@pytest.mark.django_db
def test_only_the_selected_rows_are_exported(admin_user, thing):
    other = Thing.objects.create(name="كتاب آخر", quantity=7)
    modeladmin = plain_admin(list_display=("name", "quantity"))
    workbook = export(export_as_xlsx, modeladmin, admin_user, Thing.objects.filter(pk=other.pk))
    assert workbook.values() == [["name", "quantity"], ["كتاب آخر", "7"]]


@pytest.mark.django_db
def test_empty_queryset_exports_only_the_header(admin_user):
    modeladmin = plain_admin(list_display=("name", "quantity"))
    workbook = export(export_as_xlsx, modeladmin, admin_user)
    assert workbook.values() == [["name", "quantity"]]
    assert workbook.sheet.find("m:autoFilter", NS).get("ref") == "A1:B1"


@pytest.mark.django_db
def test_fields_option_sets_columns_and_order(admin_user, thing):
    action = make_xlsx_export_action(fields=("name_ar", shout, "slug", "nonexistent"))
    assert export(action, plain_admin(), admin_user).values() == [
        ["name ar", "صوت عالٍ", "Slug", "nonexistent"],
        ["التعلم العميق", "DEEP LEARNING", "deep-learning"],
    ]


@pytest.mark.django_db
def test_admin_methods_properties_and_callable_objects(admin_user, thing):
    class Column:
        short_description = "عمود"

        def __call__(self, obj):
            return obj.quantity

    class MethodAdmin(admin.ModelAdmin):
        list_display = ("slug", "shout", "broken", Column())

        @admin.display(description="الشكل الكبير")
        def shout(self, obj):
            return obj.name.upper()

        @admin.display(description="معطوب")
        def broken(self, obj):
            raise ObjectDoesNotExist

    workbook = export(export_as_xlsx, MethodAdmin(Thing, AdminSite()), admin_user)
    assert workbook.values() == [
        ["Slug", "الشكل الكبير", "معطوب", "عمود"],
        ["deep-learning", "DEEP LEARNING", "1234"],
    ]
    assert workbook.cell("D2").kind == "n"


@pytest.mark.django_db
def test_related_paths_tolerate_missing_objects_and_bad_names(admin_user, thing):
    Book.objects.create(title="بلا تصنيف", isbn="978-0-00-000000-2")
    action = make_xlsx_export_action(fields=("title", "category", "category__name"))
    assert export(action, plain_admin(Book), admin_user).values()[1] == ["بلا تصنيف"]
    action = make_xlsx_export_action(fields=("slug__upper", "slug__nonexistent"))
    assert export(action, plain_admin(), admin_user).values()[1] == ["DEEP-LEARNING"]


@pytest.mark.django_db
def test_html_display_values_become_plain_text(admin_user, thing):
    def badge(obj):
        return format_html("<b>{}</b>", "نص & مال ١٢")

    class Html:
        def __html__(self):
            return "<i>مال &amp; أعمال</i>"

    def column(obj):
        return Html()

    action = make_xlsx_export_action(fields=(badge, column))
    assert export(action, plain_admin(), admin_user).values()[1] == ["نص & مال 12", "مال & أعمال"]


@pytest.mark.django_db
def test_header_name_option_uses_raw_names(admin_user, thing, thing_admin):
    action = make_xlsx_export_action(header="name")
    assert export(action, thing_admin, admin_user).values()[0] == [
        "name",
        "name_ar",
        "reference",
        "quantity",
        "is_active",
        "upper_name",
    ]
    action = make_xlsx_export_action(fields=(shout,), header="name")
    assert export(action, plain_admin(), admin_user).values()[0] == ["shout"]


@pytest.mark.django_db
def test_headers_and_direction_follow_the_request_language(admin_user, thing):
    class TranslatedAdmin(admin.ModelAdmin):
        list_display = ("search_column",)

        @admin.display(description=gettext_lazy("Search"))
        def search_column(self, obj):
            return obj.name

    modeladmin = TranslatedAdmin(Thing, AdminSite())
    with translation.override("ar"):
        arabic = export(export_as_xlsx, modeladmin, admin_user)
    with translation.override("en"):
        english = export(export_as_xlsx, modeladmin, admin_user)
    assert arabic.values()[0] == ["ابحث"]
    assert arabic.sheet_view.get("rightToLeft") == "1"
    assert english.values()[0] == ["Search"]
    assert english.sheet_view.get("rightToLeft") is None


@pytest.mark.django_db
@pytest.mark.parametrize(("rtl", "expected"), [(True, "1"), (False, None)])
def test_rtl_option_overrides_the_language(admin_user, thing, rtl, expected):
    action = make_xlsx_export_action(fields=("name",), rtl=rtl)
    for language in ("ar", "en"):
        with translation.override(language):
            workbook = export(action, plain_admin(), admin_user)
        assert workbook.sheet_view.get("rightToLeft") == expected


@pytest.mark.django_db
def test_arabic_model_name_becomes_the_sheet_and_file_name(admin_user, thing, monkeypatch):
    monkeypatch.setattr(Thing._meta, "verbose_name_plural", "الأشياء [المخزون]")
    response = run(export_as_xlsx, plain_admin(), admin_user)
    disposition = response["Content-Disposition"]
    assert "filename*=UTF-8''" + quote("الأشياء [المخزون].xlsx", safe="") in disposition
    assert 'filename="alashyaa-almkhzwn.xlsx"' in disposition
    assert read_xlsx(response.content).sheet_name == "الأشياء المخزون"


@pytest.mark.django_db
def test_custom_filename_option(admin_user, thing):
    action = make_xlsx_export_action(filename="تقرير الكتب.xlsx")
    disposition = run(action, plain_admin(), admin_user)["Content-Disposition"]
    assert "filename*=UTF-8''" + quote("تقرير الكتب.xlsx", safe="") in disposition
    assert 'filename="tqryr-alktb.xlsx"' in disposition
    action = make_xlsx_export_action(filename='re"port\r\n.xlsx')
    assert run(action, plain_admin(), admin_user)["Content-Disposition"] == (
        "attachment; filename=\"report.xlsx\"; filename*=UTF-8''re%22port.xlsx"
    )
    action = make_xlsx_export_action(filename='"')
    assert 'filename="export.xlsx"' in run(action, plain_admin(), admin_user)["Content-Disposition"]


@pytest.mark.django_db
def test_digits_option_applies_to_text_only(admin_user):
    Thing.objects.create(name="الإصدار ١٢٣", reference="رقم ۴۵۶", quantity=45)
    fields = ("name", "reference", "quantity")
    latin = export(make_xlsx_export_action(fields=fields), plain_admin(), admin_user)
    assert latin.values()[1] == ["الإصدار 123", "رقم 456", "45"]
    native = make_xlsx_export_action(fields=fields, digits="native")
    with translation.override("ar-eg"):
        workbook = export(native, plain_admin(), admin_user)
    # The quantity is a numeric cell: it holds a value, not digits.
    assert workbook.values()[1] == ["الإصدار ١٢٣", "رقم ٤٥٦", "45"]
    assert workbook.cell("C2").kind == "n"
    with translation.override("en"):
        assert export(native, plain_admin(), admin_user).values()[1][0] == "الإصدار 123"


@pytest.mark.django_db
def test_formulas_and_long_ids_survive_the_action(admin_user):
    Thing.objects.create(name="=SUM(A1:A2)", reference="00123456789012345678", quantity=3)
    action = make_xlsx_export_action(fields=("name", "reference", lambda obj: 10**16 + 1))
    workbook = export(action, plain_admin(), admin_user)
    cells = list(workbook.rows[1].values())
    assert [(cell.kind, cell.value) for cell in cells] == [
        ("s", "=SUM(A1:A2)"),
        ("s", "00123456789012345678"),
        ("s", "10000000000000001"),
    ]
    assert not any(cell.has_formula for cell in cells)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"digits": "arab"},
        {"header": "pretty"},
        {"max_rows": 0},
        {"max_rows": -1},
        {"max_rows": MAX_ROWS + 1},
        {"max_rows": True},
        {"max_rows": 10.0},
        {"max_rows": "10"},
        {"max_rows": None},
    ],
)
def test_invalid_options_are_rejected(kwargs):
    with pytest.raises(ValueError):
        make_xlsx_export_action(**kwargs)


def test_the_row_limit_bounds_are_accepted():
    assert make_xlsx_export_action(max_rows=1).__name__.startswith("export_xlsx_")
    assert make_xlsx_export_action(max_rows=MAX_ROWS).__name__.startswith("export_xlsx_")


def test_action_metadata_and_translated_label():
    assert export_as_xlsx.__name__ == "export_as_xlsx"
    assert export_as_xlsx.allowed_permissions == ["view"]
    action = make_xlsx_export_action()
    assert action.allowed_permissions == ["view"]
    for candidate in (export_as_xlsx, action):
        with translation.override("en"):
            assert str(candidate.short_description) == "Export selected rows as XLSX"
        with translation.override("ar"):
            assert str(candidate.short_description) == "تصدير الصفوف المحددة بصيغة XLSX"


@pytest.mark.django_db
def test_factory_actions_get_distinct_names_and_coexist(admin_user, thing):
    first = make_xlsx_export_action(fields=("name",))
    second = make_xlsx_export_action(fields=("quantity",), max_rows=10)
    assert first.__name__ != second.__name__
    assert make_xlsx_export_action(fields=("name",)).__name__ == first.__name__
    assert make_xlsx_export_action(fields=(shout,)).__name__ != first.__name__

    class MultiAdmin(admin.ModelAdmin):
        actions = (export_as_xlsx, first, second)

    modeladmin = MultiAdmin(Thing, AdminSite())
    assert modeladmin.check() == []
    request = RequestFactory().get(URL)
    request.user = admin_user
    assert {"export_as_xlsx", first.__name__, second.__name__} <= set(
        modeladmin.get_actions(request)
    )
    assert export(first, modeladmin, admin_user).values()[0] == ["name"]
    assert export(second, modeladmin, admin_user).values()[0] == ["quantity"]


# -- the row limit ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_over_max_rows_gives_an_error_message_and_no_file(admin_user):
    Thing.objects.bulk_create([Thing(name=f"عنصر {index}") for index in range(4)])
    action = make_xlsx_export_action(fields=("name",), max_rows=3)
    for language, expected in (
        (
            "en",
            "XLSX export is limited to 3 rows, but 4 were selected. "
            "Select fewer rows and try again.",
        ),
        (
            "ar",
            "يتجاوز عدد الصفوف المحددة (4) الحد الأقصى لتصدير XLSX (3). "
            "حدّد صفوفًا أقل ثم أعد المحاولة.",
        ),
    ):
        request = post(admin_user)
        with translation.override(language):
            assert action(plain_admin(), request, Thing.objects.all()) is None
        [message] = get_messages(request)
        assert message.level == ERROR
        assert message.message == expected
    # Exactly at the limit the file is produced.
    workbook = export(action, plain_admin(), admin_user, Thing.objects.all()[:3])
    assert len(workbook.rows) == 4


@pytest.mark.django_db
def test_the_default_limit_is_50000_rows(admin_user, thing, monkeypatch):
    counts = iter([50_001, 50_000])
    monkeypatch.setattr(type(Thing.objects.all()), "count", lambda self: next(counts))
    request = post(admin_user)
    assert export_as_xlsx(plain_admin(), request, Thing.objects.all()) is None
    assert len(list(get_messages(request))) == 1
    assert export_as_xlsx(plain_admin(), post(admin_user), Thing.objects.all()).status_code == 200


# -- permissions ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_anonymous_user_is_denied(thing):
    request = RequestFactory().post(URL)
    request.user = AnonymousUser()
    for action in (export_as_xlsx, make_xlsx_export_action()):
        with pytest.raises(PermissionDenied):
            action(plain_admin(), request, Thing.objects.all())


@pytest.mark.django_db
def test_staff_without_view_permission_is_denied_and_does_not_see_the_action(
    thing, django_user_model
):
    user = django_user_model.objects.create_user(username="staff", password="pw", is_staff=True)
    with pytest.raises(PermissionDenied):
        run(export_as_xlsx, plain_admin(), user)

    class MultiAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
        actions = (make_xlsx_export_action(fields=("name",)),)

    request = RequestFactory().get(URL)
    request.user = user
    actions = MultiAdmin(Thing, AdminSite()).get_actions(request)
    assert "export_as_xlsx" not in actions
    assert not any(name.startswith("export_xlsx_") for name in actions)


@pytest.mark.django_db
@pytest.mark.parametrize("codename", ["view_thing", "change_thing"])
def test_view_or_change_permission_is_enough(thing, django_user_model, codename):
    user = django_user_model.objects.create_user(username="viewer", password="pw", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename=codename))
    workbook = export(export_as_xlsx, plain_admin(list_display=("name",)), user)
    assert workbook.values()[1] == ["Deep Learning"]

    class MixinAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
        pass

    request = RequestFactory().get(URL)
    request.user = user
    assert "export_as_xlsx" in MixinAdmin(Thing, AdminSite()).get_actions(request)


# -- the mixin --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_mixin_adds_the_action_once(admin_user):
    class Plain(XlsxExportAdminMixin, admin.ModelAdmin):
        pass

    class WithActions(XlsxExportAdminMixin, admin.ModelAdmin):
        actions = ("mark",)

        @admin.action(description="علّم")
        def mark(self, request, queryset):
            return None

    class AlreadyListed(XlsxExportAdminMixin, admin.ModelAdmin):
        actions = [export_as_xlsx]

    class ListedByName(XlsxExportAdminMixin, admin.ModelAdmin):
        actions = ["export_as_xlsx"]

        def export_as_xlsx(self, request, queryset):
            return None

    class Disabled(XlsxExportAdminMixin, admin.ModelAdmin):
        actions = None

    request = RequestFactory().get(URL)
    request.user = admin_user
    assert list(Plain(Thing, AdminSite()).actions) == [export_as_xlsx]
    with_actions = WithActions(Thing, AdminSite())
    assert list(with_actions.actions) == ["mark", export_as_xlsx]
    # The class attribute is left alone; each instance gets its own list.
    assert WithActions.actions == ("mark",)
    assert list(with_actions.get_actions(request))[-2:] == ["mark", "export_as_xlsx"]
    assert with_actions.check() == []
    assert AlreadyListed(Thing, AdminSite()).actions == [export_as_xlsx]
    assert ListedByName(Thing, AdminSite()).actions == ["export_as_xlsx"]
    disabled = Disabled(Thing, AdminSite())
    assert disabled.actions is None
    assert disabled.get_actions(request) == {}


@pytest.mark.django_db
def test_the_mixin_attributes_configure_the_action(admin_user, thing):
    class ConfiguredAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
        list_display = ("name",)
        xlsx_export_fields = ["name_ar", "quantity"]
        xlsx_export_filename = "جرد.xlsx"
        xlsx_export_header = "name"
        xlsx_export_digits = "native"
        xlsx_export_rtl = False
        xlsx_export_max_rows = 1

    modeladmin = ConfiguredAdmin(Thing, AdminSite())
    assert check_xlsx_export_admin(modeladmin) == []
    with translation.override("ar-eg"):
        response = run(export_as_xlsx, modeladmin, admin_user)
    assert "filename*=UTF-8''" + quote("جرد.xlsx", safe="") in response["Content-Disposition"]
    workbook = read_xlsx(response.content)
    assert workbook.values() == [["name_ar", "quantity"], ["التعلم العميق", "1234"]]
    assert workbook.sheet_view.get("rightToLeft") is None
    Thing.objects.create(name="ثانٍ")
    request = post(admin_user)
    assert export_as_xlsx(modeladmin, request, Thing.objects.all()) is None
    assert [message.level for message in get_messages(request)] == [ERROR]


@pytest.mark.django_db
def test_the_mixin_defaults_follow_list_display(admin_user, thing):
    class DefaultAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
        list_display = ("name", "quantity")

    class EmptyAdmin(DefaultAdmin):
        xlsx_export_fields = ()

    for cls in (DefaultAdmin, EmptyAdmin):
        workbook = export(export_as_xlsx, cls(Thing, AdminSite()), admin_user)
        assert workbook.values() == [["name", "quantity"], ["Deep Learning", "1234"]]


@pytest.mark.django_db
def test_invalid_mixin_options_fail_loudly_at_export_time(admin_user, thing):
    for attribute, value in (
        ("xlsx_export_header", "pretty"),
        ("xlsx_export_digits", "arab"),
        ("xlsx_export_max_rows", 0),
    ):
        modeladmin = plain_admin(**{attribute: value})
        with pytest.raises(ValueError, match=attribute.removeprefix("xlsx_export_")):
            run(export_as_xlsx, modeladmin, admin_user)


# -- through the admin views -------------------------------------------------------------------------


@pytest.fixture
def books(db):
    history = Category.objects.create(name="تاريخ")
    first = Book.objects.create(
        title="مقدمة ابن خلدون",
        isbn="978-9953-0-0001-1",
        category=history,
        status="published",
        published_on=date(2024, 2, 29),
        available_from=datetime(2025, 1, 1, 9, 30, tzinfo=dt_timezone.utc),
        launch_time=time(18, 45),
        price=Decimal("120.50"),
    )
    Chapter.objects.create(book=first, number=1, title="الفصل الأول")
    Chapter.objects.create(book=first, number=2, title="الفصل الثاني")
    second = Book.objects.create(title="Dune", isbn="978-0-441-01359-3", price=Decimal("129"))
    third = Book.objects.create(title="الأيام", isbn="978-9953-0-0005-9")
    return [first, second, third]


@pytest.mark.urls("tests.testapp.xlsx_urls")
@pytest.mark.parametrize(("language", "right_to_left"), [("ar", "1"), ("en", None)])
def test_the_changelist_action_downloads_the_selected_rows(
    admin_client, books, language, right_to_left
):
    url = reverse("xlsx_admin:testapp_book_changelist")
    headers = {"accept-language": language}
    changelist = admin_client.get(url, headers=headers)
    label = {"ar": "تصدير الصفوف المحددة بصيغة XLSX", "en": "Export selected rows as XLSX"}
    assert f'<option value="export_as_xlsx">{label[language]}</option>' in (
        changelist.content.decode()
    )

    with timezone.override("Asia/Riyadh"):
        response = admin_client.post(
            url,
            {"action": "export_as_xlsx", "_selected_action": [books[0].pk, books[1].pk]},
            headers=headers,
        )
    assert response.status_code == 200
    assert response["Content-Type"] == XLSX_CONTENT_TYPE
    assert 'filename="books.xlsx"' in response["Content-Disposition"]
    workbook = read_xlsx(response.content)
    assert workbook.sheet_view.get("rightToLeft") == right_to_left
    assert workbook.sheet_name == "books"
    assert workbook.values()[0] == [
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
    rows = {
        row[f"A{number}"].value: row for number, row in enumerate(workbook.rows, 1) if number > 1
    }
    assert set(rows) == {"مقدمة ابن خلدون", "Dune"}
    first = {ref.rstrip("0123456789"): cell for ref, cell in rows["مقدمة ابن خلدون"].items()}
    assert [first[column].value for column in "BCD"] == ["978-9953-0-0001-1", "تاريخ", "Published"]
    assert (first["E"].kind, first["E"].raw) == ("n", "45351")
    assert float(first["F"].raw) == pytest.approx(45658 + 12.5 / 24, abs=1e-9)
    assert first["G"].raw == "0.78125"
    assert (first["H"].kind, first["H"].raw) == ("n", "120.50")
    assert (first["I"].kind, first["I"].raw) == ("n", "2")
    dune = {ref.rstrip("0123456789"): cell for ref, cell in rows["Dune"].items()}
    # Missing category, dates and times leave their cells empty.
    assert sorted(dune) == ["A", "B", "D", "H", "I"]
    assert (dune["H"].raw, dune["I"].raw) == ("129.00", "0")


@pytest.mark.urls("tests.testapp.xlsx_urls")
def test_the_changelist_shows_an_error_instead_of_a_file_over_the_limit(
    admin_client, books, monkeypatch
):
    monkeypatch.setattr(XlsxBookAdmin, "xlsx_export_max_rows", 2)
    url = reverse("xlsx_admin:testapp_book_changelist")
    response = admin_client.post(
        url,
        {"action": "export_as_xlsx", "_selected_action": [book.pk for book in books]},
        follow=True,
    )
    assert response.redirect_chain == [(url, 302)]
    assert response["Content-Type"].startswith("text/html")
    [message] = response.context["messages"]
    assert message.level == ERROR
    assert message.message == (
        "XLSX export is limited to 2 rows, but 3 were selected. Select fewer rows and try again."
    )
    assert '<li class="error">' in response.content.decode()


@pytest.mark.urls("tests.testapp.xlsx_urls")
def test_the_changelist_hides_the_action_from_users_without_view_permission(
    client, books, django_user_model
):
    user = django_user_model.objects.create_user(username="adder", password="pw", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="add_book"))
    client.force_login(user)
    url = reverse("xlsx_admin:testapp_book_changelist")
    assert client.get(url).status_code == 403
    response = client.post(url, {"action": "export_as_xlsx", "_selected_action": [books[0].pk]})
    assert response.status_code == 403


# -- the system check -----------------------------------------------------------------------------------


def checked(model=Thing, **attrs):
    cls = type("CheckedAdmin", (XlsxExportAdminMixin, admin.ModelAdmin), attrs)
    return check_xlsx_export_admin(cls(model, AdminSite()))


def test_valid_export_configurations_pass_the_check():
    def display(obj):
        return obj.pk

    assert checked() == []
    assert check_xlsx_export_admin(plain_admin()) == []
    assert check_xlsx_export_admin(site._registry[Book]) == []
    assert checked(xlsx_export_fields=()) == []
    assert (
        checked(
            xlsx_export_fields=["name", "pk", "slug", "__str__", display, "upper_name"],
            upper_name=lambda self, obj: obj.name.upper(),
            xlsx_export_max_rows=MAX_ROWS,
        )
        == []
    )
    assert (
        checked(
            Book,
            xlsx_export_fields=(
                "category",
                "category__name",
                "category__name__upper",
                "category__pk",
                "published_on__year",
                "chapter_set__count",
            ),
            xlsx_export_max_rows=1,
            xlsx_export_header="name",
            xlsx_export_digits="native",
        )
        == []
    )
    # A path through two forward relations is followed model by model.
    assert (
        checked(
            Chapter,
            xlsx_export_fields=("book__category", "book__category__name", "book__title__upper"),
        )
        == []
    )
    [issue] = checked(Chapter, xlsx_export_fields=("book__category__missing",))
    assert "'book__category__missing'" in issue.msg
    assert "testapp.Chapter" in issue.msg


@pytest.mark.parametrize(
    "name",
    [
        "missing",
        "nam",
        "chapter",  # a reverse relation's query name is not an attribute of a book
        "category__missing",
        "missing__name",
        "category__name_ar",
        5,
        None,
        b"name",
    ],
)
def test_the_check_reports_a_missing_field_or_attribute(name):
    [issue] = checked(Book, xlsx_export_fields=("title", name))
    assert isinstance(issue, Error)
    assert issue.id == "rtl_admin.E019"
    assert issue.obj.__name__ == "CheckedAdmin"
    assert issue.msg == (
        f"xlsx_export_fields entry {name!r} is not a field of testapp.Book "
        "or an attribute of the model or of CheckedAdmin."
    )
    assert "list_display" in issue.hint


@pytest.mark.parametrize("value", ["name", b"name", 5, {"name"}])
def test_the_check_reports_a_non_sequence(value):
    [issue] = checked(xlsx_export_fields=value)
    assert issue.id == "rtl_admin.E019"
    assert issue.msg == (
        "xlsx_export_fields must be None or a sequence of column names and display callables."
    )


@pytest.mark.parametrize("value", [0, -5, MAX_ROWS + 1, True, 100.0, "100", None])
def test_the_check_reports_max_rows_outside_the_sheet(value):
    [issue] = checked(xlsx_export_max_rows=value)
    assert issue.id == "rtl_admin.E019"
    assert issue.msg == (
        f"xlsx_export_max_rows must be an integer from 1 to 1048575, got {value!r}."
    )
    # The attribute is checked on any admin that sets it, with or without the mixin.
    [issue] = check_xlsx_export_admin(plain_admin(xlsx_export_max_rows=value))
    assert issue.id == "rtl_admin.E019"


def test_the_check_reports_invalid_header_and_digits_and_every_problem_together():
    issues = checked(
        xlsx_export_fields=("missing", "name", "gone"),
        xlsx_export_max_rows=0,
        xlsx_export_header="pretty",
        xlsx_export_digits="arab",
    )
    assert [issue.id for issue in issues] == ["rtl_admin.E019"] * 5
    assert issues[3].msg == "xlsx_export_header must be 'verbose' or 'name', got 'pretty'."
    assert issues[4].msg == "xlsx_export_digits must be 'latn' or 'native', got 'arab'."


def test_the_registered_check_covers_every_admin_site(monkeypatch):
    from django.core.checks import registry

    assert "check_xlsx_export_fields" in {
        check.__name__ for check in registry.registry.get_checks()
    }
    assert [issue for issue in run_checks() if issue.id == "rtl_admin.E019"] == []
    monkeypatch.setattr(XlsxBookAdmin, "xlsx_export_fields", ("title", "missing"))
    monkeypatch.setattr(XlsxBookAdmin, "xlsx_export_max_rows", 2_000_000)
    issues = [issue for issue in run_checks() if issue.id == "rtl_admin.E019"]
    assert [issue.obj for issue in issues] == [XlsxBookAdmin, XlsxBookAdmin]
    assert "'missing'" in issues[0].msg
    assert "2000000" in issues[1].msg
    from django.apps import apps

    assert [
        issue
        for issue in run_checks(app_configs=[apps.get_app_config("auth")])
        if issue.id == "rtl_admin.E019"
    ] == []


@override_settings(INSTALLED_APPS=["django_rtl_admin", "django.contrib.contenttypes"])
def test_the_check_is_silent_without_the_admin(monkeypatch):
    from django_rtl_admin import checks

    monkeypatch.setattr(XlsxBookAdmin, "xlsx_export_max_rows", 0)
    assert checks.check_xlsx_export_fields(None) == []


# -- public API and documentation ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["XlsxExportAdminMixin", "build_xlsx", "export_as_xlsx", "make_xlsx_export_action"]
)
def test_the_public_names_are_exported_lazily(name):
    assert name in django_rtl_admin.__all__
    assert django_rtl_admin._LAZY[name] == ".xlsx"
    assert getattr(django_rtl_admin, name) is getattr(xlsx_module, name)
    assert name in xlsx_module.__all__


def test_the_writer_uses_only_the_standard_library_and_django():
    import ast
    import sys

    tree = ast.parse((REPO_ROOT / "src/django_rtl_admin/xlsx.py").read_text(encoding="utf-8"))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            roots.add(node.module.split(".")[0])
    assert roots - set(sys.stdlib_module_names) == {"django"}


@pytest.mark.parametrize(
    "path",
    [
        "docs/xlsx-export.md",
        "docs/xlsx-export.ar.md",
        "docs/api.md",
        "docs/api.ar.md",
        "docs/system-checks.md",
        "docs/system-checks.ar.md",
        "docs/llms.txt",
        "README.md",
        "README.ar.md",
        "CHANGELOG.md",
    ],
)
def test_the_feature_is_documented(path):
    text = (REPO_ROOT / path).read_text(encoding="utf-8")
    assert "rtl_admin.E019" in text
    for name in ("export_as_xlsx", "make_xlsx_export_action", "XlsxExportAdminMixin"):
        if not path.startswith("docs/system-checks"):
            assert name in text
    assert "xlsx_export_fields" in text


def test_the_guide_is_in_the_navigation_in_both_languages():
    config = (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert "      - XLSX export: xlsx-export.md\n" in config
    assert "            XLSX export: تصدير XLSX\n" in config
