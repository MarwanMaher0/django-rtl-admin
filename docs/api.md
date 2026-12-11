---
title: Python API | django-rtl-admin
description: Use Python and ORM helpers for Arabic sorting, search, and slugs, numeric input normalization, bidi isolation, digit transliteration, and locale-aware formatting.
---

# Python API

Use the isolation and formatting helpers in display methods or custom templates.
They can read Django's active language and the [configuration](configuration.md).
For incoming form data, use `normalize_numeric_input`; for Arabic-tolerant
`iregex` queries, use `arabic_search_regex`; and for slugs from Arabic-script
text, use `arabic_slugify`. These helpers return values without saving them.

## Normalizing numeric input

`normalize_numeric_input(value, *, decimal_separator=".")` returns non-strings
unchanged. For strings it:

- Converts Arabic-Indic (`٠١٢٣٤٥٦٧٨٩`) and Persian (`۰۱۲۳۴۵۶۷۸۹`) digits to `0`–`9`.
- Replaces the Arabic decimal separator `٫` (U+066B) with `decimal_separator`
  and the minus sign `−` (U+2212) with ASCII `-`.
- Removes the Arabic thousands separator `٬` (U+066C). Inside the text it also
  removes nonbreaking space (U+00A0), narrow nonbreaking space (U+202F), and
  thin space (U+2009), but only when the space is directly between two digits.
- Strips Unicode `Bidi_Control` characters and trims surrounding whitespace.

```python
from django_rtl_admin import normalize_numeric_input

assert normalize_numeric_input("−١٬٢٣٤٫٥٠") == "-1234.50"
assert normalize_numeric_input("۱۲٫۵", decimal_separator=",") == "12,5"
assert normalize_numeric_input("١٢,٣ USD") == "12,3 USD"
```

