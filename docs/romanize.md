---
title: Arabic name romanization | django-rtl-admin
description: Transliterate Arabic personal names to Latin script using ICAO Doc 9303 MRZ rules or a readable mixed-case UI form, with a template filter, ModelAdmin mixin, and system check.
---

# Arabic name romanization

Bilingual admin interfaces often need a consistent Latin spelling alongside an
Arabic personal name — for passport exports, aviation records, banking feeds,
or mixed-script tables. `django_rtl_admin.romanize` provides pure-Python
transliteration with no external dependencies, a `|romanize` template filter,
and `RomanizedNameMixin` for `ModelAdmin`.

## Schemes

`romanize_arabic(text, *, scheme="icao")` supports two documented schemes:

| Scheme | Target use | Case & characters | Definite article `ال` |
| --- | --- | --- | --- |
| `"icao"` | Machine-readable passports (MRTD / MRZ) | Uppercase ASCII `A`–`Z` with `X`-escapes, no diacritics | `AL`, no hyphen, no sun-letter assimilation |
| `"simple"` | Admin columns and UI display | Readable mixed-case ASCII, no `X`-escapes or diacritics | Hyphenated `al-` with sun-letter assimilation |

In both schemes:

- Arabic presentation forms (`U+FB50`–`U+FDFF` and `U+FE70`–`U+FEFC`, including
  the Allah ligature `U+FDF2`, lam-alef ligatures `U+FEF5`–`U+FEFC`, and shaped
  letters) are folded to their base Arabic letters before transliteration via
  NFKC on those ranges only (non-Arabic compatibility characters are untouched).
- Tanween (`ً ٌ ٍ`), sukun (`ْ`), superscript alef (`ٰ`), and tatweel (`ـ`) are
  removed. Short-vowel harakat (`َ ُ ِ`) are removed in `"icao"` and rendered
  when written in `"simple"`.
- Arabic-Indic (`٠`–`٩`) and Extended Arabic-Indic (`۰`–`۹`) digits are
  converted to ASCII `0`–`9`.
- Non-Arabic characters, Latin text, punctuation, and ASCII digits pass through
  unchanged.
- `None` and `""` return `""`.
- Unknown scheme names raise `ValueError`.

### ICAO Doc 9303 (`icao`) { #icao-scheme }

The `"icao"` scheme implements the Standard Arabic transliteration table from
ICAO Doc 9303 Part 3 (8th Edition, 2021, Appendix B, Section B.5.4). `X` is
used as an escape prefix so every Arabic letter maps deterministically to
uppercase `A`–`Z`:

| Arabic | ICAO | Arabic | ICAO | Arabic | ICAO |
| --- | --- | --- | --- | --- | --- |
| `ء` | `XE` | `د` | `D` | `ق` | `Q` |
| `آ` | `XAA` | `ذ` | `XDH` | `ك` | `K` |
| `أ` | `XAE` | `ر` | `R` | `ل` | `L` |
| `ؤ` | `U` | `ز` | `Z` | `م` | `M` |
| `إ` | `I` | `س` | `S` | `ن` | `N` |
| `ئ` | `XI` | `ش` | `XSH` | `ه` | `H` |
| `ا` | `A` | `ص` | `XSS` | `و` | `W` |
| `ب` | `B` | `ض` | `XDZ` | `ى` | `XAY` |
| `ة` | `XAH` / `XTA` | `ط` | `XTT` | `ي` | `Y` |
| `ت` | `T` | `ظ` | `XZZ` | `ٱ` | `XXA` |
| `ث` | `XTH` | `ع` | `E` | `ڤ` | `V` |
| `ج` | `J` | `غ` | `G` | `ڥ` | `XF` |
| `ح` | `XH` | `ف` | `F` | `ـ` | *(omitted)* |
| `خ` | `XKH` | | | | |

Special ICAO rules:

- **Teh marbuta (`ة`)**: `XAH` at the end of a word or name component
  (`فاطمة` → `FAXTTMXAH`) and `XTA` when followed immediately by another Arabic
  letter (`فاطمةالزهراء` → `FAXTTMXTAALZHRAXE`).
- **Shadda (`ّ`)**: repeats the preceding letter's full transliterated sequence
  (`عبّاس` → `EBBAS`, `فضّة` → `FXDZXDZXAH`, `فوزيّ` → `FWZYY`), independent of
  combining order with short vowels. On a second consecutive `ل` (such as
  `اللّه`), shadda does not triple `L` (`اللّه` → `ALLH`).
- **Definite article (`ال`)**: per Doc 9303 § B.5.3, `ال` is always rendered as
  `AL` without hyphens or sun-letter assimilation (`الرازي` → `ALRAZY`,
  `الشافعي` → `ALXSHAFEY`).

### Readable UI form (`simple`) { #simple-scheme }

The `"simple"` scheme produces consistent, readable mixed-case ASCII without
`X`-escapes or diacritics. It never guesses unwritten short vowels with a name
dictionary; every output follows the rules below:

- **Base mapping**: `ا آ أ ٱ` → `a`, `إ ئ` → `i`, `ؤ` → `u`,
  `ب` → `b`, `ت ط` → `t`, `ث` → `th`, `ج` → `j`, `ح ه` → `h`, `خ` → `kh`,
  `د ض` → `d`, `ذ` → `dh`, `ر` → `r`, `ز ظ` → `z`, `س ص` → `s`, `ش` → `sh`,
  `ع` → `a`, `غ` → `gh`, `ف ڥ` → `f`, `ق` → `q`, `ك` → `k`, `ل` → `l`,
  `م` → `m`, `ن` → `n`, `ى` → `a`, `ڤ` → `v`.
