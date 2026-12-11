"""XLSX export for the Django admin, on the standard library alone.

Excel opens a CSV file left-to-right and guesses every cell's type: Arabic
columns read backwards, dates are parsed by the reader's locale and a long ID
loses its last digits.  An ``.xlsx`` workbook states all of that explicitly, so
this module writes one with ``zipfile`` and hand-built XML -- no dependency --
and exposes it as an admin action next to the CSV export in ``actions.py``.
"""

from __future__ import annotations

import datetime
import hashlib
import html
import math
import re
import zipfile
from collections.abc import Iterable, Sequence
from decimal import Decimal
from io import BytesIO
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import quote

from django.contrib import admin, messages
from django.contrib.admin.utils import lookup_field
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist, PermissionDenied
from django.db.models.constants import LOOKUP_SEP
from django.http import HttpResponse
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.html import strip_tags
from django.utils.safestring import SafeData
from django.utils.translation import gettext, gettext_lazy

from .actions import _header, _resolve_related
from .bidi import BIDI_CONTROL_CHARS, is_rtl_language
from .formatting import arabic_slugify, numbering_system, transliterate_digits

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Protocol

    from django.contrib.admin import ModelAdmin
    from django.contrib.admin.sites import AdminSite
    from django.core.checks import CheckMessage
    from django.db.models import Field, Model, QuerySet
    from django.http import HttpRequest

    #: One export column: a ``list_display``-style name or a display callable.
    _Entry = str | Callable[[Model], Any]

    class _XlsxAction(Protocol):
        """An admin action function, with the attributes the admin reads."""

        __name__: str
        short_description: str

        def __call__(
            self,
            modeladmin: ModelAdmin[Any],
            request: HttpRequest,
            queryset: QuerySet[Any],
        ) -> HttpResponse | None: ...

    _AdminBase = ModelAdmin[Any]
else:
    _AdminBase = object

__all__ = [
    "MAX_CELL_CHARS",
    "MAX_COLUMNS",
    "MAX_ROWS",
    "XLSX_CONTENT_TYPE",
    "XlsxExportAdminMixin",
    "build_xlsx",
    "check_xlsx_export_admin",
    "export_as_xlsx",
    "make_xlsx_export_action",
]

#: The media type of an ``.xlsx`` workbook.
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

#: Data rows a sheet can hold: Excel's 1,048,576 rows minus the header row.
MAX_ROWS = 1_048_575
#: Columns a sheet can hold (``A`` to ``XFD``).
MAX_COLUMNS = 16_384
#: Characters (UTF-16 code units) one cell can hold.
MAX_CELL_CHARS = 32_767

#: Default cap on exported rows; the workbook is built in memory.
_DEFAULT_MAX_ROWS = 50_000
#: Rows per database fetch inside ``QuerySet.iterator()``.
_CHUNK_SIZE = 2000

_MAX_SHEET_NAME = 31
_DEFAULT_SHEET_NAME = "Sheet1"
#: Excel stores 15 significant decimal digits; a longer number would be rounded.
_MAX_DIGITS = 15
#: From this size on, Excel's General format shows an integer as ``1.23E+11``.
_WIDE_INTEGER = 10**11
#: Excel's largest number is 9.99999999999999E+307, its smallest 2.2250738585072E-308.
_MAX_EXPONENT = 307
_SMALLEST_NORMAL = 2.2250738585072014e-308

#: Serial 0 of the 1900 date system, shifted one day back for Excel's
#: fictitious 1900-02-29: correct for every date from 1900-03-01 on.
_SERIAL_EPOCH = datetime.date(1899, 12, 30)
_FIRST_SERIAL_DATE = datetime.date(1900, 3, 1)
_MICROSECONDS_PER_DAY = 86_400_000_000

# Cell style indexes: positions in <cellXfs> of the stylesheet below.
_STYLE_HEADER = 1
_STYLE_DATE = 2
_STYLE_DATETIME = 3
_STYLE_TIME = 4
_STYLE_INTEGER = 5

_MIN_WIDTH = 8
_MAX_WIDTH = 60
_WIDTH_PADDING = 2
_DATE_WIDTH = len("2024-02-29")
_DATETIME_WIDTH = len("2024-02-29 12:30:00")
_TIME_WIDTH = len("12:30:00")
_BOOLEAN_WIDTH = len("FALSE")

