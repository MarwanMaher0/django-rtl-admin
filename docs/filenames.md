---
title: Arabic filenames | django-rtl-admin
description: Work with Arabic filenames in Django without confusing the name shown to a reader with a storage path or a file type.
---

# Arabic filenames { #filenames }

An Arabic filename such as `فاتورة.pdf` combines a right-to-left name with a
left-to-right extension. Treat the name shown to a reader separately from the
path your storage backend uses. A readable filename is not a unique identifier,
and its extension does not tell you what the file contains.

## Inspect the original name { #inspection }

Call `inspect_filename(name)` **before** cleaning the input. Its frozen
`FileNameInfo` records `base`, `ext`, `has_bidi_override`, `has_control_chars`,
`reserved_on_windows`, `byte_length` (the UTF-8 length of the entire input),
and `spoof_risk`. The `base` and `ext` describe the
last path component in its logical (stored) character order, not the order in
which a browser paints it. Only the last suffix is the extension, including
its dot: for `أرشيف.tar.gz`, `base` is `أرشيف.tar` and `ext` is `.gz`.

`has_bidi_override` detects *all* Unicode `Bidi_Control` characters, including
the right-to-left override (RLO, U+202E), direction marks, and isolates. An
override can make the apparent suffix differ from `ext`; use the logical suffix
when reviewing the name. `spoof_risk` also flags other
control and formatting characters in the original input, even in a directory
component that will be discarded. ZWNJ (U+200C) and ZWJ (U+200D) are exceptions:
they shape words and join emoji without changing text direction. Neither those
join controls nor a mix of Arabic and Latin letters triggers a warning. Neither is a Windows device name such as `CON.txt`: that's
a storage compatibility issue, not evidence of a misleading display.

```python
from django_rtl_admin.filenames import inspect_filename

info = inspect_filename("receipts/فاتورة.pdf")
assert (info.base, info.ext, info.spoof_risk) == ("فاتورة", ".pdf", False)
assert inspect_filename("فاتورة\u200f.pdf").has_bidi_override
assert inspect_filename("CON.txt").reserved_on_windows
```

## Choose a storage name { #storage-name }

`safe_filename(name, *, max_length=100, max_bytes=255, replacement="_", keep_arabic=True)`
returns one filename, not a path. Both limits apply to the entire result:
`max_length` counts Unicode code points; `max_bytes` counts UTF-8 bytes.
The stem is shortened at a grapheme boundary rather than in the middle of a
letter and its diacritics.

- Keep only the last path component, treating both `/` and `\` as separators
  regardless of the server's operating system.
- Normalize to Unicode NFC, strip control and format characters, and replace
  Windows-illegal punctuation with `replacement` (an underscore by default).
  ZWNJ and ZWJ are kept, as are Arabic letters and diacritics, joined emoji,
  and other legal symbols. With `keep_arabic=False`, all non-ASCII characters
  are replaced, not romanized.
- `None` is treated like an empty name: inspection reports zero bytes, display
  returns an empty string, and storage uses the same fallback as for `""`.
- Trailing spaces and dots are removed. If nothing remains, use `file`.
  Reserved Windows device names get a leading underscore, so `CON.txt` becomes
  `_CON.txt` even on a Linux server.
- When shortening a name, keep the complete cleaned extension. If the length
  limit cannot fit even a one-character stem beside it, expect `ValueError`;
  increase the limit rather than silently changing the apparent file type.

```python
from django_rtl_admin.filenames import safe_filename

assert safe_filename(r"receipts\فاتورة?.pdf") == "فاتورة_.pdf"
assert safe_filename("CON.txt") == "_CON.txt"
assert safe_filename("ممم.txt", max_bytes=8) == "مم.txt"
```

## Uploads with `FileField` { #safe-upload-to }

Pass `SafeUploadTo` to `upload_to` to clean new filenames automatically. The
prefix is a **trusted relative directory** in your application, not input from
the client. `date_path=True` adds the local date as `YYYY/MM/DD/` between the
prefix and the filename. For example, an upload on 7 March 2026 can get the
path `receipts/2026/03/07/فاتورة.pdf`.

```python
from django.db import models

