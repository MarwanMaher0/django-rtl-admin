"""Read back a workbook written by ``django_rtl_admin.xlsx`` with the standard library.

The unit tests and the browser test share this reader, so both look at the
file the way a spreadsheet application does: through the package
relationships, the shared string table and the stylesheet.
"""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOC_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
NS = {"m": MAIN, "r": DOC_RELS, "p": PACKAGE_RELS, "ct": CONTENT_TYPES}
# SpreadsheetML escapes a character as _xHHHH_; applications decode it on load.
ESCAPED = re.compile(r"_x([0-9A-Fa-f]{4})_")


@dataclass
class Cell:
    ref: str
    kind: str  # "n" (number), "s" (text), "b" (boolean)
    raw: str  # the content of <v>
    value: object  # text for "s", the raw numeric string for "n", a bool for "b"
    number_format: str  # the format code, "General" when none is applied
    bold: bool
    has_formula: bool


@dataclass
class Workbook:
    parts: dict[str, bytes]
    sheet_name: str
    sheet: ElementTree.Element
    strings: list[str]
    rows: list[dict[str, Cell]] = field(default_factory=list)

    @property
    def sheet_view(self) -> ElementTree.Element:
        return self.sheet.find("m:sheetViews/m:sheetView", NS)

    def cell(self, ref: str) -> Cell | None:
        for row in self.rows:
            if ref in row:
                return row[ref]
        return None

    def values(self) -> list[list[object]]:
        """Each row as the list of its cell values, in column order, gaps omitted."""
        return [[cell.value for cell in row.values()] for row in self.rows]


def relationships(parts: dict[str, bytes], source: str) -> dict[str, tuple[str, str]]:
    """``{relationship id: (type, absolute part name)}`` for one source part ("" is the package)."""
    directory, name = posixpath.split(source)
    rels_name = posixpath.join(directory, "_rels", f"{name}.rels")
    root = ElementTree.fromstring(parts[rels_name])
    return {
        relationship.get("Id"): (
            relationship.get("Type"),
            posixpath.normpath(posixpath.join(directory, relationship.get("Target"))),
        )
        for relationship in root.findall("p:Relationship", NS)
    }


def read_xlsx(data: bytes) -> Workbook:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}

    [(kind, workbook_name)] = relationships(parts, "").values()
    assert kind == f"{DOC_RELS}/officeDocument"
    workbook = ElementTree.fromstring(parts[workbook_name])
    workbook_rels = relationships(parts, workbook_name)
    by_kind = {kind.rsplit("/", 1)[1]: target for kind, target in workbook_rels.values()}

    [sheet_entry] = workbook.findall("m:sheets/m:sheet", NS)
    sheet_kind, sheet_part = workbook_rels[sheet_entry.get(f"{{{DOC_RELS}}}id")]
    assert sheet_kind == f"{DOC_RELS}/worksheet"
    sheet = ElementTree.fromstring(parts[sheet_part])

    strings = [
        ESCAPED.sub(
            lambda match: chr(int(match[1], 16)),
            "".join(text.text or "" for text in item.iter(f"{{{MAIN}}}t")),
        )
        for item in ElementTree.fromstring(parts[by_kind["sharedStrings"]]).findall("m:si", NS)
    ]
    styles = ElementTree.fromstring(parts[by_kind["styles"]])
    formats = {
        fmt.get("numFmtId"): fmt.get("formatCode")
        for fmt in styles.findall("m:numFmts/m:numFmt", NS)
    }
    formats.update({"0": "General", "1": "0"})
    fonts = styles.findall("m:fonts/m:font", NS)
    cell_formats = styles.findall("m:cellXfs/m:xf", NS)

    result = Workbook(parts, sheet_entry.get("name"), sheet, strings)
    for row in sheet.findall("m:sheetData/m:row", NS):
        cells = {}
        for element in row.findall("m:c", NS):
            kind = element.get("t", "n")
            raw = element.findtext("m:v", default="", namespaces=NS)
            value: object = raw
            if kind == "s":
                value = strings[int(raw)]
            elif kind == "b":
                value = raw == "1"
            xf = cell_formats[int(element.get("s", "0"))]
            cells[element.get("r")] = Cell(
                ref=element.get("r"),
                kind=kind,
                raw=raw,
                value=value,
                number_format=formats[xf.get("numFmtId")],
                bold=fonts[int(xf.get("fontId"))].find("m:b", NS) is not None,
                has_formula=element.find("m:f", NS) is not None,
            )
        result.rows.append(cells)
    return result
