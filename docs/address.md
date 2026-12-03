---
title: Postal addresses | django-rtl-admin
description: Format postal addresses in the national line order of nine Arab countries, parse the Saudi National Address short address, and validate postal codes with bilingual labels and bidi-safe lines.
---

# Postal addresses { #postal-addresses }

Admin sites in the Arab region store and print postal addresses, and every
country orders the lines differently: Saudi Arabia's National Address puts the
district before the city and postal code, Morocco writes the postal code before
the city, and the UAE, Qatar and Bahrain have no postal-code system at all and
address mail to a P.O. Box. The `django_rtl_admin.address` module formats
addresses in each country's documented national order, parses the Saudi short
address (`RRRD2929`), and validates postal codes. It is pure Python: no new
runtime dependency and no network lookup. These are format checks, not
deliverability checks.

## Formatting addresses { #format-address }

`format_address(address, *, country, language=None)` returns a list of display
lines. `address` is a mapping; every part is optional and unknown keys are
ignored:

| Key | Meaning |
| --- | --- |
| `name` | Recipient line (person or company). |
| `short_address` | Saudi National Address short address; rendered for `SA` only. |
| `building` | Building number or name, joined with the street on one line. |
| `street` | Street name, in any script. |
| `district` | District, neighbourhood or area (`حي`, منطقة), written as entered. |
| `city` | City or locality. |
| `postal_code` | Postal code; written bare next to its city, labelled otherwise. |
| `po_box` | P.O. Box **number only** — the `P.O. Box` / `ص.ب` label is added for you. |

Missing parts never leave an empty line or a stray separator. Labels are
Arabic when `language` has the base subtag `ar` (`ar`, `ar-eg`, `AR_SA`…);
any other language — including other RTL languages such as Hebrew — selects
English. When `language` is omitted the active Django language decides. Digits
are displayed exactly as entered: Arabic-Indic digits are not rewritten.

