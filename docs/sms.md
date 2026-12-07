---
title: SMS segment counting | django-rtl-admin
description: Count GSM-7 and UCS-2 SMS segments for Arabic, Persian, mixed and emoji text, with a validator, model and form fields, a live admin counter, a preview action and system check rtl_admin.E012.
---

# SMS segment counting { #sms }

An SMS is not billed by characters. Text that fits the GSM-7 alphabet carries
160 units in one message, or 153 units per segment when a longer message is
split. One character outside that alphabet — Arabic or Persian text, an emoji,
even a curly quote (`’`) in otherwise Latin text — switches the whole message
to UCS-2, where one message holds only 70 UTF-16 units, or 67 per segment when
split. A short Arabic announcement can therefore cost several messages with no
warning in the admin. `django_rtl_admin.sms` counts this in pure Python, with
no new dependency and no raw SQL.

## How counting works { #how-counting-works }

| Text | Encoding | One segment | Per split segment |
| --- | --- | --- | --- |
| GSM-7 basic and extension characters | `gsm7` | 160 | 153 |
| Anything else (Arabic, Persian, emoji, `’`) | `ucs2` | 70 | 67 |

- GSM-7 extension characters (`^ { } \ [ ~ ] | €` and form feed) are sent as an
  escape code plus a character code, so each counts as 2 units.
- In UCS-2, characters outside the Basic Multilingual Plane (most emoji) count
  as 2 UTF-16 units; every other character counts as 1.
- `remaining` is the number of free units in the current (last) segment, and
  `ucs2_characters` lists the distinct characters that forced UCS-2, in the
  order they first appear.

## Python helper { #python-helper }

`sms_info(text)` never raises: `None` counts as empty, and non-string values
are converted with `str()`. It returns the frozen `SmsInfo` dataclass.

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

## Model, form and validator { #fields-and-validator }

`SmsTextField` is a model `TextField`, and `SmsTextFormField` is its form
counterpart. Both take `max_segments` (default 3) and enforce it with
`SmsSegmentsValidator`, whose translated error names the actual segment count
and, for UCS-2 text, the characters that forced UCS-2.

```python
from django import forms
from django.db import models

from django_rtl_admin import SmsSegmentsValidator, SmsTextField, SmsTextFormField


class Announcement(models.Model):
    body = SmsTextField(max_segments=3, blank=True)


class AnnouncementForm(forms.Form):
    body = SmsTextFormField(max_segments=2, required=False)


SmsSegmentsValidator(1)("Hello")
```

## Admin counter and preview { #admin }

Put `SmsAdminMixin` before `admin.ModelAdmin` and list text fields in
`sms_fields`. Their widgets show a live counter (encoding, segments and
remaining units) rendered on the server first, so it is readable without
JavaScript, and updated on every keystroke by the dependency-free
`django_rtl_admin/js/sms-counter.js`. Logical CSS properties mirror the
counter in RTL pages. The mixin also adds the **Preview SMS segment counts**
action, which reports the encoding, length, segments and remaining units of
the selected rows.

```python
from django.contrib import admin

from django_rtl_admin import SmsAdminMixin


@admin.register(Announcement)
class AnnouncementAdmin(SmsAdminMixin, admin.ModelAdmin):
    list_display = ("body",)
    sms_fields = ("body",)
    sms_max_segments = 3
```

Declared directly, `SmsTextFormField` uses the same counter widget
(`SmsTextarea`) in any Django form.

## System check { #system-check }

System check [`rtl_admin.E012`](system-checks.md) reports an `sms_fields`
entry that names a missing field or a field that is not a `CharField` or
`TextField`, and a `max_segments` limit below 1.

::: django_rtl_admin.sms
    options:
      heading_level: 2
      members:
        - SmsInfo
        - sms_info
        - SmsSegmentsValidator
        - SmsTextField
        - SmsTextFormField
        - SmsTextarea
        - SmsAdminMixin
        - check_sms_admin