#: Everything XML 1.0 cannot carry (C0 controls, lone surrogates, U+FFFE and
#: U+FFFF) plus the Unicode bidi controls, which a spreadsheet shows as boxes.
_STRIPPED = re.compile(
    "[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]|["
    + "".join(sorted(BIDI_CONTROL_CHARS))
    + "]"
)
#: Characters Excel refuses in a sheet name.
_SHEET_NAME_FORBIDDEN = re.compile(r"[\\/?*\[\]:]")
#: SpreadsheetML reads ``_x000D_`` as an escaped character; a literal one needs
#: its leading underscore escaped the same way.
_ESCAPE_LOOKALIKE = re.compile(r"_(?=x[0-9A-Fa-f]{4}_)")

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_DOC_RELS_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE_RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_XML_DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

_CONTENT_TYPES = (
    _XML_DECLARATION
    + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" '
    f'ContentType="{XLSX_CONTENT_TYPE}.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
    '<Override PartName="/xl/sharedStrings.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
    "</Types>"
)

_ROOT_RELS = (
    _XML_DECLARATION + f'<Relationships xmlns="{_PACKAGE_RELS_NS}">'
    f'<Relationship Id="rId1" Type="{_DOC_RELS_NS}/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>"
)

_WORKBOOK_RELS = (
    _XML_DECLARATION + f'<Relationships xmlns="{_PACKAGE_RELS_NS}">'
    f'<Relationship Id="rId1" Type="{_DOC_RELS_NS}/worksheet" Target="worksheets/sheet1.xml"/>'
    f'<Relationship Id="rId2" Type="{_DOC_RELS_NS}/styles" Target="styles.xml"/>'
    f'<Relationship Id="rId3" Type="{_DOC_RELS_NS}/sharedStrings" Target="sharedStrings.xml"/>'
    "</Relationships>"
)

# The date formats are written out rather than taken from Excel's built-in
# ones, which follow the reader's regional settings: year-month-day reads the
# same everywhere.
_STYLES = (
    _XML_DECLARATION + f'<styleSheet xmlns="{_MAIN_NS}">'
    '<numFmts count="3">'
    '<numFmt numFmtId="164" formatCode="yyyy\\-mm\\-dd"/>'
    '<numFmt numFmtId="165" formatCode="yyyy\\-mm\\-dd\\ hh:mm:ss"/>'
    '<numFmt numFmtId="166" formatCode="hh:mm:ss"/>'
    "</numFmts>"
    '<fonts count="2">'
    '<font><sz val="11"/><name val="Calibri"/><family val="2"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/><family val="2"/></font>'
    "</fonts>"
    '<fills count="2">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    "</fills>"
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="6">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="1" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    "</cellXfs>"
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)

#: The action label, translated in the active language.
_DESCRIPTION = gettext_lazy("Export selected rows as XLSX")


# -- text ---------------------------------------------------------------------


def _cap(text: str, limit: int) -> str:
    """Cut ``text`` to ``limit`` UTF-16 code units, never inside a surrogate pair."""
    if len(text) * 2 <= limit:
        return text
    units = 0
    for index, char in enumerate(text):
        units += 2 if char > "\uffff" else 1
        if units > limit:
            return text[:index]
    return text


def _clean_text(value: str) -> str:
    """Text a cell can hold: no XML-illegal or bidi control characters, capped."""
    if "\r" in value:
        # An XML parser turns a bare carriage return into a line feed anyway.
        value = value.replace("\r\n", "\n").replace("\r", "\n")
    return _cap(_STRIPPED.sub("", value), MAX_CELL_CHARS)


