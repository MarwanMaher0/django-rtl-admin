---
title: Finding possible duplicate names | django-rtl-admin
description: Review possible duplicate records across Arabic and Latin name fields with a read-only Django admin action or a bounded QuerySet scan.
---

# Finding possible duplicate names { #duplicate-finder }

A customer may appear as `مُحَمَّد` in one record and `Mohammed` in another.
The duplicate finder compares Arabic and Latin spellings to suggest records
for review. It does not merge, delete, or update records, and it needs no new
dependencies or migrations.

## Enable the admin action { #admin-action }

Add `DuplicateFinderAdminMixin` before `admin.ModelAdmin` and name the fields to
compare. This example assumes `Customer` has two text fields, `name` and `name_ar`:

```python
from django.contrib import admin

from django_rtl_admin import DuplicateFinderAdminMixin

from .models import Customer


@admin.register(Customer)
class CustomerAdmin(DuplicateFinderAdminMixin, admin.ModelAdmin):
    duplicate_fields = ("name", "name_ar")
    duplicate_threshold = 0.85
    duplicate_limit = 500
```

Use a sequence of field names, such as `("name",)` for one field, not the string
`"name"` on its own. Each name must refer directly to a `CharField`, a `TextField`,
or one of their subclasses on the model. Relationships, lookups such as
`customer__name`, and properties are not supported. The Django system check
`rtl_admin.E009` reports an invalid `duplicate_fields` configuration.

In the changelist, narrow the results with search or filters, then tick the
rows to compare. If needed, use Django's **Select all** to include rows on other
pages of the filtered list. Run **Find possible duplicates** to open a read-only
results page with similarity scores and links to the matching records. The
action requires change permission for the model. It also checks change
permission for each record, after applying the row limit, so the report may
compare fewer records than the limit. The admin scans at most 500 rows per run,
even if `duplicate_limit` is higher. Lower the limit or narrow the changelist
for smaller reviews. Rows outside the selection or scan limit are not compared.

## How matching works { #how-matching-works }

1. Each configured name field is converted to a comparison key. A non-empty key
   is an alias for the row: `name` on one row can match `name_ar` on another.
2. Keys are compared only within a block. To select a block, fold a leading
   `kh`, `sh`, `th`, `dh`, or `gh` to `k`, `s`, `t`, `d`, or `g`, then take the
   first two characters (or the whole result if shorter). This lets `Khaled`
   and `Kaled` be compared.
   The score is `1 - edit_distance / max_key_length`, using Levenshtein distance
   in which dropping a marker `i` costs `0.5`, so `كريم` and `Karim` (keys `krim`
   and `krm`) score `0.88`. When two keys differ by `kh`/`k`, `sh`/`s`, `th`/`t`,
   `dh`/`d` or `gh`/`g`, the score of the folded keys times `0.95` is used if it
   is higher, so `Khaled` and `Kaled` score `0.95`. A score exactly equal to the
   threshold qualifies. The default is `0.85`. `عمرو` (Amr, with its silent waw)
   keeps its own key `amrw`, so it does not match `عمر` (Omar).
3. Qualifying pairs link records into groups. If A links to B and B links to C,
   all three appear together even if A and C do not qualify as a pair. The score
   beside a record is its strongest direct link, not a score for the group.

`name_key()` uses Unicode compatibility normalization, removes combining marks
and tatweel, and folds variants of Arabic alef, hamza, ta marbuta and yeh. It uses
[the simple romanization scheme](romanize.md#simple-scheme), ignores common
standalone name particles such as `ibn`/`bin`/`ben`, `bint`, and `abu`/`abou` and
their Arabic equivalents, and strips the definite article, including assimilated
Latin forms such as `ar-`. It treats joined and spaced `Abd` compounds alike.
It keeps initial `y` and `w` as consonants and uses `a` to mark other vowel
onsets. Within each word, it preserves front-vowel spellings such as `ai`, `ay`,
`ei`, `ee`, and `ii` (or a single `i` if it is the only medial vowel run) as `i`.
It preserves `o`, `u`, or `w` as `u` in the final syllable after at least three
consonant letters. Other vowel runs are dropped, including final `i` or `y`
after a vowel. Repeated sounds are folded and weak final `h` is dropped.

For example, `Ali`, `Aly`, and `علي` share `al`. `Mohamed`, `Muhammad`,
`Mohammed`, and `محمّد` share `mhmd`, while `Mahmoud` and `محمود` have `mhmud`
and score `0.80` against those spellings. `Ahmed` (`أحمد`) vs. `Hamed` (`حامد`)
and `Said` (`سعيد`) vs. `Saad` (`سعد`) also score below the default threshold.
`Youssef`/`Yusuf`/`Yousef` (`يوسف`), `Hussein`/`Hossein` (`حسين`), and
`Abdulrahman`/`Abd al-Rahman` (`عبد الرحمن`) still match exactly within each name.

These keys deliberately lose spelling information. Even a score of `1.0` means
only that the keys match, not that the records identify the same person. The
prefix rule also means a difference at the start of a key can hide a possible
match. Lowering the threshold can find more matches within a block, but can
also bring in unrelated names. Review the original names and other trusted
record details before deciding what to do. Do not use the keys as identifiers,
uniqueness constraints, or legal transcriptions.

## Scan a queryset in Python { #python-queryset }

Use `find_duplicates()` with a queryset of model instances if you do not need
the admin. You control which records the queryset includes; the helper does
not enforce admin permissions. It slices the queryset in SQL before reading
rows with `iterator()`. Groups appear in order of their first scanned row, and
matches within each group are also in scan order, not sorted by score. If the
queryset has no ordering and has not already been sliced, the scan orders by
`pk`. If you slice the queryset yourself, set its order before slicing. For
repeatable scans when names tie, include `pk` as a final ordering field. Keep
scans small: identical keys are indexed once per block, but a block with many
**distinct** keys sharing a prefix can still require many pairwise comparisons.

```python
from django_rtl_admin import find_duplicates

from .models import Customer

customers = Customer.objects.order_by("name", "pk")
for group in find_duplicates(customers, ("name", "name_ar"), threshold=0.85, limit=100):
    for match in group.matches:
        print(match.obj.pk, match.score)
```

See the [Python API](api.md#duplicate-finder) for return types and for comparing
individual names without querying the database.
