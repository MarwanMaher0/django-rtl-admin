---
title: XLSX export | django-rtl-admin
description: Export Django admin changelists to a right-to-left Excel workbook with typed numbers and dates, a frozen filterable header, and no formula injection, using only the standard library.
---

# XLSX export { #xlsx-export }

Excel opens a CSV file left-to-right and guesses the type of every cell. An
Arabic table then reads backwards, `03/04/2024` becomes March or April
depending on the reader's regional settings, and a 16-digit ID loses its last
digit. An `.xlsx` workbook states the sheet direction and each cell's type, so
nothing is guessed.

`django_rtl_admin.xlsx` writes that workbook with `zipfile` and plain XML. It
adds no dependency. Use it next to the [CSV export](admin-mixin.md#csv-export):
CSV streams and suits other programs; XLSX suits people who open the file in
Excel, LibreOffice Calc or Google Sheets.

## Add the action { #add-the-action }

`export_as_xlsx` is an admin action for any `ModelAdmin`. It exports the
selected rows in `list_display` order:

```python
from django.contrib import admin

from django_rtl_admin import export_as_xlsx

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "isbn", "published_on", "price")
    actions = (export_as_xlsx,)
```

`XlsxExportAdminMixin` adds the same action for you and lets you choose the
columns. Put it before `admin.ModelAdmin`:

```python
from django.contrib import admin

from django_rtl_admin import XlsxExportAdminMixin

from .models import Book


@admin.register(Book)
class BookAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
    list_display = ("title", "isbn")
    xlsx_export_fields = ("title", "isbn", "category__name", "published_on", "price")
    xlsx_export_max_rows = 20_000
```

Both follow the column, header, filename and permission rules of the CSV
export:

- A column is a model field, a related `field__subfield` path, an admin
  method, a model property or a display callable.
- Headers use each column's `short_description` or verbose name, translated
  in the active language.
- The file is named after the model's `verbose_name_plural`, for example
  `books.xlsx`. A non-ASCII name is sent RFC 6266 encoded with an ASCII
  fallback. The sheet tab gets the same name.
- The action is decorated with `admin.action(permissions=["view"])`, so the
  admin offers it only to users with the model's view permission. Calling it
  without that permission raises `PermissionDenied`.

## What the workbook contains { #workbook }

| Part | Behaviour |
| --- | --- |
| Direction | The sheet is right-to-left (`rightToLeft` on the sheet view, column A on the right) when the active language is right-to-left, and left-to-right otherwise. |
| Header | Row 1 holds the column titles in bold. It is frozen, so it stays visible while scrolling, and it carries an autofilter. |
| Column widths | Each column is sized to its longest value, between 8 and 60 characters, so dates never show as `####`. |
| Cells | Every cell has an explicit type. See [Cell types](#cell-types). |
| File | One sheet, no macros, no creation date or author. Identical input gives a byte-identical file, so exports can be compared or cached. |

## Cell types { #cell-types }

The action reads the raw value of each column through Django's `lookup_field`,
not the text the changelist shows, and writes it by its Python type:

| Value | Cell |
| --- | --- |
| `str`, and any other object through `str()` | Text. Text that looks like a number, a date or a formula stays text: `0123`, `2024-02-29` and `=SUM(A1:A2)` are stored as typed. |
| `bool` | Boolean. |
| `int`, `float`, `Decimal` with at most 15 significant digits | Number. `Decimal("349.90")` is written as `349.90`. |
| A number with more than 15 significant digits, NaN, infinity | Text, with every digit kept. Excel stores 15 significant digits, so `1234567890123456` as a number would become `1234567890123450`. |
| `date` | Excel serial number with the format `yyyy-mm-dd`. 2024-02-29 is 45351. |
| `datetime` | Serial number with the format `yyyy-mm-dd hh:mm:ss`. An aware value is converted to the current Django time zone first. |
| `time` | Fraction of a day with the format `hh:mm:ss`. |
| A date before 1900-03-01 | ISO 8601 text. Excel counts a 29 February 1900 that never existed, so earlier serial numbers are off by one day. |
| `None`, empty text | Empty cell. |

Other rules apply to every text cell and header:

- Characters XML cannot carry (control characters, unpaired surrogates) and
  Unicode bidi control characters are removed.
- A cell holds at most 32,767 characters, Excel's limit. Longer text is cut.
- A field with `choices` exports its display label. A display method that
  returns HTML exports its plain text. A related object exports its `str()`.

A float is judged by its shortest round-trip form. `0.1 + 0.2` is
`0.30000000000000004`, which has 17 significant digits and is written as
text. Round such a value in a display method if you need a numeric cell.

Text cells cannot run as formulas in the workbook. If a reader saves the
sheet as CSV and opens that file again, the spreadsheet application treats
the CSV as untyped. Use the [CSV export](admin-mixin.md#csv-export), which
neutralises formulas, when you need CSV.

## Options { #options }

`make_xlsx_export_action(fields=None, *, filename=None, header="verbose",
digits="latn", rtl=None, max_rows=50000)` builds an action with its own
options:

```python
from django_rtl_admin import make_xlsx_export_action

export_prices = make_xlsx_export_action(
    fields=("title", "price"),
    filename="أسعار الكتب.xlsx",
    header="verbose",
    digits="latn",
    rtl=True,
    max_rows=10_000,
)
```

| Option | Mixin attribute | Default | Effect |
| --- | --- | --- | --- |
| `fields` | `xlsx_export_fields` | `None` | Column names or display callables, in order. `None` follows `list_display`. |
| `filename` | `xlsx_export_filename` | `None` | Download filename. `None` uses the translated `verbose_name_plural` plus `.xlsx`. |
| `header` | `xlsx_export_header` | `"verbose"` | `"verbose"` uses translated `short_description` or verbose names. `"name"` uses raw field or callable names. |
| `digits` | `xlsx_export_digits` | `"latn"` | `"latn"` converts Arabic-Indic and Persian digits in text cells and headers to ASCII. `"native"` converts them to the active locale's digits. Numeric and date cells hold values, not digits. |
| `rtl` | `xlsx_export_rtl` | `None` | `None` follows the active language. `True` or `False` fixes the sheet direction. |
| `max_rows` | `xlsx_export_max_rows` | `50000` | The most rows one export may hold, from 1 to 1,048,575. |

Add the returned action to `actions`, for example
`actions = (export_prices,)`. Each factory action gets a distinct `__name__`
derived from its options, so several can share one `ModelAdmin`. An invalid
`header`, `digits` or `max_rows` raises `ValueError` when the action is built.

`export_as_xlsx` reads the mixin attributes from the admin it runs on. You can
set them on a `ModelAdmin` that lists the action itself, without the mixin.

## Row limit { #row-limit }

The workbook is built in memory before it is sent. An export is therefore
limited to `max_rows` rows, 50,000 by default. When more rows are selected,
the action counts them, shows an error message on the changelist and sends no
file:

> XLSX export is limited to 50000 rows, but 61234 were selected. Select fewer
> rows and try again.

Raise the limit up to 1,048,575, the rows a sheet holds below its header, if
your server has the memory. For larger or unbounded exports use the streaming
CSV action.

## Build a workbook in Python { #build-xlsx }

`build_xlsx(rows, *, headers, sheet_name="Sheet1", rtl=True)` returns the
bytes of a workbook. It applies the same cell rules without the admin:

```python
import datetime
from decimal import Decimal

from django_rtl_admin import build_xlsx

content = build_xlsx(
    [
        ["مقدمة ابن خلدون", "978-9953-0-0001-1", Decimal("120.50"), datetime.date(2024, 2, 29)],
        ["=SUM(C2:C2)", "00123", 1234567890123456, None],
    ],
    headers=["العنوان", "ISBN", "السعر", "تاريخ النشر"],
    sheet_name="الكتب",
)
assert content[:2] == b"PK"

with open("books.xlsx", "wb") as handle:
    handle.write(content)
```

`rows` is any iterable of rows; a row may be shorter or longer than
`headers`. `rtl=None` follows the active language. The sheet name loses the
characters Excel forbids (`\ / ? * [ ] :`) and is cut to 31 characters; an
empty name becomes `Sheet1`. Columns past `Z` continue with `AA`, `AB` and so
on up to `XFD`. More than 16,384 columns or 1,048,575 rows raises
`ValueError`.

## System check { #system-check }

[`rtl_admin.E019`](system-checks.md#xlsx-export-check) reports an
`xlsx_export_fields` entry that names no field or attribute, and an
`xlsx_export_max_rows` outside 1 to 1,048,575. It also reports an
`xlsx_export_header` or `xlsx_export_digits` value the action does not
accept. See the [Python API](api.md#xlsx-export) for the generated reference.