The helper neither parses nor validates a number: it leaves letters and all
other punctuation alone. In particular, it does not guess whether an ASCII
comma is a decimal or grouping separator. The [admin mixin](admin-mixin.md#numeric-and-date-input)
uses it before Django parses a field, supplying Django's active decimal
separator for localized numeric fields.

## Arabic search folding

`arabic_search_regex(term)` turns a plain search term into a portable regular
expression that matches equivalent Arabic letter forms, diacritics, tatweel, and
digits across SQLite, PostgreSQL, and MySQL 8:

- Strips harakat (U+064B–U+065F, U+0670), tatweel (`ـ`, U+0640), and Unicode
  `Bidi_Control` characters from `term`.
- Folds alef variants (`آ`/`أ`/`إ`/`ا`/`ٱ`), teh marbuta and heh (`ة`/`ه`), alef
  maksura, yeh, Persian yeh, and yeh with hamza (`ئ`/`ى`/`ي`/`ی`), Arabic and
  Persian kaf (`ك`/`ک`), waw and waw with hamza (`ؤ`/`و`), and each digit across
  ASCII (`0`–`9`), Arabic-Indic (`٠`–`٩`), and Persian (`۰`–`۹`) into bracket
  character classes.
- Follows every Arabic letter with `[\u0640\u064b-\u065f\u0670]*` so stored
  harakat and tatweel never prevent a match.
- Wraps punctuation and symbol characters in single-character bracket classes
  and emits only literals, bracket classes, and `*`.

```python
import re

from django_rtl_admin import arabic_search_regex

pattern = arabic_search_regex("احمد ١٤٤٦")
assert re.fullmatch(pattern, "أَحْمَدُ 1446")
```

The [admin mixin](admin-mixin.md#arabic-search-folding) uses this helper in
`get_search_results()` for terms containing an Arabic letter or an Arabic-Indic
or Persian digit.

## Normalized Arabic search { #normalized-arabic-search }

`normalize_arabic()` produces a search key in Python; `arabic_search_expression(field_name)`
produces an ORM expression for the same default substitutions on a text field.
The expression leaves SQL `NULL` as `NULL`; the Python helper returns `""` for `None`.
The following query assumes a `Book` model with a text field called `title`.
Normalize both sides when comparing user input to stored text:

```python
from django_rtl_admin import arabic_search_expression, normalize_arabic

assert normalize_arabic("مَكْتَبَة ١٢") == "مكتبه 12"
assert normalize_arabic("مَكْتَبَة ۱۲", digits="keep") == "مكتبه ۱۲"
assert normalize_arabic(None) == ""
books = Book.objects.alias(search_key=arabic_search_expression("title"))
matches = books.filter(search_key__icontains=normalize_arabic("مكتبة ۱۲"))
```

The Python helper takes keyword-only `strip_tashkeel`, `strip_tatweel`,
`fold_hamza`, `fold_ta_marbuta`, and `fold_alef_maqsura` (all `True` by default),
plus `digits` (`"ascii"` by default, or `"keep"`). Combining maddah and hamza
marks (U+0653–U+0655) are removed if `fold_hamza` or `strip_tashkeel` is on;
to keep them, turn both off. With `strip_tashkeel=False`, other harakat are
preserved. The expression and mixin use the defaults; for custom rules, use
the same options on a stored key and its input.

For admin search, put `ArabicSearchMixin` before `admin.ModelAdmin`. In
`arabic_search_fields`, `title` uses normalized `icontains`, `^author` uses
normalized `istartswith`, and `=publisher__name` uses normalized `iexact`.
Use `__` for relationships, not lookup suffixes. `@` is unsupported. These
lookups compare text, not `iregex` patterns. See [Normalized Arabic search](search.md)
for the rules, [SQLite compatibility](search.md#database-expression), index definition,
and a stored-column alternative.

## Recover text typed with the wrong keyboard layout { #keyboard-layouts }

`swap_layout(text, *, source="auto", target="auto")` returns what the same
physical keys would have typed on another layout. It does not translate words
or transliterate their sounds.

```python
from django_rtl_admin import swap_layout

assert swap_layout("lvpfh") == "مرحبا"
assert swap_layout("سنع-42") == "sku-42"
assert swap_layout("مرحبا lvpfh!", source="en") == "مرحبا مرحبا!"
assert swap_layout("50%", target="ar-mac") == "٥٠٪"
assert swap_layout("لا", target="en") == "b"
```

Both `source` and `target` accept `"auto"` (the default), `"en"` (US), `"ar"`
(Windows Arabic 101), or `"ar-mac"` (macOS Arabic – PC). If you specify only
one layout, the other is inferred: `en` pairs with `ar`, and either Arabic
layout pairs with `en`. Identical layouts, or two explicit Arabic layouts,
leave the text unchanged. An unsupported layout name raises `ValueError`.
With both set to `auto`, the helper counts characters found only on the Arabic
side of the table and those found only on the US side. Arabic is the source
only if its count is higher; ties favour US, including ties on ASCII punctuation.
One direction applies to the whole string. Unknown characters and letters
already in the target layout pass through unchanged.

The key table in `django_rtl_admin/keyboard.py` follows the
[Windows Arabic 101 shift states](https://kbdlayout.info/kbda1/shiftstates).
Each row pairs the US keys with their Arabic outputs in the same order,
separated by spaces. The first four rows are unshifted; the next four use Shift.

```text
--8<-- "src/django_rtl_admin/keyboard.py:key-table"
```

The [macOS Arabic – PC number row](https://www.unicode.org/cldr/charts/43/keyboards/layouts/ar.html)
produces Arabic-Indic digits, `٪` on Shift+5 and `ـ` on Shift+minus. When
converting back to US, either Arabic layout accepts Arabic-Indic digits and `٪`;
tatweel (`ـ`) maps to `J`. A round trip need not recover the original keys:
`b` and `gh` both produce `لا`, but the reverse matches the two characters
as one key (`b`). Likewise `لإ`, `لأ`, and `لآ` map to `T`, `G`, and `B`.

### Opt in to wrong-layout admin search { #wrong-layout-search }

Put `WrongLayoutSearchMixin` first, before `admin.ModelAdmin` and before
`BidiSafeAdminMixin` if you use it. Both search terms go through
`super().get_search_results()`, so the configured `search_fields` and any
Arabic search folding apply to both.

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, WrongLayoutSearchMixin


class BookAdmin(WrongLayoutSearchMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    search_fields = ("title_ar", "title_en", "isbn")
```

The mixin searches the original term first. It adds matches for a **different**
swapped term only if there are no original matches or `detect_wrong_layout(text)`
returns `True`. This helper splits text on whitespace and looks for any token
matching one of these patterns:

- Five or more lowercase ASCII consonants and nothing else (e.g. `lvpfh`).
  Here `y` does not count as a consonant.
- Three or more of those consonants with internal punctuation on unshifted
  keys that produce Arabic letters (e.g. the comma in `ghb,kd` produces `و`).
- An Arabic token that swaps to a stock code: two or more ASCII letters,
  a hyphen, then digits (e.g. `سنع-42` becomes `sku-42`).

```python
from django_rtl_admin import detect_wrong_layout

assert detect_wrong_layout("غلاف سنع-42")
assert detect_wrong_layout("ghb,kd")
assert not detect_wrong_layout("hello")
```

These patterns do not detect every typing mistake. The search box keeps the
original query; the translated info notice naming the alternative is for the
changelist only, not autocomplete.

## `arabic_slugify` { #arabic-slugify }

`arabic_slugify(value, *, allow_unicode=False, max_length=None)` makes a slug
from Arabic-script text. In both modes it removes Arabic diacritics
(U+064B–U+065F and U+0670), tatweel (`ـ`, U+0640), and Unicode `Bidi_Control`
characters, and converts Arabic-Indic and Persian digits to ASCII.

- With `allow_unicode=True`, Django's Unicode `slugify()` runs on the cleaned
  text and can keep Arabic-script letters.
- In the default ASCII mode, compatibility normalization handles Arabic
  presentation forms. The helper transliterates the letters below before
  applying Django's ASCII `slugify()`. This is a fixed letter-by-letter mapping,
  not phonetic romanization. If the input contains Arabic characters but no
  ASCII slug survives, the result falls back to `arabic`.

| Letters | ASCII | Letters | ASCII | Letters | ASCII |
| --- | --- | --- | --- | --- | --- |
| `ا أ إ آ ٱ ء ع ى` | `a` | `ز` | `z` | `ق` | `q` |
| `ب` | `b` | `س ص` | `s` | `ك ک` | `k` |
| `ت ط` | `t` | `ش` | `sh` | `ل` | `l` |
| `ث` | `th` | `ظ` | `z` | `م` | `m` |
| `ج` | `j` | `غ` | `gh` | `ن` | `n` |
| `ح ه ة ہ ۀ ە` | `h` | `ف` | `f` | `و ؤ` | `w` |
| `خ` | `kh` | `پ` | `p` | `ي ی ئ` | `y` |
| `د ض` | `d` | `چ` | `ch` | `گ` | `g` |
| `ذ` | `dh` | `ژ` | `zh` | `ر` | `r` |

If the slug exceeds `max_length`, it is cut at the last hyphen at or before
that limit, omitting the hyphen itself. If the first segment is too long,
it is cut to the limit. `None` means no limit; zero or a negative limit returns
an empty string.

```python
from django_rtl_admin import arabic_slugify

assert arabic_slugify("مُقَدِّمَة ١٢") == "mqdmh-12"
assert arabic_slugify("مُقَدِّمَة ١٢", allow_unicode=True) == "مقدمة-12"
assert arabic_slugify("پژوهش ۱۴۰۳") == "pzhwhsh-1403"
assert arabic_slugify("مقدمة الكتاب", max_length=9) == "mqdmh"
assert arabic_slugify("مقدمة الكتاب", max_length=3) == "mqd"
```

This helper does not check uniqueness. See [Arabic slug prepopulation](admin-mixin.md#arabic-slug-prepopulation)
for admin integration and validation behavior.

::: django_rtl_admin.arabic_slugify
    options:
      heading_level: 3
      show_root_full_path: false

## Arabic slugs on models { #arabic-slugs }

Import `arabic_slugify` from **`django_rtl_admin.slugs`** to generate a Unicode
slug or one based on the [simple romanization scheme](romanize.md#simple-scheme).
The [package-root helper above](#arabic-slugify) keeps its original signature
and transliteration rules. Neither helper queries the database.

Use `ArabicSlugField` (also available from the package root) on a model to
populate a blank slug and resolve collisions for generated values. See
[Arabic slugs](slugs.md) for normalization examples, field declarations, scoped
uniqueness constraints and admin previews.

::: django_rtl_admin.slugs
    options:
      heading_level: 3
      members:
        - arabic_slugify
        - ArabicSlugField

## Arabic sort keys

Use `arabic_sort_key(value)` as the `key` for Python's `sorted()`. It returns a
lowercase string, or the empty string (`""`) for `None`. It strips harakat
(U+064B–U+065F and U+0670), tatweel (`ـ`), and Unicode `Bidi_Control` characters.
It maps `آ`, `أ`, `إ`, and `ٱ` to `ا`; `ة` to `ه`; `ى` and `ئ` to `ي`; and
`ؤ` to `و`. Arabic-Indic and Persian digits become ASCII digits. The result is a text
key, not a numeric value or a replacement for the original spelling.

```python
from django_rtl_admin import arabic_sort_key

assert arabic_sort_key("مَكْتَبَة ١٢") == arabic_sort_key("مكتبه ۱۲") == "مكتبه 12"
assert arabic_sort_key(None) == ""
titles = ["آفاق العلم", "أبواب المدينة", "إدارة الوقت"]
assert sorted(titles, key=arabic_sort_key) == ["أبواب المدينة", "إدارة الوقت", "آفاق العلم"]
```

For a queryset, `arabic_sort_expression(field_name)` builds a Django ORM
expression that applies the same substitutions with `Replace` and lowercases
the result with `Lower`. For example, given a `Book` model with a text field
`title_ar`:

```python
from django_rtl_admin import arabic_sort_expression

by_title = arabic_sort_expression("title_ar")
ascending = Book.objects.order_by(by_title.asc(), "pk")
descending = Book.objects.order_by(by_title.desc(), "pk")
```

PostgreSQL and MySQL 8 use nested `REPLACE` calls followed by `LOWER`. SQLite
uses a scalar `WITH` subquery to avoid the parser stack limit on older versions:
shorter chains of `REPLACE` calls pass their results to the next stage, and the
final `SELECT` applies `LOWER`.

No custom collation is installed. The query computes the key for each row, so a
normal index on the title may not speed up this sort. The secondary `pk` gives
tied titles a predictable order.
The database still supplies the collation, case conversion, and `NULL` placement:
unlike the Python helper, the expression leaves `NULL` as `NULL`. Don't assume
identical ordering across backends or a full locale-specific dictionary sort.
Neither helper needs the [admin mixin](admin-mixin.md#arabic-changelist-ordering)
or changes the stored text.

## Arabic initial list filter

`arabic_initial_filter(field_name, *, title=None, parameter_name=None, include_latin=True, include_digits=True)`
returns an `ArabicInitialListFilter` subclass for `ModelAdmin.list_filter`.
Pass a text field name or a related path such as `publisher__name_ar`. By
default `title` is the terminal field's `verbose_name` (the label of `name_ar`
in this example). The default `parameter_name` is
`field_name.replace("__", "_") + "__initial"`: `title` gives `title__initial`,
while `publisher__name_ar` gives `publisher_name_ar__initial`. Replacing the
path separators keeps Django from treating the URL parameter as a related-field
lookup. Override `title` to change the sidebar heading or `parameter_name` to
choose a different URL query parameter.

You can also subclass `ArabicInitialListFilter` directly. Set `field_name` on
the class and pass the class itself to `list_filter`:

```python
from django.contrib import admin

from django_rtl_admin import ArabicInitialListFilter


class PublisherInitialFilter(ArabicInitialListFilter):
    field_name = "publisher__name_ar"
    include_digits = False


class BookAdmin(admin.ModelAdmin):
    list_filter = (PublisherInitialFilter,)
```

With `include_digits=False`, names starting with a digit appear under **Other**.
`include_latin=False` does the same for Latin initials. See the
[changelist example](admin-mixin.md#filter-by-arabic-initial) for the factory
form, the source of the choices, and their order.

## Choosing an isolation helper

- `isolate()` strips any existing Unicode `Bidi_Control` characters and wraps an
  entire plain-text value; use `direction="ltr"` for an opaque identifier such
  as an ISBN.
- `isolate_runs()` strips existing Unicode `Bidi_Control` characters and isolates
  opposite-direction fragments inside plain-text prose.
- `mark_isolated()` and `mark_isolated_runs()` are the HTML-producing variants.
  Keep `autoescape=True` for untrusted text. `mark_isolated()` strips existing
  `Bidi_Control` characters when wrapping; already-safe HTML is not re-escaped,
  and `mark_isolated_runs()` leaves already-safe HTML untouched to avoid
  damaging markup.
- `strip_isolates()` removes all twelve Unicode `Bidi_Control` characters
  (`ALM`, `LRM`, `RLM`, `LRE`, `RLE`, `PDF`, `LRO`, `RLO`, `LRI`, `RLI`, `FSI`,
  and `PDI`). It does not strip HTML or non-bidi control characters.

```python
from django.utils import translation

from django_rtl_admin.bidi import isolate, mark_isolated_runs
from django_rtl_admin.formatting import format_number

reference = isolate("978-0-13-468599-1", direction="ltr")
with translation.override("ar-eg"):
    description = mark_isolated_runs("الإصدار v1.2.3")
    amount = format_number(1234.5, decimal_pos=2)
```

Isolation inserts Unicode characters, not HTML elements. Apply it when rendering,
not before saving business identifiers; the controls can survive copy/paste.

::: django_rtl_admin.bidi
    options:
      heading_level: 2
      members:
        - rtl_languages
        - is_rtl_language
        - current_direction
        - text_direction
        - has_mixed_direction
        - isolate
        - is_isolated
        - strip_isolates
        - mark_isolated
        - isolate_runs
        - mark_isolated_runs

## Bidi-safe truncation { #bidi-safe-truncation }

Django's `truncatechars` and `truncatewords` count code points and ignore
direction. On an Arabic, Persian, or Hebrew title they can strand a letter
without its harakat, cut a lam-alef or an emoji sequence in half, drop the
`PDI` that closes an isolate, and draw the ellipsis at the start of the text
instead of its end.

`truncate_text(value, length, *, unit="chars", ellipsis="…", isolate=True)`
returns plain text and avoids all four:

- `unit="chars"` counts grapheme clusters, and a lam with its alef as one, so
  a cluster is never split. The ellipsis counts towards `length`, as in
  `truncatechars`.
- `unit="words"` keeps the first `length` words, split on Unicode whitespace,
  and appends the ellipsis without counting it. A Persian word containing a
  ZWNJ stays one word, and the spacing between kept words is not changed.
- The paired bidi controls (`LRI`, `RLI`, `FSI`, `PDI`, `LRE`, `RLE`, `PDF`,
  `LRO`, and `RLO`) never count towards `length`. Well-formed pairs are kept, a
  `PDI` or `PDF` with nothing to close is stripped, and whatever the cut
  leaves open is closed before the ellipsis, so the result is always balanced.
- With `isolate=True` the shortened text is wrapped in `FSI`…`PDI`. The
  ellipsis then follows the direction of the text: left of Arabic, right of
  English, in either page direction, even when the cut lands in a Latin run.
  A value already wrapped in one isolate keeps it, with the ellipsis inside.
  `FSI` skips nested isolates when it looks for the first strong character, so
  text that is right-to-left only inside nested isolates gets an `RLM` right
  after the `FSI`.
- Text that already fits is returned unchanged, with no ellipsis and no
  isolate. The only exception is a value with unbalanced bidi controls, which
  is rebalanced.

```python
from django_rtl_admin import truncate_text
from django_rtl_admin.bidi import FSI, LRI, PDI

title = "مُقَدِّمَة ابن خلدون"
assert truncate_text(title, 6) == FSI + "مُقَدِّمَة…" + PDI
assert truncate_text(title, 2, unit="words") == FSI + "مُقَدِّمَة ابن…" + PDI
assert truncate_text(title, 6, isolate=False) == "مُقَدِّمَة…"
assert truncate_text(title, 40) == title
assert truncate_text("سلامة", 3) == FSI + "سلا…" + PDI

versioned = "كتاب " + LRI + "v1.2.3-beta" + PDI + " الجديد"
assert truncate_text(versioned, 9) == FSI + "كتاب " + LRI + "v1." + PDI + "…" + PDI
```

`length` must be a non-negative integer; a negative value or an unknown `unit`
raises `ValueError`. A `length` of `0` returns an empty string for text that
does not fit, and `1` leaves room for the ellipsis alone. `None` becomes an
empty string. The result is not escaped: in templates use the
[`bidi_truncatechars` and `bidi_truncatewords` filters](template-tags.md#bidi_truncatechars).

Grapheme clusters come from the optional `regex` package (`\X`) when it is
installed, for example with `pip install "django-rtl-admin[graphemes]"`.
Without it a built-in fallback keeps combining marks (harakat, Hebrew points,
variation selectors), ZWNJ and ZWJ, emoji modifiers, emoji ZWJ sequences, and
flag pairs attached. It does not implement the Indic conjunct rule; install
`regex` if you truncate Indic scripts.

### `truncated_display` { #truncated-display }

`truncated_display(field_name, length, *, unit="chars", ellipsis="…",
isolate=True, description=None, ordering=None)` returns a callable for
`ModelAdmin.list_display` that shows the field through `truncate_text()`.
`field_name` is a field, property, or method without arguments and may follow
relations; a field with `choices` shows its label, and `None` is left for the
admin's `empty_value_display`.

```python
from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from django_rtl_admin import truncated_display


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = (
        truncated_display("title_ar", 40, description=_("العنوان")),
        truncated_display("publisher__name_ar", 3, unit="words"),
        "isbn",
    )
```

The column behaves like the field it shows:

- `admin_order_field` is `field_name`, so the header still sorts. Pass
  `ordering="other_field"` to sort by another field, or `ordering=False` for a
  property or method the database cannot sort by.
- `short_description` is `description`. When omitted it is the last part of
  `field_name` with underscores replaced by spaces, which is Django's label
  for a field without a `verbose_name`. The helper does not know the model, so
  pass `description` to show a translated `verbose_name`.
- `__name__` is `field_name`. The cell keeps its `field-<name>` CSS class, and
  [`export_as_csv`](#csv-export) exports the full value, not the truncated one.

No mixin is required. `BidiSafeAdminMixin` leaves the callable as it is.

::: django_rtl_admin.truncate
    options:
      heading_level: 3
      members:
        - truncate_text
        - truncated_display

## Locale-aware formatting

Install `django-rtl-admin[babel]` for CLDR separators and currency/date patterns.
Without Babel, or with `USE_BABEL=False`, number formatting renders from a
built-in CLDR table — the locale's own group and decimal separators, grouping
convention and digits — matching Babel's output for the supported locales, and
only locales the table does not cover fall back to Django plus digit
transliteration; date/time formatting still uses Django. An explicit `language`
is respected on every path.

Use `short`, `medium`, `long`, or `full` for portable date/datetime requests.
The Django fallback looks up patterns in the requested language's locale format
modules. Project modules in `FORMAT_MODULE_PATH` take precedence over Django's
built-in modules. For dates and datetimes, `short` selects the short format;
`medium`, `long`, and `full` select the regular format. If the locale does not
define `DATETIME_FORMAT`, the fallback combines `DATE_FORMAT` with `TIME_FORMAT`.
If it lacks `SHORT_DATETIME_FORMAT`, it combines `SHORT_DATE_FORMAT` with
`TIME_FORMAT` instead. Built-in CLDR patterns fill the gaps for Urdu (`ur`) and,
where Django has no Uyghur format module (4.2), Uyghur (`ug`). If neither the
locale modules nor the table cover a language, Django's defaults still apply.

On the Django fallback, `format_time()` uses the locale's `TIME_FORMAT` for
all four named styles. To request a specific layout, pass a Django format
string as `fmt`, such as `H:i:s` for hours, minutes, and seconds. Babel still
uses its own named styles and CLDR patterns for dates and times; digit
transliteration is unchanged on both paths.

When `USE_TZ=True`, `format_datetime()` and `format_time()` convert aware
`datetime` values to Django's active time zone with `django.utils.timezone.localtime()`
on both the Babel and Django fallback paths (and the `l10n_datetime` and
`l10n_time` template filters declare `expects_localtime=True`, respecting
`{% localtime off %}`); naive `datetime`/`time` values and plain `date` values
are left untouched.

`NUMERALS` controls digit shapes, not every separator. `transliterate_digits()`
converts digits among `latn`, `arab`, and `arabext` without changing punctuation.
The [admin mixin](admin-mixin.md#changelist-digit-localization) calls
`transliterate_digits(text, numbering_system())` on eligible numeric and temporal
changelist cells when `LOCALIZE_CHANGELIST_DIGITS` or `bidi_local_digits` is
enabled, preserving Django's rendered separators. Formatting helpers return text;
apply isolation separately when needed.

`format_timedelta()` formats a `timedelta` or a number of seconds with CLDR unit
patterns; without Babel it uses Django's translated `timesince` strings. Its
`granularity`, `threshold`, `add_direction`, and `format` arguments mirror
`babel.dates.format_timedelta`. `format_filesize()` formats a byte count, using
powers of 1000 by default and powers of 1024 with `binary=True`; Django's
translated unit names are used on both backends.

::: django_rtl_admin.formatting
    options:
      heading_level: 2
      members:
        - arabic_search_regex
        - arabic_sort_key
        - arabic_sort_expression
        - numbering_system
        - normalize_numeric_input
        - transliterate_digits
        - format_number
        - format_currency
        - format_percent
        - format_timedelta
        - format_filesize
        - format_date
        - format_datetime
        - format_time
        - format_hijri_date

## Arabic numbers and amounts in words { #arabic-words }

Use `amount_to_arabic_words()` to print invoice or receipt totals in Arabic,
regardless of the active language. It accepts a `Decimal`, integer, or numeric
string in Western, Arabic-Indic, or Persian digits. Use `.` or `٫` as the
decimal separator; `٬` may group thousands, but ASCII commas are not accepted.
The amount is rounded half-up to the currency's precision before spelling it
out. A zero major or minor part is omitted, except when both parts are zero:
for SAR, a zero amount is `صفر ريال فقط`. The output ends in `فقط` unless you
pass `only=False`. Negative amounts begin with `سالب` unless they round to zero.

The built-in codes are `SAR` (the default), `AED`, `KWD`, `QAR`, `BHD`, `OMR`,
`EGP`, `JOD`, and `USD`, matched case-insensitively. KWD, BHD, OMR, and JOD
use three minor digits; the others use two. Currency nouns follow the final
number component: `ثلاثة دنانير`, `أحد عشر دينارًا`, `مائة دينار`.

`number_to_arabic_words()` takes an integer. The `gender` argument is the
**counted noun's** gender; three books are `ثلاثة كتب`, but three invoices are
`ثلاث فواتير`. Use `ordinal=True` for a rank such as `الحادية والعشرون`.
In ordinal mode, zero is `الصفر` for either gender. Large ordinals use a
definite cardinal for the hundreds and higher places.
Both helpers support magnitudes below `10**15` (after rounding for amounts)
and raise `ValueError` on invalid input.

```python
from decimal import Decimal

from django_rtl_admin import amount_to_arabic_words, number_to_arabic_words

assert number_to_arabic_words(3, gender="feminine") == "ثلاث"
assert number_to_arabic_words(21, gender="feminine", ordinal=True) == "الحادية والعشرون"
assert number_to_arabic_words(0, ordinal=True) == "الصفر"
assert number_to_arabic_words(0, gender="feminine", ordinal=True) == "الصفر"
assert amount_to_arabic_words("٠٫٥٠", "SAR") == "خمسون هللةً فقط"
assert amount_to_arabic_words(102_000, "SAR") == "مائة ألف وألفا ريال فقط"
assert amount_to_arabic_words("٢٫٠٥", "SAR") == "ريالان اثنان وخمس هللات فقط"
assert amount_to_arabic_words(Decimal("11.02"), "EGP") == "أحد عشر جنيهًا وقرشان اثنان فقط"
```

For a custom currency, pass a dictionary instead of a code. Set `minor_digits`
(0–15) and supply both `major` and `minor` noun forms. Give the indefinite
singular and nominative dual. The singular accusative is normally derived
from the singular; provide `accusative` explicitly for an irregular form or
multiword unit name.

```python
syp = {
    "minor_digits": 2,
    "major": {"singular": "ليرة", "dual": "ليرتان", "plural": "ليرات", "gender": "feminine"},
    "minor": {"singular": "قرش", "dual": "قرشان", "plural": "قروش", "gender": "masculine"},
}
assert amount_to_arabic_words("1.03", syp, only=False) == "ليرة واحدة وثلاثة قروش"
```

See [Arabic wording filters](template-tags.md#arabic-wording-filters) for
use in templates.

## Hijri dates { #hijri-dates }

Saudi and Gulf admins usually need the Umm al-Qura calendar, which Babel does
not provide. `to_hijri()` and `from_hijri()` convert between Gregorian dates
and the official Umm al-Qura table for 1343–1500 AH (1 August 1924 to
16 November 2077 CE) without adding a runtime dependency. Dates outside that
range raise `ValueError`; `to_hijri()` also accepts a `datetime`, converting
aware values to the active time zone when `USE_TZ=True`.

`HijriDate` is a frozen dataclass with `year`, `month`, `day`, and
`month_length`. `format_hijri_date()` renders it with full month names:
Arabic for `ar`, Persian for `fa`, Urdu for `ur`, and an English
transliteration otherwise. `long` writes the day, month, and year; `medium`
zero-pads the day; `short` writes `dd/mm/yyyy`. Digits follow `NUMERALS` and
the locale's numbering system, and the era suffix (`هـ`, `هجری قمری`, `ہجری`,
or `AH`) is included unless `suffix=False`.

```python
from datetime import date

from django_rtl_admin import format_hijri_date, from_hijri, to_hijri

hijri = to_hijri(date(2024, 3, 11))
assert (hijri.year, hijri.month, hijri.day) == (1445, 9, 1)
assert from_hijri(1445, 9, 1) == date(2024, 3, 11)
assert format_hijri_date(date(2024, 3, 11), language="ar-eg") == "١ رمضان ١٤٤٥ هـ"
assert format_hijri_date(date(2024, 3, 11), language="en", suffix=False) == "1 Ramadan 1445"
```

In templates, use the `hijri_date` filter from `{% load rtl_admin %}`:

```html
{% load rtl_admin %}
{{ book.published_on|hijri_date }}
{{ book.published_on|hijri_date:"short" }}
```

::: django_rtl_admin.hijri
    options:
      heading_level: 3
      members:
        - HijriDate
        - to_hijri
        - from_hijri

### Hijri date forms { #hijri-date-forms }

Use `HijriDateField` when a user should **enter** a Hijri date, not just see a
Gregorian date formatted in Hijri. It is a Django form field: `cleaned_data`
contains a Gregorian `datetime.date`, ready for an ordinary `models.DateField`.
There is no model change or migration. For example, a publication date entered
as 1 Ramadan 1445 is stored as 11 March 2024 and shown in Hijri on the edit form.

```python
from datetime import date

from django import forms

from django_rtl_admin import HijriDateField, parse_hijri_date


class PublicationForm(forms.Form):
    published_on = HijriDateField(min_date=date(2024, 1, 1), max_date=date(2024, 12, 31))


form = PublicationForm({"published_on": "١٤٤٥/٠٩/٠١"})
assert form.is_valid()
assert form.cleaned_data["published_on"] == date(2024, 3, 11)
assert parse_hijri_date("۱۴۴۵-۹-۱") == date(2024, 3, 11)
```

`parse_hijri_date(text)` reads **year, month, day**, in that order: four digits
for the year and one or two for each other part. Use the same separator twice:
`/`, `-`, `.`, or one or more spaces. Latin (`1445/09/01`), Arabic-Indic (`١٤٤٥/٠٩/٠١`), and Persian
(`۱۴۴۵/۰۹/۰۱`) digits work in any interface language. Surrounding whitespace
and Unicode bidi controls are ignored. The parser does not guess a calendar,
read month names, or accept day-first output from `format_hijri_date(..., fmt="short")`.

The default `HijriDateWidget` is a text input, not an HTML date picker; it
uses `dir="ltr"` and `inputmode="numeric"` and shows `1447/03/15` when empty.
The field displays Gregorian initial dates and valid submitted text as Hijri
`YYYY/MM/DD`, using the active language's digits or the `NUMERALS` override.
Changing digit shapes alone does not mark the field as changed. Unparseable
text stays in the input so the user can fix it.

The calendar is Saudi Umm al-Qura, not an arithmetic approximation. The table
runs from 1 Muharram 1343 to 30 Dhu al-Hijjah 1500, inclusive (1924-08-01 to
2077-11-16 CE). Valid days depend on the month **and year**: 30 Ramadan is
valid in 1445 but not in 1446. To narrow the range, pass `min_date` and/or
`max_date` as **Gregorian** `datetime.date` objects; the form compares them
after conversion and accepts both endpoints.

`parse_hijri_date()` raises `ValueError` with a `.code` of `invalid_characters`,
`invalid_format`, `year_range`, `invalid_month`, or `invalid_day`. The field raises Django's
`ValidationError` instead. For form errors, read
`form.errors.as_data()["published_on"][0].code` rather than comparing the
translated message:

| Error code | What to correct |
| --- | --- |
| `required` | Supply a date, or set `required=False` to allow an empty value (`None`). |
| `invalid_characters` | Use only the supported digits and separators. |
| `invalid_format` | Enter the year, month and day with the same separator between them. |
| `year_range` | Use a year covered by the Umm al-Qura table (1343–1500 AH). |
| `invalid_month` | Use a month from 1 to 12. |
| `invalid_day` | Use a day that exists in that Hijri month and year. |
| `min_date`, `max_date` | The date is valid but falls outside the bounds configured on this form field. |

To opt in on one `ModelAdmin`, pass `hijri_date_formfield` as `form_class`.
Using `HijriDateField` directly would keep Django's inherited Gregorian
`AdminDateWidget`; the helper replaces that stock widget with `HijriDateWidget`
but respects a custom widget. No mixin is required.

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import hijri_date_formfield

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    formfield_overrides = {models.DateField: {"form_class": hijri_date_formfield}}
```

To build just one field, call `hijri_date_formfield(Book._meta.get_field("published_on"))`.
The helper delegates to `db_field.formfield(**kwargs)`, preserving the model's
label, help text, and `blank` setting. It also works as a `formfield_callback`:
other model field types keep their ordinary form fields.

### Hijri date list filter { #hijri-date-list-filter }

Django's `DateFieldListFilter` and `date_hierarchy` browse a changelist by
Gregorian periods only. `HijriDateListFilter` offers Umm al-Qura periods for a
`DateField` or a `DateTimeField`. The column keeps its Gregorian values, so
there is no model change or migration.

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

The sidebar lists these choices, in this order:

| Choice | Rows shown | Link |
| --- | --- | --- |
| Any date | Every row; this clears the filter. | Neither parameter |
| Today | Today's date in the current time zone. | `?published_on__hijri_year=today` |
| This Hijri month | The Hijri month that contains today. | `?published_on__hijri_year=this-month` |
| Last Hijri month | The month before it. In Muharram this is Dhu al-Hijjah of the previous year. | `?published_on__hijri_year=last-month` |
| This Hijri year | The Hijri year that contains today, from 1 Muharram to the last day of Dhu al-Hijjah. | `?published_on__hijri_year=this-year` |
| A Hijri year, such as `1445` | That year. Choosing it also lists its twelve months under it. | `?published_on__hijri_year=1445` |
| A month of the chosen year, such as `Ramadan 1445` | That month. | `?published_on__hijri_year=1445&published_on__hijri_month=9` |

**Relative and fixed choices.** *Today*, *This Hijri month*, *Last Hijri month*,
and *This Hijri year* are relative. Their links hold a reserved word instead of
numbers, and the filter resolves the word against today's date in the current
time zone on every request. A bookmark of *This Hijri month* shows Ramadan when
it is opened in Ramadan and Shawwal when it is opened a month later. A year or
month entry is fixed: its link holds the numbers, so `Ramadan 1445` shows the
same rows whenever it is opened. The marked choice is the one the URL names.
*This Hijri month* and the entry of the current month are therefore two
choices, even while they show the same rows, and a relative choice does not
open the list of months.

The years are the Hijri years that have at least one row, newest first. The
list stops after five years; pass `years` to change that. An empty table lists
no year. The year in the URL is always listed, even when it has no rows or
lies beyond the cap, so the current selection and its months stay on screen.
When today is outside the table's range, the four relative choices are left
out and their reserved words are ignored.

Finding the years takes one query. When the model declares an index that
starts with the column (`db_index=True`, `unique=True`, or the first field of
a `Meta.indexes` entry) and the admin's `get_queryset()` adds no condition,
that query is one index lookup per year of the table, so its cost does not
grow with the number of rows. Otherwise it reads the column once, as the year
list of `date_hierarchy` does. Index the column if the table is large.

`hijri_date_filter(field_name, *, title=None, years=None)` returns the
`(field_name, filter class)` pair that `list_filter` accepts: put the result in
the list as it is, not inside another tuple. `field_name` is a field name or a
related path such as `order__paid_at`. `title` replaces the field's
`verbose_name` as the sidebar heading. `years` must be a positive integer;
anything else raises `ImproperlyConfigured`, as does a field that is not a
`DateField` or `DateTimeField`. You can also subclass `HijriDateListFilter`
and set `title` or `years` on the class.

**Labels.** The five fixed labels are translated in every shipped catalog.
Month names follow `format_hijri_date()`: Arabic for `ar`, Persian for `fa`,
Urdu for `ur`, and an English transliteration otherwise. Years and facet
counts use the digits of the active locale, or the `NUMERALS` override. As
elsewhere in the package, `ar-eg` and `ar-sa` give `١٤٤٥`, while plain `ar`
gives `1445` unless you set `NUMERALS` to `"arab"`.

**Query string.** The filter reads two parameters, `<field>__hijri_year` and
`<field>__hijri_month`. The year is four ASCII digits from 1343 to 1500, or
one of the reserved words `today`, `this-month`, `last-month`, and
`this-year`, written exactly like that. The month is a number from 1 to 12 in
ASCII digits, and it only counts next to a numeric year. For a related path
the whole path is the prefix: `order__paid_at__hijri_year`. Anything else is
ignored: the page still loads, without an error message or a redirect. When a
parameter is repeated, its last value is used.

| Query string | Result |
| --- | --- |
| `?published_on__hijri_year=1445` | The year 1445. |
| `?published_on__hijri_year=1445&published_on__hijri_month=9` | Ramadan 1445. |
| `?published_on__hijri_year=1445&published_on__hijri_month=13` | The year 1445; the month is ignored. |
| `?published_on__hijri_year=this-month&published_on__hijri_month=9` | The current Hijri month; a month next to a reserved word is ignored. |
| `?published_on__hijri_year=1501` or `?published_on__hijri_year=abc` | No filter. |
| `?published_on__hijri_month=9` | No filter: a month means nothing without a valid year. |

The filter builds its links from the reserved words and validated numbers
only. An ignored or repeated value never appears in its labels or links, and
when two Hijri filters share a page, each one's links restate only the valid
selection of the other. Links that Django builds itself, such as sorting,
paging, and other filters, repeat the current query string as they do for any
parameter.

**Database query.** Each choice becomes a Gregorian half-open range
`[start, end)`, computed with `to_hijri()` and `from_hijri()` only. The end of
a month is the first day of the next one, so 29-day and 30-day months and the
change of year need no special case:

```python
from datetime import date

from django_rtl_admin import from_hijri

# ?published_on__hijri_year=1445&published_on__hijri_month=9
start, end = from_hijri(1445, 9, 1), from_hijri(1445, 10, 1)
assert (start, end) == (date(2024, 3, 11), date(2024, 4, 10))
# Book.objects.filter(published_on__gte=start, published_on__lt=end)
```

The comparison is made on the stored column, without `__date`, `__year`, or
any database date function, so the database can use an index on that column.

For a `DateTimeField`, the two bounds are midnights. With `USE_TZ=True` they
are midnights in Django's current time zone, and *Today* is the current date
in that zone. A book saved at 21:30 UTC on 10 March 2024 therefore falls in
Ramadan 1445 when the current time zone is `Asia/Riyadh`, where it is already
11 March, and in Sha'ban 1445 when it is `UTC`. With `USE_TZ=False` the bounds
are naive datetimes. The Hijri day changes at midnight, as it does in
`to_hijri()`, not at sunset.

On Django 5.0 and later the filter supports
[facet counts](https://docs.djangoproject.com/en/stable/ref/contrib/admin/filters/#facet-filters):
with `show_facets` enabled, each choice shows how many rows it would return.

::: django_rtl_admin.hijri_filters
    options:
      heading_level: 4
      members:
        - HijriDateListFilter
        - hijri_date_filter

## CSV export

`export_as_csv(modeladmin, request, queryset)` is a Django admin action that
exports the selected rows as a spreadsheet-safe UTF-8 CSV stream. It works on
any `ModelAdmin`; `BidiSafeAdminMixin` is not required. See the
[admin mixin guide](admin-mixin.md#csv-export) for adding it to `actions` and
the full behavior list.

`make_csv_export_action(fields=None, *, filename=None, digits="latn",
header="verbose", bom=True, delimiter=",")` returns the same action with
custom options. Invalid `digits`, `header`, or `delimiter` values raise
`ValueError`.

```python
from django_rtl_admin import export_as_csv, make_csv_export_action

native_digits = make_csv_export_action(digits="native", delimiter=";")
```

Both actions are decorated with `admin.action(permissions=["view"])` and a
translated label, check the model's view permission (`PermissionDenied`
otherwise), stream rows through `StreamingHttpResponse` and
`QuerySet.iterator()`, strip Unicode bidi control characters, convert
Arabic-Indic and Persian digits with `transliterate_digits()` (leaving ISO 8601
date/datetime/time cells in ASCII), format dates and datetimes as ISO 8601 in
the current time zone, resolve related `field__subfield` lookups on every
supported Django, prefix cells starting with `=`, `+`, `-`, `@`, tab, or
carriage return with an apostrophe, and send an RFC 6266 `Content-Disposition`
filename with a UTF-8 BOM by default. Each factory action gets a distinct
`__name__` derived from its options, so several can share one `ModelAdmin`.

::: django_rtl_admin.actions
    options:
      heading_level: 3
      members:
        - export_as_csv
        - make_csv_export_action


## CSV import { #csv-import }

`read_arabic_csv(file, *, encoding=None, delimiter=None)` returns an iterator of
`dict[str, str]` keyed by the headers in the first row. Pass a binary file or a
text file opened with `newline=""` to preserve line endings inside quoted fields.

- For binary input with `encoding=None`, a UTF-8 BOM selects UTF-8 with BOM.
  Otherwise, decoding tries strict UTF-8 and then Windows-1256. Pass `encoding`
  to select a codec explicitly for binary input; a text file has already been
  decoded.
- With `delimiter=None`, the reader looks for comma, semicolon, tab, or Arabic
  comma (`،`). It defaults to comma for a single column and breaks detection ties
  in the order listed. Pass `delimiter` explicitly if you know the separator.
- The reader respects CSV quoting and strips Unicode bidi controls and
  surrounding whitespace from headers and cells. It preserves the digits as
  written and does not validate against a Django model or save any records.
- Empty files yield no rows. Empty or duplicate headers, invalid CSV quoting,
  and rows with the wrong number of cells raise `csv.Error` when read.

```python
from io import BytesIO

from django_rtl_admin.imports import read_arabic_csv

sample = BytesIO('العنوان;الكمية\r\n"مقدمة; الطبعة الثانية";١٢\r\n'.encode("utf-8"))
rows = read_arabic_csv(sample, encoding="utf-8", delimiter=";")
assert next(rows) == {"العنوان": "مقدمة; الطبعة الثانية", "الكمية": "١٢"}
```

`CsvImportAdminMixin`, also from `django_rtl_admin.imports`, adds an upload,
preview, and confirmation flow to a `ModelAdmin`. Unlike the reader, the mixin
converts Arabic-Indic and Eastern Arabic-Indic digits to ASCII in all mapped
values. See [Arabic CSV import](imports.md) for field aliases, validation,
permissions, and deployment requirements.

## Phone numbers { #phone-numbers }

`normalize_phone(value, *, default_region="SA")` normalizes regional phone input
to E.164 (for example `"+966501234567"`), and `validate_phone(value, *,
regions=None, mobile_only=False)` raises `django.core.exceptions.ValidationError`
with a translated error message when the number is invalid, from a disallowed
region, or a landline when `mobile_only=True`.

Both helpers convert Arabic-Indic (`٠١٢٣٤٥٦٧٨٩`) and Persian (`۰۱۲۳۴۵۶۷۸۹`)
digits with `transliterate_digits()`, strip Unicode `Bidi_Control` characters,
whitespace, dashes, dots, and parentheses, accept `+` and `00` international
prefixes as well as the local trunk `0`, and reject letters.

Without any extra runtime dependency, built-in numbering rules cover Saudi
Arabia (`SA`, `+966`), the United Arab Emirates (`AE`, `+971`), Kuwait (`KW`,
`+965`), Qatar (`QA`, `+974`), Bahrain (`BH`, `+973`), Oman (`OM`, `+968`),
Egypt (`EG`, `+20`), and Jordan (`JO`, `+962`). If the optional `phonenumbers`
package (`pip install phonenumbers`) is installed, `normalize_phone()`,
`validate_phone()`, and `format_phone_display()` delegate parsing, validation,
and international grouping to it instead after the same digit transliteration,
bidi stripping, and letter rejection.

```python
from django_rtl_admin import (
    PhoneNumberField,
    format_phone_display,
    normalize_phone,
    validate_phone,
)

assert normalize_phone("٠٥٠ ١٢٣-٤٥٦٧") == "+966501234567"
assert normalize_phone("۰۰۹۷۱ ۵۰ ۱۲۳ ۴۵۶۷") == "+971501234567"
assert normalize_phone("010 1234 5678", default_region="EG") == "+201012345678"
validate_phone("+962 79 123 4567", regions=("JO", "SA"), mobile_only=True)
display = format_phone_display("+966501234567")
```

For Django forms and `ModelAdmin` change forms, `PhoneNumberField` (a
`forms.CharField` subclass) cleans valid numbers to E.164, accepts
`default_region`, `regions`, and `mobile_only`, and renders its text input with
`dir="ltr"`, `inputmode="tel"`, and `autocomplete="tel"`:

```python
from django import forms

from django_rtl_admin import PhoneNumberField


class CustomerForm(forms.Form):
    phone = PhoneNumberField(default_region="SA", mobile_only=True)
```

In templates, use the `phone_display` filter from `{% load rtl_admin %}` to
render E.164 numbers grouped by country and wrapped in LTR isolation:

```django
{% load rtl_admin %}
{{ customer.phone|phone_display }}
```

::: django_rtl_admin.phones
    options:
      heading_level: 3
      members:
        - normalize_phone
        - validate_phone
        - format_phone_display
        - PhoneNumberField


## National IDs { #national-ids }

These helpers check the structure of Saudi (`SA`), Egyptian (`EG`), and
Emirates (`AE`) IDs. They do not consult a population register or establish
that a number was issued to the person entering it. Treat an ID as text, not
as an integer.

| Operation | Result | When to use it |
| --- | --- | --- |
| `normalize_national_id()` | A string of ASCII digits without display separators or bidi controls. | Convert Arabic-Indic or Persian digits before storage or comparison. This checks the characters, **not** the length, embedded date, or check digit. |
| `validate_national_id()` | `None` on success, as for other Django validators. | Reject an invalid ID without extracting its details. A validator does not replace a field's value with normalized text. |
| `parse_national_id()` | A `NationalIDInfo` dataclass. | Validate and read the metadata encoded by the issuing country. |

Pass `country` by keyword to all three helpers; the code is case-insensitive.
Input must be a string. Normalization strips Unicode `Bidi_Control` characters,
whitespace, dashes (category `Pd`), and the minus sign `−` (U+2212). After
transliteration at least one ASCII digit must remain; letters, dots, slashes,
and other characters are rejected. For example, the deliberately incomplete
fragment below can be normalized but cannot pass Saudi validation:

```python
from django_rtl_admin import normalize_national_id

assert normalize_national_id("\u2066٠١-۲۳\u2069", country="SA") == "0123"
```

An unsupported country is a configuration error (`ValueError`). For bad input,
normalization raises `ValueError`; parsing and validation raise
`django.core.exceptions.ValidationError` instead. `validate_national_id(value,
country="SA", kinds=("resident",))` also rejects a citizen's ID.

`parse_national_id(value, country=...)` returns a frozen `NationalIDInfo` with
`country`, `kind`, `birth_date`, `gender`, `governorate`, and `birth_year`.
Only Egyptian IDs (`EG`) provide `birth_date`, `gender`, and `governorate`;
these fields are `None` otherwise. `birth_year` is an `int` or `None`:

- `SA`: `birth_year` is `None`; the ID does not encode a birth year.
- `AE`: `birth_year` is the four-digit year encoded in the ID. `birth_date` is
  `None` because the ID does not encode a month or day.
- `EG`: `birth_year` equals `birth_date.year`.

| Country | Structure and metadata |
| --- | --- |
| `SA` | Ten digits with a Luhn check digit. A leading `1` identifies a citizen's national ID (`kind="citizen"`); a leading `2` identifies a resident's Iqama (`kind="resident"`). |
| `EG` | Fourteen digits. The century and six date digits encode a Gregorian date of birth, which must exist and must not be in the future. Positions 8–9 give the governorate code as a **two-digit string**, preserving the leading zero. An odd digit at position 13 means `"male"`, an even one `"female"`. The kind is `"national"`. |
| `AE` | Fifteen digits starting with `784`, with a four-digit year and a Luhn check digit. A zero year or a future year is invalid. The kind is `"national"`: it describes the ID scheme, not the holder's citizenship. |

### Egyptian birth registration codes and check digit { #egyptian-id-rules }

The [Egyptian Civil Status Organization's field guide (archived)](https://web.archive.org/web/20060720173826id_/http://www.cso.gov.eg:80/index.aspx?lid=15)
assigns `2` to births in 1900–1999 and `3` to births in 2000–2099. Positions
2–7 hold `YYMMDD`; positions 10–13 are a registration serial. `birth_date` is
a `datetime.date`. The governorate is where the birth was registered, not
the holder's current address.

The [CAPMAS governorate data dictionary](https://metadata.capmas.gov.eg/en/index.php/catalog/747/variable/F34/V5875?name=Gov)
lists the 27 domestic codes. The [VLens national ID developer reference](https://vlenseg.com/en/egypt-national-id-api/)
also documents `88` for a birth registered abroad. Only these two-digit codes
are accepted; the gaps in the sequence are not valid governorates.

| Code | Place of registration | Code | Place of registration |
| --- | --- | --- | --- |
| `01` | Cairo | `22` | Beni Suef |
| `02` | Alexandria | `23` | Faiyum |
| `03` | Port Said | `24` | Minya |
| `04` | Suez | `25` | Asyut |
| `11` | Damietta | `26` | Sohag |
| `12` | Dakahlia | `27` | Qena |
| `13` | Sharqia | `28` | Aswan |
| `14` | Qalyubia | `29` | Luxor |
| `15` | Kafr El Sheikh | `31` | Red Sea |
| `16` | Gharbia | `32` | New Valley |
| `17` | Monufia | `33` | Matrouh |
| `18` | Beheira | `34` | North Sinai |
| `19` | Ismailia | `35` | South Sinai |
| `21` | Giza | `88` | Birth registered abroad |

**The Egyptian checksum is not verified.** The issuer's guide identifies digit
14 as a check digit but gives no formula; VLens explicitly notes that the
algorithm is unpublished. The validator therefore requires a final decimal
digit (`0`–`9`, including `0`) but does not recompute it with Luhn, modulus 11,
or any other guessed rule. Passing these structural checks is not confirmation
of a matching Civil Status record.

### Model and form validation { #national-id-fields }

Use `NationalIDValidator` in a model field's `validators` list. Django can
serialize it in migrations. To normalize what a user submits, declare
`NationalIDField` on the form as well. It is a **form** field, not a model
field. Here the model and the form both accept Iqamas only:

```python
from django import forms
from django.db import models

from django_rtl_admin import NationalIDField, NationalIDValidator


class Resident(models.Model):
    iqama = models.CharField(
        max_length=10, validators=[NationalIDValidator(country="SA", kinds=("resident",))]
    )


class ResidentForm(forms.ModelForm):
    iqama = NationalIDField(country="SA", kinds=("resident",))

    class Meta:
        model = Resident
        fields = ("iqama",)
```

Use `form = ResidentForm` on a `ModelAdmin` to get the same input in the admin.
Its text widget defaults to `dir="ltr"` and `inputmode="numeric"`; the cleaned
value contains only ASCII digits. Outside a form, `Model.full_clean()` runs
model validators but does not replace the value with their return value;
`Model.save()` does not call `full_clean()` automatically. When assigning raw
input directly, normalize it **before** calling `full_clean()`: the model's
`max_length` counts any spaces and dashes still present on the object.

### Display without reordering { #national-id-display }

In Python use `national_id_display(value, country="AE")`; in a template pass
the country to the [`national_id_display` filter](template-tags.md#national_id_display):

```django
{% load rtl_admin %}
{{ value|national_id_display:"AE" }}
```

Keep the LRI/PDI controls and grouping in the rendered text only. The filter
shows the full number; avoid putting it in logs or public pages.

::: django_rtl_admin.nationalid
    options:
      heading_level: 3
      members:
        - NationalIDInfo
        - normalize_national_id
        - validate_national_id
        - parse_national_id
        - NationalIDValidator
        - NationalIDField
        - national_id_display

## IBANs { #ibans }

These helpers normalize, validate, parse, and display Arab-region International
Bank Account Numbers (IBANs) according to ISO 13616 and ISO/IEC 7064 (MOD 97-10).
They perform local structural checks only and do not verify that an account
exists at a financial institution or belongs to its presenter. All examples
below are synthetic.

| Operation | Result | When to use it |
| --- | --- | --- |
| `normalize_iban()` | Compact uppercase ASCII letters and digits with separators and bidi controls removed. | Normalize localized or punctuated input before storage or comparison. Checks characters only, **not** country, length, or check digits. |
| `validate_iban()` | `None` on success, raising `ValidationError` when invalid. | Reject invalid or disallowed IBANs without mutating the stored value. |
| `parse_iban()` | A frozen `IBANInfo` dataclass (`country`, `check_digits`, `bban`, `compact`, `display`). | Validate an IBAN and read its components and canonical four-character grouped string. |
| `format_iban_display()` | Four-character space-separated blocks wrapped in Unicode LTR isolation (`U+2066`..`U+2069`). | Render an IBAN inside RTL or bilingual prose without visual reordering. |

Normalization converts Arabic-Indic (`٠١٢٣٤٥٦٧٨٩`) and Persian (`۰۱۲۳۴۵۶۷۸۹`)
digits via `transliterate_digits()`, strips Unicode `Bidi_Control` characters,
whitespace, dashes (category `Pd` and `−` U+2212), and ASCII dots (`.`),
uppercases ASCII Latin letters, and raises `ValueError` if any other character
is present or nothing remains.

Validation checks the two-letter country prefix, optional `countries`
restriction, exact country length from the public SWIFT ISO 13616 IBAN Registry,
two numeric check digits (`02`–`98`), and the ISO 13616 MOD 97-10 remainder
(moving the first four characters to the end, mapping `A`..`Z` to `10`..`35`,
and requiring remainder `1`). Validation errors are translated, name the failed
rule, and never echo the submitted IBAN.

Country coverage includes the 14 Arab-region countries verified in the public
SWIFT ISO 13616 IBAN Registry:

| Country | Code | Length | Country | Code | Length |
| --- | --- | --- | --- | --- | --- |
| Saudi Arabia | `SA` | 24 | Lebanon | `LB` | 28 |
| United Arab Emirates | `AE` | 23 | Iraq | `IQ` | 23 |
| Egypt | `EG` | 29 | Tunisia | `TN` | 24 |
| Jordan | `JO` | 30 | Libya | `LY` | 25 |
| Kuwait | `KW` | 30 | Mauritania | `MR` | 27 |
| Bahrain | `BH` | 22 | Sudan | `SD` | 18 |
| Qatar | `QA` | 29 | Palestine | `PS` | 29 |

Morocco (`MA`) and Algeria (`DZ`) are intentionally omitted because neither
country has registered an ISO 13616 IBAN format in the public SWIFT IBAN
Registry (domestic accounts use national RIB formats instead). Passing an
unsupported country code in `countries` raises `ValueError`.

```python
from django_rtl_admin import (
    format_iban_display,
    normalize_iban,
    parse_iban,
    validate_iban,
)

assert normalize_iban("sa٦٩ ٠٠٠٠-٠٠٠٠.٠٠٠٠ ٠٠٠٠ ٠١٠٢") == "SA6900000000000000000102"
validate_iban("ae۲۵-۰۰۰۰-۰۰۰۰-۰۰۰۰-۰۰۰۰-۱۰۲", countries=("SA", "AE"))
info = parse_iban("SA69 0000 0000 0000 0000 0102")
assert (info.country, info.check_digits, info.display) == (
    "SA",
    "69",
    "SA69 0000 0000 0000 0000 0102",
)
display = format_iban_display(info.compact)
```

### Model and form validation { #iban-fields }

Use the migration-serializable `IBANValidator` on a model `CharField` and
`IBANField` on a Django form or admin `ModelForm`. `IBANField` cleans valid
input to the compact uppercase ASCII representation, renders its text input with
`dir="ltr"` and `autocomplete="off"`, and omits the HTML `maxlength` attribute
so users can paste spaced, dashed, or bidi-wrapped IBANs freely:

```python
from django import forms
from django.db import models

from django_rtl_admin import IBANField, IBANValidator


class Beneficiary(models.Model):
    iban = models.CharField(max_length=34, validators=[IBANValidator(countries=("SA", "AE"))])


class BeneficiaryForm(forms.ModelForm):
    iban = IBANField(countries=("SA", "AE"))

    class Meta:
        model = Beneficiary
        fields = ("iban",)
```

Outside a form, `Model.full_clean()` runs `IBANValidator` without rewriting the
stored field value; normalize raw input with `normalize_iban()` before calling
`full_clean()` if the model field's `max_length` matches the compact length.

### Display without reordering { #iban-display }

In Python call `format_iban_display(value)`; in a template use the
[`iban_display` filter](template-tags.md#iban_display) from
`{% load rtl_admin %}`:

```django
{% load rtl_admin %}
{{ beneficiary.iban|iban_display }}
```

Store the compact uppercase string (`info.compact`), keeping the spaces and
`U+2066`..`U+2069` LTR isolate controls in rendered output only.

::: django_rtl_admin.ibans
    options:
      heading_level: 3
      members:
        - IBAN_LENGTHS
        - SUPPORTED_COUNTRIES
        - IBANInfo
        - normalize_iban
        - validate_iban
        - parse_iban
        - format_iban_display
        - IBANValidator
        - IBANField

## Tax numbers { #tax-numbers }

Use these helpers to accept locally typed tax numbers and store ASCII digits
without separators. Leading zeroes are preserved. The checks cover **format
only**: they do not show that a number was issued, is active, or belongs to a
particular taxpayer.

| Country | Supported format | Public specification |
| --- | --- | --- |
| Saudi Arabia (`SA`) | VAT number: 15 digits, starting and ending with `3`. | [ZATCA Electronic Invoice XML Implementation Standard, BR-KSA-40 and BR-KSA-44](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf#page=56) |
| United Arab Emirates (`AE`) | VAT TRN: 15 digits, starting with `1` and ending with `03`. This is not the rule for corporate tax TRNs. | [FTA UAE e-invoicing FAQ](https://tax.gov.ae/en/taxes/Vat/uae.einvoicing.aspx) and [PINT AE billing rule IBR-132-AE](https://docs.peppol.eu/poac/ae/v1.0.5/pint-ae/trn-invoice/rule/ibr-132-ae/) |
| Bahrain (`BH`) | VAT account number: 15 digits, with no documented fixed digits. | [NBR VAT FAQ §2.12](https://www.nbr.gov.bh/vat_faqs/2) |
| Oman (`OM`) | VATIN numeric body: 10 digits, with no universally fixed digits. The full e-invoice form is `OM` followed by these digits. Enter **only the digits** here; VATINs containing `X` are outside this digits-only API. | [Tax Authority Fawtara FAQ §3.4](https://tms.taxoman.gov.om/portal/documents/d/taxportal/monthly-faq-s-2-pdf), [PINT OM rule IBR-003-OM](https://docs.peppol.eu/poac/om/pint-om/trn-invoice/rule/IBR-003-OM/), and the [Tax Authority rollout checker](https://tms.taxoman.gov.om/portal/potential-rollout-checking) |
| Egypt (`EG`) | Tax registration number: 9 digits, with no documented fixed digits. | [ETA eInvoicing & eReceipt SDK, Main Calculations, rules 1–2](https://sdk.invoicing.eta.gov.eg/main-calculations/#validation-rules-and-calculations-for-all-the-elements-are-as-follows) |

These published format rules do not identify a check digit or give its
calculation for any supported number. The fixed digits above are not
checksums. `TaxIDInfo.has_check_digit` is therefore `False` for these formats;
that does not rule out internal checks by the issuing authorities.

- `normalize_tax_id(value)` maps Arabic-Indic and Persian digits to ASCII,
  removes whitespace, dashes, dots, slashes and bidi controls, and raises
  `ValueError` for other characters or missing digits. It does not check length
  or fixed digits.
- `validate_tax_id(value, country=...)` returns `None` on success, and
  `parse_tax_id(value, country=...)` returns a frozen `TaxIDInfo` with the
  uppercase `country`, `compact` digits, `display` (space-separated groups of
  three from the left), and `has_check_digit`.
- Both take a case-insensitive country code. An unsupported code raises
  `ValueError`. Invalid numbers raise Django's `ValidationError` with a
  translated message naming the failed rule but not repeating the input.

```python
from django_rtl_admin import parse_tax_id

# Synthetic number, not a registration lookup.
info = parse_tax_id("٠١٢ ٣٤٥ ٦٧٨", country="EG")
assert info.compact == "012345678"
assert info.display == "012 345 678"
```

In an admin `ModelForm`, use `TaxIDField` to clean input before saving. The
widget is left-to-right, requests a numeric keyboard, turns off autocomplete,
and omits `maxlength` so that typing separators does not use up the digit
limit. `TaxIDValidator` can be serialized in migrations and checks a model
`CharField` when `full_clean()` is called, without rewriting it. Django's
`save()` does not call `full_clean()` on its own.

```python
from django import forms
from django.db import models

from django_rtl_admin import TaxIDField, TaxIDValidator


class Taxpayer(models.Model):
    tax_number = models.CharField(max_length=9, validators=[TaxIDValidator(country="EG")])


class TaxpayerForm(forms.ModelForm):
    tax_number = TaxIDField(country="EG")

    class Meta:
        model = Taxpayer
        fields = ("tax_number",)
```

For templates, use [`tax_id_display`](template-tags.md#tax_id_display) to group
and isolate the digits inside RTL text. This changes the display, not the
stored number, and does not mask digits.

```django
{% load rtl_admin %}
{{ taxpayer.tax_number|tax_id_display:"EG" }}
```

::: django_rtl_admin.taxids
    options:
      show_root_heading: false
      members:
        - TaxIDInfo
        - normalize_tax_id
        - validate_tax_id
        - parse_tax_id
        - TaxIDField
        - TaxIDValidator

## ZATCA QR payloads { #zatca-qr }

Saudi simplified tax invoices must carry a QR code whose payload is the
ZATCA (Fatoora) phase 1 TLV structure in Base64. `encode_zatca_qr()` builds
that payload text from the five documented fields; `decode_zatca_qr()`
reads one back without raising, reporting problems instead. No QR image is
rendered and no dependency is added: pass the Base64 string to a QR library
such as `qrcode` or `segno`. See [ZATCA QR payloads](zatca.md) for the full
guide.

```python
from django_rtl_admin import decode_zatca_qr, encode_zatca_qr

payload = encode_zatca_qr(
    seller_name="مؤسسة الكتب السعودية",
    vat_number="310122393500003",
    timestamp="2022-04-25T15:30:00Z",
    total="1150.00",
    vat="150.00",
)
decoded = decode_zatca_qr(payload)
assert decoded.seller_name == "مؤسسة الكتب السعودية"
assert decoded.total == "1150.00"
assert decoded.problems == []
```

Each record is one tag byte, one length byte and the UTF-8 value; lengths
count bytes, so Arabic letters count as two and no value may exceed 255
bytes. Amounts accept `Decimal`, `int`, `float` or numeric strings and are
quantized to two decimals with `ROUND_HALF_UP`, written with ASCII digits.
Timestamps accept a `date`, a naive or aware `datetime` (its own offset is
kept) or an ISO 8601 string (kept verbatim, so a trailing `Z` survives).

`SaudiVatNumberValidator` checks the documented Saudi VAT format — 15
digits, first and last both `3` — accepting Arabic-Indic digits and spaces.
Its messages are translated in the six shipped catalogs.

```python
from django.core.exceptions import ValidationError
from django_rtl_admin import SaudiVatNumberValidator

SaudiVatNumberValidator()("٣١٠ ١٢٢ ٣٩٣ ٥٠٠ ٠٠٣")
try:
    SaudiVatNumberValidator()("12345")
except ValidationError as error:
    assert error.code == "invalid_length"
```

`check_vat_consistency(total, vat, rate=Decimal("0.15"))` compares the VAT
total with the VAT share of a VAT-inclusive total, `total * rate / (1 +
rate)`, and accepts a difference of up to one halala (`0.01`) because
line-by-line rounding can differ from rounding the invoice once.

```python
from django_rtl_admin import check_vat_consistency

assert check_vat_consistency("1000.00", "130.43")
assert check_vat_consistency("115.00", "15.00")
assert not check_vat_consistency("1000.00", "150.00")
```

In templates, `{{ invoice|zatca_qr }}` encodes a dict or object with the
five fields; the output is pure Base64 and autoescape-safe. In the admin,
`zatca_payload_display(**field_map)` returns a callable for `list_display`
and `readonly_fields`:

```python
from django.contrib import admin
from django_rtl_admin import zatca_payload_display


class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "seller",
        zatca_payload_display(
            seller_name="seller",
            vat_number="vat_id",
            timestamp="issued_at",
            total="total",
            vat="vat_amount",
        ),
    )
```

::: django_rtl_admin.zatca
    options:
      show_root_heading: false
      members:
        - encode_zatca_qr
        - decode_zatca_qr
        - ZatcaQR
        - SaudiVatNumberValidator
        - check_vat_consistency
        - zatca_payload_display

## Arabic counted nouns { #arabic-counted-nouns }

`count_phrase(n, noun, *, digits="arabic-indic")` selects the noun form for
an Arabic count. `noun` accepts an `ArabicNoun` or a key set by
`register_noun(key, noun)`, including `user`, `item`, `record`, `file`, and
`order`. Pass `digits="western"` for Western numerals or `digits="words"`
for Arabic words. `ArabicCountMessagesMixin` rewrites Django's stock delete
success wording in Arabic when an Arabic noun is available, including in custom
actions that use the same wording. For other wording, use
`message_count(request, n, message=None)`. See [Arabic counted nouns](counting.md)
for the number rules, template filter, and model examples.

::: django_rtl_admin.counting
    options:
      show_root_heading: false
      members:
        - ArabicNoun
        - count_phrase
        - register_noun
        - ArabicCountMessagesMixin

## Arabic ordinals { #arabic-ordinals }

Python and Django have no Arabic ordinal words, so invoice, ranking, step, and
floor numbers end up as bare digits or an English `1st` on an Arabic page.
`ordinal_words(value, *, gender="masculine", definite=True)` spells a positive
integer as a Modern Standard Arabic (Fusha) ordinal that agrees with the noun
it follows: `الطابق الثالث`, `الفاتورة الثالثة`, `طابق ثالث`. `gender` is
`"masculine"` or `"feminine"` (`"m"` and `"f"` are accepted), and
`definite=False` drops the article.

| Value | Masculine | Feminine | Indefinite masculine | Indefinite feminine |
| --- | --- | --- | --- | --- |
| 1 | الأول | الأولى | أول | أولى |
| 2 | الثاني | الثانية | ثانٍ | ثانية |
| 3 | الثالث | الثالثة | ثالث | ثالثة |
| 11 | الحادي عشر | الحادية عشرة | حادي عشر | حادية عشرة |
| 12 | الثاني عشر | الثانية عشرة | ثاني عشر | ثانية عشرة |
| 20 | العشرون | العشرون | عشرون | عشرون |
| 21 | الحادي والعشرون | الحادية والعشرون | حادٍ وعشرون | حادية وعشرون |
| 99 | التاسع والتسعون | التاسعة والتسعون | تاسع وتسعون | تاسعة وتسعون |
| 100 | المئة | المئة | مئة | مئة |
| 125 | المئة والخامس والعشرون | المئة والخامسة والعشرون | مئة وخامس وعشرون | مئة وخامسة وعشرون |

From 1 to 99 the result is the ordinal proper: the irregular forms for 1 and 2;
the compounds for 11 to 19, in which both halves agree in gender and only the
first takes the article; the tens, which have one form for both genders; and
the units joined to the tens by `و`, with the article on both. The indefinite
masculine of the defective forms keeps its tanwin (`ثانٍ`, `حادٍ وعشرون`),
except in 11 to 19, which are invariable.

Arabic has no ordinal form for a hundred, a thousand, or anything larger; those
keep their cardinal word, with the article when definite (`المئة`, `المئتان`,
`الألف`). A value above 100 is therefore written as the cardinal number of its
hundreds and above, followed by `و` and the ordinal of its last two digits,
which is the only part that takes the gender: `المئة والخامسة والعشرون` for
125, `الألف والمئتان والرابع والثلاثون` for 1234. Thousands, millions, and
billions follow the classical rules for the counted noun (`ثلاثة آلاف`,
`أحد عشر ألفًا`, `مئة ألف`), and a definite number places the article where
each construction takes it (`ثلاثة الآلاف`, `الأحد عشر ألفًا`). The largest
value spelled out is 999,999,999,999.

The words are unvocalized apart from the tanwin of `ثانٍ`, `حادٍ`, and an
accusative counted noun such as `ألفًا`. They use the spelling `مئة` and are in
the nominative case, the form used for a heading, a label, or a table cell.
Integer strings in Latin, Arabic-Indic, or Persian digits are accepted.

`ordinal_short(value, *, language=None)` writes the short ordinal of a language,
the active one by default. English appends `st`, `nd`, `rd`, or `th`. Arabic has
no ordinal suffix: the marker is the definite article followed by a tatweel,
`الـ`, written before the digits (`الذكرى الـ25`), and it reads as the definite
ordinal whatever the gender of the noun. Other languages get the digits alone.

The digits honour the existing digit localization switch,
[`LOCALIZE_CHANGELIST_DIGITS`](admin-mixin.md#changelist-digit-localization),
which is read from `RTL_ADMIN` on every call. It is off by default, and the
digits are Latin (`الـ25`), as in the numeric cells of a changelist. When it is
on, they are written in the numbering system of the language, which `NUMERALS`
can override: `ordinal_short(25, language="ar-eg")` is then `الـ٢٥`, while plain
`ar` and `ar-ma` keep `الـ25`. The per-admin `bidi_local_digits` attribute does
not apply, because the helper is not tied to a `ModelAdmin`.

```python
from django_rtl_admin import ordinal_short, ordinal_words

assert ordinal_words(1) == "الأول"
assert ordinal_words(3, gender="feminine") == "الثالثة"
assert ordinal_words(2, definite=False) == "ثانٍ"
assert ordinal_words(11, gender="f") == "الحادية عشرة"
assert ordinal_words(21) == "الحادي والعشرون"
assert ordinal_words(99, gender="f", definite=False) == "تاسعة وتسعون"
assert ordinal_words(100) == "المئة"
assert ordinal_words(125, gender="f") == "المئة والخامسة والعشرون"
assert ordinal_words(1234) == "الألف والمئتان والرابع والثلاثون"

assert ordinal_short(3, language="en") == "3rd"
assert ordinal_short(22, language="en") == "22nd"
assert ordinal_short(25, language="ar") == "الـ25"
```

Both functions raise `ValueError` with a message naming the value for zero, a
negative number, a `bool`, a `float`, a string that is not an integer, and any
other non-integer value. `ordinal_words()` also raises it for an unknown
`gender` and for a value above its range.

`ordinal_display(field_name, gender="masculine", *, definite=True,
description=None)` returns a callable for `ModelAdmin.list_display` that shows
an integer field as ordinal words. `field_name` may follow relations with `__`.
The callable keeps the field's sorting through `admin_order_field` and the
field's `column-<name>` and `field-<name>` CSS classes; `description` sets the
column header. An empty field renders as the admin's empty value, and a stored
value that is not a positive integer is shown as it is. The words are Arabic in
every interface language, and `BidiSafeAdminMixin` is not required.

```python
from django.contrib import admin

from django_rtl_admin import ordinal_display


class FloorAdmin(admin.ModelAdmin):
    list_display = (
        "building",
        ordinal_display("number", gender="masculine", description="الطابق"),
    )
```

In templates, use the `ordinal_ar` and `ordinal_short` filters from
`{% load rtl_admin %}`. The argument of `ordinal_ar` sets the gender and the
definiteness:

```django
{% load rtl_admin %}
{{ floor.number|ordinal_ar }}
{{ invoice.sequence|ordinal_ar:"f" }}
{{ step.position|ordinal_ar:"f,indef" }}
{{ ranking.position|ordinal_short }}
```

::: django_rtl_admin.ordinals
    options:
      heading_level: 3
      members:
        - ordinal_words
        - ordinal_short
        - ordinal_display
## Calendar week and weekend defaults { #calendar-week }

Django's admin date widget (`CalendarNamespace` in `admin/js/calendar.js`) uses
`0` = Sunday through `6` = Saturday (`Date.prototype.getDay()`), omits
`FIRST_DAY_OF_WEEK` from several RTL locale format modules (including `ar`,
`he`, and `ur`), and does not distinguish weekend columns.

`django_rtl_admin.calendar` resolves both settings for the active locale without
modifying Django's `calendar.js`:

- `get_first_day_of_week(language=None)` returns `RTL_ADMIN["FIRST_DAY_OF_WEEK"]`
  when set to an integer `0`–`6`. When `None`, it inspects Django's active
  locale format modules first (honouring `FORMAT_MODULE_PATH` and stock modules
  such as `en`, `en_GB`, and `fa`), honours an explicitly overridden
  `settings.FIRST_DAY_OF_WEEK`, supplements locales where Django omits
  `FIRST_DAY_OF_WEEK` from `LOCALE_WEEK_DEFAULTS`, and falls back to `0`
  (Sunday).
- `get_weekend_days(language=None)` returns `RTL_ADMIN["WEEKEND_DAYS"]` as a
  deduplicated tuple of weekday integers `0`–`6` when configured (pass `[]` to
  disable shading). When `None`, it looks up the active locale in
  `LOCALE_WEEK_DEFAULTS` and falls back to `DEFAULT_WEEKEND_DAYS` (`(6, 0)`,
  Saturday–Sunday).
- `locale_week_defaults(language=None)` normalizes case and underscores,
  matching exact regional tags first (`ar-sa`, `ar-eg`, `ar-ae`), then
  `<language>-<region>` across script subtags (`ar-Arab-EG`), and finally the
  base language tag (`ar`, `fa`, `he`, `ur`).

Every row of `LOCALE_WEEK_DEFAULTS` follows Unicode CLDR 46+
`common/supplemental/supplementalData.xml` (`<weekData>`, resolved through
`likelySubtags.xml` for regionless language tags):

| Locale | `first_day_of_week` | `weekend_days` | Week start and weekend | Source |
| --- | --- | --- | --- | --- |
| `ar` | `6` | `(5, 6)` | Saturday start, Friday–Saturday weekend | CLDR `likelySubtags` (`ar` → `ar-Arab-EG`) + `supplementalData` `weekData` (`EG` and `BH`, `DZ`, `IQ`, `JO`, `KW`, `LY`, `OM`, `QA`, `SD`, `SY`: `firstDay="sat"`, `weekendStart="fri"`, `weekendEnd="sat"`) |
| `ar-sa` | `0` | `(5, 6)` | Sunday start, Friday–Saturday weekend (Saudi Arabia) | CLDR `supplementalData` `weekData` (`SA`: `firstDay="sun"`, `weekendStart="fri"`, `weekendEnd="sat"`) |
| `ar-eg` | `6` | `(5, 6)` | Saturday start, Friday–Saturday weekend (Egypt) | CLDR `supplementalData` `weekData` (`EG`: `firstDay="sat"`, `weekendStart="fri"`, `weekendEnd="sat"`) |
| `ar-ae` | `1` | `(6, 0)` | Monday start, Saturday–Sunday weekend (UAE) | CLDR 46+ `supplementalData` `weekData` (`AE`: `firstDay="mon"`, updated from `sat` in CLDR 46, inheriting territory `001` `weekendStart="sat"` / `weekendEnd="sun"`) |
| `fa` | `6` | `(5,)` | Saturday start, Friday weekend | CLDR `likelySubtags` (`fa` → `fa-Arab-IR`) + `supplementalData` `weekData` (`IR`: `firstDay="sat"`, `weekendStart="fri"`, `weekendEnd="fri"`) |
| `he` | `0` | `(5, 6)` | Sunday start, Friday–Saturday weekend | CLDR `likelySubtags` (`he` → `he-Hebr-IL`) + `supplementalData` `weekData` (`IL`: `firstDay="sun"`, `weekendStart="fri"`, `weekendEnd="sat"`) |
| `ur` | `0` | `(6, 0)` | Sunday start, Saturday–Sunday weekend | CLDR `likelySubtags` (`ur` → `ur-Arab-PK`) + `supplementalData` `weekData` (`PK`: `firstDay="sun"`, inheriting territory `001` `weekendStart="sat"` / `weekendEnd="sun"`) |

Unlisted locales (such as `en` or `fr`) keep their Django format module's
`FIRST_DAY_OF_WEEK` and fall back to `(6, 0)` (Saturday–Sunday, CLDR territory
`001`) for `weekend_days`.

```python
from django_rtl_admin.calendar import (
    LOCALE_WEEK_DEFAULTS,
    calendar_week_config,
    get_first_day_of_week,
    get_weekend_days,
)

assert get_first_day_of_week("ar-sa") == 0
assert get_first_day_of_week("ar-eg") == 6
assert get_first_day_of_week("ar-ae") == 1
assert get_weekend_days("ar-sa") == (5, 6)
assert get_weekend_days("fa") == (5,)
assert get_weekend_days("ur") == (6, 0)
assert calendar_week_config("he").weekend_days == (5, 6)
assert LOCALE_WEEK_DEFAULTS["ar"].first_day_of_week == 6
```

Override either value globally in `settings.py`:

```python
RTL_ADMIN = {
    "FIRST_DAY_OF_WEEK": 6,
    "WEEKEND_DAYS": [5, 6],
}
```

`django_rtl_admin/base_site.html` includes
`django_rtl_admin/calendar_week.html`, which emits the deferred
`django_rtl_admin/js/calendar-week.js` script with `data-first-day-of-week` and
`data-weekend-days` attributes:

```django
{% include "django_rtl_admin/calendar_week.html" %}
```

In the browser, `calendar-week.js` sets `CalendarNamespace.firstDayOfWeek` and
wraps `CalendarNamespace.draw` so weekend date cells receive the
`rtl-admin-weekend` class (`rtl-admin.css` provides WCAG AA light and dark theme
styles).

::: django_rtl_admin.calendar
    options:
      heading_level: 3
      members:
        - LOCALE_WEEK_DEFAULTS
        - LocaleWeekDefaults
        - CalendarWeekConfig
        - locale_week_defaults
        - get_first_day_of_week
        - get_weekend_days
        - calendar_week_config

## Business days { #business-days }

Working-day arithmetic for Arab country weekends, exported from the package
root alongside everything else. Weekday numbers follow Python's convention
(`0` = Monday .. `6` = Sunday); the country table, the `RTL_ADMIN_WEEKEND`
override and the rules for holidays are explained in the
[Business days](workweek.md) guide.

- `get_weekend(country)` returns the weekend weekday numbers for `SA`, `EG`,
  `JO`, `KW`, `QA`, `BH`, `OM`, `AE` and `MA` (see the table in
  [the guide](workweek.md#weekend-table)), normalizes case and whitespace,
  and falls back to `(5, 6)` (Saturday, Sunday) for every other country.
- `is_business_day(day, *, country, holidays=None)` is `True` when `day`
  falls outside that weekend and the project's `holidays` do not claim it.
- `add_business_days(day, n, *, country, holidays=None)` moves `n` business
  days forward (`n > 0`) or backward (`n < 0`); `n = 0` returns `day`
  unchanged, weekends and holidays included.
- `business_days_between(start, end, *, country, holidays=None,
  inclusive=False)` counts the half-open span `[start, end)` by default,
  `[start, end]` with `inclusive=True`, and is negative when `end` comes
  first.
- `next_business_day(day, *, country, holidays=None)` and
  `previous_business_day(day, *, country, holidays=None)` are the first
  business day strictly after and strictly before `day` -- the same as
  `add_business_days(day, 1)` and `add_business_days(day, -1)`.
- `BusinessDayValidator(country, holidays=None)` is a migration-serializable
  validator for `DateField` (and any field carrying dates), and
  `BusinessDayFieldMixin` adds the same validation to a Django form field.

```python
from datetime import date

from django_rtl_admin import (
    add_business_days,
    business_days_between,
    get_weekend,
    is_business_day,
    next_business_day,
)

assert get_weekend("SA") == (4, 5) and get_weekend("AE") == (5, 6)
assert get_weekend("ZZ") == (5, 6)  # the fallback weekend
assert is_business_day(date(2024, 1, 5), country="SA") is False  # a Friday
assert add_business_days(date(2024, 1, 4), 1, country="SA") == date(2024, 1, 7)
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
assert next_business_day(date(2024, 1, 5), country="SA") == date(2024, 1, 7)
```

`holidays` is any project-supplied iterable of dates, inclusive
`(start, end)` ranges, or a `day -> bool` predicate. No holiday data ships
with the package: Eid al-Fitr and the other lunar holidays are announced by
each country's moon-sighting authority shortly before the date and slide back
about eleven days every year, so a table built into a generic package would
be wrong for future years and would choose a religious-calendar policy on
your behalf.

Every helper accepts a plain `date` or an aware `datetime` and keeps the type
it was given. A date is never shifted; an aware datetime is read in the
active time zone (`settings.TIME_ZONE`, or the zone activated by
`django.utils.timezone.override`), and the result keeps the input's
wall-clock time and UTC offset, so the calendar day moves only by the
business days actually counted.

::: django_rtl_admin.workweek
    options:
      heading_level: 3
      show_root_heading: true
      members:
        - WEEKENDS
        - DEFAULT_WEEKEND
        - BUSINESS_DAY_MESSAGE
        - get_weekend
        - is_business_day
        - add_business_days
        - business_days_between
        - next_business_day
        - previous_business_day
        - BusinessDayValidator
        - BusinessDayFieldMixin

## Arabic name romanization { #arabic-name-romanization }

`romanize_arabic(text, *, scheme="icao")` transliterates Arabic personal names
and phrases to Latin script with zero runtime dependencies. `"icao"` (default)
implements the ICAO Doc 9303 Part 3 MRZ table (uppercase `A`–`Z` with
`X`-escapes, final `ة` → `XAH` / non-final `XTA`, shadda doubling, no
sun-letter assimilation); `"simple"` produces a readable mixed-case ASCII form
with hyphenated `al-` and sun-letter assimilation. Non-Arabic text passes
through unchanged and Arabic-Indic digits become ASCII.

```python
from django_rtl_admin import RomanizedNameMixin, romanize_arabic

assert romanize_arabic("فاطمة الزهراء") == "FAXTTMXAH ALZHRAXE"
assert romanize_arabic("فاطمة الزهراء", scheme="simple") == "Fatma az-Zhra"
assert romanize_arabic("عبد الرحمن", scheme="simple") == "Abd ar-Rhmn"
```

See [Arabic name romanization](romanize.md) for the complete letter tables,
the `|romanize` template filter, `RomanizedNameMixin`, and the
`rtl_admin.E002` system check.

::: django_rtl_admin.romanize
    options:
      heading_level: 3
      members:
        - ICAO_TABLE
        - SUN_LETTERS
        - romanize_arabic
        - RomanizedNameMixin
        - check_romanized_admin

## Arabic personal names { #arabic-personal-names }

The helpers behind [Arabic personal names](names.md) split a full name into
its parts, render it back in any style, and transliterate it to Latin:

```python
from django_rtl_admin import format_arabic_name, split_arabic_name, transliterate_name

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert (name.given, name.father, name.grandfather, name.family) == ("محمد", "علي", "أحمد", "الشمري")
assert name.prefix == "ال" and not name.ambiguous
assert format_arabic_name(name, "short") == "محمد الشمري"
assert format_arabic_name(name, "formal-letter") == "محمد علي أحمد الشمري"
assert transliterate_name(name, style="short") == "Mhmd Ash-Shmri"
```

Public names: `split_arabic_name`, `format_arabic_name`, `transliterate_name`,
`is_laqab`, `is_nisba`, `ArabicName`, `STYLES`, `NameStyle`,
`ArabicNameField`, `ArabicNameWidget`, `ArabicNameAdminMixin`. System check
`rtl_admin.E014` validates `arabic_name_fields`.

## Finding possible duplicate names { #duplicate-finder }

Import `name_key`, `name_similarity`, `find_duplicates`, and
`DuplicateFinderAdminMixin` from `django_rtl_admin` or
`django_rtl_admin.duplicates`.

| API | Result |
| --- | --- |
| `name_key(value: str \| None) -> str` | A heuristic comparison key for a name spelling. `None` and empty input produce `""`. |
| `name_similarity(a, b) -> float` | Normalized Levenshtein similarity between the two names' keys, from `0.0` to `1.0`. If either key is empty, the score is `0.0`. This standalone helper does not require a shared prefix. |
| `find_duplicates(queryset, fields, *, threshold=0.85, limit=500)` | A `list[DuplicateGroup]` from the first `limit` rows of the queryset. Pass a queryset of model instances and a sequence of direct text field names. |
| `DuplicateFinderAdminMixin` | Adds a read-only admin action. Configure `duplicate_fields`, `duplicate_threshold`, and `duplicate_limit` on the `ModelAdmin`. |

```python
from django_rtl_admin import name_key, name_similarity

assert name_key(None) == ""
assert name_key("عبد الرحمن") == name_key("Abdulrahman")
assert name_similarity("مُحَمَّد", "Mohammed") == 1.0
assert name_similarity("مُحَمَّد", None) == 0.0
```

The result types `DuplicateGroup` and `DuplicateMatch` are available from
`django_rtl_admin.duplicates`. `DuplicateGroup.matches` is a
`tuple[DuplicateMatch, ...]`. Each match has `obj` (the model instance) and
`score` (the highest score of any direct, qualifying link to another row).
There is no group score.

The scan compares non-empty keys across configured fields, using the first two
characters of a key (or the whole shorter key) to restrict comparisons. The
threshold is inclusive and must be between `0.0` and `1.0`. Groups are connected components,
so not every pair in a group necessarily reaches the threshold. Results follow
queryset scan order; an unordered, unsliced queryset is ordered by `pk`. The
`limit` must be nonnegative and is applied in SQL before iteration. A limit of
`0` returns no groups. Use an explicit ordering before slicing a queryset
if the subset matters. No records are written.

See the [duplicate finder guide](duplicates.md) for setup, matching rules, and
limitations. The comparison key is not a legal transcription or an identifier.

## Postal addresses { #postal-addresses }

`django_rtl_admin.address` formats and validates postal addresses for nine
Arab countries: `format_address(address, *, country, language=None)`
returns display lines in the documented national order of `SA`, `AE`, `EG`,
`JO`, `KW`, `QA`, `BH`, `OM` and `MA`, with a documented generic fallback for
any other code. Labels are Arabic or English, chosen by `language` or the
active language, and every line is bidi-isolated with `isolate_runs`.

| Operation | Result | When to use it |
| --- | --- | --- |
| `format_address()` | A list of plain-text display lines with Unicode isolates. | Print or display an address in the country's national line order. |
| `parse_saudi_short_address()` | A frozen `SaudiShortAddress` dataclass (`normalized`, `letters`, `digits`). | Accept the Saudi National Address short address (`RRRD2929`) in lower case, with spaces or Arabic-Indic digits. |
| `SaudiShortAddressValidator` | `None` on success; migration-serializable. | Validate a model `CharField` without rewriting it. |
| `SaudiShortAddressFormField` | The compact uppercase form on clean. | Normalize form input (`"rrrd ٢٩٢٩"` → `"RRRD2929"`). |
| `PostalCodeValidator(country)` | `None` on success; migration-serializable. | Check the documented postal-code format: five digits for `SA` (optionally `-` and the four-digit additional number, `13337-1234`), `EG`, `JO`, `KW`, `MA`; three for `OM`; `AE`, `QA`, `BH` have no postal codes and accept empty only. |

```python
from django_rtl_admin import format_address
from django_rtl_admin.bidi import strip_isolates

lines = format_address(
    {"building": "12", "street": "شارع النيل", "city": "القاهرة", "postal_code": "11511"},
    country="EG",
    language="ar",
)
assert [strip_isolates(line) for line in lines] == ["12 شارع النيل", "القاهرة 11511"]
```

In templates use `{{ address|address_lines:"SA" }}` (optionally
`"SA,en"` for English labels). See [Postal addresses](address.md) for the
line orders, the generic fallback, error codes and the filter's escaping.

## SMS segment counting { #sms-segments }

`django_rtl_admin.sms` counts SMS segments: GSM-7 text holds 160 units in one
segment (153 per split segment, extension characters counting as 2), while
text with Arabic, Persian, emoji or any other non-GSM character uses UCS-2 at
70 UTF-16 units (67 per split segment, astral characters counting as 2).
`sms_info(text)` never raises and returns the frozen `SmsInfo` (`encoding`,
`length`, `segments`, `per_segment_limit`, `remaining`, `ucs2_characters`).
`SmsSegmentsValidator(max_segments)`, the `SmsTextField` model field and the
`SmsTextFormField` form field enforce a segment budget, and `SmsAdminMixin`
adds a live counter and the **Preview SMS segment counts** action for
`sms_fields`; system check `rtl_admin.E012` validates that configuration.
See [SMS segment counting](sms.md).

```python
from django_rtl_admin import sms_info

assert sms_info("Hello").encoding == "gsm7"
assert sms_info("Hello").per_segment_limit == 160
assert sms_info("a" * 161).segments == 2
assert sms_info("€" * 80).length == 160
info = sms_info("مرحبا بالعالم")
assert info.encoding == "ucs2"
assert info.per_segment_limit == 70
assert sms_info("م" * 71).segments == 2
assert sms_info("Hi 😀").length == 5
assert sms_info("it’s").ucs2_characters == ("’",)
```

::: django_rtl_admin.sms
    options:
      heading_level: 3
      members:
        - SmsInfo
        - sms_info
        - SmsSegmentsValidator
        - SmsTextField
        - SmsTextFormField
        - SmsTextarea
        - SmsAdminMixin
        - check_sms_admin

## Arabic filenames { #filenames }

Import these names from `django_rtl_admin.filenames` or the package root.
Inspection reports what was submitted; storage and display deliberately use
different rules.

| API | Result |
| --- | --- |
| `inspect_filename(name)` | A frozen `FileNameInfo(base, ext, has_bidi_override, has_control_chars, reserved_on_windows, byte_length, spoof_risk)` describing the original input. The logical final suffix includes its dot. |
| `safe_filename(name, *, max_length=100, max_bytes=255, replacement="_", keep_arabic=True)` | One NFC storage component. Limits count code points and UTF-8 bytes respectively, including the extension. Raises `ValueError` if the extension leaves no room for a stem. |
| `display_filename(name)` | The cleaned leaf stem in FSI/PDI followed by the extension outside the isolate. Returns plain text, not a storage key or HTML. |
| `SafeFileNameValidator()` | Validates a filename or an object with a `.name`. Raises `ValidationError` with code `unsafe_filename` when `spoof_risk` is true. Does not rename the file. |
| `SafeFileNameAdminMixin` | Validates admin uploads to fields in `safe_filename_fields` and shows their isolated leaf names in `list_display`. `rtl_admin.E017` reports invalid field declarations. |
| `SafeUploadTo(prefix="", date_path=False)` | A migration-serializable `upload_to` callable for `FileField` or `ImageField`. Adds an optional relative prefix and local `YYYY/MM/DD/`, then fits the sanitized filename into the field's remaining length. |

```python
from django_rtl_admin.filenames import inspect_filename, safe_filename

assert inspect_filename("أرشيف.tar.gz").ext == ".gz"
assert safe_filename("receipts/فاتورة?.pdf") == "فاتورة_.pdf"
```

See [Arabic filenames](filenames.md) for the storage rules and admin setup.

::: django_rtl_admin.filenames
    options:
      heading_level: 3
      members:
        - FileNameInfo
        - inspect_filename
        - safe_filename
        - display_filename
        - SafeUploadTo
        - SafeFileNameValidator
        - SafeFileNameAdminMixin

## Reading time { #reading-time }

Import these names from `django_rtl_admin.readtime`:

| API | Result |
| --- | --- |
| `count_words(text, *, strip_html=True)` | A Unicode word count for plain text or HTML. |
| `reading_time(text, *, wpm=None, strip_html=True)` | A frozen `ReadingTime(words, minutes, seconds)`. |
| `format_reading_time(minutes, *, language=None)` | A localized label for whole minutes, using Django's active language by default. |
| `ReadingTimeAdminMixin` | An opt-in changelist column and read-only change-form row, based on `reading_time_fields`. |

`reading_time()` rounds down to whole seconds, with a minimum of one second for
at least one word, then splits the total into minutes and remaining seconds.
Pass a positive integer `wpm` to override `RTL_ADMIN_READING_WPM` for one call;
the default is `DEFAULT_READING_WPM` (200). See [Reading time](reading-time.md)
for counting rules, the `rtl_readtime` template library, and admin setup.

::: django_rtl_admin.readtime
    options:
      heading_level: 3
      members:
        - count_words
        - reading_time
        - ReadingTime
        - format_reading_time
        - ReadingTimeAdminMixin

## Vehicle plates { #vehicle-plates }

`django_rtl_admin.plates` normalizes, stores, searches and displays Saudi
Arabia (`SA`) and Egypt (`EG`) vehicle registration plates in pure Python with
no new runtime dependency and no raw SQL. See [Vehicle plates](plates.md) for
the complete 17-letter tables, sources, admin integration and template filter.

```python
from django_rtl_admin import format_plate, normalize_plate

plate = normalize_plate("1234-abj", country="SA")
assert plate.display == "ا ب ح 1234"
assert format_plate(plate, country="SA", style="latin") == "ABJ 1234"
assert format_plate(plate, country="SA", style="both") == "ا ب ح 1234 / ABJ 1234"
```

::: django_rtl_admin.plates
    options:
      heading_level: 3
      members:
        - Plate
        - SA_ARABIC_TO_LATIN
        - SA_LATIN_TO_ARABIC
        - EG_ARABIC_TO_LATIN
        - EG_LATIN_TO_ARABIC
        - normalize_plate
        - format_plate
        - PlateField
        - PlateFormField

## Bilingual fields { #bilingual-fields }

`django_rtl_admin.bilingual` pairs Arabic (`<name>_ar`) and English
(`<name>_en`) columns behind one logical model attribute while keeping plain,
migration-stable Django columns:

- `BilingualField` contributes ordinary `models.CharField` or
  `models.TextField` columns (`<name>_ar`, `<name>_en`) via
  `contribute_to_class()` and installs a read-only `BilingualDescriptor` that
  resolves the active language, then the other side, then `""`.
- `bilingual(value_ar, value_en, *, language=None)` applies the same
  active-language fallback outside a model. In templates, use
  `{{ obj.title_ar|bilingual:obj.title_en }}`.
- `BilingualAdminMixin` groups each pair into one labelled admin form row with
  `dir="rtl" lang="ar"` and `dir="ltr" lang="en"`, enforces `required="ar"` /
  `required="en"` with a translated validation message, and expands logical
  names in `search_fields`, `list_display`, `list_display_links`,
  `sortable_by`, `exclude`, and `ordering`.
- System check `rtl_admin.E007` validates `required` and detects field name
  clashes.

```python
from django.db import models

from django_rtl_admin import BilingualField, bilingual


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")


assert bilingual("كتاب", "Book", language="ar") == "كتاب"
assert bilingual("", "Book", language="ar") == "Book"
```

See [Bilingual fields](bilingual.md) for full model, template, and admin
examples.

::: django_rtl_admin.bilingual
    options:
      heading_level: 3
      members:
        - BilingualField
        - BilingualDescriptor
        - bilingual
        - BilingualAdminMixin
        - get_bilingual_fields
        - check_bilingual_model
        - check_bilingual_models

## Arabic-aware uniqueness { #arabic-aware-uniqueness }

`django_rtl_admin.uniqueness` rejects values that differ from a stored one only
by tashkeel, tatweel, alef and hamza forms, ta marbuta, alef maqsura,
Arabic-Indic digits or invisible bidi controls:

- `arabic_unique_key(value)` returns `normalize_arabic(strip_isolates(value))`
  with the default rules; two values collide when their keys are equal.
- `ArabicUniqueValidator(field_name=None, *, queryset=None, scope=(),
  condition=None, instance=None, message=None, code=None)` works on a model
  field (comparing against `_base_manager`, excluding the row being edited) or
  on a form field given `queryset`.
- `ArabicUniqueConstraint(field_name, *, name, scope=(), condition=None, ...)`
  is a `UniqueConstraint` over a functional index on the key. PostgreSQL folds
  every rule in SQL; SQLite folds the characters in `SQL_NORMALIZED_CHARS["sqlite"]`.
  `validate()` always applies the full key in Python.
- `ArabicUniqueAdminMixin` turns an `IntegrityError` from such a constraint into
  a form error or an admin message instead of a server error.
- System check `rtl_admin.E010` reports either one on a non-text field.

```python
from django_rtl_admin import arabic_unique_key

assert arabic_unique_key("مُحَمَّد") == "محمد"
assert arabic_unique_key("مدرسة ١٢") == "مدرسه 12"
```

See [Arabic-aware uniqueness](uniqueness.md) for models, forms, migrations,
the admin and what each backend computes in SQL.

::: django_rtl_admin.uniqueness
    options:
      heading_level: 3
      members:
        - arabic_unique_key
        - ArabicUniqueValidator
        - ArabicUniqueConstraint
        - ArabicUniqueAdminMixin
        - SQL_NORMALIZED_CHARS
        - check_arabic_unique_model
        - check_arabic_unique_models

## Arabic collation { #arabic-collation }

`django_rtl_admin.collation` orders Arabic names in dictionary order and
indexes them by letter. Its `arabic_sort_key(text)` is a stable, hashable key
for `sorted()`: hamza forms of alef fold onto alef across the whole name (a
fixed tie-break only separates names equal on every folded letter), ta marbuta
onto ha, alef maqsura and yeh-with-hamza onto ye, tashkeel, tatweel
and bidi controls are ignored, Persian and Urdu letters follow their base
letters, and Latin sorts after the whole Arabic alphabet. `None` and `""`
return `((), ())`, which sorts first. The package-root `arabic_sort_key` from the
formatting helpers is a different, unchanged key.

```python
from django_rtl_admin.collation import arabic_sort_key, first_letter

assert sorted(["آمنة", "أحمد", "اسماء"], key=arabic_sort_key) == ["أحمد", "اسماء", "آمنة"]
assert arabic_sort_key("مُحَمَّد") == arabic_sort_key("محمد")
assert arabic_sort_key("پدر") > arabic_sort_key("بشر")
assert arabic_sort_key("يوسف") < arabic_sort_key("Dune")
assert first_letter("الكتاب") == "ا"
assert first_letter("الكتاب", skip_article=True) == "ك"
```

`first_letter(text, *, skip_article=False)` returns the index letter: an
`ARABIC_ALPHABET` letter, an uppercase Latin letter, or `""`. With
`skip_article=True` a leading `al-` article is skipped. `ArabicLetterListFilter`
is a changelist sidebar of the whole alphabet plus Latin and Other groups with
counts; set `field_name` on a subclass (relations allowed) and optionally
`skip_article = True`. Selection filters in the database with `istartswith` on
the folded forms, no raw SQL. `ArabicOrderingAdminMixin` orders the changelist
by the key on `arabic_ordering_fields` (a sequence of text field paths, `-`
prefix for descending): PostgreSQL with the runtime-detected `ar-x-icu` ICU
collation sorts in SQL via `Collate`; other backends sort in Python up to
`ARABIC_ORDERING_ROW_LIMIT` (2000) rows, override per admin with
`arabic_ordering_row_limit`; above the limit the default ordering stays and
one admin warning is shown. System check `rtl_admin.E013` rejects missing or
non-text fields in either setting. See [Arabic collation and letter index](collation.md)
for the rules, the strategies and examples.

::: django_rtl_admin.collation
    options:
      heading_level: 3
      members:
        - arabic_sort_key
        - first_letter
        - ARABIC_ALPHABET
        - ArabicLetterListFilter
        - ArabicOrderingAdminMixin
        - ICU_COLLATION
        - ARABIC_ORDERING_ROW_LIMIT
        - check_arabic_collation_admin
