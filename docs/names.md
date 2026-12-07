---
title: Arabic personal names | django-rtl-admin
description: Split a full Arabic name into kunya, given, father, grandfather and family parts without guessing, render it in five styles from full to short, transliterate it to Latin, store it with ArabicNameField and a read-only parts widget, search and list it in the admin, and check arabic_name_fields with rtl_admin.E014.
---

# Arabic personal names { #names }

An application form, a letter and a government record all keep a person's
name in one string, while the paperwork behind them needs the parts: the
given name, the father, the grandfather, the family name with its `ال` or
`Al` prefix, the `أبو` / `Umm` kunya, a laqab such as `عبد الله` or
`صلاح الدين`, and a nisba such as `المصري`. `django_rtl_admin.names`
parses one string into those parts in pure Python — no new dependency and no
raw SQL — and it never guesses: every part it cannot assign stays in `raw`
and flags the result through `ambiguous`.

## Parsing rules { #parsing-rules }

| Part | Taken from | Example |
| --- | --- | --- |
| `kunya` | The kunya: `أبو` / `ابو` / `أم` / `ام` / `Abu` / `Umm` plus the name it introduces — a laqab compound such as `عبد الله` included — confirmed only when at least two elements follow it | `أبو بكر` in `أبو بكر محمد بن علي الشمري`, `أبو عبد الله` in `أبو عبد الله محمد بن علي` |
| `given` | The given name: the first element, compounds kept whole | `محمد`, `عبد الله` in `عبد الله بن يوسف العمري`, `Abd Al Rahman` |
| `father` | The father's given name: the first `بن` / `ابن` / `إبن` / `بنت` / `bin` / `ibn` / `bint` link, or the second position without connectors | `علي` |
| `grandfather` | The grandfather's given name: the third element of a four-part name, or the second linked element of a chain | `أحمد` |
| `family` | The family name: the last element, or the first unlinked element of a chain, with its prefix attached | `الشمري`, `Al-Masri`, `آل فهد` |
| `prefix` | The written family prefix, also reported separately while `family` keeps it | `ال`, `Al-`, `آل` |

- Compound names stay one element: `أبو بكر` and `أم كلثوم` before a real
  name — a kunya that introduces a laqab keeps it, so `أبو عبد الله` is one
  unit and `Allah` is never a family name — `عبد الله` and `عبد الرحمن` in
  leading position, written with spaces as `Abd Al Rahman` just like the
  hyphenated form, and `نور الدين`, `صلاح الدين`, `زين العابدين`, `… الله`
  in trailing position.
- A definite article or `أبي` written as its own word glues to the name it
  introduces: `أحمد ال سعود` and `علي بن أبي طالب` keep `ال سعود` and
  `أبي طالب` whole instead of reading `ال` or `Abi` as a father's name.
- Connectors are matched through `normalize_arabic`, so hamza, tashkeel and
  tatweel spellings (`ابن`, `إبن`, `ابْن`, `بِنْت`) are recognized while
  the parts keep exactly the spelling that was written.
- A name with connectors reads its linked elements as the ancestry chain,
  and the first unlinked element after the given name is the family; without
  connectors the last element is the family and the ones in between fill
  father, then grandfather. A chain written out of order (`Shams al-Din
  Muhammad bin Ahmad`) keeps the written order in the parts and is flagged
  instead of being rearranged behind the user's back.
- More elements than the four core parts, a dangling connector, a kunya
  marker used inside the name (`سعد أبو عبد الله`), a token with no letters
  (digits, tatweel), a bare `ال` / `Al` / `أبي` with nothing left to glue
  to, or parts the requested style did not extract stay only in `raw` and
  set `ambiguous`.

```python
from django_rtl_admin import split_arabic_name

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert (name.given, name.father, name.grandfather) == ("محمد", "علي", "أحمد")
assert name.family == "الشمري" and name.prefix == "ال"
assert not name.ambiguous

compound = split_arabic_name("أم هند بنت سعيد الدوسري")
assert compound.given == "أم هند" and compound.father == "سعيد"
assert compound.family == "الدوسري" and not compound.ambiguous

glued = split_arabic_name("أحمد ال سعود")
assert glued.family == "ال سعود" and glued.prefix == "ال"

reordered = split_arabic_name("Shams al-Din Muhammad bin Ahmad")
assert reordered.ambiguous and reordered.raw == "Shams al-Din Muhammad bin Ahmad"

empty = split_arabic_name("   ")
assert empty.raw == "   " and not empty.given and not empty.ambiguous
```

## Rendering styles { #rendering-styles }

| Style | Parts | Joining |
| --- | --- | --- |
| `full` | kunya, given, father, grandfather, family | `بن` between the linked parts |
| `quad` | given, father, grandfather, family (الاسم الرباعي) | `بن` between the linked parts |
| `triple` | given, father, family (الاسم الثلاثي) | `بن` between given and father |
| `short` | given, family | a space |
| `formal-letter` | every part, for a form or letter template | a space |

A name written in Latin only is joined with `bin` instead of `بن`. An
ambiguous name renders as `raw` in every style except `short`, so no
renderer can silently drop a part.