from django_rtl_admin.filenames import SafeUploadTo


class Receipt(models.Model):
    document = models.FileField(upload_to=SafeUploadTo("receipts", date_path=True))
```

The prefix, separators, and date count toward the field's `max_length`. If
they leave too little room for a stem and its extension, increase the field's
limit or shorten the prefix. The callable can be serialized in Django
migrations and does not rename existing files. `upload_to` proposes a path;
`storage.get_valid_name()` may change or remove characters that `safe_filename()`
keeps, such as emoji or combining marks. The storage backend determines the
final stored name and how to handle collisions.

## Display a filename { #display }

`display_filename(name)` returns plain text. It surrounds the stem with FSI
(U+2068) and PDI (U+2069), leaving the real extension **outside** the isolate.
Keep HTML autoescaping enabled; an isolate sets text direction, not HTML safety.

```python
from django_rtl_admin.filenames import display_filename

assert display_filename("receipts/فاتورة.pdf") == "\u2068فاتورة\u2069.pdf"
```

For an existing file, show the leaf name without the supplied directory or
untrusted controls. Display does not truncate the name, rename the stored file,
or apply storage-name substitutions. Use the storage backend's actual key to
open the file, not the text rendered in the interface.

In a template, load `rtl_admin`. Use `display_filename` for a reader-facing
label and `safe_filename` to preview the default storage name. Neither filter
writes to storage. Both render an empty value for missing input; the storage
filter also returns an empty string when the extension cannot fit.

```django
{% load rtl_admin %}
{{ receipt.document.name|display_filename }}
{{ receipt.document.name|safe_filename }}
```

Without an argument, `safe_filename` uses the function defaults: 100 Unicode
code points and 255 UTF-8 bytes, including the extension. Use
`{{ name|safe_filename:60 }}` to change only the character limit, or
`{{ name|safe_filename:"60,120" }}` to set both limits (characters first,
bytes second). Each limit must be a positive integer; invalid arguments
render an empty string.

## Reject misleading names on upload { #validation }

When users should rename a suspicious file themselves, attach
`SafeFileNameValidator()` to a model or form file field. It checks the name
that reaches the `FileField` (or the object's `.name`) without reading the file.
Django's default multipart parser may already have stripped nonprintable
characters; the validator cannot flag characters removed before it runs.
A name with
`spoof_risk=True` raises a translated `ValidationError` with code
`unsafe_filename`; the validator does not rewrite the name. A clean Arabic
name passes. This is filename validation, not an extension allowlist or a
content check. As with other Django model validators, `save()` by itself does
not run it.

```python
from django import forms

from django_rtl_admin.filenames import SafeFileNameValidator


class ReceiptForm(forms.Form):
    document = forms.FileField(validators=[SafeFileNameValidator()])
```

## Django admin { #admin }

To apply the validator only on admin upload forms, put `SafeFileNameAdminMixin`
before `admin.ModelAdmin` and opt in the file fields by name. Unlisted fields
keep their normal behavior. To show an isolated leaf name in the changelist,
include that field in `list_display`; `safe_filename_fields` alone does not
add a column. A field in `list_editable` remains a file input. The mixin does
not set `upload_to`; configure `SafeUploadTo` on the model if you also want
portable names in storage.

```python
from django.contrib import admin

from django_rtl_admin.filenames import SafeFileNameAdminMixin

from .models import Receipt


@admin.register(Receipt)
class ReceiptAdmin(SafeFileNameAdminMixin, admin.ModelAdmin):
    list_display = ("document",)
    safe_filename_fields = ("document",)
```

## System check { #system-check }

[`rtl_admin.E017`](system-checks.md#safe-filename-field-check) checks
`safe_filename_fields` on registered admins. Use a sequence of direct, concrete
`FileField` or `ImageField` names, not a bare string, a path through a relation,
or the name of a text field. See the [Python API](api.md#filenames) for all
public signatures.