- **Written short vowels (`َ ُ ِ`)**: when fatha (`َ`), damma (`ُ`), or kasra
  (`ِ`) is explicitly written in the input, it inserts `a`, `u`, or `i` after
  the consonant (without duplicating a matching long vowel that immediately
  follows): `مُحَمَّد` → `Muhammad`, `عُمَر` → `Umar`, `فَاطِمَة` → `Fatima`,
  `خَالِد` → `Khalid`, `يُوسُف` → `Yusuf`. When short vowels are not written,
  they are never guessed (`محمد` → `Mhmd`, `عمر` → `Amr`, `فاطمة` → `Fatma`).
- **Medial hamza (`ء أ إ ؤ ئ`)**: inside a word, hamza is rendered as an
  apostrophe `'` (`فُؤَاد` → `Fu'ad`, `مَأْمُون` → `Ma'mun`, `وَائِل` →
  `Wa'il`, `بَرَاءَة` → `Bara'a`, `بِئْر` → `Bi'r`). At the start or end of a
  word, no apostrophe is emitted (`أحمد` → `Ahmd`, `إبراهيم` → `Ibrahim`,
  `أسماء` → `Asma`, `إسراء` → `Isra`).
- **Contextual `و` and `ي`**: `و` is `w` at word start, before a vowel letter
  (`ا ى ي و ة`), when carrying a written short vowel, or when doubled by shadda
  (`مروان` → `Mrwan`, `فوّاز` → `Fwwaz`, `قَوِيّ` → `Qawiyy`), and `u`
  otherwise (`محمود` → `Mhmud`, `نور` → `Nur`). `ي` is `y` at word start,
  before `ا ى و ة`, when carrying a written short vowel, or when doubled by
  shadda (`يوسف` → `Yusf`, `نادية` → `Nadya`, `ريّان` → `Ryyan`), and `i`
  otherwise (`إبراهيم` → `Ibrahim`, `علي` → `Ali`).
- **Teh marbuta (`ة`)**: `a` at word end (`فاطمة` → `Fatma`) and `t` inside a
  word.
- **Shadda (`ّ`)**: doubles the preceding letter's transliteration
  (`عبّاس` → `Abbas`, `بشّار` → `Bshshar`).
- **Definite article `ال` and sun letters**: words starting with `ال` (length
  ≥ 4) are hyphenated. Before the 14 sun letters (`ت ث د ذ ر ز س ش ص ض ط ظ ل ن`),
  `ل` assimilates to the sun letter (`الرازي` → `Ar-Razi`, `الشافعي` →
  `Ash-Shafai`, `عبد الرحمن` → `Abd ar-Rhmn`), and an assimilation shadda on
  that sun letter is not doubled a second time (`عَبْدُ الرَّحْمَن` →
  `Abdu ar-Rahman`). Before moon letters, `ال` stays `al-` (`عبد العزيز` →
  `Abd al-Aziz`). The article is capitalized at the start of a line and
  lowercase mid-line.
- **Special word `الله`**: `الله`, `اللّه`, and the Allah ligature `ﷲ`
  (`U+FDF2`) render as `Allah` (`عبد الله` → `Abd Allah`).

## Python API

```python
from django_rtl_admin import romanize_arabic

assert romanize_arabic("فاطمة الزهراء") == "FAXTTMXAH ALZHRAXE"
assert romanize_arabic("فاطمة الزهراء", scheme="simple") == "Fatma az-Zhra"
assert romanize_arabic("مُحَمَّد", scheme="simple") == "Muhammad"
assert romanize_arabic("فُؤَاد", scheme="simple") == "Fu'ad"
assert romanize_arabic("عبد الرحمن", scheme="simple") == "Abd ar-Rhmn"
assert romanize_arabic("شارع ١٥ مايو ٢٠٢٦", scheme="simple") == "Shara 15 Mayu 2026"
assert romanize_arabic("Dr. محمد Ali", scheme="icao") == "Dr. MXHMD Ali"
```

## Template filter

Load `rtl_admin` and apply `|romanize` with an optional scheme argument
(`"icao"` by default, or `"simple"`):

```django
{% load rtl_admin %}
{{ person.name_ar|romanize }}
{{ person.name_ar|romanize:"simple" }}
```

`None` and empty strings render empty. Unknown scheme names fall back to the
original value unchanged. Normal Django auto-escaping remains active.

## Admin mixin

Mix `RomanizedNameMixin` into a `ModelAdmin` and declare `romanized_fields` to
add a read-only computed column labeled `<field> (Latin)` for each listed field
in both the changelist (`list_display`) and the change form
(`readonly_fields`):

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, RomanizedNameMixin

from .models import Person


@admin.register(Person)
class PersonAdmin(RomanizedNameMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("name_ar",)
    romanized_fields = ("name_ar",)
    romanize_scheme = "simple"  # defaults to "icao"
```

Each computed column is backed by a real column function (and real class method
when the `ModelAdmin` does not already define `<field>_romanized`), so Django's
`admin.E108` / `admin.E035` checks, IDE tooling, and user-defined overrides all
work cleanly. Each computed column sorts by the underlying model field
(`admin_order_field`).

## System check

`django_rtl_admin` registers a system check (`rtl_admin.E002`) that validates
every registered `ModelAdmin` declaring `romanized_fields` or
`romanize_scheme`. Unsupported `romanize_scheme` values (anything other than
`"icao"` or `"simple"`), unknown field names, non-concrete relations,
non-string entries, and non-sequence values (such as a bare string) are
reported by `python manage.py check`. See
[System checks](system-checks.md#rtl_admine002-invalid-romanized_fields) for
details.
