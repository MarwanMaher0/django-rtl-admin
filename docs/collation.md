---
title: Arabic collation and letter index | django-rtl-admin
description: Sort Arabic names in dictionary order with arabic_sort_key, jump to a letter with ArabicLetterListFilter, and order changelists with ArabicOrderingAdminMixin on PostgreSQL ICU or a bounded Python sort.
---

# Arabic collation and letter index

A database orders text by code point, so `أحمد`, `إبراهيم` and `آمنة` land far
away from `اسماء`, ta marbuta and alef maqsura sort after the whole alphabet,
and the Persian letters `پ چ ژ گ` scatter between unrelated letters. The
`django_rtl_admin.collation` module fixes the order and adds a letter index to
the changelist. It needs no new dependency and no raw SQL, and it never changes
stored values.

The package-root `arabic_sort_key` from the formatting helpers is unchanged;
the collation key below is a different, richer key imported from
`django_rtl_admin.collation`.

## The sort key

`arabic_sort_key(text)` returns a stable, hashable key for `sorted()` and
`min()`/`max()`:

```python
from django_rtl_admin.collation import arabic_sort_key

names = ["يوسف", "أحمد", "آمنة", "إبراهيم", "اسماء", "پدر", "بشر", "Dune"]
assert sorted(names, key=arabic_sort_key) == [
    "إبراهيم",
    "أحمد",
    "اسماء",
    "آمنة",
    "بشر",
    "پدر",
    "يوسف",
    "Dune",
]
assert arabic_sort_key("مُحَمَّد") == arabic_sort_key("محمد")
assert arabic_sort_key(None) == ((), ())
```

The key is a pair `(primaries, secondaries)`: the primary weight of every
letter is compared across the whole name first, and only then do the variant
ranks break ties. That is why the alef forms interleave with plain-alef names
letter by letter rather than forming one block per form.

The rules, in order of precedence:

| Rule | Effect |
| --- | --- |
| Hamza forms of alef | `أ إ آ ٱ` fold onto `ا` for the primary order and interleave letter by letter; a fixed tie-break (`ا`, then `أ`, `إ`, `آ`, `ٱ`) only separates names equal on every folded letter. |
| Other folded letters | `ة` folds onto `ه`, `ى` and `ئ` onto `ي`, `ؤ` onto `و`, each after the plain form. |
| Tashkeel and tatweel | U+064B–U+065F, superscript alef U+0670, tatweel U+0640 and the bidi controls are ignored, so names differing only in them compare equal. |
| Persian and Urdu letters | They sort right after their base letters: `ب پ`, `ت ٹ`, `ج چ`, `د ڈ`, `ر ڑ`, `ز ژ`, `ن ں`, `ك ک گ`, `ه ھ ہ`, `ي ے ێ ی`. |
| Latin after Arabic | Latin letters sort after the whole Arabic alphabet, case-insensitive with lowercase first (`apple`, `Apple`, `banana`). |
| Everything else | Digits, punctuation and other scripts follow Latin by code point. `None` and `""` return `((), ())`, which sorts first. |

Standalone hamza `ء` keeps the first position of the traditional hijāʾī order.
Distinct characters never tie, so the key is a total order and sorting is
deterministic even for names that fold onto the same letters.

## The index letter

`first_letter(text)` returns the letter a name is indexed under: an
`ARABIC_ALPHABET` letter, an uppercase Latin letter, or `""` for names that
start with a digit, punctuation or nothing at all.

```python
from django_rtl_admin.collation import first_letter

assert first_letter("أحمد") == "ا"
assert first_letter("فاطمة") == "ف"
assert first_letter("الكتاب") == "ا"
assert first_letter("الكتاب", skip_article=True) == "ك"
assert first_letter("apple") == "A"
assert first_letter("٣ كتب") == ""
```

Tashkeel, tatweel and bidi controls are stripped before the first character is
read. With `skip_article=True` a leading `al-` article (any alef form followed
by `ل`, with or without harakat) is skipped, so `الكتاب` indexes under `ك` and
`الأيام` under `ا`. The skip is a spelling heuristic: it also applies to words
that merely start like the article, such as `الله` (indexed under `ل`). It is
off by default.

## The letter index filter

`ArabicLetterListFilter` is a changelist sidebar listing the whole Arabic
alphabet (with the Persian letters), a Latin group and an Other group, each
with its count:

```python
from django.contrib import admin

from django_rtl_admin import ArabicLetterListFilter

from .models import Book


class TitleLetterFilter(ArabicLetterListFilter):
    field_name = "title"
    skip_article = False  # True indexes الكتاب under ك


class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "isbn")
    list_filter = (TitleLetterFilter,)
```

- Every bucket is always listed, including letters with a count of zero, so a
  bookmarked letter link keeps working. Counts are computed against the admin's
  base queryset in one aggregate query.
- Selecting a letter filters in the database with `istartswith` on the folded
  forms of that letter: `ا` matches `ا أ إ آ ٱ`, `ه` matches `ه ة`, `ي` matches
  `ي ى ئ`. No raw SQL is used.
- Latin gathers `A`–`Z` case-insensitively. Other gathers digits, punctuation,
  other scripts, empty names and `NULL` related values.
- `field_name` may traverse relations, such as `category__name`; rows are then
  deduplicated. The filter title defaults to the field's verbose name and the
  query parameter to `<field>__letter`.
- Matching is on the stored leading characters: a name that begins with
  tashkeel or tatweel before its first letter falls into Other.

## Changelist ordering

`ArabicOrderingAdminMixin` orders the changelist by `arabic_sort_key` on the
fields you list, in either direction:

```python
from django.contrib import admin

from django_rtl_admin import ArabicOrderingAdminMixin

from .models import Book


class BookAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
    arabic_ordering_fields = ("title",)
    list_display = ("title", "isbn")
```

The configured fields replace the admin's default ordering. Clicking a column
header sorts by that column: a configured field keeps the collation, any other
column sorts normally. The strategy is chosen per request:

| Backend | Strategy |
| --- | --- |
| PostgreSQL with ICU | `ORDER BY … COLLATE "ar-x-icu"` through Django's `Collate`, detected at runtime with a probe query. The collation must already exist on the server; the package never creates it. |
| Anything else, up to 2000 rows | The filtered rows are sorted in Python by `arabic_sort_key`, then paginated. The limit is `ARABIC_ORDERING_ROW_LIMIT`; override it per admin with `arabic_ordering_row_limit`. |
| Anything else, above the limit | The default ordering is kept and one admin warning explains why. Narrow the filters, raise the limit, or move to PostgreSQL with ICU. |

The Python fallback applies when the collation owns the whole sort; a
multi-column click that mixes configured and other columns stays in the
database. `RTL_ADMIN["ARABIC_ORDERING"] = False` disables the mixin, and an
empty `arabic_ordering_fields` leaves the stock changelist untouched. The ICU
collation follows CLDR Arabic tailoring, which is close to — but not identical
with — the Python key's fixed tie-breaks.

## System check

[System check `rtl_admin.E013`](system-checks.md#rtl_admine013-arabic-collation-on-a-non-text-field)
reports `arabic_ordering_fields` or `ArabicLetterListFilter.field_name` entries
that name a missing field or end at a non-text field. See the
[Python API](api.md#arabic-collation) for the full signatures.
