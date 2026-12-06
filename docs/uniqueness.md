---
title: Arabic-aware uniqueness | django-rtl-admin
description: Stop duplicate Arabic names that differ only by tashkeel, tatweel, hamza forms, ta marbuta, alef maqsura, Arabic-Indic digits or invisible bidi marks, with a validator, a unique constraint, an admin mixin and system check rtl_admin.E010.
---

# Arabic-aware uniqueness { #arabic-aware-uniqueness }

`unique=True` compares the stored strings byte by byte. To the database,
`محمد` and `مُحَمَّد` are different values, and so are `أحمد` and `احمد`,
`فاطمة` and `فاطمه`, or `مصطفى` and `مصطفي`. A reader sees the same name each
time. `django_rtl_admin.uniqueness` compares a normalized key instead:

- `arabic_unique_key()` computes the key in Python.
- `ArabicUniqueValidator` rejects a value whose key matches another row. It
  works on a model field or a form field.
- `ArabicUniqueConstraint` adds a functional unique index on the key. The
  database then also refuses duplicates written concurrently or outside forms.
- `ArabicUniqueAdminMixin` shows the database error on the admin form instead
  of a server error.
- System check [`rtl_admin.E010`](system-checks.md#rtl_admine010-arabic-uniqueness-on-a-non-text-field)
  reports a validator or constraint attached to a field that is not text.

No raw SQL and no new dependency: the index is built from Django expressions.

## The normalized key { #normalized-key }

The key is `normalize_arabic(strip_isolates(value))` with the default options of
[`normalize_arabic()`](search.md#what-counts-as-a-match). Two values collide when
their keys are equal.

| Rule | Example | Key |
| --- | --- | --- |
| Remove tashkeel U+064B–U+065F, including the combining maddah and hamza U+0653–U+0655, and superscript alef U+0670 | `مُحَمَّد` | `محمد` |
| Remove tatweel `ـ` (U+0640) | `محـــمد` | `محمد` |
| `آ`, `أ`, `إ`, `ٱ` become `ا`; `ؤ` becomes `و`; `ئ` becomes `ي` | `إبراهيم`, `آمنة` | `ابراهيم`, `امنه` |
| Ta marbuta `ة` becomes `ه` | `فاطمة` | `فاطمه` |
| Alef maqsura `ى` becomes `ي` | `مصطفى` | `مصطفي` |
| Arabic-Indic `٠–٩` and Persian `۰–۹` digits become ASCII `0–9` | `مدرسة ١٢` | `مدرسه 12` |
| Remove every Unicode `Bidi_Control` character: ALM (U+061C), LRM, RLM, the embeddings and overrides U+202A–U+202E and the isolates U+2066–U+2069 | `\u200fسارة` | `ساره` |

```python
from django_rtl_admin import arabic_unique_key

assert arabic_unique_key("مُحَمَّد") == "محمد"
assert arabic_unique_key("محـــمد") == "محمد"
assert arabic_unique_key("إبراهيم") == arabic_unique_key("ابراهيم") == "ابراهيم"
assert arabic_unique_key("آمنة") == "امنه"
assert arabic_unique_key("مصطفى") == "مصطفي"
assert arabic_unique_key("مدرسة ١٢") == "مدرسه 12"
assert arabic_unique_key("\u200fسارة") == "ساره"
assert arabic_unique_key(None) == ""
```

Nothing else changes: there is no case, whitespace or NFC/NFKC folding
beyond the rules above, so `Ali` and `ali`, or `عبد الله`
and `عبدالله`, are different keys. Persian `ی` and `ک` stay distinct from
Arabic `ي` and `ك`. Strip and fold those in your own `clean()` if your data
needs it. The key decides uniqueness only; the stored value keeps the spelling
that was typed.

## Validate a model field { #model-validator }

Add the validator to the field. It runs in `Model.full_clean()`, which
`ModelForm` and the admin call:

```python
from django.db import models
from django.utils.translation import gettext_lazy as _

from django_rtl_admin import ArabicUniqueConstraint, ArabicUniqueValidator


class Author(models.Model):
    name = models.CharField(_("name"), max_length=100, validators=[ArabicUniqueValidator()])

    class Meta:
        verbose_name = _("author")
        constraints = [
            ArabicUniqueConstraint("name", name="author_name_arabic_unique"),
        ]

    def __str__(self):
        return self.name
```

With `محمد` already saved, `Author(name="مُحَمَّد").full_clean()` raises a
`ValidationError` on `name`, naming the stored spelling:

```text
Author with this name already exists: “محمد”.
```

The Arabic template is `%(model_name)s بهذا %(field_label)s موجود مسبقًا: «%(conflict)s».`;
with the verbose names translated as `مؤلف` and `الاسم` in your catalog, it reads
`مؤلف بهذا الاسم موجود مسبقًا: «محمد».` The conflicting
value is wrapped in FSI/PDI isolates so it does not reorder the sentence around
it. The message params are `model_name`, `field_label`, `conflict` and `value`;
pass `message=` and `code=` to replace the message or the code
(`"arabic_unique"` by default).

The validator compares against every row of the model through
`_base_manager`, so rows a custom default manager hides still count. Saving an
existing row compares against the other rows only: editing `محمد` to
`مُحَمَّد` on the same row is allowed.

The validator learns which model and row it is checking from the model field
it is attached to. Called on its own, outside `full_clean()` and without a
`queryset`, it has nothing to compare against and accepts every value.

### Scoped uniqueness and conditions { #scope-and-condition }

`scope` names fields whose values must also match, for example one name per
tenant. A `None` scope value skips the check, as `NULL` does in a unique index.
`condition` filters the rows compared against, as a `Q` object or a dict of
lookups:

```python
class Member(models.Model):
    tenant = models.ForeignKey("Tenant", on_delete=models.CASCADE)
    name = models.CharField(max_length=100, validators=[ArabicUniqueValidator(scope=("tenant",))])
    is_archived = models.BooleanField(default=False)

    class Meta:
        constraints = [
            ArabicUniqueConstraint(
                "name",
                scope=("tenant",),
                condition=models.Q(is_archived=False),
                name="member_tenant_name_arabic_unique",
            ),
        ]
```

`فاطمة الزهراء` in one tenant does not block `فاطِمه الزَّهراء` in another.
A scope field missing from the form (such as a tenant set in `save_model()`)
must already be set on the instance when the form is cleaned, otherwise it is
`None` and the check is skipped.

## Validate a form field { #form-validator }

A plain form has no model instance. Pass the rows to compare against as
`queryset`, already filtered to the scope you need, and the model field name
as `field_name`. Pass `instance=` when the form edits an existing row so that
row is excluded:

```python
from django import forms

from django_rtl_admin import ArabicUniqueValidator


class SignupForm(forms.Form):
    name = forms.CharField(max_length=100)

    def __init__(self, *args, tenant, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].validators.append(
            ArabicUniqueValidator("name", queryset=Member.objects.filter(tenant=tenant))
        )
```

The form error names the model and field from the queryset:
`Member with this name already exists: “فاطمة الزهراء”.`

## Enforce it in the database { #constraint }

A validator runs before the save and cannot see a concurrent save of an
equivalent value, nor writes that skip `full_clean()` such as `save()`,
`bulk_create()` or `update()`. `ArabicUniqueConstraint` adds a functional
unique index on the key:

```python
ArabicUniqueConstraint(
    "name",
    name="member_tenant_name_arabic_unique",
    scope=("tenant",),
    condition=models.Q(is_archived=False),
)
```

| Argument | Effect |
| --- | --- |
| `field_name` | The `CharField` or `TextField` (or a subclass) whose key must be unique. |
| `name` | Required, as for every Django constraint. |
| `scope` | Field names added to the index, so the key is unique per combination. |
| `condition` | A `Q` object; the index is partial and only rows matching it count. |
| `violation_error_message`, `violation_error_code` | As on Django's `UniqueConstraint`. `violation_error_code` needs Django 5.0 or newer. |

`ArabicUniqueConstraint.validate()`, which `full_clean()` calls, applies the
full Python key, so a model with only the constraint and no validator still
gets the field error above. With a `condition`, a row that does not match it
is not checked at all, and only matching rows are compared against. The
validator's `condition` filters the rows compared against but checks every
value. Use the same condition on both when you declare both.

`conflicting_value(model, instance, using="default")` returns the stored
value `instance` would collide with, or `None`.

## What runs in SQL and what runs in Python { #sql-and-python }

`django_rtl_admin.uniqueness.SQL_NORMALIZED_CHARS` lists the characters each
backend folds in the index.
The validator and `validate()` always apply every rule in Python, so through
forms, the admin and `full_clean()` the result is the same everywhere. The
difference matters only for writes that skip validation.

| Rule | PostgreSQL index | SQLite index | Validator |
| --- | --- | --- | --- |
| `آ أ إ ٱ ؤ ئ ة ى` | SQL | SQL | Python |
| Tatweel | SQL | SQL | Python |
| The eight common harakat U+064B–U+0652 | SQL | SQL | Python |
| Combining maddah and hamza U+0653–U+0655, superscript alef U+0670 | SQL | SQL | Python |
| Rarer marks U+0656–U+065F | SQL | Python only | Python |
| Arabic-Indic and Persian digits | SQL | Python only | Python |
| ALM, LRM, RLM | SQL | SQL | Python |
| Embeddings, overrides and isolates U+202A–U+202E, U+2066–U+2069 | SQL | Python only | Python |

On PostgreSQL one `TRANSLATE()` call computes the full key, derived from
`arabic_unique_key()` itself so SQL never folds a character Python keeps.
SQLite and other backends use nested `REPLACE()` calls. SQLite before 3.46 has
a fixed parser stack that allows only about 29 nested calls, and an index must
parse on every SQLite version that later opens the database file, so the
SQLite index folds the 24 most common characters only.

```python
from django_rtl_admin.uniqueness import SQL_NORMALIZED_CHARS

assert "\u064e" in SQL_NORMALIZED_CHARS["sqlite"]  # fatha
assert "\u0661" not in SQL_NORMALIZED_CHARS["sqlite"]  # Arabic-Indic one
assert "\u0661" in SQL_NORMALIZED_CHARS["postgresql"]
```

PostgreSQL and SQLite are tested. Other backends receive the `REPLACE()` chain
and need functional unique indexes (MySQL 8.0.13 or newer). MySQL has no
partial indexes, so Django skips a constraint with a `condition` there and
reports `models.W036`.

## Migrations { #migrations }

`makemigrations` writes the constraint by field name, not as the expression,
so a second `makemigrations` finds no changes:

```python
migrations.AddConstraint(
    model_name="member",
    constraint=django_rtl_admin.uniqueness.ArabicUniqueConstraint(
        "name", name="member_tenant_name_arabic_unique", scope=("tenant",)
    ),
)
```

The validator serializes as `django_rtl_admin.uniqueness.ArabicUniqueValidator()`.
The SQL expression is generated by the installed package, not stored in the
migration. An index already created keeps the expression it was built with
until the constraint is removed and added again.

## Find existing duplicates first { #existing-duplicates }

Adding the constraint to a table that already holds equivalent values fails
with an `IntegrityError` during `migrate`. List them first and merge or rename
them:

```python
from collections import defaultdict

from django_rtl_admin import arabic_unique_key

groups = defaultdict(list)
for pk, tenant_id, name in Member.objects.values_list("pk", "tenant_id", "name"):
    groups[(tenant_id, arabic_unique_key(name))].append(pk)
duplicates = {key: pks for key, pks in groups.items() if len(pks) > 1}
```

## Admin integration { #admin }

Validation errors already appear on the field in the admin. Add
`ArabicUniqueAdminMixin` for the case the validator cannot see: two staff
members saving equivalent names at the same moment. The database rejects the
second save; without the mixin that is a server error.

```python
from django.contrib import admin

from django_rtl_admin import ArabicUniqueAdminMixin


@admin.register(Author)
class AuthorAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    list_display = ("name",)
```

The mixin runs `save_model()` and `save_formset()` in a savepoint. When an
`ArabicUniqueConstraint` of the model rejects the save, the change form is
shown again with the submitted data and the error on the field, naming the
value saved first. An inline row's error is shown above the form, because the
failing row is not known. On a `list_editable` changelist the error is shown as
a message. Other `IntegrityError`s are raised as before. Put the mixin before
`admin.ModelAdmin`.

## System check { #system-check }

[`rtl_admin.E010`](system-checks.md#rtl_admine010-arabic-uniqueness-on-a-non-text-field)
reports an `ArabicUniqueConstraint` whose `field_name` is not a `CharField`
or `TextField`, and an `ArabicUniqueValidator` attached to such a field. A
`field_name` that does not exist is left to Django's own `models.E012`.

## Limits { #limits }

- The key decides that two values may not coexist. It does not decide that two
  people or organizations are the same; keep the original spelling.
- The error message shows the stored spelling of the conflicting row. If the
  values are private, for example in a signup form open to the public, pass a
  `message=` without `%(conflict)s`.
- On SQLite before 3.46 the validator's database lookup uses the Python
  function that `arabic_search_expression()` registers on Django's connection,
  while the index uses only `REPLACE()`. Run writes through Django there.
- A `NULL` value is never a duplicate, in the index and in the validator.
- An empty string has the key `""`. Like every Django validator,
  `ArabicUniqueValidator` skips empty values, but the constraint does not:
  two blank values collide. Use `null=True` or a `condition` to allow several.