def _escape(text: str) -> str:
    """Escape cleaned text for XML character data or a quoted attribute."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace('"', "&quot;")
    if "\n" in text or "\t" in text:
        # Kept as references so attribute-value normalization cannot eat them.
        text = text.replace("\n", "&#10;").replace("\t", "&#9;")
    return text


def _sheet_name(value: Any) -> str:
    """A name Excel accepts: at most 31 characters, none of ``\\ / ? * [ ] :``."""
    text = _STRIPPED.sub("", force_str(value)).replace("\n", " ").replace("\t", " ")
    text = _SHEET_NAME_FORBIDDEN.sub("", text).strip().strip("'").strip()
    text = _cap(text, _MAX_SHEET_NAME).strip().strip("'").strip()
    if not text:
        return _DEFAULT_SHEET_NAME
    if text.casefold() == "history":
        # Reserved by Excel for its change-tracking sheet.
        return text + "_"
    return text


def _column_letters(index: int) -> str:
    """Zero-based column index to its letters: 0 is A, 26 is AA, 702 is AAA."""
    letters = ""
    number = index + 1
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


class _Strings:
    """The shared string table: each distinct text is stored once, in first-use order."""

    def __init__(self) -> None:
        self.items: list[str] = []
        self.uses = 0
        self._index: dict[str, tuple[int, int]] = {}

    def add(self, value: str) -> tuple[int, int] | None:
        """``(index, display width)`` of ``value``; ``None`` if nothing is left of it."""
        known = self._index.get(value)
        if known is None:
            text = _clean_text(value)
            if not text:
                return None
            known = self._index.get(text)
            if known is None:
                escaped = _ESCAPE_LOOKALIKE.sub("_x005F_", _escape(text))
                # Without xml:space, readers trim leading and trailing whitespace.
                preserve = ' xml:space="preserve"' if text != text.strip() or "\n" in text else ""
                known = (len(self.items), max(map(len, text.split("\n"))))
                self.items.append(f"<si><t{preserve}>{escaped}</t></si>")
                self._index[text] = known
            self._index[value] = known
        self.uses += 1
        return known

    def xml(self) -> str:
        return (
            _XML_DECLARATION
            + f'<sst xmlns="{_MAIN_NS}" count="{self.uses}" uniqueCount="{len(self.items)}">'
            + "".join(self.items)
            + "</sst>"
        )


# -- numbers and dates ----------------------------------------------------------


def _significant(digits: str) -> int:
    """Significant digits in a run of decimal digits: zeros at either end do not count."""
    return len(digits.strip("0")) or 1


def _number(value: int | float | Decimal) -> str | None:
    """The form Excel reads back digit for digit, or ``None`` if it cannot.

    Excel keeps 15 significant digits and has no NaN or infinity, so a longer
    integer, ``Decimal`` or float (judged by its shortest ``repr``) and every
    non-finite value is left for the caller to write as text.
    """
    if isinstance(value, int):
        if abs(value) >= 10 ** (_MAX_EXPONENT + 1):
            return None
        text = str(value)
        return text if _significant(text.lstrip("-")) <= _MAX_DIGITS else None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value == 0:
            return "0"
        if not _SMALLEST_NORMAL <= abs(value) < float(f"1e{_MAX_EXPONENT + 1}"):
            return None
        text = repr(value)
        mantissa = text.partition("e")[0].lstrip("-").replace(".", "")
        if _significant(mantissa) > _MAX_DIGITS:
            return None
        return text[:-2] if text.endswith(".0") else text
    if not value.is_finite():
        return None
    if not value:
        return "0"
    digits = "".join(map(str, value.as_tuple().digits))
    if _significant(digits) > _MAX_DIGITS or not -_MAX_EXPONENT <= value.adjusted() <= (
        _MAX_EXPONENT
    ):
        return None
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and -20 <= exponent and value.adjusted() <= 20:
        return format(value, "f")
    return format(value.normalize(), "e")


def _number_text(value: int | float | Decimal) -> str:
    """How a number that cannot be a numeric cell is written as text."""
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        return repr(value)
    return str(value)


def _day_fraction(value: datetime.datetime | datetime.time) -> int:
    seconds = (value.hour * 60 + value.minute) * 60 + value.second
    return seconds * 1_000_000 + value.microsecond


def _serial(days: int, microseconds: int) -> str:
    if not microseconds:
        return str(days)
    return repr(days + microseconds / _MICROSECONDS_PER_DAY)


def _cell(value: Any, strings: _Strings, zone: datetime.tzinfo) -> tuple[str, int] | None:
    """One value as ``(cell XML after the reference, display width)``.

    ``None`` means the cell is left out: ``None`` itself and text with nothing
    left after cleaning.  Text always goes to the shared string table, so it can
    never be read as a number, a date or a formula.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return f' t="b"><v>{int(value)}</v></c>', _BOOLEAN_WIDTH
    if isinstance(value, (int, float, Decimal)):
        number = _number(value)
        if number is None:
            value = _number_text(value)
        else:
            wide = isinstance(value, int) and abs(value) >= _WIDE_INTEGER
            style = f' s="{_STYLE_INTEGER}"' if wide else ""
            return f"{style}><v>{number}</v></c>", len(number)
    elif isinstance(value, datetime.datetime):
        moment = value.astimezone(zone) if value.utcoffset() is not None else value
        if moment.date() < _FIRST_SERIAL_DATE:
            value = moment.isoformat()
        else:
            serial = _serial((moment.date() - _SERIAL_EPOCH).days, _day_fraction(moment))
            return f' s="{_STYLE_DATETIME}"><v>{serial}</v></c>', _DATETIME_WIDTH
    elif isinstance(value, datetime.date):
        if value < _FIRST_SERIAL_DATE:
            value = value.isoformat()
        else:
            serial = str((value - _SERIAL_EPOCH).days)
            return f' s="{_STYLE_DATE}"><v>{serial}</v></c>', _DATE_WIDTH
    elif isinstance(value, datetime.time):
        return f' s="{_STYLE_TIME}"><v>{_serial(0, _day_fraction(value))}</v></c>', _TIME_WIDTH
    elif not isinstance(value, str):
        value = force_str(value, errors="replace")
    shared = strings.add(value)
    if shared is None:
        return None
    return f' t="s"><v>{shared[0]}</v></c>', shared[1]


