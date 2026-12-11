---
title: Cleaning Arabic-script text | django-rtl-admin
description: Find and fix common Arabic-script text artifacts in Python, opt in on Django fields, or preview and confirm cleanup of stored values in the admin.
---

# Cleaning Arabic-script text { #textfix }

Use text cleanup for display fields such as titles and descriptions. It is
opt-in, and it is not the same as [normalized Arabic search](search.md): the
rules do not fold hamzas, ta marbuta, or alef maksura, remove harakat, convert
digits, or remove line breaks. They are not a spelling checker or an HTML
sanitizer. Review proposed changes before applying them to names or other text
whose exact spelling matters.

## Inspect or clean a value in Python { #python-helpers }

`find_text_issues()` reports issues without changing the value.
`fix_arabic_text()` returns cleaned plain text; it neither saves nor HTML-escapes
it. Neither function coerces non-strings: the inspector returns `[]` and the
cleaner returns `""`, including for `None`.

```python
from django_rtl_admin import find_text_issues, fix_arabic_text

text = "  مَکـتبة\u00a0١٢\nالطبعة الثانية  "
assert fix_arabic_text(text) == "مَكتبة ١٢\nالطبعة الثانية"
assert fix_arabic_text("می\u200cروم", rules={"locale": "fa"}) == "می\u200cروم"
assert find_text_issues("ک")[0].code == "letter_variant"
assert find_text_issues("ک", locale="fa") == []
```

`TextIssue` is a frozen dataclass with `code`, `start`, `end`, `found`, and
`suggested`. The offsets are zero-based and half-open (`[start, end)`), counted
in Unicode code points in the original string, not bytes or grapheme clusters.
Issues are sorted by their start offset, and spans may overlap, for example if a
presentation form expands to a letter variant. To apply the rules together, use
`fix_arabic_text()` rather than editing each reported span on its own.

## Rules and issue codes { #rules-and-issue-codes }

`TextFixRules` is a partial `TypedDict` with a string `locale` and a boolean
switch for each of the seven stable codes below. Omitted switches default to
`True`; pass, for example, `rules={"confusable": False}` to disable just that rule.
Select the language of the **text**, not the admin interface, with
`rules={'locale':'fa'}` for Persian or `rules={"locale": "ur"}` for Urdu. The
base language is used (`fa-IR` and `fa_IR` both mean `fa`); the default is `ar`,
independent of Django's active language. `find_text_issues()` takes `locale=`
separately and always uses the default switches.

| Code | What the rule changes |
| --- | --- |
| `letter_variant` | Maps only `ک` → `ك`, `ی` → `ي`, and `ہ` → `ه`. Both `fa` and `ur` keep all three original variants. It does not map Arabic letters back to Persian or Urdu forms. |
| `confusable` | Maps only Latin `l` and `I` and Cyrillic `І`, `Ӏ`, and `ӏ` to `ا`; maps only Latin `o` and `O` and Cyrillic `о` and `О` to `ه`. It does so only within a word with a strict majority of Arabic-script letters and only if **every** non-Arabic letter in that word is listed here. |
| `tatweel` | Removes `ـ` (U+0640). |
| `whitespace` | Collapses runs of horizontal whitespace (including tabs and nonbreaking spaces) to a single ASCII space, and trims those runs at the ends of the whole value. It preserves newlines; it does not trim each line separately. |
| `presentation_form` | Expands Arabic presentation forms only when a Unicode compatibility decomposition exists: `ﻻ` becomes `لا`, but `﷽` stays as written. For isolated harakat, the spacing placeholder is dropped and the mark is kept. This is not whole-string NFKC normalization. |
| `bidi_control` | Removes Unicode `Bidi_Control` characters, including directional marks, embeddings, overrides, and isolates. |
| `zero_width` | Removes the characters at U+00AD, U+034F, U+180E, U+200B–U+200D, U+2060–U+2064, and U+FEFF. Persian (`fa`) keeps U+200C (the zero-width non-joiner, or ZWNJ). |

For the lookalike rule, a word is a run of letters, numbers, combining marks,
underscores, or joiners that remain after the initial character rules. Only
letters count toward the majority. For example, `كتlب` becomes `كتاب`, but
`كتاب Latin`, `عl`, and `كتlxب` are not changed by this rule: the Latin word is
separate, the second example is a tie, and `x` is not a listed lookalike.
This is a heuristic, not general mixed-script or spoof detection.

