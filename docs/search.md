---
title: Normalized Arabic search | django-rtl-admin
description: Match substrings, prefixes, or whole values in selected Arabic text fields after normalization. Index substring searches on PostgreSQL or store a search key.
---

# Normalized Arabic search

A reader looking for `مكتبه 12` can find a title stored as `مَكْتَبَة ١٢`.
`ArabicSearchMixin` normalizes the term and the selected columns **for comparison
only**; the reader still sees the original title. No migration is needed to start.

## Choose the admin fields

```python
from django.contrib import admin

from django_rtl_admin import ArabicSearchMixin

from .models import Book


@admin.register(Book)
class BookAdmin(ArabicSearchMixin, admin.ModelAdmin):
    arabic_search_fields = ("title", "^author", "=publisher__name")
    search_fields = ("isbn",)
```

Put the mixin before `admin.ModelAdmin`. Each entry in `arabic_search_fields`
chooses how to compare the normalized term with the normalized field:

| Entry | Lookup | Example |
| --- | --- | --- |
| `title` | `icontains`: anywhere in the text | `مكتبه` matches `دليل مَكْتَبَة المدينة`. |
| `^author` | `istartswith`: at the start of the field | `احمد` matches `أحمد شوقي`, not `محمد أحمد`. |
| `=publisher__name` | `iexact`: the whole field | `النهضه` matches `النَّهْضَة`, not `دار النهضة`. |