# -- the workbook ----------------------------------------------------------------


def _package(parts: Sequence[tuple[str, str]]) -> bytes:
    """Zip the parts with fixed metadata, so equal parts give equal bytes."""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            # Both default to values that depend on the platform and the Python version.
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, content.encode("utf-8"), compresslevel=6)
    return buffer.getvalue()


def build_xlsx(
    rows: Iterable[Iterable[Any]],
    *,
    headers: Sequence[Any],
    sheet_name: str = "Sheet1",
    rtl: bool | None = True,
) -> bytes:
    """Build a one-sheet ``.xlsx`` workbook and return its bytes.

    ``rows``
        An iterable of rows, each an iterable of cell values.  Rows may be
        shorter or longer than ``headers``.
    ``headers``
        The column titles, written in bold as row 1.  The row is frozen and
        carries an autofilter over the header columns.
    ``sheet_name``
        The tab name.  Excel's forbidden characters (``\\ / ? * [ ] :``) are
        removed and the name is cut to 31 characters; an empty result becomes
        ``Sheet1``.
    ``rtl``
        ``True`` (the default) lays the sheet out right-to-left, with column A
        on the right; ``False`` leaves it left-to-right; ``None`` follows the
        active Django language.

    Each value is written with an explicit type, so Excel never guesses one:

    * ``str`` (and any other object, through ``str()``) is text, even when it
      looks like a number, a date or a formula -- a leading ``=`` stays literal.
      XML-illegal characters and Unicode bidi controls are removed, and a cell
      is cut to 32,767 characters.
    * ``bool`` is a boolean cell.
    * ``int``, ``float`` and ``Decimal`` are numbers when they have at most 15
      significant digits, which is all Excel stores.  Longer values, NaN and
      infinity are written as text so no digit is lost.
    * ``date``, ``datetime`` and ``time`` are Excel serial numbers with a
      year-month-day number format.  An aware ``datetime`` is converted to the
      current Django time zone first.  Dates before 1900-03-01, where Excel's
      calendar is wrong, are written as ISO 8601 text.
    * ``None`` and empty text leave the cell empty.

    The same input always gives the same bytes: the archive has fixed
    timestamps and part order and no creation metadata.  ``ValueError`` is
    raised for more than 1,048,575 rows or 16,384 columns, the limits of a
    sheet.
    """
    if isinstance(headers, (str, bytes)):
        raise TypeError("headers must be a sequence of column titles, not a string")
    strings = _Strings()
    zone = timezone.get_current_timezone()
    letters: list[str] = []
    widths: list[int] = []
    sheet_rows: list[str] = []

    def add_row(values: Iterable[Any], style: str = "") -> None:
        number = len(sheet_rows) + 1
        cells: list[str] = []
        for index, value in enumerate(values):
            if index == len(letters):
                if index == MAX_COLUMNS:
                    raise ValueError(f"A sheet holds at most {MAX_COLUMNS} columns.")
                letters.append(_column_letters(index))
                widths.append(0)
            cell = _cell(value, strings, zone)
            if cell is None:
                continue
            body, width = cell
            if width > widths[index]:
                widths[index] = width
            cells.append(f'<c r="{letters[index]}{number}"{style}{body}')
        sheet_rows.append(f'<row r="{number}">{"".join(cells)}</row>')

    # Header cells are always text; _cell() would type a numeric title.
    add_row(
        ("" if title is None else force_str(title) for title in headers),
        style=f' s="{_STYLE_HEADER}"',
    )
    header_columns = len(letters)
    for row in rows:
        if len(sheet_rows) > MAX_ROWS:
            raise ValueError(f"A sheet holds at most {MAX_ROWS} rows below the header.")
        add_row(row)

    last_row = len(sheet_rows)
    last_cell = f"{letters[-1] if letters else 'A'}{last_row}"
    name = _sheet_name(sheet_name)
    right_to_left = is_rtl_language() if rtl is None else bool(rtl)

    columns = ""
    if letters:
        columns = "<cols>" + "".join(
            f'<col min="{index}" max="{index}" '
            f'width="{min(max(width + _WIDTH_PADDING, _MIN_WIDTH), _MAX_WIDTH)}" customWidth="1"/>'
            for index, width in enumerate(widths, start=1)
        )
        columns += "</cols>"
    auto_filter = ""
    defined_names = ""
    if header_columns:
        last_header = letters[header_columns - 1]
        auto_filter = f'<autoFilter ref="A1:{last_header}{last_row}"/>'
        quoted = _escape(name.replace("'", "''"))
        # Excel keeps the filter range as a hidden name next to the autofilter.
        defined_names = (
            '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" '
            f"hidden=\"1\">'{quoted}'!$A$1:${last_header}${last_row}</definedName></definedNames>"
        )

    sheet = (
        _XML_DECLARATION
        + f'<worksheet xmlns="{_MAIN_NS}">'
        + f'<dimension ref="A1:{last_cell}"/>'
        + "<sheetViews><sheetView"
        + (' rightToLeft="1"' if right_to_left else "")
        + ' tabSelected="1" workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>'
        "</sheetView></sheetViews>"
        '<sheetFormatPr defaultRowHeight="15"/>'
        + columns
        + "<sheetData>"
        + "".join(sheet_rows)
        + "</sheetData>"
        + auto_filter
        + "</worksheet>"
    )
    workbook = (
        _XML_DECLARATION
        + f'<workbook xmlns="{_MAIN_NS}" xmlns:r="{_DOC_RELS_NS}">'
        + "<bookViews><workbookView/></bookViews>"
        + f'<sheets><sheet name="{_escape(name)}" sheetId="1" r:id="rId1"/></sheets>'
        + defined_names
        + "</workbook>"
    )
    return _package(
        (
            ("[Content_Types].xml", _CONTENT_TYPES),
            ("_rels/.rels", _ROOT_RELS),
            ("xl/workbook.xml", workbook),
            ("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS),
            ("xl/worksheets/sheet1.xml", sheet),
            ("xl/styles.xml", _STYLES),
            ("xl/sharedStrings.xml", strings.xml()),
        )
    )


# -- the admin action -------------------------------------------------------------


def _typed(field: Field[Any, Any] | None, value: Any, digits_to: str) -> Any:
    """One raw value as the Python object ``build_xlsx()`` should type.

    Numbers, booleans, dates and times pass through untouched.  Everything else
    becomes the text the CSV export writes: the display label of a choice,
    the plain text of an HTML display value, ``str()`` of a related object.
    """
    if value is None or isinstance(value, (datetime.date, datetime.time)):
        return value
    if field is not None and getattr(field, "choices", None):
        value = dict(field.flatchoices).get(value, value)
    if isinstance(value, SafeData) or hasattr(value, "__html__"):
        # Display methods may return HTML (boolean icons, badges, isolates).
        markup = value.__html__() if hasattr(value, "__html__") else force_str(value)
        return transliterate_digits(html.unescape(strip_tags(markup)), digits_to)
    if isinstance(value, (bool, int, float, Decimal)):
        return value
    return transliterate_digits(force_str(value), digits_to)


def _value(entry: _Entry, obj: Model, modeladmin: ModelAdmin[Any], digits_to: str) -> Any:
    """Typed value of one column for ``obj``.

    The lookup rules are those of the CSV export: a name goes through Django's
    ``lookup_field`` (model fields, admin methods, model properties), a
    ``field__subfield`` path is walked attribute by attribute, a callable whose
    ``__name__`` names such an attribute -- the changelist wrappers of
    ``BidiSafeAdminMixin`` -- is resolved by that name so the raw value is
    exported, and any other callable is called.
    """
    name = entry if isinstance(entry, str) else getattr(entry, "__name__", None)
    if isinstance(name, str):
        if LOOKUP_SEP in name and all(name.split(LOOKUP_SEP)):
            return _typed(*_resolve_related(name, obj), digits_to)
        try:
            field, attr, value = lookup_field(name, obj, modeladmin)
        except (AttributeError, FieldDoesNotExist, ObjectDoesNotExist):
            pass
        else:
            # lookup_field() reports an unresolvable name as (None, None, None).
            if field is not None or attr is not None:
                return _typed(field, value, digits_to)
    if callable(entry):
        return _typed(None, entry(obj), digits_to)
    return None


def _content_disposition(filename: str) -> str:
    """RFC 6266 attachment header: ASCII fallback plus ``filename*=UTF-8``."""
    name = filename.replace("\r", "").replace("\n", "")
    try:
        name.encode("ascii")
    except UnicodeEncodeError:
        stem = name[:-5] if name.lower().endswith(".xlsx") else name
        ascii_name = (arabic_slugify(stem) or "export") + ".xlsx"
    else:
        ascii_name = name
    ascii_name = ascii_name.replace("\\", "").replace('"', "") or "export.xlsx"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def _is_max_rows(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_ROWS


def _validate_options(header: object, digits: object, max_rows: object) -> None:
    if header not in ("verbose", "name"):
        raise ValueError(f"header must be 'verbose' or 'name'; got {header!r}")
    if digits not in ("latn", "native"):
        raise ValueError(f"digits must be 'latn' or 'native'; got {digits!r}")
    if not _is_max_rows(max_rows):
        raise ValueError(f"max_rows must be an integer from 1 to {MAX_ROWS}; got {max_rows!r}")


def _export(
    modeladmin: ModelAdmin[Any],
    request: HttpRequest,
    queryset: QuerySet[Any],
    *,
    fields: Sequence[_Entry] | None,
    filename: str | None,
    header: str,
    digits: str,
    rtl: bool | None,
    max_rows: int,
) -> HttpResponse | None:
    if not modeladmin.has_view_permission(request):
        raise PermissionDenied
    count = queryset.count()
    if count > max_rows:
        modeladmin.message_user(
            request,
            gettext(
                "XLSX export is limited to %(limit)s rows, but %(count)s were selected. "
                "Select fewer rows and try again."
            )
            % {"limit": max_rows, "count": count},
            messages.ERROR,
        )
        return None
    entries: tuple[_Entry, ...] = (
        tuple(fields) if fields else tuple(modeladmin.get_list_display(request))
    )
    digits_to = "latn" if digits == "latn" else numbering_system()
    plural = force_str(modeladmin.opts.verbose_name_plural)
    content = build_xlsx(
        (
            [_value(entry, obj, modeladmin, digits_to) for entry in entries]
            for obj in queryset.iterator(chunk_size=_CHUNK_SIZE)
        ),
        headers=[
            transliterate_digits(_header(entry, modeladmin, header), digits_to) for entry in entries
        ],
        sheet_name=plural,
        rtl=rtl,
    )
    response = HttpResponse(content, content_type=XLSX_CONTENT_TYPE)
    response["Content-Disposition"] = _content_disposition(filename or f"{plural}.xlsx")
    return response


def _action_name(
    fields: tuple[_Entry, ...] | None,
    filename: str | None,
    header: str,
    digits: str,
    rtl: bool | None,
    max_rows: int,
) -> str:
    """A distinct ``__name__`` per option set, so factory actions can coexist."""
    field_key = (
        None
        if fields is None
        else tuple(f if isinstance(f, str) else getattr(f, "__name__", repr(f)) for f in fields)
    )
    key = repr((field_key, filename, header, digits, rtl, max_rows))
    return "export_xlsx_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def make_xlsx_export_action(
    fields: Sequence[_Entry] | None = None,
    *,
    filename: str | None = None,
    header: str = "verbose",
    digits: str = "latn",
    rtl: bool | None = None,
    max_rows: int = _DEFAULT_MAX_ROWS,
) -> _XlsxAction:
    """Build an XLSX export admin action with custom options.

    ``fields``
        Column names or display callables to export, in order.  ``None``
        (the default) uses the admin's ``list_display`` for the request.
    ``filename``
        Download filename.  ``None`` uses the model's translated
        ``verbose_name_plural`` plus ``.xlsx``.  Non-ASCII names are sent
        RFC 6266 encoded (``filename*=UTF-8``) with an ASCII fallback.
    ``header``
        ``"verbose"`` (the default) uses each column's ``short_description``
        or verbose name, translated in the active language; ``"name"`` uses
        the raw field or callable name.
    ``digits``
        ``"latn"`` (the default) converts Arabic-Indic and Persian digits in
        text cells and headers to ASCII; ``"native"`` converts them to the
        active locale's numbering system.  Numeric and date cells hold values,
        not digits, so the option does not apply to them.
    ``rtl``
        ``None`` (the default) makes the sheet right-to-left when the active
        language is; ``True`` or ``False`` fixes the direction.
    ``max_rows``
        The most rows one export may hold, from 1 to 1,048,575; 50,000 by
        default.  The workbook is built in memory, so a larger selection gets
        an error message on the changelist and no file.

    The returned action exports only the selected rows with the column,
    header, filename and permission rules of ``make_csv_export_action()``, but
    keeps each value's type: see ``build_xlsx()`` for how numbers, dates and
    text are written.  The sheet is named after the model's
    ``verbose_name_plural``.  The action raises ``PermissionDenied`` unless the
    user has the view permission, is decorated with
    ``admin.action(permissions=["view"])`` so the admin also hides it from
    users without that permission, and gets a distinct ``__name__`` derived
    from its options so several factory actions can be registered on one
    ``ModelAdmin``.
    """
    _validate_options(header, digits, max_rows)
    selected = tuple(fields) if fields is not None else None

    @admin.action(permissions=["view"], description=_DESCRIPTION)
    def export_xlsx(
        modeladmin: ModelAdmin[Any], request: HttpRequest, queryset: QuerySet[Any]
    ) -> HttpResponse | None:
        return _export(
            modeladmin,
            request,
            queryset,
            fields=selected,
            filename=filename,
            header=header,
            digits=digits,
            rtl=rtl,
            max_rows=max_rows,
        )

    action = cast("_XlsxAction", export_xlsx)
    action.__name__ = _action_name(selected, filename, header, digits, rtl, max_rows)
    return action


@admin.action(permissions=["view"], description=_DESCRIPTION)
def export_as_xlsx(
    modeladmin: ModelAdmin[Any], request: HttpRequest, queryset: QuerySet[Any]
) -> HttpResponse | None:
    """Export the selected rows as an ``.xlsx`` workbook.

    Add it to any ``ModelAdmin``'s ``actions``; no mixin is required.  Columns
    follow ``list_display`` (callables, admin methods and properties
    included), headers use the translated verbose names, the sheet is
    right-to-left when the active language is, and every value keeps its
    type: numbers stay numbers, dates become real Excel dates in the current
    time zone and text can never turn into a formula.  The view permission is
    required, and a selection of more than 50,000 rows gets an error message
    instead of a file.

    The action reads the ``xlsx_export_*`` attributes documented on
    ``XlsxExportAdminMixin`` when the admin defines them.  See
    ``make_xlsx_export_action()`` for an action with its own options.
    """
    header = getattr(modeladmin, "xlsx_export_header", "verbose")
    digits = getattr(modeladmin, "xlsx_export_digits", "latn")
    max_rows = getattr(modeladmin, "xlsx_export_max_rows", _DEFAULT_MAX_ROWS)
    _validate_options(header, digits, max_rows)
    return _export(
        modeladmin,
        request,
        queryset,
        fields=getattr(modeladmin, "xlsx_export_fields", None),
        filename=getattr(modeladmin, "xlsx_export_filename", None),
        header=header,
        digits=digits,
        rtl=getattr(modeladmin, "xlsx_export_rtl", None),
        max_rows=max_rows,
    )


class XlsxExportAdminMixin(_AdminBase):
    """Add the **Export selected rows as XLSX** action to a ``ModelAdmin``.

    Put the mixin before ``admin.ModelAdmin``.  It appends ``export_as_xlsx``
    to the admin's ``actions`` (unless they are disabled with
    ``actions = None``) and configures it through these attributes, which
    mirror the arguments of ``make_xlsx_export_action()``:

    ``xlsx_export_fields``
        Column names or display callables, in order; ``None`` (the default)
        follows ``list_display``.
    ``xlsx_export_filename``
        Download filename; ``None`` uses the plural model name plus ``.xlsx``.
    ``xlsx_export_header``
        ``"verbose"`` (the default) or ``"name"``.
    ``xlsx_export_digits``
        ``"latn"`` (the default) or ``"native"``.
    ``xlsx_export_rtl``
        ``None`` (the default) follows the active language.
    ``xlsx_export_max_rows``
        The most rows one export may hold; 50,000 by default.

    System check ``rtl_admin.E019`` validates the attributes.
    """

    xlsx_export_fields: Sequence[_Entry] | None = None
    xlsx_export_filename: str | None = None
    xlsx_export_header: str = "verbose"
    xlsx_export_digits: str = "latn"
    xlsx_export_rtl: bool | None = None
    xlsx_export_max_rows: int = _DEFAULT_MAX_ROWS

    def __init__(self, model: type[Model], admin_site: AdminSite) -> None:
        super().__init__(model, admin_site)
        actions = self.actions
        if actions is not None and not any(
            action == "export_as_xlsx" or getattr(action, "__name__", None) == "export_as_xlsx"
            for action in actions
        ):
            self.actions = [*actions, export_as_xlsx]


# -- the system check ---------------------------------------------------------------


def _is_resolvable(name: str, model_admin: ModelAdmin[Any]) -> bool:
    """Whether ``name`` names something the export can read for a row."""
    model: Any = model_admin.model
    parts = name.split(LOOKUP_SEP)
    if len(parts) > 1 and all(parts):
        # A related path is read attribute by attribute at export time; follow
        # it as far as forward relations make the next model known.
        for part in parts:
            if not hasattr(model, part):
                return False
            try:
                field = model._meta.get_field(part)
            except FieldDoesNotExist:
                return True
            if not (field.many_to_one or field.one_to_one) or field.related_model is None:
                return True
            model = field.related_model
        return True
    # Every field Django can display is an attribute of the model class; a
    # reverse relation's query name ("chapter") is not, and cannot be exported.
    return hasattr(model_admin, name) or hasattr(model, name)


def check_xlsx_export_admin(model_admin: ModelAdmin[Any]) -> list[CheckMessage]:
    """Check the ``xlsx_export_*`` attributes of one registered admin (``rtl_admin.E019``)."""
    admin_cls = type(model_admin)
    model_label = model_admin.model._meta.label

    def error(message: str, hint: str) -> CheckMessage:
        return Error(message, hint=hint, obj=admin_cls, id="rtl_admin.E019")

    issues: list[CheckMessage] = []
    names = getattr(model_admin, "xlsx_export_fields", None)
    fields_hint = (
        "List model fields, related field paths, model or admin attributes, or display "
        "callables, as in list_display; use None to follow list_display."
    )
    if names is not None:
        if isinstance(names, (str, bytes, bytearray)) or not isinstance(names, Sequence):
            issues.append(
                error(
                    "xlsx_export_fields must be None or a sequence of column names "
                    "and display callables.",
                    fields_hint,
                )
            )
        else:
            for name in names:
                if callable(name) or (isinstance(name, str) and _is_resolvable(name, model_admin)):
                    continue
                issues.append(
                    error(
                        f"xlsx_export_fields entry {name!r} is not a field of {model_label} "
                        f"or an attribute of the model or of {admin_cls.__name__}.",
                        fields_hint,
                    )
                )

    max_rows = getattr(model_admin, "xlsx_export_max_rows", _DEFAULT_MAX_ROWS)
    if not _is_max_rows(max_rows):
        issues.append(
            error(
                f"xlsx_export_max_rows must be an integer from 1 to {MAX_ROWS}, got {max_rows!r}.",
                f"A sheet holds {MAX_ROWS} rows below its header row.",
            )
        )
    for attribute, choices in (
        ("xlsx_export_header", ("verbose", "name")),
        ("xlsx_export_digits", ("latn", "native")),
    ):
        value = getattr(model_admin, attribute, choices[0])
        if value not in choices:
            issues.append(
                error(
                    f"{attribute} must be {choices[0]!r} or {choices[1]!r}, got {value!r}.",
                    f"Use {choices[0]!r}, the default, or {choices[1]!r}.",
                )
            )
    return issues