```python
from django_rtl_admin import format_arabic_name, split_arabic_name

name = split_arabic_name("أبو بكر محمد بن علي الشمري")
assert format_arabic_name(name, "full") == "أبو بكر محمد بن علي الشمري"
assert format_arabic_name(name, "quad") == "محمد بن علي الشمري"
assert format_arabic_name(name, "triple") == "محمد بن علي الشمري"
assert format_arabic_name(name, "short") == "محمد الشمري"
assert format_arabic_name(name, "formal-letter") == "أبو بكر محمد علي الشمري"

latin = split_arabic_name("Ahmed ibn Ali Al-Fahad")
assert format_arabic_name(latin, "full") == "Ahmed bin Ali Al-Fahad"
assert format_arabic_name(latin, "short") == "Ahmed Al-Fahad"
```

## Python helpers { #python-helpers }

`split_arabic_name(text, *, style="quad")` returns the frozen `ArabicName`
dataclass (`given`, `father`, `grandfather`, `family`, `kunya`, `prefix`,
`raw`, `ambiguous`). The `style` argument is a budget for how many of the
four core parts the parse extracts: `short` takes two (given and family),
`triple` takes three, and `quad`, `full` and `formal-letter` take four. A
part the style does not extract stays in `raw` and flags the result, and
formatting a name back with `"full"` returns the same parts it was parsed
from. `STYLES` lists the five accepted style names and an unknown one
raises `ValueError`.

`transliterate_name(name, *, scheme="simple", style="full")` renders the
same parts in Latin through `romanize_arabic`, joining linked parts with
`bin`; an ambiguous name falls back to its romanized `raw` text.
`is_laqab(token)` and `is_nisba(token)` classify a compound or a family
name, and the parsed `ArabicName.laqab` / `ArabicName.nisba` properties
report them for the parts of one name.

```python
from django_rtl_admin import (
    format_arabic_name,
    is_laqab,
    is_nisba,
    split_arabic_name,
    transliterate_name,
)

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert transliterate_name(name) == "Mhmd bin Ali bin Ahmd Ash-Shmri"
assert transliterate_name(name, style="short") == "Mhmd Ash-Shmri"
assert transliterate_name(name, scheme="icao") == ("MXHMD bin ELY bin XAEXHMD ALXSHMRY")

assert is_laqab("عبد الرحمن") and is_laqab("صلاح الدين")
assert not is_laqab("محمد")
assert is_nisba("المصري") and is_nisba("Al-Shammari")
assert not is_nisba("الحسن")

short = split_arabic_name("محمد بن علي الشمري", style="short")
assert (short.given, short.family) == ("محمد", "الشمري")
assert short.ambiguous  # the father stayed in raw only

ambiguous = split_arabic_name("محمد بن")
assert ambiguous.ambiguous
assert format_arabic_name(ambiguous, "quad") == "محمد بن"
```

## Model field and form widget { #model-field-and-widget }

`ArabicNameField` is a `CharField`: the column and the stored value are
untouched, one text column holding whatever was entered. Each model instance
gains a read-only `<field>_parts` attribute returning the parsed
`ArabicName`, and the form widget renders those parts read-only under the
input as soon as the form comes back with a value. In the admin the widget
takes over Django's own text input and carries its `vTextField` styling over,
so the parts show up on every admin form that uses the field. They are
rendered server-side — readable without JavaScript — each label is
translated into the active language, the block carries `dir="rtl"`, and the
stylesheet `django_rtl_admin/css/name-parts.css` comes with the widget's
`Media`.

```python
from django.db import models

from django_rtl_admin import ArabicNameField


class Resident(models.Model):
    full_name = ArabicNameField(max_length=200)


resident = Resident.objects.create(full_name="محمد بن علي بن أحمد الشمري")
assert resident.full_name == "محمد بن علي بن أحمد الشمري"
assert resident.full_name_parts.given == "محمد"
assert resident.full_name_parts.grandfather == "أحمد"
assert resident.full_name_parts.family == "الشمري"
```

## Admin search and list column { #admin-search-and-list-column }

Set `arabic_name_fields` on an `ArabicNameAdminMixin` admin to the text
fields holding whole personal names. The mixin:

- merges each field into the normalized search of
  [ArabicSearchMixin](search.md), so a term is folded through
  `normalize_arabic` before it is matched — hamza, tashkeel, tatweel and
  digit spellings all find the stored string;
- appends a read-only `<field>_short` list column rendering the `short`
  style, with the header `full_name (short)` translated like every other
  column header.

```python
from django.contrib import admin

from django_rtl_admin import ArabicNameAdminMixin


class ResidentAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
    list_display = ("full_name", "city")
    search_fields = ("city",)
    arabic_name_fields = ("full_name",)
```

A `full_name_short` method you define yourself on the admin is kept instead
of the generated column.

## System check { #system-check }

`rtl_admin.E014` validates `arabic_name_fields` on every registered admin,
with messages written in English like the other admin checks:

| Message | Meaning |
| --- | --- |
| `arabic_name_fields must be a sequence of field names.` | The value is not a list or tuple — a bare string, for example. |
| `arabic_name_fields entry {name!r} names a missing field on {label}.` | The entry is not a string or names a field the model does not have. |
| `arabic_name_fields entry {name!r} is not a text field on {label}.` | The entry names a field that is not a `CharField` or `TextField`. |

See [System checks](system-checks.md#rtl_admine014-invalid-arabic_name_fields)
for the command line view, and
[Python API](api.md#arabic-personal-names) for the reference listing.