Use a list or tuple of paths, even for one field: `("^author",)`, not `"^author"`.
Use `__` to follow a relation, as in `publisher__name`. The path must end in a
text field; lookup suffixes such as `__icontains` and the `@` full-text prefix
are not supported. [System check `rtl_admin.E005`](system-checks.md#arabic-search-field-check)
reports invalid entries.

The Arabic fields alone enable the search box. Add `search_fields` for other
fields such as `isbn`. Repeating `publisher__name` there, with or without an
admin prefix, does not loosen the normalized exact match. Explicit lookup
suffixes in ordinary `search_fields` (such as `publisher__name__icontains`)
are left to Django and can still match independently.

As in stock admin search, each word must match at least one field; quote a
phrase to keep it together. An empty search leaves the list unfiltered. A
nonempty term made only of removable marks (such as `َ`) cannot match a
normalized field. Ordinary fields can still match the original term.

This is separate from the [regular-expression search on `BidiSafeAdminMixin`](admin-mixin.md#arabic-search-folding).
Choose the normalized lookup when you want control over which fields are folded
or want to index the expression; `BidiSafeAdminMixin` is not required. Combining
search mixins can add matches: if you use `BidiSafeAdminMixin` for display but
don't want its regex matches, set `bidi_fold_search = False` on that admin.

## What counts as a match?

`normalize_arabic()` builds a text key in Python. When letters are written in
decomposed form, the combining maddah, hamza above and hamza below
(U+0653–U+0655) are removed if **either** `fold_hamza` or `strip_tashkeel` is
`True`. Set both to `False` to keep those marks. Other harakat stay in the key
whenever `strip_tashkeel=False`.

| Option and default | Effect |
| --- | --- |
| `fold_hamza=True` | `آ`, `أ`, `إ`, `ٱ` become `ا`; `ؤ` becomes `و` and `ئ` becomes `ي`. Standalone `ء` stays `ء`. |
| `fold_ta_marbuta=True` | `ة` becomes `ه`. |
| `fold_alef_maqsura=True` | `ى` becomes `ي`. |
| `strip_tashkeel=True` | Remove tashkeel U+064B–U+065F and superscript alef U+0670. |
| `strip_tatweel=True` | Remove tatweel `ـ` (U+0640). |
| `digits="ascii"` | Convert Arabic-Indic `٠١٢٣٤٥٦٧٨٩` and Persian `۰۱۲۳۴۵۶۷۸۹` digits to ASCII `0123456789`. `digits="keep"` preserves the digits; other modes raise `ValueError`. |

`None` returns `""`. The helper preserves other characters, including Latin
case, punctuation, and spaces. Normalizing an already normalized key does not
change it.

```python
from django_rtl_admin import normalize_arabic

assert normalize_arabic("قِـرَاءَة ١۲") == "قراءه 12"
assert normalize_arabic("قِـرَاءَة ١۲", digits="keep") == "قراءه ١۲"
assert normalize_arabic("مُدَرِّس", strip_tashkeel=False) == "مُدَرِّس"
assert normalize_arabic("مُو\u0654من", strip_tashkeel=False) == "مُومن"
assert normalize_arabic("مُو\u0654من", strip_tashkeel=False, fold_hamza=False) == "مُو\u0654من"
```

These substitutions are useful for finding records, not for determining that
two names or identifiers belong to the same person. Keep the original spelling.
The mixin and `arabic_search_expression()` use the default rules. If you need a
different rule, such as keeping `ة` distinct from `ه`, use a [shadow column](#store-a-normalized-shadow-column-instead)
and pass `fold_ta_marbuta=False` when normalizing both the title and the term.

## How the database computes the key { #database-expression }

On PostgreSQL and SQLite 3.46 or newer, `arabic_search_expression()` applies the
rules with nested SQL `REPLACE` calls. On SQLite before 3.46, a deeply nested
expression can exceed the parser's stack limit. There, a deterministic Python
function registered on the Django connection handles digits and marks; the
remaining rules still use nested `REPLACE`. Run queries that use this expression
through Django on older SQLite: a separate `sqlite3` connection does not inherit
the registered function. On both databases, a `NULL` column produces SQL `NULL`,
not the empty string that `normalize_arabic(None)` returns in Python.

## Index the expression on PostgreSQL

For an occasional search, computing the key in the query may be enough. Without
a matching index, the database must apply the substitutions to candidate rows
before testing the substring. An ordinary B-tree on `title` does not index the
normalized expression, and is not
a general index for a leading-wildcard pattern (`%term%`). For frequent
substring searches, try a functional GIN index with PostgreSQL's `pg_trgm`.
Django's PostgreSQL `icontains` lookup uses `UPPER` on the left: include `Upper`
in the index, not just `arabic_search_expression("title")`.

Add `"django.contrib.postgres"` to `INSTALLED_APPS` before creating this index.
Its `PostgresConfig.ready()` registers `OpClass` as an index expression wrapper;
importing `OpClass` alone does not register it. The database also needs the
`pg_trgm` extension, enabled by the migration below.

```python
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models.functions import Upper

from django_rtl_admin import arabic_search_expression


class Book(models.Model):
    title = models.CharField(max_length=250)

    class Meta:
        indexes = [
            GinIndex(
                OpClass(Upper(arabic_search_expression("title")), name="gin_trgm_ops"),
                name="book_title_ar_trgm",
            ),
        ]
```

Generate the index migration from `Meta.indexes`. Enable `pg_trgm` **before**
the index is created: for example, make the index migration depend on this
extension migration (replace `library` and the dependency with your app and
previous migration). The database role must be allowed to install the extension,
or an administrator must install it first.

```python
from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("library", "0001_initial")]
    operations = [TrigramExtension()]
```

Index a **local** field: for `publisher__name`, the corresponding index belongs
on `Publisher.name`, not on a join in `Book.Meta.indexes`. Check the query plan
on representative data:

```python
from django_rtl_admin import arabic_search_expression, normalize_arabic

books = Book.objects.alias(title_key=arabic_search_expression("title"))
matches = books.filter(title_key__icontains=normalize_arabic("مَكْتَبَة"))
print(matches.explain())
```

`QuerySet.explain()` runs `EXPLAIN`; look for the index name in the plan. The
planner may prefer a sequential scan on a small table, for a common term, or
when a short term supplies too few trigrams. A matching index is not a promise
of an index scan. Weigh read savings against index build time, disk space, and
extra work on inserts and title updates. This index recipe is PostgreSQL-only.

## Store a normalized shadow column instead

For a read-heavy table you can compute the key **at write time**. Add a second
field for searching and keep `title` for display. The save hook below updates
both columns on a full save or `save(update_fields=["title"])`. It leaves the
key alone on unrelated partial saves, even if the in-memory title has changed.

```python
from django.db import models

from django_rtl_admin import normalize_arabic


class Book(models.Model):
    title = models.CharField(max_length=250)
    title_search = models.CharField(max_length=250, editable=False)

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None):
        if update_fields is not None:
            update_fields = set(update_fields)
            if "title" in update_fields:
                update_fields.add("title_search")
            else:
                update_fields.discard("title_search")
        if update_fields is None or "title" in update_fields:
            self.title_search = normalize_arabic(self.title)
        return super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )
```

Backfill existing rows in a data migration before switching searches to the
new column. `QuerySet.update()`, `bulk_update()`, `bulk_create()`, and raw SQL
bypass `save()`. For `update()`, supply the new title and its normalized value in
the **same** update. For bulk writes, set each object's key before writing and
include both columns in `bulk_update()`:

```python
for book in changed_books:
    book.title_search = normalize_arabic(book.title)
Book.objects.bulk_update(changed_books, ["title", "title_search"])
```

Use the same normalization options for the backfill, **every writer**, and the
query term; rebuild stored keys if the rules change. Search the stored key
directly, without `arabic_search_expression()` or nested `Replace` calls:

```python
term = normalize_arabic("مَكْتَبَة ۱۲")
matches = Book.objects.filter(title_search__icontains=term) if term else Book.objects.none()
```

For a title-only admin, use ordinary `search_fields = ("title_search",)` and
pass the normalized term to Django. Do **not** put the shadow field in
`arabic_search_fields`: that would normalize the column again.

```python
class BookAdmin(admin.ModelAdmin):
    search_fields = ("title_search",)

    def get_search_results(self, request, queryset, search_term):
        term = normalize_arabic(search_term)
        if search_term and not term:
            return queryset.none(), False
        return super().get_search_results(request, queryset, term)
```

Storing the key avoids per-row substitutions but does not by itself index
substring matches. If needed on PostgreSQL, use the same trigram recipe with
`Upper("title_search")` as the indexed expression.