Each line is passed through [`isolate_runs`](api.md#choosing-an-isolation-helper)
with the label language's direction as the base, so a Latin street name inside
an Arabic line (or an Arabic name inside an English line) keeps its reading
order on RTL pages. The lines are plain text with Unicode isolates, not HTML;
use the [`address_lines` filter](#address-lines-filter) or escape them yourself
when producing markup.

```python
from django_rtl_admin import format_address
from django_rtl_admin.bidi import strip_isolates

address = {
    "name": "شركة النور",
    "building": "8228",
    "street": "طريق الملك فهد",
    "district": "حي الملك فهد",
    "city": "الرياض",
    "postal_code": "12613",
    "short_address": "RRRD2929",
}
lines = format_address(address, country="SA", language="ar")
assert [strip_isolates(line) for line in lines] == [
    "شركة النور",
    "RRRD2929",
    "8228 طريق الملك فهد",
    "حي الملك فهد",
    "الرياض 12613",
]
assert format_address({"po_box": "61461", "city": "الرياض"}, country="SA", language="ar") == [
    "ص.ب 61461",
    "الرياض",
]
```

## National line orders { #line-orders }

`country` is a case-insensitive ISO 3166-1 alpha-2 code. The supported countries
use these orders, which follow each national postal operator's addressing
convention (SPL National Address, Emirates Post, Egypt Post, Jordan Post,
Kuwait Post, Qatar Post, Bahrain Post, Oman Post and Poste Maroc):

| Country | Line order |
| --- | --- |
| `SA` | name · short address · building + street · district · P.O. Box · city + postal code |
| `AE` | name · P.O. Box · building + street · district · city |
| `EG` | name · building + street · district · P.O. Box · city + postal code |
| `JO` | name · building + street · district · P.O. Box · city + postal code |
| `KW` | name · building + street · district · P.O. Box · postal code + city |
| `QA` | name · building + street · district · P.O. Box · city |
| `BH` | name · building + street · district · P.O. Box · city |
| `OM` | name · building + street · district · P.O. Box · labelled postal code · city |
| `MA` | name · building + street · district · P.O. Box · postal code + city |

Kuwait and Morocco write the postal code **before** the city (`13055 الكويت`,
`20000 الدار البيضاء`); Oman's three-digit code is labelled and written on its
own line after the P.O. Box line, so no comma is ever glued to a box number.
The UAE, Qatar and Bahrain have no postal codes, so a `postal_code` value is
not rendered for them.

**Generic fallback.** Any other country code (or an empty one) uses the
documented generic order: name · building + street · district · P.O. Box ·
city + postal code. The short-address line is Saudi-only.

```python
from django_rtl_admin import format_address
from django_rtl_admin.bidi import strip_isolates

kw = {"po_box": "5454", "postal_code": "13055", "city": "الكويت"}
assert [strip_isolates(line) for line in format_address(kw, country="KW", language="ar")] == [
    "ص.ب 5454",
    "13055 الكويت",
]
om = {"po_box": "3", "postal_code": "112", "city": "مسقط"}
assert [strip_isolates(line) for line in format_address(om, country="OM", language="en")] == [
    "P.O. Box 3",
    "Postal code 112",
    "مسقط",
]
```

## Saudi short addresses { #saudi-short-address }

The Saudi National Address short address is four Latin letters followed by
four digits, such as `RRRD2929`. `parse_saudi_short_address(value)` accepts
lower case, whitespace anywhere, Unicode `Bidi_Control` characters and
Arabic-Indic (or Persian) digits, and returns a frozen `SaudiShortAddress`
dataclass with `normalized` (compact uppercase), `letters` and `digits`.
An empty value, a wrong length or any other character raises
`django.core.exceptions.ValidationError` with the codes `empty`,
`invalid_length` or `invalid_characters`; messages follow the active language
(Arabic under `ar`, English otherwise).

`SaudiShortAddressValidator` is a migration-serializable model validator; it
checks without rewriting the stored value. `SaudiShortAddressFormField` is a
form field that **normalizes on clean**: `"rrrd ٢٩٢٩"` cleans to `"RRRD2929"`.
Its widget renders with `dir="ltr"` and no HTML `maxlength`, so spaced or
bidi-wrapped pastes are never truncated.

```python
from django import forms

from django_rtl_admin import (
    PostalCodeValidator,
    SaudiShortAddressFormField,
    SaudiShortAddressValidator,
    parse_saudi_short_address,
)

info = parse_saudi_short_address("rrrd ٢٩٢٩")
assert info.normalized == "RRRD2929"
assert (info.letters, info.digits) == ("RRRD", "2929")


class DeliveryForm(forms.Form):
    short_address = SaudiShortAddressFormField()
    postal_code = forms.CharField(validators=[PostalCodeValidator("SA")], required=False)


form = DeliveryForm({"short_address": "rrrd ٢٩٢٩"})
assert form.is_valid()
assert form.cleaned_data["short_address"] == "RRRD2929"
```

## Postal codes { #postal-codes }

`PostalCodeValidator(country)` checks the documented postal-code format of one
country. Input may use Arabic-Indic (or Persian) digits, whitespace and Unicode
`Bidi_Control` characters; after transliteration and whitespace removal exactly
the documented format must remain.

| Country | Format |
| --- | --- |
| `SA` | Exactly five digits, optionally followed by `-` and the four-digit National Address **additional number** (`13337-1234`). |
| `EG`, `JO`, `KW`, `MA` | Exactly five digits. |
| `OM` | Exactly three digits. |
| `AE`, `QA`, `BH` | **No postal-code system.** An empty value is accepted; a non-empty one is rejected with an explanatory message. |

The Saudi 5+4 form requires an ASCII hyphen and exactly four additional digits;
`13337-123`, `133371234` and other shapes are rejected. The additional number
is not accepted for any other country.

For the five- and three-digit countries an empty value is rejected
(`code="empty"`) — let the form field's `required` flag decide whether a code
must be entered. Wrong lengths raise `invalid_length`, other characters
`invalid_characters`. An unsupported country is a configuration error
(`ValueError`). The validator is migration-serializable and, like all Django
validators, does not rewrite the value it checks.

```python
from django.core.exceptions import ValidationError

from django_rtl_admin import PostalCodeValidator

PostalCodeValidator("SA")("١٢٦١٣")
PostalCodeValidator("SA")("13337-1234")
PostalCodeValidator("OM")("112")
PostalCodeValidator("AE")("")
try:
    PostalCodeValidator("EG")("1234")
except ValidationError as exc:
    assert exc.code == "invalid_length"
```

## The address_lines filter { #address-lines-filter }

In templates, `{{ address|address_lines:"SA" }}` formats a mapping with
`format_address` and returns the escaped lines joined with `<br>`. The
argument is the country code, optionally followed by a comma and a label
language; without a language the active one decides. Each line is escaped
before the join, so HTML in the input stays inert; `{% autoescape off %}`
disables escaping. Values that are not mappings render empty.

```django
{% load rtl_admin %}
{{ customer.address|address_lines:"SA" }}
{{ customer.address|address_lines:"SA,en" }}
```

::: django_rtl_admin.address
    options:
      heading_level: 3
      members:
        - format_address
        - SaudiShortAddress
        - parse_saudi_short_address
        - SaudiShortAddressValidator
        - SaudiShortAddressFormField
        - PostalCodeValidator