## Clean or reject input with Django fields { #django-fields }

Put `ArabicCleanFormFieldMixin` before a `forms.CharField` subclass to clean
values before form validation. `strict=True` rejects input with enabled issues
instead of silently fixing it. It raises Django `ValidationError` with one error
per distinct issue code, so you can use `.code` rather than comparing translated
messages. The field defaults to `strip=False` so ordinary `CharField` stripping
does not conceal whitespace issues before the rules inspect the input.

```python
from django import forms
from django.db import models

from django_rtl_admin import ArabicCleanFormFieldMixin, ArabicCleanTextField


class CleanTitleField(ArabicCleanFormFieldMixin, forms.CharField):
    pass


class BookForm(forms.Form):
    title = CleanTitleField(strict=True, max_length=200)


class Book(models.Model):
    description = ArabicCleanTextField(blank=True, rules={"locale": "fa"})
```

`ArabicCleanTextField` is a `models.TextField` subclass and also accepts `rules`
and `strict`. It cleans during model field validation (`Model.full_clean()`)
and in the field's `pre_save()` when Django writes the field. An ordinary
`save()` does not call `full_clean()` automatically. Django's `bulk_create()`
also calls the field's `pre_save()` for inserted values, even though it does not
call `Model.save()` or send the `pre_save` signal. `QuerySet.update()` and
`bulk_update()` bypass this hook, and expression assignments (such as `F()`)
are not cleaned. Clean those values explicitly if the write path requires it.
The model field preserves `None` for nullable fields and follows Django's field
conversion for other values, rather than treating every non-string as empty.
With `choices` or a custom `form_class` that does not use the mixin, Django's
usual form-field behavior applies; the model field still checks the value.

## Review and apply fixes in the admin { #admin-action }

Put `TextFixAdminMixin` before `admin.ModelAdmin` and list the fields to review.
The mixin does not require a model field change or a migration. The example
assumes `Book` has a text field named `description`:

```python
from django.contrib import admin

from django_rtl_admin import TextFixAdminMixin

from .models import Book


@admin.register(Book)
class BookAdmin(TextFixAdminMixin, admin.ModelAdmin):
    textfix_fields = ("description",)
    textfix_rules = {"locale": "fa"}
```

Use a sequence of direct `CharField` or `TextField` names, including subclasses,
not a bare string, a property, or a path through a relation. Do not include
primary keys or generated fields. The system check
[`rtl_admin.E011`](system-checks.md#textfix-field-check) reports invalid
`textfix_fields`. Ordinary fields use `textfix_rules`; an `ArabicCleanTextField`
uses its own `rules` instead, even if those are the defaults.

1. Select records in the changelist and run **Review text issues**. The action
   requires model change permission and checks change permission on each
   record. It skips non-string values and shows only fields that would change.
2. Compare the **Before** and **After** values and the issue codes. Both values
   are HTML-escaped and isolated for direction. The preview renders bidi
   controls and the listed zero-width characters as visible labels such as
   `[U+200C]`, even when a character is preserved in the result. The preview
   writes nothing.
3. Review in batches if needed. A preview scans at most **500 records** and
   shows at most **500 changed-field rows**. It does not split a record: if
   adding all its rows would exceed the display limit, that record and the
   remaining records are left out. Narrow the selection to review what was
   omitted. Confirmation applies only to the records in the preview.
4. Choose **Confirm text fixes** to save the reviewed changes. The signed
   preview is valid for 20 minutes and tied to the user, admin site, model,
   database, and previewed changes. The action rechecks change permissions and
   recomputes the changes from the current selection, taking row locks where
   the database supports them. If the signature is invalid or expired or the
   recomputed changes differ, nothing is saved; run a fresh preview.

The action validates each proposed value with `field.clean()` and requires it
still to match the preview. It calls the regular model `save()` with
`update_fields` for the changed fields and checks that the stored values match
what was previewed. It does not use `ModelAdmin.save_model()` or run model
`full_clean()` itself. All saves and one Django admin `LogEntry`
per changed record are written in one transaction on the same database. In a
multi-database setup, that database must also support the admin history write.
Validation failures and database write errors such as SQL uniqueness conflicts
roll back the batch, including its log entries. Conflicting records are not
merged or deleted.

See the [Python API reference](api.md#textfix) for the public types and signatures.
