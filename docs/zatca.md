---
title: ZATCA QR payloads | django-rtl-admin
description: Build and decode the ZATCA (Fatoora) phase 1 TLV Base64 QR payload for Saudi simplified tax invoices, validate Saudi VAT numbers, and check VAT arithmetic.
---

# ZATCA QR payloads for simplified tax invoices { #zatca-qr }

Saudi shops running Django must print a QR code on simplified tax invoices.
In the generation phase (phase 1) of ZATCA's e-invoicing programme (Fatoora),
the QR code holds a Base64 string built from five tag-length-value (TLV)
records. The `django_rtl_admin.zatca` module builds and reads that payload
text in pure Python. It renders no QR image and adds no dependency: you pass
the Base64 string to the QR library of your choice.

## What the QR code holds { #what-the-qr-holds }

Each record is one tag byte, one length byte, then the value in UTF-8. The
length counts **bytes**, not characters, so an Arabic letter counts as two.
A single length byte means no value may exceed 255 UTF-8 bytes. The records
are concatenated without separators and the whole byte array is Base64
encoded.

| Tag | Field | Notes |
| --- | --- | --- |
| 1 | Seller name | As registered with ZATCA; Arabic is fine. |
| 2 | VAT registration number | 15 digits, first and last both `3` (BR-KSA-40 / BR-KSA-44). |
| 3 | Invoice timestamp | ISO 8601, for example `2022-04-25T15:30:00Z`. |
| 4 | Invoice total with VAT | Two decimals, ASCII digits. |
| 5 | VAT total | Two decimals, ASCII digits. |

Tags 6–9 (invoice hash, signatures and public keys) belong to phase 2
(integration) and are not produced here; the decoder reports them as
unknown tags.

## Encoding a payload { #encoding-a-payload }

`encode_zatca_qr(*, seller_name, vat_number, timestamp, total, vat)` returns
the Base64 payload text. Amounts accept `Decimal`, `int`, `float` or numeric
strings and are quantized to two decimals with `ROUND_HALF_UP` (so `0.005`
becomes `0.01`), written with ASCII digits; negative amounts for credit
notes are allowed. Timestamps accept a `date`, a naive or aware `datetime`
(written with `isoformat()`, keeping its own offset) or an ISO 8601 string
(validated and kept verbatim, so a trailing `Z` survives). The VAT number
accepts Arabic-Indic digits and spaces and is written as compact ASCII
digits. Invalid input raises `ValueError`.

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

The encoder does not cross-check the two amounts; use
`check_vat_consistency` for that.

## Decoding and inspecting payloads { #decoding }

`decode_zatca_qr(value)` accepts the Base64 text (or the same text as bytes)
and returns a frozen `ZatcaQR` dataclass with the five fields as raw strings
(`None` when a tag is absent or unreadable) plus a `problems` list. The
decoded `total` and `vat` are plain strings exactly as encoded — two-decimal
text, not `Decimal` values; parse them with `Decimal(decoded.total)` when
arithmetic is needed. The decoder never raises: invalid Base64, truncated
records, invalid UTF-8, unknown tags, duplicate tags and missing required
tags (`missing tag 3` and so on) are reported in `problems`, and whatever
could be read is still returned. The first occurrence of a duplicate tag
wins. Invalid Base64 is reported on its own, since nothing can be read
from it.

```python
from django_rtl_admin import decode_zatca_qr

# The worked example from ZATCA's published QR-code guide.
guide = "AQxCb2JzIFJlY29yZHMCDzMxMDEyMjM5MzUwMDAwMwMUMjAyMi0wNC0yNVQxNTozMDowMFoEBzEwMDAuMDAFBjE1MC4wMA=="
decoded = decode_zatca_qr(guide)
assert decoded.seller_name == "Bobs Records"
assert decoded.vat_number == "310122393500003"
assert decoded.timestamp == "2022-04-25T15:30:00Z"
assert decoded.total == "1000.00"
assert decoded.vat == "150.00"
assert decoded.problems == []
```

## Validating the Saudi VAT number { #saudi-vat-validator }

