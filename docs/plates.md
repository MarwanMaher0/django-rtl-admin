---
title: Vehicle plates | django-rtl-admin
description: Normalize, store, search and display Saudi (SA) and Egyptian (EG) vehicle registration plates across Arabic and Latin letters and local digits.
---

# Vehicle plates { #vehicle-plates }

Users type the same vehicle registration plate in many different ways: Arabic or
Latin letters, ASCII, Arabic-Indic (`٠–٩`) or Persian (`۰–۹`) digits, letters
before or after digits, arbitrary spaces or dashes, tatweel (`هـ`), or
copy-pasted Unicode bidi control characters. Plain `CharField` storage treats
every variant as a distinct value, so admin search and database lookups miss
matches.

`django_rtl_admin.plates` normalizes Saudi Arabia (`SA`) and Egypt (`EG`)
plates in pure Python with no extra runtime dependencies and no raw SQL.

## Normalize and format plates { #normalize-and-format }

`normalize_plate(value, *, country="SA")` parses a raw plate string and returns
a frozen `Plate(country, letters, latin_letters, digits, display)` dataclass.
Invalid input or an unsupported country raises `ValueError` with a clear
message.

```python
from django_rtl_admin import format_plate, normalize_plate

plate = normalize_plate("1234-abj", country="SA")
assert plate.country == "SA"
assert plate.letters == "ابح"
assert plate.latin_letters == "ABJ"
assert plate.digits == "1234"
assert plate.display == "ا ب ح 1234"

assert normalize_plate("أ ب ح ١٢٣٤", country="SA") == plate
assert format_plate("1234-abj", country="SA", style="arabic") == "ا ب ح 1234"
assert format_plate("ابح ١٢٣٤", country="SA", style="latin") == "ABJ 1234"
assert format_plate("1234-abj", country="SA", style="both") == "ا ب ح 1234 / ABJ 1234"

eg = normalize_plate("١٢٣ أ ب ج", country="EG")
assert eg.display == "أ ب ج 123"
assert format_plate(eg, country="EG", style="both") == "أ ب ج 123 / ABG 123"
```

Normalization rules:

- Strips Unicode `Bidi_Control` characters (`strip_isolates`), whitespace,
  Unicode dashes (category `Pd` and minus sign `−`, U+2212), and tatweel
  (`ـ`, U+0640, so `هـ` folds to `ه`).
- Converts Arabic-Indic (`٠–٩`) and Persian (`۰–۹`) digits to ASCII `0`–`9`.
- Accepts letters before digits or digits before letters, as long as letters
  and digits form two separate contiguous groups (interleaved values such as
  `ا 1 ب 2` are rejected).
- Requires 1 to 3 letters and 1 to 4 digits.
- Rejects mixing Arabic and Latin letters in a single plate, and rejects any
  letter outside the issuing country's 17-letter set.

## Official letter tables and sources { #letter-tables }

### Saudi Arabia (`SA`) { #saudi-letter-table }

Saudi vehicle registration plates use a fixed 17-letter Arabic set with a
one-to-one official Latin equivalent printed on the plate. Variant forms of
alef (`أ`, `إ`, `آ`, `ٱ`) fold to `ا`, and dotted yeh (`ي`, `ی`) folds to `ى`.

Source: General Department of Traffic (Ministry of Interior, Saudi Arabia),
documented in
[Vehicle registration plates of Saudi Arabia](https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Saudi_Arabia).

| Arabic | Latin | Arabic | Latin | Arabic | Latin |
| --- | --- | --- | --- | --- | --- |
| `ا` | `A` | `ص` | `X` | `م` | `Z` |
| `ب` | `B` | `ط` | `T` | `ن` | `N` |
| `ح` | `J` | `ع` | `E` | `ه` | `H` |
| `د` | `D` | `ق` | `G` | `و` | `U` |
| `ر` | `R` | `ك` | `K` | `ى` | `V` |
| `س` | `S` | `ل` | `L` | | |

### Egypt (`EG`) { #egypt-letter-table }

Egyptian vehicle registration plates under the 2008 plate system use a
documented 17-letter Arabic set chosen to avoid visually similar dot patterns,
with a one-to-one Latin mapping. Variant forms of alef (`ا`, `إ`, `آ`, `ٱ`)
fold to `أ`, and dotless yeh (`ى`, `ی`) folds to `ي`.

Source: General Traffic Department (Ministry of Interior, Egypt; 2008 plate
system), documented in
[Vehicle registration plates of Egypt](https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Egypt).

| Arabic | Latin | Arabic | Latin | Arabic | Latin |
| --- | --- | --- | --- | --- | --- |
| `أ` | `A` | `ص` | `C` | `م` | `M` |
| `ب` | `B` | `ط` | `T` | `ن` | `N` |
| `ج` | `G` | `ع` | `E` | `ه` | `H` |
| `د` | `D` | `ف` | `F` | `و` | `W` |
| `ر` | `R` | `ق` | `K` | `ي` | `Y` |
| `س` | `S` | `ل` | `L` | | |

## Model and form fields { #model-and-form-fields }

`PlateField` subclasses `models.CharField` (default `max_length=16`,
`country="SA"`). It stores one canonical Arabic form (`"ا ب ح 1234"` for `SA`,
`"أ ب ج 1234"` for `EG`) and normalizes lookup values so exact, `iexact`,
`in`, `contains` and `icontains` queries match whether the user types Arabic
or Latin letters, local digits, or compact/reordered forms.

```python
from django.db import models

from django_rtl_admin import PlateField


class Vehicle(models.Model):
    plate = PlateField(country="SA")
    egypt_plate = PlateField(country="EG", blank=True)


# Any accepted spelling saves as "ا ب ح 1234" and matches lookups:
Vehicle.objects.filter(plate="ABJ 1234")
Vehicle.objects.filter(plate="ابح ١٢٣٤")
Vehicle.objects.filter(plate__icontains="abj")
```

`PlateFormField(country="SA")` is used automatically by `PlateField.formfield()`
and can also be declared directly on a Django `Form` or `ModelForm`. It sets
`dir="auto"` and `autocomplete="off"`, omits HTML `maxlength` so spaced or
bidi-wrapped pastes are never cut off, and reports translated validation errors
across all six shipped locales.

Run `python manage.py check` to catch an unsupported country on a model field:
[`rtl_admin.E006`](system-checks.md#rtl_admine006-invalid-plate-country)
reports any `PlateField` whose `country` is not `"SA"` or `"EG"`.

## Template filter `|plate` { #template-filter }

Load `rtl_admin` and apply `|plate` to render a bidi-safe `<span>` with `dir`
and `lang` attributes so plate letters and digits do not reorder inside RTL or
bilingual pages:

```django
{% load rtl_admin %}
{{ vehicle.plate|plate }}
{{ vehicle.plate|plate:"latin" }}
{{ vehicle.plate|plate:"SA,both" }}
{{ vehicle.egypt_plate|plate:"EG,both" }}
```

- Arabic output renders `<span class="rtl-admin-plate" dir="rtl" lang="ar">ا ب ح 1234</span>`.
- Latin output renders `<span class="rtl-admin-plate" dir="ltr" lang="en">ABJ 1234</span>`.
- `"both"` wraps each script in its own `dir` and `lang` span.
- `None` and blank strings render empty. Unrecognized text is wrapped in a
  bidi-safe `<span class="rtl-admin-plate" dir="auto">`, escaped when
  autoescaping is enabled and left unescaped inside `{% autoescape off %}`.
