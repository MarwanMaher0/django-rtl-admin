# django-rtl-admin

[![CI](https://github.com/MarwanMaher0/django-rtl-admin/actions/workflows/ci.yml/badge.svg)](https://github.com/MarwanMaher0/django-rtl-admin/actions/workflows/ci.yml)
[![Coverage](https://coveralls.io/repos/github/MarwanMaher0/django-rtl-admin/badge.svg?branch=main)](https://coveralls.io/github/MarwanMaher0/django-rtl-admin?branch=main)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue)](https://github.com/MarwanMaher0/django-rtl-admin)
[![Django](https://img.shields.io/badge/django-4.2%20%7C%205.x%20%7C%206.x-092e20)](https://www.djangoproject.com/)
[![License](https://img.shields.io/badge/license-MIT-green)](https://github.com/MarwanMaher0/django-rtl-admin/blob/main/LICENSE)

[اقرأ بالعربية](README.ar.md)

The Django admin is *nearly* bilingual. Switch it to Arabic, Hebrew, Persian or
Urdu and the page does flip — but a specific, repeatable set of things stays
pointing the wrong way, and any value that mixes scripts (an ISBN, an email, a
file path, a version string, a hyphenated date) is quietly reordered on screen.

`django-rtl-admin` fixes those things. It is one app you add to
`INSTALLED_APPS`; it does not replace the admin, restyle it, or ask you to
change your `ModelAdmin` classes. Python 3.10+, Django 4.2 through 6.1.

| English | Arabic (Egypt) |
| --- | --- |
| ![The example admin in English](https://raw.githubusercontent.com/MarwanMaher0/django-rtl-admin/main/docs/admin-en.png) | ![The same admin in Arabic](https://raw.githubusercontent.com/MarwanMaher0/django-rtl-admin/main/docs/admin-ar.png) |

Same project, same `ModelAdmin`, one language switch. Note the Arabic-Indic
digits in the price column, the identifiers that stayed the right way round,
and the language switcher. All English computed properties measured by the
browser suite match the stock admin.

---

## The problem, specifically

Django styles the admin with *physical* CSS properties (`margin-left`,
`padding-right`, `float: left`, `text-align: left`) and then ships a
hand-maintained `admin/css/rtl.css` that flips a subset of them back. Missed
mirror rules can cause visible defects. The numbered cases below start from
`getComputedStyle` measurements on Django 5.2 in an `ar-EG` admin, with notes
on newer versions and cases that already match stock:

1. **The "Add" button's `+` icon does not move.** `.object-tools a.addlink`
   computes `background-position: calc(100% - 7px) 50%; padding-right: 26px` —
   the icon stays on the leading edge instead of the trailing one. There is no
   rule for it in `rtl.css`.
2. **The object-tools buttons run in LTR order before Django 6.0.**
   `.object-tools li` keeps `float: left; margin-left: 5px`; the fix floats right
   with a 5px right margin in RTL. Django 6.0+ (including 6.1) uses inline-block
   items without floats, which the package preserves in both languages; the
   first item's margins stay zero, so that case checks stock parity.
3. **The action dropdown's gap is on the wrong side.**
   `#changelist .actions select` keeps `margin-left: 10px`.
4. **The date/time widget's margins are not mirrored.** Both split-widget
   inputs retain stock LTR left/right margins: 5px/2px before Django 6.1 and
   0/2px on 6.1+. The fix mirrors these exactly in RTL to 2px/5px and 2px/0,
   respectively, while preserving the stock English margins.
5. **Correction: the stock sidebar chevrons already mirror correctly.** The
   browser mirrors the literal `»`/`«` characters in RTL; the package does not
   swap them. Tests assert stock parity in both expanded and collapsed states,
   not a failing negative control. The earlier claim that unswapped literals
   pointed the wrong way was incorrect.
6. **Aligned field help text has incorrect padding before Django 6.1.**
   Stock RTL left/right padding is 10px/10px, rather than the mirror of stock
   LTR's 10px/3px. The fix uses 3px/10px in RTL and preserves English padding.
   On Django 6.1+ both sides are already zero in both languages and stay so;
   this is a stock-parity case.
7. **English labels render with the colon on the wrong side** — `:Title
   (Arabic)` instead of `Title (Arabic):` — because nothing in the admin is
   direction-aware at the text level.
8. **An English fieldset description, or a field's help text, gets its full
   stop at the *start* of the line**, for the same reason. (`unicode-bidi` is
   not an inherited property and the admin wraps help text in a second `<div>`,
   so fixing this needs the child element named explicitly — which is the kind
   of detail a hand-maintained mirror file is never going to keep up with.)
9. **A path typed into a text input is reordered.**
   `/archive/ar/2024-03-05/file.pdf` displays with the leading slash at the
   other end. The database is fine; the human reads the wrong string.
10. **Whole rules have no RTL counterpart at all:** `.colSM`,
    `.colSM #content-related`, `.colSM #content-main` (the sidebar-left column
    layout), `#content-related .actionlist li` (recent actions),
    `.related-lookup`, `.file-upload .deletelink`, `form div.radiolist div`,
    `form div.radiolist input[type="radio"]`, `form div.radiolist label` (on
    Django 6.1), `.aligned .vCheckboxLabel` (above 767px),
    `.delete-confirmation form .cancel-link`, `.selector-chooseall`,
    `.selector-clearall`, `.selector .selector-filter label`, `.stacked`,
    `.stacked ul.selector-chooser`, `.stacked .selector-chooser li`,
    `blockquote`, and
    `table thead th.sorted .sortoptions a.sortremove::after`.

And one more that is not a bug so much as a gap: **Django's l10n has no concept
of a numbering system.** `django.utils.formats.number_format` will never give
you `١٢٣٤` for `ar-EG`, no matter how you set `USE_THOUSAND_SEPARATOR`, because
CLDR numbering systems are simply not modelled.

---

## Install

```bash
pip install django-rtl-admin

# optional, for CLDR-accurate numbers, dates and currency:
pip install "django-rtl-admin[babel]"

# optional, for full UAX #29 grapheme clusters when truncating text:
pip install "django-rtl-admin[graphemes]"
```

Then put the app **above** `django.contrib.admin`, so its template overrides win:

```python
INSTALLED_APPS = [
    "django_rtl_admin",  # must come first
    "django.contrib.admin",
    ...,
]
```

A system check (`rtl_admin.W001`) tells you if you get the order wrong.

For the language switcher you also need `LocaleMiddleware` and the `set_language`
view, which is the standard Django i18n setup:

```python
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # <-- here
    "django.middleware.common.CommonMiddleware",
    ...,
]

LANGUAGES = [("en", "English"), ("ar-eg", "Arabic (Egypt)")]
USE_I18N = True
```

```python
# urls.py
urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
```

Checks `rtl_admin.W003` and `rtl_admin.W004` flag both of those if they are
missing, and the switcher renders nothing rather than raising.

When you deploy, set `STATIC_ROOT` and run `python manage.py collectstatic` as
for any app with static files; that copies the stylesheet and switcher script.

That is the whole installation. Everything below is optional.

---

## Quickstart

### Stop identifiers being reordered in the changelist and read-only fields

```python
from django.contrib import admin
from django_rtl_admin import BidiSafeAdminMixin


@admin.register(Book)
class BookAdmin(BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("title_ar", "isbn", "edition", "catalogue_path", "published_on")
    readonly_fields = ("archive_note",)
```

Every changelist cell is now wrapped in a Unicode isolate, and embedded
opposite-direction runs inside `readonly_fields` on the change form are isolated
too. Column headers, sort links, `column-<name>` / `field-<name>` CSS classes,
field labels, help text and the link to the change form are unchanged; boolean
fields (which render as icons), `SafeString` HTML values and anything in
`list_editable` are not wrapped.

The object's name is isolated as well where the admin quotes it: on the delete
confirmation page and in the "added", "changed" and "deleted" messages.

### Parse prices and dates with Arabic-Indic or Persian digits

With the mixin above, Django can parse `١٬٢٣٤٫٥٠` as `1234.50` or `۲۰۲۴-۰۳-۰۵`
as `2024-03-05` in any UI language. This works on admin-generated integer,
decimal, float, date, time, and datetime fields (including split date/time),
`list_editable` fields, and inlines that themselves use the mixin. Normalization
runs in the field's `to_python()`, so it preserves the original bound form data
and uses Django's decimal separator for localized numeric fields. The mixin
changes digit shapes, not calendars: an ordinary date field still expects a
Gregorian date. For Hijri input, opt in to `HijriDateField` instead.

For the same conversion in your own form, import `normalize_numeric_input` from
`django_rtl_admin`. See the [Python API](https://marwanmaher0.github.io/django-rtl-admin/api/#normalizing-numeric-input)
for the exact characters it handles.

### Match equivalent Arabic forms and digits in admin search

On the same mixin-enabled admin, `search_fields` and autocomplete queries fold
equivalent Arabic forms and digits: searching `احمد` matches `أحمد`, `محمد`
matches `مُحَمَّدٌ` or `مـحمد`, `مدرسه` matches `مدرسة`, `علي` matches `على` or
`علی`, `كتاب` matches `کتاب`, and `٢٦٢`, `۲۶۲`, or `كتاب 978` matches across
ASCII, Arabic-Indic, and Persian digits. Prefixes `"^"` and `"="` are honoured,
`"@"` and non-text fields are skipped, and pure ASCII, Latin, or Hebrew queries
keep Django's exact stock SQL. Use `arabic_search_regex` from `django_rtl_admin`
in custom queries; see the
[Python API](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-search-folding).

For normalized search on **selected fields**, use `ArabicSearchMixin` with
`arabic_search_fields`. For example, `^author` lets `احمد` find `أحمد شوقي`
but not `محمد أحمد`. The [Arabic search guide](https://marwanmaher0.github.io/django-rtl-admin/search/)
shows all three match modes and how to index a title or store its search key.

### Search with the other keyboard layout

If a reader types `lvpfh` while looking for `مرحبا`, the admin can search for
both. Add `WrongLayoutSearchMixin` first on the admin that owns the search
fields; `BidiSafeAdminMixin` is optional.

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, WrongLayoutSearchMixin

from .models import Book


@admin.register(Book)
class BookAdmin(WrongLayoutSearchMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    search_fields = ("title_ar", "title_en", "isbn")
```

The search box keeps what the reader typed. The mixin tries the other layout
when the original search has no matches or the term looks mistyped. To convert
text outside the admin, use `swap_layout("lvpfh")` for `مرحبا` or
`swap_layout("سنع-42")` for `sku-42`. See the
[keyboard layout API](https://marwanmaher0.github.io/django-rtl-admin/api/#keyboard-layouts)
for layout choices and the fallback rules.

### Prepopulate slugs from Arabic-script titles

On a mixin-enabled admin with `prepopulated_fields = {"slug": ("title_ar",)}`,
a blank slug on the add form can be generated from `مُقَدِّمَة ١٢`: `mqdmh-12`
for an ASCII `SlugField`, or `مقدمة-12` with `allow_unicode=True`. This also
works for new rows on mixin-enabled inlines, including on a parent's change
form. Existing records and nonblank slugs are left alone, and normal Django
validation still applies; slugs are not made unique automatically.

```python
from django_rtl_admin import arabic_slugify

assert arabic_slugify("مُقَدِّمَة ١٢") == "mqdmh-12"
assert arabic_slugify("مُقَدِّمَة ١٢", allow_unicode=True) == "مقدمة-12"
assert arabic_slugify("پژوهش ۱۴۰۳") == "pzhwhsh-1403"
```

See [Arabic slug prepopulation](https://marwanmaher0.github.io/django-rtl-admin/admin-mixin/#arabic-slug-prepopulation)
for inline setup and opt-outs, or the [Python API](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-slugify)
for the helper's cleanup and length rules.

### Choose how to generate a slug

| Use case | API |
| --- | --- |
| Generate a Unicode or romanized Latin slug without a model | Import `arabic_slugify` from `django_rtl_admin.slugs`. |
| Populate a blank slug when saving a model | Declare `slug = ArabicSlugField(populate_from="title", unique=True)`; use `unique_with` instead for a slug local to a category or site. |
| Keep the original fixed transliteration used with ordinary `SlugField` | Continue importing `arabic_slugify` from `django_rtl_admin`. |

See [Arabic slugs](https://marwanmaher0.github.io/django-rtl-admin/slugs/) for
examples, scoped database constraints and admin previews.

### Sort Arabic titles in the changelist

On a `BidiSafeAdminMixin` admin, list the text columns that should use an Arabic
sort key. For example, to sort book titles without treating `أ`, `إ`, and `آ`
as separate initial letters:

```python
class BookAdmin(BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("title_ar", "isbn")
    bidi_arabic_ordering = ("title_ar",)
    ordering = ("title_ar", "isbn")
```

The initial list uses the folded title, then the ordinary ISBN for ties. Clicking
the title header sorts on the same key in either direction, in an English or an
Arabic UI. Readers still see `أبواب المدينة`, `إدارة الوقت`, and `آفاق العلم`
as entered. The database compares the keys using its own collation; the mixin
does not install an Arabic dictionary collation. Omit `bidi_arabic_ordering` to
keep stock sorting, or set `RTL_ADMIN["ARABIC_ORDERING"] = False` to disable it
across admins. Outside the admin, use `arabic_sort_key()` with `sorted()` and
`arabic_sort_expression()` with `QuerySet.order_by()`; see the
[Python API](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-sort-keys).

### Export changelists to Excel-friendly CSV

`export_as_csv` is an admin action for any `ModelAdmin` — the mixin is not
required. It exports the selected rows in `list_display` order as UTF-8 with
a BOM, strips bidi controls, converts Arabic-Indic and Persian digits to
ASCII, writes ISO 8601 dates in the current time zone, neutralises formula
injection, and streams so large exports never load into memory at once:

```python
from django.contrib import admin

from django_rtl_admin import export_as_csv, make_csv_export_action


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title_ar", "isbn", "price")
    actions = (export_as_csv,)
```

Use `make_csv_export_action(fields=None, *, filename=None, digits="latn",
header="verbose", bom=True, delimiter=",")` for custom columns, filenames
(Arabic names are RFC 6266 encoded), native digits, raw header names, or a
different delimiter. The view permission is required. See
[CSV export](https://marwanmaher0.github.io/django-rtl-admin/admin-mixin/#csv-export).

### Export changelists to a right-to-left Excel workbook

Excel opens CSV left-to-right and guesses every cell's type. `export_as_xlsx`
writes a real `.xlsx` workbook instead, using only the standard library:

```python
from django.contrib import admin

from django_rtl_admin import XlsxExportAdminMixin


@admin.register(Book)
class BookAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
    list_display = ("title_ar", "isbn")
    xlsx_export_fields = ("title_ar", "isbn", "published_on", "price")
```

| Tool | Use it to |
| --- | --- |
| `export_as_xlsx` | Export the selected rows from any `ModelAdmin` with `actions = (export_as_xlsx,)`. The sheet is right-to-left in a right-to-left language, with a frozen, filterable header row. The view permission is required. |
| `XlsxExportAdminMixin` | Add the action for you and choose columns with `xlsx_export_fields`. System check `rtl_admin.E019` reports a column that does not exist and a row limit a sheet cannot hold. |
| `make_xlsx_export_action(fields=None, *, filename=None, header="verbose", digits="latn", rtl=None, max_rows=50000)` | Build an action with its own columns, filename, sheet direction or row limit. Selecting more than `max_rows` rows shows an admin error and sends no file. |
| `build_xlsx(rows, *, headers, sheet_name="Sheet1", rtl=True)` | Get the workbook bytes in Python, outside the admin. |

Numbers, dates and times are real numeric cells; numbers longer than 15
significant digits stay text so no digit is lost; text can never run as a
formula. See [XLSX export](https://marwanmaher0.github.io/django-rtl-admin/xlsx-export/).

### Import Arabic CSV files

| Tool | Use it to |
| --- | --- |
| `CsvImportAdminMixin` | Add CSV upload to a `ModelAdmin` with explicit Arabic or English column aliases. Preview row errors before confirming valid rows; requires the add permission. |
| `read_arabic_csv()` | Read CSV rows in Python with automatic encoding and delimiter detection (including Windows-1256 and the Arabic comma), while keeping the original digit shapes. |

Both are available from `django_rtl_admin.imports`. See the
[Arabic CSV import guide](https://marwanmaher0.github.io/django-rtl-admin/imports/).

### Filter book titles by initial

Import `arabic_initial_filter` from `django_rtl_admin` and set
`list_filter = (arabic_initial_filter("title_ar"),)` on your `ModelAdmin`.
Selecting `ا` shows titles beginning with `أ`, `إ`, or `آ` together; no mixin
is required. See [Filter by Arabic initial](https://marwanmaher0.github.io/django-rtl-admin/admin-mixin/#filter-by-arabic-initial)
for sidebar choices and the [`ArabicInitialListFilter` API](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-initial-list-filter)
for subclassing and options.

### Browse Arabic names by letter, in dictionary order

The `django_rtl_admin.collation` module adds a full letter index and a
dictionary-order changelist sort. `ArabicLetterListFilter` lists the whole
Arabic alphabet (with the Persian letters), a Latin group and an Other group,
each with its count; selecting a letter filters in the database with
`istartswith` on the folded forms, no raw SQL. `ArabicOrderingAdminMixin`
orders the changelist by `arabic_sort_key` from
`django_rtl_admin.collation`: hamza forms fold onto alef with a deterministic
tie-break, ta marbuta onto ha, alef maqsura onto ye, tashkeel and tatweel are
ignored, Persian and Urdu letters follow their base letters, and Latin sorts
after Arabic.

```python
from django.contrib import admin

from django_rtl_admin import ArabicLetterListFilter, ArabicOrderingAdminMixin


class TitleLetterFilter(ArabicLetterListFilter):
    field_name = "title_ar"


class BookAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
    arabic_ordering_fields = ("title_ar",)
    list_display = ("title_ar", "isbn")
    list_filter = (TitleLetterFilter,)
```

PostgreSQL with the `ar-x-icu` ICU collation (detected at runtime) sorts in
SQL; other backends sort in Python up to `ARABIC_ORDERING_ROW_LIMIT` (2000)
rows, and above the limit the default order stays with one admin warning.
`first_letter(text, skip_article=True)` indexes `الكتاب` under `ك`. System
check `rtl_admin.E013` rejects missing or non-text fields. See
[Arabic collation and letter index](https://marwanmaher0.github.io/django-rtl-admin/collation/)
and the [Python API](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-collation).

### Truncate Arabic titles without breaking them

`truncatechars` and `truncatewords` can separate a letter from its harakat,
cut a lam-alef or an emoji sequence in half, drop the `PDI` that closes an
isolate, and draw the ellipsis at the start of an Arabic title instead of its
end. `truncate_text()` counts grapheme clusters or words, keeps the bidi
controls balanced, and wraps the shortened text in `FSI`…`PDI` so the ellipsis
follows the direction of the text. Text that already fits is returned
unchanged.

```python
from django.contrib import admin

from django_rtl_admin import truncate_text, truncated_display
from django_rtl_admin.bidi import FSI, PDI

title = "مُقَدِّمَة ابن خلدون"
assert truncate_text(title, 6) == FSI + "مُقَدِّمَة…" + PDI
assert truncate_text(title, 2, unit="words") == FSI + "مُقَدِّمَة ابن…" + PDI
assert truncate_text(title, 40) == title


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = (truncated_display("title_ar", 40), "isbn")
```

`truncated_display(field_name, length)` returns a `list_display` callable that
keeps the column sortable (`admin_order_field`) and labelled
(`short_description`); pass `description=` to reuse a translated
`verbose_name`. In templates, use `{{ book.title_ar|bidi_truncatechars:30 }}`
and `{{ book.summary_ar|bidi_truncatewords:12 }}`, which escape after cutting.
Grapheme clusters use the optional `regex` package when it is installed
(`pip install "django-rtl-admin[graphemes]"`) and a built-in fallback
otherwise. See the [truncation reference](https://marwanmaher0.github.io/django-rtl-admin/api/#bidi-safe-truncation).

### In your own templates

```django
{% load rtl_admin %}

{{ book.isbn|bidi_isolate }}              {# 978-0-262-03561-3, the right way round #}
{{ note|bidi_runs }}                      {# isolate only the embedded runs #}
{{ book.price|l10n_currency:"EGP" }}      {# ٣٤٩٫٩٠ ج.م.‏ in ar-EG, EGP349.90 in en #}
{{ book.published_on|l10n_date:"long" }}
<td dir="{{ value|bidi_dir }}">{{ value }}</td>
```

### In Python

```python
from django_rtl_admin import mark_isolated, format_currency, format_number


@admin.display(description="Reference")
def reference(self, obj):
    return mark_isolated(obj.reference)  # escaped first, then isolated


format_number(1234567.891, language="ar-eg")  # '١٬٢٣٤٬٥٦٧٫٨٩١'
format_currency("349.90", "EGP", language="ar-eg")
```

### Invoice and receipt totals in Arabic words

```django
{% load rtl_admin %}
<p lang="ar" dir="rtl">{{ invoice.total|amount_in_words:"SAR" }}</p>
```

For a total of `2.05`, this prints `ريالان اثنان وخمس هللات فقط`.
Use `EGP` for Egyptian pounds or choose another supported currency. In Python,
use `amount_to_arabic_words()` for totals and `number_to_arabic_words()` for
integers and ordinals. See the [wording API](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-words)
for rounding, custom currency forms, and Arabic-Indic and Persian digit input.

### Hijri dates (Umm al-Qura)

Saudi and Gulf admin sites need the Umm al-Qura calendar, which Babel does not
provide. The package has a built-in table for 1343–1500 AH (1924-08-01 to
2077-11-16 CE), so conversion needs no extra runtime dependency:

```python
from datetime import date

from django_rtl_admin import format_hijri_date, from_hijri, to_hijri

hijri = to_hijri(date(2024, 3, 11))
assert (hijri.year, hijri.month, hijri.day) == (1445, 9, 1)
assert from_hijri(1445, 9, 1) == date(2024, 3, 11)
assert format_hijri_date(date(2024, 3, 11), language="ar-eg") == "١ رمضان ١٤٤٥ هـ"
assert format_hijri_date(date(2024, 3, 11), language="en", suffix=False) == "1 Ramadan 1445"
```

`to_hijri()` returns a frozen `HijriDate` (`year`, `month`, `day`,
`month_length`) and accepts plain dates or datetimes; aware datetimes are
converted to the active time zone when `USE_TZ=True`. Dates outside the range
raise `ValueError`. `format_hijri_date()` uses full Arabic month names for
`ar`, Persian for `fa`, Urdu for `ur`, and English transliterations otherwise.
Its `fmt` is `long`, `medium`, or `short`, digits follow `NUMERALS` and the
locale's numbering system, and the Hijri era suffix is included unless
`suffix=False`. In templates, use `{{ book.published_on|hijri_date }}` or
`{{ book.published_on|hijri_date:"short" }}`.

### Enter Hijri dates on an admin form

Keep `published_on` as a `models.DateField`. To edit dates in the Umm al-Qura
calendar on this admin, use the helper as `form_class`. It also replaces the
admin's stock Gregorian widget, which the form field class alone would keep:

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import hijri_date_formfield

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    formfield_overrides = {models.DateField: {"form_class": hijri_date_formfield}}
```

Entering `١٤٤٥/٠٩/٠١` (1 Ramadan 1445) saves the Gregorian date `2024-03-11`;
opening the form again shows the Hijri date. Other admins are unchanged. For
an ordinary Django form, declare `published_on = HijriDateField()` instead.
Outside a form, `parse_hijri_date()` accepts the same year-first text in Latin,
Arabic-Indic, or Persian digits. See the [Hijri form API](https://marwanmaher0.github.io/django-rtl-admin/api/#hijri-date-forms)
for input formats, validation, and applying the helper to just one model field.

### Filter a changelist by Hijri month or year

Django's date filter and `date_hierarchy` only know Gregorian periods. To
browse a `DateField` or `DateTimeField` by Umm al-Qura periods, add
`HijriDateListFilter` to `list_filter`:

```python
from django.contrib import admin

from django_rtl_admin import HijriDateListFilter, hijri_date_filter

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_filter = [
        ("published_on", HijriDateListFilter),
        hijri_date_filter("created_at", title="Added", years=10),
    ]
```

The sidebar offers any date, today, this Hijri month, last Hijri month, this
Hijri year, and the newest Hijri years that have rows (five by default).
Choosing a year lists its twelve months, such as `رمضان ١٤٤٥` in Arabic or
`Ramadan 1445` in English. `hijri_date_filter()` returns the
`(field, filter class)` pair with its own sidebar `title` and `years` cap, so
it goes into the list as it is.

Each choice is turned into a Gregorian range, `published_on >= 2024-03-11` and
`published_on < 2024-04-10` for Ramadan 1445, so the stored values stay
Gregorian and the database can use the column's index. A `DateTimeField` is
compared with midnights in the current time zone when `USE_TZ=True`.

The URL carries two parameters, `published_on__hijri_year` and
`published_on__hijri_month`. A year or month entry puts its numbers there, so
its link always means the same period. The four choices that depend on today
put a reserved word in the year instead (`today`, `this-month`, `last-month`,
or `this-year`), which is resolved on each request: a bookmark of *This Hijri
month* keeps showing the current month. Any other value is ignored. See the
[Hijri date list filter API](https://marwanmaher0.github.io/django-rtl-admin/api/#hijri-date-list-filter)
for the labels, the query parameters, and time zones.

### Normalize and validate regional phone numbers

Admin users in Gulf countries, Egypt, and Jordan regularly type phone numbers
with Arabic-Indic or Persian digits, spaces, dashes, dots, parentheses, `00` or
`+` prefixes, local trunk zeros, and copy-pasted bidi controls. Built-in rules
cover `SA`, `AE`, `KW`, `QA`, `BH`, `OM`, `EG`, and `JO` with no extra runtime
dependency; if the optional `phonenumbers` package is installed, it is used
instead:

```python
from django import forms

from django_rtl_admin import (
    PhoneNumberField,
    format_phone_display,
    normalize_phone,
    validate_phone,
)

assert normalize_phone("٠٥٠ ١٢٣-٤٥٦٧") == "+966501234567"
assert normalize_phone("00971 50 123 4567") == "+971501234567"
validate_phone("+20 10 1234 5678", regions=("EG", "SA"), mobile_only=True)


class CustomerForm(forms.Form):
    phone = PhoneNumberField(default_region="SA")
```

`PhoneNumberField` cleans valid input to E.164 and renders an input with
`dir="ltr"`, `inputmode="tel"`, and `autocomplete="tel"`. In templates,
`{{ customer.phone|phone_display }}` groups E.164 numbers by country and wraps
them in Unicode LTR isolation so they read cleanly inside Arabic prose. See
[Phone numbers](https://marwanmaher0.github.io/django-rtl-admin/api/#phone-numbers).

### Accept national IDs in local digits

Use `NationalIDField` on a form or admin `ModelForm` to accept Saudi (`SA`),
Egyptian (`EG`), or Emirates (`AE`) IDs. The field checks the ID for the
specified country and returns ungrouped ASCII digits in `cleaned_data`:

```python
from django import forms

from django_rtl_admin import NationalIDField


class ResidencyForm(forms.Form):
    iqama = NationalIDField(country="SA", kinds=("resident",))
```

Use `NationalIDValidator` on a model `CharField` to enforce the same checks
during model validation; the validator alone does not rewrite the stored text.
For display, `{{ value|national_id_display:"AE" }}` keeps the digit groups in
left-to-right order. For Egypt, validation checks the birth date, governorate,
and presence of the final check digit, not its unpublished calculation. See
[National IDs](https://marwanmaher0.github.io/django-rtl-admin/api/#national-ids)
for parsed metadata, the governorate table, and sources.

### Accept Arab-region IBANs in local digits

Use `IBANField` on a form or admin `ModelForm` and `IBANValidator` on a model
`CharField` to validate IBANs across the 14 Arab-region countries registered in
the public SWIFT ISO 13616 IBAN Registry (`SA`, `AE`, `EG`, `JO`, `KW`, `BH`,
`QA`, `LB`, `IQ`, `TN`, `LY`, `MR`, `SD`, `PS`; `MA` and `DZ` are omitted
because neither is ISO 13616-registered):

```python
from django import forms

from django_rtl_admin import (
    IBANField,
    format_iban_display,
    normalize_iban,
    parse_iban,
    validate_iban,
)

assert normalize_iban("sa٦٩ ٠٠٠٠-٠٠٠٠.٠٠٠٠ ٠٠٠٠ ٠١٠٢") == "SA6900000000000000000102"
validate_iban("ae۲۵-۰۰۰۰-۰۰۰۰-۰۰۰۰-۰۰۰۰-۱۰۲", countries=("SA", "AE"))
info = parse_iban("SA69 0000 0000 0000 0000 0102")
display = format_iban_display(info.compact)


class BeneficiaryForm(forms.Form):
    iban = IBANField(countries=("SA", "AE"))
```

`IBANField` cleans valid input to the compact uppercase ASCII representation,
renders its input with `dir="ltr"` and `autocomplete="off"`, and omits HTML
`maxlength` so spaced or bidi-wrapped pastes are never truncated. In templates,
`{{ beneficiary.iban|iban_display }}` groups four characters per block inside
Unicode LTR isolation (`U+2066`..`U+2069`). See
[IBANs](https://marwanmaher0.github.io/django-rtl-admin/api/#ibans).

### Accept tax numbers in local digits

Use `TaxIDField` on an admin `ModelForm` and `TaxIDValidator` on a model
`CharField` for Saudi (`SA`) and Emirati (`AE`) VAT numbers, Bahraini (`BH`)
VAT account numbers, the digits of Omani (`OM`) VATINs, and Egyptian (`EG`)
tax registration numbers.

```python
from django_rtl_admin import TaxIDField, parse_tax_id

# Declare this on a form or ModelForm:
tax_number = TaxIDField(country="EG")
# Synthetic input with a leading zero:
assert parse_tax_id("٠١٢ ٣٤٥ ٦٧٨", country="EG").compact == "012345678"
```

The field accepts Arabic-Indic and Persian digits, common separators, and
bidi controls. It cleans to compact ASCII digits and has no HTML `maxlength`.
Use `{{ value|tax_id_display:"EG" }}` to group and isolate the digits in a
bilingual template. These are format checks, not registration checks. For
published rules, including which part of an Oman VATIN to enter, see
[Tax numbers](https://marwanmaher0.github.io/django-rtl-admin/api/#tax-numbers).

### Store and print postal addresses

Every Arab country orders address lines differently, and the UAE, Qatar and
Bahrain have no postal codes at all. `format_address()` returns display lines
in the documented national order of `SA`, `AE`, `EG`, `JO`, `KW`, `QA`, `BH`,
`OM` and `MA` (with a documented generic fallback), labels them in Arabic or
English, and isolates mixed Arabic/Latin runs for RTL pages:

```python
from django_rtl_admin import format_address, parse_saudi_short_address
from django_rtl_admin.bidi import strip_isolates

lines = format_address(
    {
        "building": "8228",
        "street": "طريق الملك فهد",
        "district": "حي الملك فهد",
        "city": "الرياض",
        "postal_code": "12613",
    },
    country="SA",
    language="ar",
)
assert [strip_isolates(line) for line in lines] == [
    "8228 طريق الملك فهد",
    "حي الملك فهد",
    "الرياض 12613",
]
assert parse_saudi_short_address("rrrd ٢٩٢٩").normalized == "RRRD2929"
```

`SaudiShortAddressFormField` cleans the Saudi National Address short address
(4 letters + 4 digits) to compact uppercase, `SaudiShortAddressValidator`
validates a model field, and `PostalCodeValidator(country)` checks each
country's documented format — five digits for `SA` (optionally `-` plus the
four-digit additional number, `13337-1234`), `EG`, `JO`, `KW`, `MA`, three for
`OM`, empty-only for `AE`, `QA`, `BH`. In templates,
`{{ customer.address|address_lines:"SA" }}` joins the escaped lines with
`<br>`. See
[Postal addresses](https://marwanmaher0.github.io/django-rtl-admin/address/).

### Print ZATCA QR payloads on simplified tax invoices

Saudi simplified tax invoices must carry a QR code holding the ZATCA
(Fatoora) phase 1 TLV payload in Base64. `encode_zatca_qr()` builds that
text and `decode_zatca_qr()` reads it back without raising.
`SaudiVatNumberValidator` checks the 15-digit Saudi VAT format (first and
last digit `3`), and `check_vat_consistency()` sanity-checks the VAT
arithmetic with a one-halala rounding tolerance.

```python
from django_rtl_admin import decode_zatca_qr, encode_zatca_qr

payload = encode_zatca_qr(
    seller_name="مؤسسة الكتب السعودية",
    vat_number="310122393500003",
    timestamp="2022-04-25T15:30:00Z",
    total="1150.00",
    vat="150.00",
)
assert decode_zatca_qr(payload).total == "1150.00"
```

Use `{{ invoice|zatca_qr }}` in a print template and
`zatca_payload_display(...)` for an admin column or read-only field. No QR
image is rendered and no dependency is added: pass the Base64 string to
`qrcode`, `segno`, or any QR renderer. See
[ZATCA QR payloads](https://marwanmaher0.github.io/django-rtl-admin/zatca/)
for the full guide.

### Spell Arabic ordinals

Python and Django have no Arabic ordinal words, so invoices, rankings, steps,
and floor numbers end up as bare digits or `1st`. `ordinal_words()` spells
Fusha ordinals that agree with their noun in gender and definiteness, and
`ordinal_short()` writes the short form a language uses next to digits:

```python
from django.contrib import admin

from django_rtl_admin import ordinal_display, ordinal_short, ordinal_words

assert ordinal_words(3) == "الثالث"
assert ordinal_words(3, gender="feminine") == "الثالثة"
assert ordinal_words(2, definite=False) == "ثانٍ"
assert ordinal_words(11, gender="f") == "الحادية عشرة"
assert ordinal_words(21) == "الحادي والعشرون"
assert ordinal_words(125) == "المئة والخامس والعشرون"

assert ordinal_short(3, language="en") == "3rd"
assert ordinal_short(25, language="ar") == "الـ25"


class FloorAdmin(admin.ModelAdmin):
    list_display = ("building", ordinal_display("number", gender="masculine"))
```

1 to 99 are the ordinals proper, including the special forms for 1 and 2, the
11 to 19 compounds, and the tens. A hundred and a thousand have no ordinal form
in Arabic, so a value above 100 is the cardinal of its hundreds and above
followed by `و` and the ordinal of its last two digits, up to 999,999,999,999.
The words are in the nominative case. The Arabic short marker is the article
and a tatweel, `الـ`, before the digits. The digits honour the existing
`LOCALIZE_CHANGELIST_DIGITS` setting: Latin while it is off, the locale's
digits and `NUMERALS` when it is on (`الـ٢٥` in `ar-eg`). Zero, negative
numbers, `bool`, `float`, and non-integer strings raise `ValueError`.
`ordinal_display()` returns a `list_display` callable that keeps the column
sortable through `admin_order_field`. In templates, use
`{{ floor.number|ordinal_ar }}`, `{{ invoice.sequence|ordinal_ar:"f,indef" }}`,
and `{{ ranking.position|ordinal_short }}`. See
[Arabic ordinals](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-ordinals).

### Count objects in Arabic

| Tool | Use |
| --- | --- |
| `ArabicNoun`, `count_phrase()`, `register_noun()` | Format Arabic counts in digits or words: `مستخدمان`, `٣ مستخدمين`, `١١ مستخدمًا`. |
| `ArabicCountMessagesMixin` | Fix the Arabic success message for bulk deletion; use `message_count()` in custom actions. Other languages keep Django's stock delete message. |
| `arabic_count` | Use `{% load arabic_count %}` and `{{ total\|arabic_count:"user" }}` in templates. |

See [Arabic counted nouns](https://marwanmaher0.github.io/django-rtl-admin/counting/).

### Locale-aware admin calendar week and weekends

Django's admin date widget calendar omits `FIRST_DAY_OF_WEEK` from several RTL
locales (`ar`, `he`, `ur`) and never marks weekend days. `django-rtl-admin`
loads `django_rtl_admin/js/calendar-week.js` through
`django_rtl_admin/calendar_week.html` (without modifying Django's
`admin/js/calendar.js`) to set `CalendarNamespace.firstDayOfWeek` and shade
weekend cells with `.rtl-admin-weekend` in both light and dark admin themes.

Out of the box (`FIRST_DAY_OF_WEEK=None`, `WEEKEND_DAYS=None`), built-in CLDR
46+ `supplementalData` (`weekData`) defaults cover `ar`
and `ar-eg` (Saturday start, Friday–Saturday weekend), `ar-sa` and `he` (Sunday
start, Friday–Saturday weekend), `ar-ae` (Monday start, Saturday–Sunday
weekend, per CLDR 46+ `weekData`), `fa`
(Saturday start, Friday weekend), and `ur` (Sunday start, Saturday–Sunday
weekend), while respecting active Django format modules (`FORMAT_MODULE_PATH`,
`en`, `en_GB`). Override either key globally in `settings.py` (`0` = Sunday ..
`6` = Saturday):

```python
RTL_ADMIN = {
    "FIRST_DAY_OF_WEEK": 6,
    "WEEKEND_DAYS": [5, 6],
}
```

Pass `"WEEKEND_DAYS": []` to disable weekend shading. See
[Calendar week and weekend defaults](https://marwanmaher0.github.io/django-rtl-admin/api/#calendar-week).

### Count working days: due dates, SLAs and leave

Admin sites for Arab countries count *working* days, and the weekend differs
by country: Friday–Saturday in Saudi Arabia, Egypt, Jordan, Kuwait, Qatar,
Bahrain and Oman; Saturday–Sunday in the UAE since 2022 and in Morocco.
`django_rtl_admin.workweek` knows that table, in pure Python with no new
runtime dependencies:

```python
from datetime import date

from django_rtl_admin import (
    add_business_days,
    business_days_between,
    get_weekend,
    is_business_day,
    next_business_day,
)

assert get_weekend("SA") == (4, 5)  # weekday numbers: 0 = Monday .. 6 = Sunday
assert get_weekend("AE") == (5, 6)
assert is_business_day(date(2024, 1, 5), country="SA") is False  # a Friday
assert add_business_days(date(2024, 1, 4), 1, country="SA") == date(2024, 1, 7)
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
assert next_business_day(date(2024, 1, 5), country="SA") == date(2024, 1, 7)
```

Countries outside the table fall back to Saturday–Sunday, and the separate
`RTL_ADMIN_WEEKEND` setting overrides any country in the table (note that its
numbers are `0` = Monday, unlike `RTL_ADMIN["WEEKEND_DAYS"]`, which is `0` =
Sunday and only styles the admin calendar widget):

```python
RTL_ADMIN_WEEKEND = {"EG": (5, 6)}
```

Holiday data is deliberately **not** shipped: Eid and the other lunar
holidays are announced by each country's moon-sighting authority days before
they start and slide back about eleven days a year, so a built-in table would
be wrong every year after it was written. Pass your own instead —
`holidays=[date(2024, 1, 4)]`, `holidays=[(start, end)]`, or a
`day -> bool` predicate. In templates,
`{{ due_on|add_business_days:"3,SA" }}` moves a date by three business days.
Helpers accept `date` or aware `datetime` values (read in the active time
zone, with the time and offset preserved), and models and forms reject
weekend and holiday dates through `BusinessDayValidator("SA")` and
`BusinessDayFieldMixin` with one message that follows the page language —
Arabic on an Arabic page, English on an English page — under the message code
`business_day`. Invalid country
codes or weekend values in `RTL_ADMIN_WEEKEND` are reported by system check
`rtl_admin.E003`. See
[Business days](https://marwanmaher0.github.io/django-rtl-admin/workweek/).

### Arabic personal name romanization

Transliterate Arabic names to Latin script with zero runtime dependencies using
`romanize_arabic()`, the `|romanize` template filter, and `RomanizedNameMixin`:

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, RomanizedNameMixin, romanize_arabic

assert romanize_arabic("فاطمة الزهراء") == "FAXTTMXAH ALZHRAXE"
assert romanize_arabic("فاطمة الزهراء", scheme="simple") == "Fatma az-Zhra"
assert romanize_arabic("عبد الرحمن", scheme="simple") == "Abd ar-Rhmn"


class PersonAdmin(RomanizedNameMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("name_ar",)
    romanized_fields = ("name_ar",)
    romanize_scheme = "simple"  # defaults to "icao"
```

`"icao"` (default) implements the ICAO Doc 9303 Part 3 MRZ Arabic table
(uppercase `A`–`Z` with `X`-escapes, final `ة` → `XAH` / non-final `XTA`,
shadda doubling, and no sun-letter assimilation); `"simple"` produces a
readable mixed-case UI form with hyphenated `al-` and sun-letter assimilation.
Non-Arabic text passes through unchanged and Arabic-Indic digits become ASCII.
In templates, use `{{ person.name_ar|romanize }}` or
`{{ person.name_ar|romanize:"simple" }}`. `RomanizedNameMixin` adds a read-only
`<field> (Latin)` column to `list_display` and `readonly_fields`, validated at
startup by system check `rtl_admin.E002`. See
[Arabic name romanization](https://marwanmaher0.github.io/django-rtl-admin/romanize/).

### Normalize, store and search Saudi and Egyptian vehicle plates

Use `PlateField` (a `CharField` subclass), `PlateFormField`, `normalize_plate()`,
and `format_plate()` to store one canonical Arabic plate form so lookups and
admin search match Arabic or Latin letters, Arabic-Indic or Persian digits, and
any ordering or spacing:

```python
from django.db import models

from django_rtl_admin import PlateField, format_plate, normalize_plate

plate = normalize_plate("1234-abj", country="SA")
assert plate.display == "ا ب ح 1234"
assert format_plate(plate, country="SA", style="both") == "ا ب ح 1234 / ABJ 1234"


class Vehicle(models.Model):
    plate = PlateField(country="SA")
```

In templates, `{{ vehicle.plate|plate }}`, `{{ vehicle.plate|plate:"latin" }}`
and `{{ vehicle.plate|plate:"SA,both" }}` render a bidi-safe `<span>` with
`dir` and `lang` so letters and digits do not reorder in RTL pages. An
unsupported `PlateField` `country` is reported by system check
`rtl_admin.E006`. See
[Vehicle plates](https://marwanmaher0.github.io/django-rtl-admin/plates/) for
the official Saudi (`SA`) and Egyptian (`EG`) 17-letter tables.

### Count SMS segments before a message doubles the bill

| Tool | Use it to |
| --- | --- |
| `sms_info(text)` | Count GSM-7 (160/153) or UCS-2 (70/67) segments, with extension characters as 2 units, astral characters as 2 UTF-16 units, and the characters forcing UCS-2 named. |
| `SmsTextField` / `SmsTextFormField` | Enforce `max_segments` with `SmsSegmentsValidator` and show a live, RTL-mirrored counter in the admin. |
| `SmsAdminMixin` | Add the counter to `sms_fields` and preview segment counts for selected rows; `rtl_admin.E012` checks the configuration. |

```python
from django_rtl_admin import sms_info

assert sms_info("Hello").segments == 1
assert sms_info("مرحبا بالعالم").encoding == "ucs2"
assert sms_info("م" * 71).segments == 2
```

See [SMS segment counting](https://marwanmaher0.github.io/django-rtl-admin/sms/).

### Estimate reading time for an article

| Tool | Use |
| --- | --- |
| `count_words()` and `reading_time()` | Count words in plain text or HTML, including mixed Arabic and English. Set `RTL_ADMIN_READING_WPM` to a positive integer to change the default of 200 words per minute. |
| `format_reading_time()` and the `reading_time` filter | Display a localized label such as `less than a minute` or `أقل من دقيقة`. In templates, use `{% load rtl_readtime %}`. |
| `ReadingTimeAdminMixin` | Set `reading_time_fields` to add a **Reading time** column and a read-only change-form row with the combined word count and reading time. |

Import the Python helpers and mixin from `django_rtl_admin.readtime`. See
[Reading time](https://marwanmaher0.github.io/django-rtl-admin/reading-time/) for examples.

### Parse a full Arabic name into its parts

Split a full Arabic name into its parts, render it back in any style, and
transliterate it to Latin:

| Tool | Use it to |
| --- | --- |
| `split_arabic_name(text, *, style=...)` | Split a full name into the frozen `ArabicName` parts — `kunya`, `given`, `father`, `grandfather`, `family`, `prefix`, `raw` and `ambiguous` — without guessing: anything unassigned stays in `raw` and sets `ambiguous`. |
| `format_arabic_name(name, style)` | Render the parsed parts as `full`, `quad`, `triple`, `short` or `formal-letter`, linked parts joined with `بن` (`bin` for a Latin name). |
| `transliterate_name(name)` / `is_laqab` / `is_nisba` | Render the same parts in Latin through `romanize_arabic`, and classify a laqab such as `عبد الله` or a nisba such as `المصري`. |
| `ArabicNameField` / `ArabicNameAdminMixin` | Store one plain text column with a read-only `<field>_parts` attribute and a parts widget under the input, plus folded admin search and a `<field>_short` list column; `rtl_admin.E014` checks `arabic_name_fields`. |

```python
from django_rtl_admin import format_arabic_name, split_arabic_name

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert (name.given, name.family) == ("محمد", "الشمري")
assert format_arabic_name(name, "short") == "محمد الشمري"
```

See [Arabic personal names](https://marwanmaher0.github.io/django-rtl-admin/names/) and the [Python API](https://marwanmaher0.github.io/django-rtl-admin/api/#arabic-personal-names).

### Bilingual (Arabic/English) model fields

Store Arabic and English pairs as plain, migration-stable `<name>_ar` and
`<name>_en` columns with one logical attribute using `BilingualField`, the
`bilingual()` helper, the `|bilingual` template filter, and
`BilingualAdminMixin`:

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import BilingualAdminMixin, BilingualField


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")
    description = BilingualField(field_class=models.TextField, required=None)

    def __str__(self):
        return self.title


@admin.register(Product)
class ProductAdmin(BilingualAdminMixin, admin.ModelAdmin):
    list_display = ("title",)
    search_fields = ("title",)
    ordering = ("title",)
```

Reading `product.title` resolves the active language, falls back to the other
column when empty, and returns `""` when both are empty. `BilingualAdminMixin`
groups each pair into one labelled admin row with `dir="rtl" lang="ar"` and
`dir="ltr" lang="en"`, enforces the required side with a translated validation
message, and expands logical names in `search_fields`, `list_display`, and
`ordering`. System check `rtl_admin.E007` catches invalid `required` values and
field name clashes. In templates, use
`{{ product.title_ar|bilingual:product.title_en }}`. See
[Bilingual fields](https://marwanmaher0.github.io/django-rtl-admin/bilingual/).

### Stop duplicate Arabic names that differ only in spelling

`unique=True` lets `محمد` and `مُحَمَّد`, `أحمد` and `احمد`, or `فاطمة` and
`فاطمه` be saved side by side. Compare a normalized key instead, in the form
and in the database:

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import (
    ArabicUniqueAdminMixin,
    ArabicUniqueConstraint,
    ArabicUniqueValidator,
)


class Author(models.Model):
    name = models.CharField(max_length=100, validators=[ArabicUniqueValidator()])

    class Meta:
        constraints = [ArabicUniqueConstraint("name", name="author_name_arabic_unique")]

    def __str__(self):
        return self.name


@admin.register(Author)
class AuthorAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    list_display = ("name",)
```

`arabic_unique_key()` ignores tashkeel, tatweel, alef/hamza forms, ta marbuta
versus ha, alef maqsura versus ya, Arabic-Indic digits and invisible bidi
marks. Adding `مُحَمَّد` next to `محمد` shows
`Author with this name already exists: “محمد”.` on the field, and editing the
same row is allowed. Pass `scope=("tenant",)` for uniqueness per tenant. The
constraint is a functional unique index that is stable across
`makemigrations`; the mixin turns a concurrent-save `IntegrityError` into the
same form error, and system check `rtl_admin.E010` rejects non-text fields. See
[Arabic-aware uniqueness](https://marwanmaher0.github.io/django-rtl-admin/uniqueness/)
for what PostgreSQL and SQLite compute in SQL.

---

## What you get

### 1. Direction-aware admin styling

A template override (`admin/base_site.html`) and a stylesheet that restates the
admin's physical rules with **logical properties** — `margin-inline-start`,
`padding-inline-end`, `inset-inline-start`, `text-align: start`,
`float: inline-end`. Logical properties express spacing in either direction;
all English computed properties measured by the browser suite match stock.
Version gates preserve changes in Django's own layout: the object-tools `li`
float/margin fix, including its CSS media-query rule, is scoped to the body class
`rtl-admin--pre-6-0`, leaving Django 6.0+ inline-block/no-float items untouched in
both languages. Datetime margins and aligned help padding also follow Django's
6.1 layout change. Direction-specific rules handle sprite offsets and mirrored
icons; sidebar chevrons are left to the browser's Unicode mirroring.

It covers the sidebar, the changelist, the filter column, the object-tools bar,
the action bar, the paginator, aligned forms, inlines, the date/time widgets,
the many-to-many selector, select2 autocompletes and the login page — the places
where stock RTL support runs out.

The stylesheet is linked from the `responsive` block of `admin/base.html`, which
is the last stylesheet hook there is, so it wins over both
`admin/css/rtl.css` and `admin/css/responsive_rtl.css`.

The package also overrides `admin/change_list_results.html`,
`admin/edit_inline/tabular.html`, and `admin/widgets/split_datetime.html` to
label action checkboxes, inline fields and deletion controls, and date/time
inputs accessibly. A project's own override of any of these templates takes
precedence and loses the corresponding accessible labels unless it merges the
package's markup; the stylesheet and other template overrides remain active.

Two CSS-level safety nets come with it, both opt-out:

- `unicode-bidi: isolate` on changelist cells, so one mixed-direction value
  cannot drag its neighbours around inside a row;
- `unicode-bidi: plaintext` on text inputs and textareas — the CSS equivalent
  of `dir="auto"`. Each field picks its own direction from what was actually
  typed into it, which is what a bilingual data-entry form needs.

Labels, legends and read-only values keep their existing plaintext safety nets
in both languages. Help text (both the outer element and its inner wrapper) and
fieldset descriptions, including their direct children, use `plaintext` **only
in RTL**; English keeps stock `unicode-bidi: isolate` on these elements. The
input/textarea opt-out does not disable these label, legend, read-only, help or
description rules.

### 2. Bidirectional text safety

The Unicode Bidirectional Algorithm reorders text at display time. That is
right for prose and wrong for identifiers. The fix is Unicode *isolates* —
U+2066 LRI, U+2067 RLI, U+2068 FSI, terminated by U+2069 PDI — which are plain
characters, not markup, so they survive escaping, copy-and-paste, `json.dumps`
and database round-trips.

```python
>>> from django_rtl_admin import isolate, isolate_runs, mark_isolated
>>> isolate("v1.2.3")
'⁨v1.2.3⁩'
>>> isolate_runs("مرحبا /srv/archive/report.pdf", base="rtl")
'مرحبا ⁦/srv/archive/report.pdf⁩'
>>> mark_isolated("<script>alert(1)</script>")     # escapes, then isolates
'⁨&lt;script&gt;alert(1)&lt;/script&gt;⁩'
```

`isolate()`, `isolate_runs()`, and their `mark_isolated*` counterparts strip any
existing Unicode `Bidi_Control` characters before wrapping, so an embedded `PDI`
or directional override cannot break out of the isolate and reorder surrounding
text. `mark_isolated()` escapes before it wraps, and `mark_isolated_runs()`
isolates the raw text before escaping so that an isolate character can never
land inside an HTML entity. Values already marked safe are honoured by
`mark_isolated()` just as `conditional_escape` honours them, while
`mark_isolated_runs()` leaves already-safe markup untouched.

`isolate_runs()` is the smarter of the two: it walks the string and wraps only
the parts the algorithm would actually reorder — Latin words inside Arabic
prose, and, in an RTL paragraph, punctuated numeric runs such as `2024-03-05`,
`1.2.3` or `10:45:02`. A bare `1234` is left alone, because it renders
correctly on its own. Punctuation glued to a run travels with it (the leading
slash of a path is exactly the character that jumps otherwise); punctuation
separated by a space stays with the surrounding sentence.

### 3. Locale-aware formatting

Arabic locales do not agree on how to write a number. `ar-EG` uses Arabic-Indic
digits with U+066C as the group separator and U+066B as the decimal separator;
`ar-MA` and plain `ar` use Latin digits with the usual comma and full stop. CLDR
knows this; Django does not model it at all.

```python
>>> from django_rtl_admin import format_number, numbering_system
>>> numbering_system("ar-eg"), numbering_system("ar"), numbering_system("fa")
('arab', 'latn', 'arabext')
>>> format_number(1234567.891, language="ar-eg")
'١٬٢٣٤٬٥٦٧٫٨٩١'
>>> format_number(1234567.891, language="en")
'1,234,567.891'
```

[Babel](https://babel.pocoo.org/) is used when it is installed. Without it,
numbers render from built-in CLDR tables (matching Babel's digits, separators,
and grouping for supported locales, falling back to `django.utils.formats` plus
digit transliteration for others) and dates and times use Django formatting plus
digit transliteration — install the `babel` extra (see Install) for full CLDR
currency, percentage, date and time patterns, though nothing here raises
without it.

### 4. A language switcher

Rendered into the admin header (and onto the login page), listing
`settings.LANGUAGES`, posting to `set_language`, preserving the current admin
URL through `next`. It is a plain `<select>` and a submit button, so it works
with JavaScript disabled; a small deferred script hides the button and submits
on change when JavaScript is available. No inline scripts, no inline styles, no
CDN.

It renders nothing — silently, no exception — when it is switched off, when
fewer than two languages are configured, or when `set_language` is not routed.

---

## Settings

Everything lives in one dict. Every key is optional; every feature can be turned off.

```python
RTL_ADMIN = {
    "CURRENCY": "EGP",
    "LANGUAGE_SWITCHER_LABELS": "both",
}
```

| Key | Default | What it does |
| --- | --- | --- |
| `ENABLE_CSS` | `True` | Link the direction-aware stylesheet into the admin `<head>`. |
| `PRINT_STYLES` | `True` | Link the logical-property print stylesheet (`media="print"`) from `base_site.html` after the main stylesheet hook. Must be a boolean. |
| `FONT_STACK` | `None` | Override the `--rtl-admin-font-stack` custom property. A string or a sequence of family names. |
| `EXTRA_RTL_LANGUAGES` | `()` | Language codes to treat as RTL on top of the ones in Django's `LANGUAGES_BIDI`. |
| `ISOLATION_DIRECTION` | `"auto"` | Default isolate used by `bidi_isolate` and the mixin: `"auto"` (FSI), `"ltr"` (LRI) or `"rtl"` (RLI). |
| `ISOLATE_CHANGELIST` | `True` | Let `BidiSafeAdminMixin` isolate changelist cells, and object names on the delete page and in plain-text messages. |
| `ISOLATE_READONLY_FIELDS` | `True` | Let `BidiSafeAdminMixin` isolate embedded opposite-direction runs in change-form `readonly_fields`. |
| `ISOLATE_TABLE_CELLS` | `True` | CSS-level `unicode-bidi: isolate` on changelist cells, linked object names in messages, the change-form subtitle and object links on the delete pages. |
| `PLAINTEXT_FORM_FIELDS` | `True` | CSS-level `unicode-bidi: plaintext` on text inputs and textareas. |
| `NORMALIZE_INPUT_DIGITS` | `True` | Normalize Arabic-Indic and Persian digits in numeric, date, and time input on mixin-enabled admins. Must be a boolean. |
| `LOCALIZE_CHANGELIST_DIGITS` | `False` | Rewrite digits in eligible numeric and temporal changelist cells on mixin-enabled admins using the active locale's numbering system, keeping Django's separators. `ordinal_short()` and the `ordinal_short` filter localize their digits under the same switch. Must be a boolean. |
| `FOLD_ARABIC_SEARCH` | `True` | Fold equivalent Arabic letter forms, diacritics, tatweel, and digits in changelist and autocomplete search on mixin-enabled admins. Must be a boolean. |
| `TRANSLITERATE_SLUGS` | `True` | Prepopulate blank slugs from Arabic-script text on mixin-enabled add forms and new inline rows. Must be a boolean. |
| `ARABIC_ORDERING` | `True` | Allow folded sorting on explicitly listed `bidi_arabic_ordering` fields. Set to `False` for stock ordering on all admins. Must be a boolean. |
| `NUMERALS` | `"auto"` | Numbering system for the formatting helpers: `"auto"` follows the locale, or force `"latn"`, `"arab"` or `"arabext"`. |
| `USE_BABEL` | `True` | Use Babel when it is installed. `False` skips Babel and uses the built-in CLDR number tables plus Django date/time formatting. |
| `CURRENCY` | `"USD"` | Default currency for `format_currency` / `l10n_currency`. |
| `FIRST_DAY_OF_WEEK` | `None` | First weekday column in the admin date widget calendar (`0` = Sunday .. `6` = Saturday); `None` follows active locale formats and built-in RTL defaults. |
| `WEEKEND_DAYS` | `None` | Weekday numbers (`0` = Sunday .. `6` = Saturday) shaded with `.rtl-admin-weekend` in the admin calendar; `None` uses the built-in locale table. |
| `LANGUAGE_SWITCHER` | `True` | Render the switcher in the admin header. |
| `LANGUAGE_SWITCHER_LANGUAGES` | `None` | `None` means `settings.LANGUAGES`; otherwise a sequence of codes or `(code, label)` pairs. |
| `LANGUAGE_SWITCHER_LABELS` | `"native"` | `"native"` (العربيّة), `"translated"` (Arabic) or `"both"`. |

Unknown keys (`rtl_admin.W002`), invalid option types (`rtl_admin.W005`), extra
RTL languages missing from `LANGUAGES_BIDI` (`rtl_admin.W006`), and invalid
choices (`rtl_admin.E001`) are reported by `manage.py check`; accessing an
invalid choice at runtime also raises `ImproperlyConfigured`.

---

## Reference

### Template filters — `{% load rtl_admin %}`

| Filter | Example | Notes |
| --- | --- | --- |
| `bidi_isolate` | `{{ v\|bidi_isolate }}`, `{{ v\|bidi_isolate:"ltr" }}` | Wrap the whole value in an isolate. Escapes first; honours `{% autoescape off %}`. |
| `bidi_runs` | `{{ note\|bidi_runs }}`, `{{ note\|bidi_runs:"rtl" }}` | Isolate only the embedded opposite-direction runs. |
| `bidi_strip` | `{{ v\|bidi_strip }}` | Remove every Unicode `Bidi_Control` character (isolates, marks, embeddings and overrides). |
| `bidi_dir` | `<td dir="{{ v\|bidi_dir }}">` | First-strong direction of the value: `"rtl"` or `"ltr"`. |
| `bidi_truncatechars` | `{{ title\|bidi_truncatechars:30 }}` | Bidi-safe `truncatechars`: counts grapheme clusters, keeps bidi controls balanced, and isolates the result so the ellipsis follows the text direction. Escapes after cutting. |
| `bidi_truncatewords` | `{{ summary\|bidi_truncatewords:12 }}` | Bidi-safe `truncatewords`: keeps whole words split on Unicode whitespace, with the same balancing, isolation, and escaping. |
| `l10n_number` | `{{ n\|l10n_number }}`, `{{ n\|l10n_number:"2" }}` | Locale-aware number in the locale's numbering system. |
| `l10n_currency` | `{{ p\|l10n_currency:"EGP" }}` | Locale-aware money; the argument is optional. |
| `l10n_percent` | `{{ ratio\|l10n_percent }}` | A 0..1 ratio as a percentage. |
| `l10n_timedelta` | `{{ seconds\|l10n_timedelta }}` | Localized duration from seconds or a `timedelta`. |
| `l10n_timesince` | `{{ published_at\|l10n_timesince }}` | Localized relative time with past/future wording. |
| `l10n_filesize` | `{{ upload.size\|l10n_filesize }}` | Locale-aware file size; pass `"binary"` for powers of 1024. |
| `l10n_date` | `{{ d\|l10n_date:"long" }}` | `short`, `medium`, `long`, `full`. |
| `hijri_date` | `{{ d\|hijri_date }}`, `{{ d\|hijri_date:"short" }}` | Umm al-Qura Hijri date with the active language's month name and digits; `long`, `medium`, `short`. |
| `l10n_datetime` | `{{ dt\|l10n_datetime }}` | |
| `l10n_time` | `{{ t\|l10n_time }}` | |
| `local_digits` | `{{ "REF-2024"\|local_digits }}` | Rewrite digits in a ready-made string. |
| `add_business_days` | `{{ due_on\|add_business_days:"3,SA" }}` | Move a date by whole business days for a country's weekend and your holidays; the country defaults to the active language's region. |
| `phone_display` | `{{ customer.phone\|phone_display }}` | Group an E.164 phone number by country and wrap it in Unicode LTR isolation. |
| `national_id_display` | `{{ value\|national_id_display:"AE" }}` | Display a national ID for `SA`, `EG`, or `AE` in left-to-right isolation. |
| `iban_display` | `{{ beneficiary.iban\|iban_display }}` | Group a valid IBAN into four-character blocks inside Unicode LTR isolation (`U+2066`..`U+2069`). |
| `tax_id_display` | `{{ taxpayer.tax_number\|tax_id_display:"EG" }}` | Group a valid tax number into three-digit blocks inside Unicode LTR isolation. |
| `plate` | `{{ vehicle.plate\|plate }}`, `{{ vehicle.plate\|plate:"EG,both" }}` | Format a Saudi (`SA`) or Egyptian (`EG`) vehicle plate inside a bidi-safe `<span>` with `dir` and `lang`. |
| `address_lines` | `{{ customer.address\|address_lines:"SA" }}`, `{{ customer.address\|address_lines:"SA,en" }}` | Postal address lines in the country's national order, escaped and joined with `<br>`; the optional suffix sets the label language. |
| `zatca_qr` | `{{ invoice\|zatca_qr }}` | Base64 ZATCA phase 1 TLV payload from a dict or object with the five invoice fields; pure Base64 output, autoescape-safe. |
| `ordinal_ar` | `{{ n\|ordinal_ar }}`, `{{ n\|ordinal_ar:"f,indef" }}` | Arabic ordinal words (`الثالث`, `ثالثة`); the argument sets the gender (`m`, `f`) and definiteness (`def`, `indef`). |
| `ordinal_short` | `{{ n\|ordinal_short }}` | Short ordinal of the active language: `3rd`, `الـ3`. |
| `arabic_words` | `{{ count\|arabic_words:"feminine" }}` | Spell an integer in Arabic; the gender argument is optional. |
| `amount_in_words` | `{{ total\|amount_in_words:"SAR" }}` | Spell a monetary total in Arabic, ending in `فقط`. |
| `rtl_admin_accessible_viewport` | `{{ block.super\|rtl_admin_accessible_viewport }}` | Remove the stock viewport's pinch-zoom restrictions while preserving the rest of the responsive block. |
| `rtl_admin_result_object` | `{{ cl.result_list\|rtl_admin_result_object:forloop.counter0 }}` | Return the changelist object at the supplied zero-based index. |
| `rtl_admin_action_label` | `{{ item\|rtl_admin_action_label:object }}` | Add an escaped, translated accessible name to a stock changelist action checkbox. |

### Template tags

| Tag | Returns |
| --- | --- |
| `{% rtl_admin_direction %}` | `"rtl"` or `"ltr"` for the active language. |
| `{% rtl_admin_body_class %}` | The `rtl-admin …` class list the stylesheet keys off. |
| `{% rtl_admin_styles %}` | The stylesheet `<link>` plus any `FONT_STACK` override. |
| `{% rtl_admin_scripts %}` | The deferred `<script>` for the switcher. |
| `{% rtl_admin_calendar_week %}` | The deferred `<script>` configuring the admin calendar's first day of the week and weekend days. |
| `{% rtl_admin_language_switcher %}` | The switcher form. |
| `{% rtl_admin_language_links %}` | The switcher's languages as plain data, for custom markup. |
| `{% rtl_admin_isolated_join values ", " %}` | Join values, isolating each. |
| `{% rtl_admin_site_name_tag %}` | `h1` or `div`, whichever the running Django's admin CSS expects. |

### Python API

```python
from django_rtl_admin import (
    ArabicInitialListFilter,
    ArabicLetterListFilter,
    ArabicOrderingAdminMixin,
    ArabicSlugField,
    ArabicSearchMixin,
    BidiSafeAdminMixin,
    WrongLayoutSearchMixin,
    detect_wrong_layout,
    swap_layout,
    arabic_initial_filter,
    arabic_search_expression,
    arabic_search_regex,
    arabic_slugify,
    arabic_sort_key,
    arabic_sort_expression,
    first_letter,
    LRI,
    RLI,
    FSI,
    PDI,
    isolate,
    isolate_runs,
    strip_isolates,
    is_isolated,
    mark_isolated,
    mark_isolated_runs,
    text_direction,
    has_mixed_direction,
    is_rtl_language,
    current_direction,
    numbering_system,
    normalize_arabic,
    normalize_numeric_input,
    transliterate_digits,
    format_number,
    format_currency,
    format_percent,
    format_timedelta,
    format_filesize,
    format_date,
    format_datetime,
    format_time,
    format_hijri_date,
    number_to_arabic_words,
    amount_to_arabic_words,
    from_hijri,
    to_hijri,
    HijriDate,
    HijriDateField,
    HijriDateWidget,
    hijri_date_formfield,
    parse_hijri_date,
    HijriDateListFilter,
    hijri_date_filter,
    normalize_phone,
    validate_phone,
    format_phone_display,
    PhoneNumberField,
    NationalIDField,
    NationalIDInfo,
    NationalIDValidator,
    national_id_display,
    normalize_national_id,
    parse_national_id,
    validate_national_id,
    IBANField,
    IBANInfo,
    IBANValidator,
    format_iban_display,
    TaxIDField,
    TaxIDInfo,
    TaxIDValidator,
    normalize_tax_id,
    parse_tax_id,
    validate_tax_id,
    SaudiVatNumberValidator,
    ZatcaQR,
    encode_zatca_qr,
    decode_zatca_qr,
    check_vat_consistency,
    zatca_payload_display,
    normalize_iban,
    parse_iban,
    validate_iban,
    format_address,
    parse_saudi_short_address,
    SaudiShortAddress,
    SaudiShortAddressValidator,
    SaudiShortAddressFormField,
    PostalCodeValidator,
    ordinal_words,
    ordinal_short,
    ordinal_display,
    romanize_arabic,
    RomanizedNameMixin,
    DuplicateFinderAdminMixin,
    find_duplicates,
    name_key,
    name_similarity,
    export_as_csv,
    make_csv_export_action,
    export_as_xlsx,
    make_xlsx_export_action,
    XlsxExportAdminMixin,
    build_xlsx,
    truncate_text,
    truncated_display,
    get_weekend,
    is_business_day,
    add_business_days,
    business_days_between,
    next_business_day,
    previous_business_day,
    BusinessDayValidator,
    BusinessDayFieldMixin,
    Plate,
    PlateField,
    PlateFormField,
    normalize_plate,
    format_plate,
    arabic_unique_key,
    ArabicUniqueValidator,
    ArabicUniqueConstraint,
    ArabicUniqueAdminMixin,
    rtl_settings,
)
```

### Normalized Arabic search

| API | Use |
| --- | --- |
| `ArabicSearchMixin` | In `arabic_search_fields`, use `title` for normalized `icontains`, `^author` for `istartswith`, or `=publisher__name` for `iexact`. Ordinary `search_fields` are optional. |
| `normalize_arabic` | Build the search term in Python: `مَكْتَبَة ١٢` becomes `مكتبه 12`. |
| `arabic_search_expression` | Apply the default normalization to a text column in a Django query or functional index. |

### Finding possible duplicate names

| API | Use |
| --- | --- |
| `DuplicateFinderAdminMixin` | Put the mixin before `admin.ModelAdmin`, set `duplicate_fields = ("name", "name_ar")`, and run **Find possible duplicates** on selected rows. The read-only action checks model and per-object change permissions and scans at most 500 rows. |
| `find_duplicates` | Scan a queryset for possible matches across Arabic and Latin name fields, with no automatic merging or edits. |
| `name_key`, `name_similarity` | Compare individual spellings in Python; even a perfect score is not proof of identity. |

See the [duplicate finder guide](https://marwanmaher0.github.io/django-rtl-admin/duplicates/) for setup and matching limits.

### `BidiSafeAdminMixin`

| Attribute | Default | What it does |
| --- | --- | --- |
| `bidi_isolate_changelist` | `None` | `True`/`False` overrides `RTL_ADMIN["ISOLATE_CHANGELIST"]` for this admin. |
| `bidi_isolate_readonly` | `None` | `True`/`False` overrides `RTL_ADMIN["ISOLATE_READONLY_FIELDS"]` for this admin. |
| `bidi_normalize_input` | `None` | Inherit `RTL_ADMIN["NORMALIZE_INPUT_DIGITS"]`, or use `True` or `False` to override it for this admin. |
| `bidi_local_digits` | `None` | Inherit `RTL_ADMIN["LOCALIZE_CHANGELIST_DIGITS"]`, or use `True` or `False` to override changelist digit localization for this admin. |
| `bidi_fold_search` | `None` | Inherit `RTL_ADMIN["FOLD_ARABIC_SEARCH"]`, or use `True` or `False` to override Arabic search folding for this admin. |
| `bidi_transliterate_slugs` | `None` | Inherit `RTL_ADMIN["TRANSLITERATE_SLUGS"]`, or use `True` or `False` to override it for this admin or inline. |
| `bidi_arabic_ordering` | `()` | Text fields to sort by their folded Arabic spelling; unlisted columns keep Django's ordering. |
| `bidi_isolate_fields` | `None` | Restrict changelist isolation to these `list_display` entries. |
| `bidi_isolate_exclude` | `()` | Leave these `list_display` or `readonly_fields` entries alone. |
| `bidi_isolation_direction` | `None` | `"auto"`, `"ltr"` or `"rtl"` for changelist cells on this admin. |

### System checks

| ID | Meaning |
| --- | --- |
| `rtl_admin.E001` | A choice setting (`ISOLATION_DIRECTION`, `NUMERALS` or `LANGUAGE_SWITCHER_LABELS`) has an unsupported value. |
| `rtl_admin.E002` | A `ModelAdmin` declares an unknown, non-concrete, or malformed `romanized_fields` entry. |
| `rtl_admin.E003` | `RTL_ADMIN_WEEKEND` is not a mapping, names a country outside the built-in table, or holds a malformed weekend value. |
| `rtl_admin.E004` | An `ArabicSlugField` names a missing source field in `populate_from`. See the [model field guide](https://marwanmaher0.github.io/django-rtl-admin/slugs/). |
| `rtl_admin.E005` | Invalid `arabic_search_fields` setting or path. Use text field paths, optionally prefixed with `^` or `=`; `@` and lookup suffixes are not supported. |
| `rtl_admin.E006` | A `PlateField` declares a `country` other than `"SA"` or `"EG"`. See [Vehicle plates](https://marwanmaher0.github.io/django-rtl-admin/plates/). |
| `rtl_admin.E007` | A `BilingualField` sets `required` to something other than `"ar"`, `"en"`, or `None`, or its logical or generated `<name>_ar` / `<name>_en` column clashes with an existing model field. See [Bilingual fields](https://marwanmaher0.github.io/django-rtl-admin/bilingual/). |
| `rtl_admin.E009` | Invalid `duplicate_fields` setting or entry. Use a sequence of direct `CharField` or `TextField` names. |
| `rtl_admin.E010` | An `ArabicUniqueConstraint` or `ArabicUniqueValidator` targets a field that is not a `CharField` or `TextField`. See [Arabic-aware uniqueness](https://marwanmaher0.github.io/django-rtl-admin/uniqueness/). |
| `rtl_admin.E013` | An `arabic_ordering_fields` or `ArabicLetterListFilter.field_name` entry names a missing field or ends at a non-text field. See [Arabic collation](https://marwanmaher0.github.io/django-rtl-admin/collation/). |
| `rtl_admin.E014` | An `arabic_name_fields` entry names a missing or non-text field, or `arabic_name_fields` is not a sequence. See [Arabic personal names](https://marwanmaher0.github.io/django-rtl-admin/names/). |
| `rtl_admin.E015` | A model's `arabic_noun` is not an `ArabicNoun` instance. See [Arabic counted nouns](https://marwanmaher0.github.io/django-rtl-admin/counting/). |
| `rtl_admin.E016` | A `reading_time_fields` entry does not name a concrete `CharField` or `TextField`. See [Reading time](https://marwanmaher0.github.io/django-rtl-admin/reading-time/#system-check). |
| `rtl_admin.E019` | An `xlsx_export_fields` entry names no field or attribute, or `xlsx_export_max_rows` is outside 1 to 1,048,575. See [XLSX export](https://marwanmaher0.github.io/django-rtl-admin/xlsx-export/#system-check). |
| `rtl_admin.W001` | `django_rtl_admin` is listed after `django.contrib.admin`, so the template overrides will not apply. |
| `rtl_admin.W002` | `RTL_ADMIN` contains keys this app does not understand. |
| `rtl_admin.W003` | The switcher is on but `set_language` cannot be reversed. |
| `rtl_admin.W004` | `LocaleMiddleware` is not installed, so a chosen language will not stick. |
| `rtl_admin.W005` | `RTL_ADMIN` is not a mapping or `None`, or a checked setting has an invalid type or value (e.g. `"false"` instead of `False`, a bare string for `EXTRA_RTL_LANGUAGES`, or an out-of-range weekday in `FIRST_DAY_OF_WEEK` / `WEEKEND_DAYS`). |
| `rtl_admin.W006` | `RTL_ADMIN["EXTRA_RTL_LANGUAGES"]` lists language codes missing from `settings.LANGUAGES_BIDI`. |
| `rtl_admin.W007` | The switcher is on and `LocaleMiddleware` is before `SessionMiddleware` or after `CommonMiddleware`. |
| `rtl_admin.W008` | The switcher is on and `RTL_ADMIN["LANGUAGE_SWITCHER_LANGUAGES"]` lists codes missing from `settings.LANGUAGES`. |

---

## Keeping your own `admin/base_site.html`

The app ships `admin/base_site.html`, which does nothing but extend
`django_rtl_admin/base_site.html`. If your project needs its own, extend the
latter and you keep everything:

```django
{% extends "django_rtl_admin/base_site.html" %}

{% block branding %}
  <div id="site-name">Acme</div>
{% endblock %}
```

---

## Browser support

The stylesheet uses CSS logical properties (`margin-inline-start`,
`inset-inline-end`, `float: inline-start`), `unicode-bidi: plaintext` and
`color-mix()`. All are available in Chrome/Edge 118+, Firefox 115+ and
Safari 16.2+. Older browsers fall back to Django's own `rtl.css`, which is what
they would have had anyway.

---

## The example project

```bash
git clone https://github.com/MarwanMaher0/django-rtl-admin
cd django-rtl-admin
pip install -e ".[babel]"

cd example
python manage.py migrate
python manage.py demodata        # creates the superuser and sample records
python manage.py runserver
```

Then open <http://127.0.0.1:8000/admin/> and log in as `demo` / `demo12345`.
The library app has a model with parallel English and Arabic fields, an inline,
an autocomplete, a date hierarchy, filters and the sorts of values that break
under bidi. Use the switcher in the header to flip between English, Arabic and
Arabic (Egypt); `ar` and `ar-eg` differ only in their numbering system, which
is the point. Kurdish Sorani, Hebrew, Persian, Uyghur and Urdu catalogs ship
with the package; add their codes to `LANGUAGES` to try them in the demo.

---

## Tests

```bash
pip install -e ".[test]"
pytest
ruff check .
ruff format --check .
```

The suite covers the isolation helpers across many input shapes, autoescape
correctness (HTML in a value must stay escaped, in Python and through the
changelist), filter and tag registration, numbering-system formatting with and
without Babel, bidi-safe truncation with and without `regex`, the mixin applied to a real changelist, the language switcher,
the settings namespace, the system checks, and the fact that the template
overrides resolve ahead of `django.contrib.admin`.

`noxfile.py` defines one test cell for every Python/Django pair that Django
itself supports — Python 3.10 to 3.14 against Django 4.2, 5.0, 5.1, 5.2, 6.0
and 6.1, 21 cells — plus a Python 3.12 / Django 5.2 cell with Babel and
`regex` uninstalled, so the fallback paths are covered too. CI reads that list from the
noxfile and runs every cell; each run prints its coverage table in the job
summary, and one cell publishes to Coveralls (the badge at the top).

```bash
pip install nox        # or: uvx nox ...
nox -l                                   # list the cells
nox -s "tests(py3.12-django5.2)"         # one cell
nox                                      # everything, then ruff and mypy
```

---

## Licence

MIT. See [LICENSE](https://github.com/MarwanMaher0/django-rtl-admin/blob/main/LICENSE).