`SaudiVatNumberValidator` checks the documented Saudi format: 15 digits
whose first and last digit are both `3`. Input may use Arabic-Indic digits,
spaces and bidi controls; they are normalized before the check. It raises
`django.core.exceptions.ValidationError` with the codes `invalid_characters`,
`invalid_length`, `invalid_prefix` and `invalid_suffix`. The messages are
marked for translation and shipped in all six catalogs. The validator is
migration-serializable and can be attached to a model `CharField`. This is
a format check, not proof of registration.

```python
from django.core.exceptions import ValidationError
from django_rtl_admin import SaudiVatNumberValidator

SaudiVatNumberValidator()("٣١٠ ١٢٢ ٣٩٣ ٥٠٠ ٠٠٣")
try:
    SaudiVatNumberValidator()("12345")
except ValidationError as error:
    assert error.code == "invalid_length"
```

## Checking the VAT arithmetic { #vat-consistency }

`check_vat_consistency(total, vat, rate=Decimal("0.15"))` returns `True`
when the VAT total matches the VAT share of a VAT-inclusive total,
`total * rate / (1 + rate)`. Both amounts are quantized to two decimals
(`ROUND_HALF_UP`) and the expectation is rounded the same way. Because
rounding VAT line by line can differ from rounding the invoice once, a
difference of up to one halala (`0.01`) is accepted. The rate defaults to
the Saudi standard rate of 15% and must be finite and non-negative. This is
an arithmetic sanity check, not a tax ruling.

```python
from django_rtl_admin import check_vat_consistency

assert check_vat_consistency("1000.00", "130.43")
assert check_vat_consistency("115.00", "15.00")
assert not check_vat_consistency("1000.00", "150.00")
```

## In templates: the `|zatca_qr` filter { #template-filter }

`{{ invoice|zatca_qr }}` takes a dict or an object with `seller_name`,
`vat_number`, `timestamp`, `total` and `vat` fields and returns the payload
text. The output is pure Base64 — ASCII with no HTML-special characters —
so it is marked safe and needs no escaping; the seller name goes into the
payload as written, HTML included. Missing fields or invalid values render
as an empty string. Feed the result to your QR renderer:

```django
{% load rtl_admin %}
<img src="{% url 'invoice-qr' invoice.pk %}" alt="QR">
{# or pass the payload text straight to a client-side QR renderer: #}
<div class="invoice-qr" data-qr="{{ invoice|zatca_qr }}"></div>
```

## In the admin { #admin-helper }

`zatca_payload_display(**field_map)` returns a display callable for
`list_display` and `readonly_fields`. Each keyword names one of the five
payload fields and maps it to a model field, property or no-argument method;
`__` relation paths and `choices` labels work as in `truncated_display`.
Omitted keywords default to a field of the same name. The column is not
sortable, and a row whose values cannot be encoded shows the admin's
`empty_value_display`.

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

## Rendering the QR image { #rendering-the-qr }

This package deliberately renders nothing. Pass the Base64 string to any QR
library; the payload is ordinary text, so every QR library works. With
[`qrcode`](https://pypi.org/project/qrcode/) installed in your project:

```python
import qrcode
from django_rtl_admin import encode_zatca_qr

payload = encode_zatca_qr(
    seller_name="مؤسسة الكتب السعودية",
    vat_number="310122393500003",
    timestamp="2022-04-25T15:30:00Z",
    total="1150.00",
    vat="150.00",
)
image = qrcode.make(payload)  # a PIL image; save it or inline it as a data URI
```

[`segno`](https://pypi.org/project/segno/) works the same way
(`segno.make(payload).save("qr.svg")`), and in a print template a
client-side renderer can read the payload from a `data-qr` attribute as
shown above. Do not Base64-encode the payload a second time: the string
returned by `encode_zatca_qr` is already the exact text the QR symbol must
carry.

## Scope and limits { #scope-and-limits }

- Phase 1 (generation) only: five fields, no invoice hash, no cryptographic
  stamp, no reporting or clearance with ZATCA. A phase 1 QR alone does not
  make an invoice compliant.
- Pure Python, no new runtime dependencies and no network access.
- Format and arithmetic checks are sanity checks, not proof of registration
  or current tax status.
- Sources: ZATCA's E-Invoicing Detailed Guidelines and QR-code guide, and
  the Electronic Invoice XML Implementation Standard (BR-KSA-40,
  BR-KSA-44). See also [Tax numbers](api.md#tax-numbers) for the regional
  tax-number helpers.
