---
title: Bilingual fields | django-rtl-admin
description: Store Arabic and English columns with BilingualField, resolve the active language with bilingual() and |bilingual, and edit, search, and sort pairs in Django admin with BilingualAdminMixin.
---

# Bilingual fields { #bilingual-fields }

Arab Django projects frequently store titles, names, and descriptions in two
columns — `<name>_ar` and `<name>_en`. `django_rtl_admin.bilingual` keeps those
as two ordinary Django database columns while giving models, templates, and
`ModelAdmin` classes a single logical field name.

## Declare a bilingual pair on a model { #bilingual-field }

```python
from django.db import models

from django_rtl_admin import BilingualField


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")
    description = BilingualField(field_class=models.TextField, required=None)
    sku = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return self.title
```

`BilingualField` contributes two standard Django columns to the model through
`contribute_to_class()`: `title_ar` and `title_en` (as `models.CharField` by
default, or `models.TextField` when `field_class=models.TextField`). Passing a
different `field_class` raises `TypeError`.

| Option | Default | Effect |
| --- | --- | --- |
| `verbose_name` | `None` | Logical label used by `BilingualAdminMixin` to build `<Field> (Arabic)` and `<Field> (English)` form labels. Defaults to the attribute name with underscores replaced by spaces. |
| `max_length` | `None` | Forwarded to both generated columns when provided. |
| `required` | `None` | `"ar"`, `"en"`, or `None`. Sets `blank=False` on the required column and `blank=True` on the optional column(s). Any other value is reported by [`rtl_admin.E007`](system-checks.md#rtl_admine007-invalid-bilingual-field). |
| `field_class` | `models.CharField` | Column class contributed for both sides (`models.CharField` or `models.TextField`). |
| `help_text` | `""` | Shown once on the pair in `BilingualAdminMixin`. |
| `db_index` | `False` | Forwarded to both generated columns. |
| `default` | `""` | Default string value for both generated columns. |
| `editable` | `True` | Forwarded to both generated columns. |

Because only the two plain columns are added to `_meta.local_fields` — without
language-dependent lazy strings serialized onto them — `python manage.py
makemigrations` records ordinary `CharField`/`TextField` operations and reports
no changes on subsequent runs in any active language. Abstract model inheritance
preserves both the generated columns and the bilingual metadata.

## Active-language lookup and fallback { #descriptor-fallback }

Declaring `title = BilingualField(...)` installs a read-only
`BilingualDescriptor` at `Product.title`. Reading `product.title` resolves the
value in a fixed fallback order:

1. The column matching Django's active language (`ar*` picks `<name>_ar`; `en*`
   picks `<name>_en`). When the active language is neither Arabic nor English —
   or when translations are inactive — `settings.LANGUAGE_CODE` decides if it
   is Arabic or English, defaulting to English first otherwise.
2. The other column, when the preferred side is `None`, empty, or
   whitespace-only.
3. The empty string `""`, when both sides are empty or whitespace-only.

Assigning to or deleting `product.title` raises `AttributeError`; assign
`product.title_ar` or `product.title_en` directly.

Outside a model, call `bilingual(value_ar, value_en, *, language=None)` to
apply the exact same resolution rules:

```python
from django.utils.translation import override

from django_rtl_admin import bilingual

with override("ar-eg"):
    assert bilingual("قهوة عربية", "Arabic Coffee") == "قهوة عربية"
    assert bilingual("", "Arabic Coffee") == "Arabic Coffee"

with override("en"):
    assert bilingual("قهوة عربية", "Arabic Coffee") == "Arabic Coffee"
    assert bilingual("قهوة عربية", "   ") == "قهوة عربية"

assert bilingual("قهوة عربية", "Arabic Coffee", language="ar") == "قهوة عربية"
```

Non-empty `SafeString` values retain their safe type; plain values are returned
as `str`.

## Template filter { #bilingual-filter }

Load `{% load rtl_admin %}` and use `|bilingual` in templates. The filter
accepts two values piped together, a 2-tuple/list `(value_ar, value_en)`, or a
mapping `{"ar": ..., "en": ...}`:

```django
{% load rtl_admin %}

<h1>{{ product.title_ar|bilingual:product.title_en }}</h1>
<p>{{ title_pair|bilingual }}</p>
<p>{{ title_dict|bilingual }}</p>
```

When Django's autoescaping is on (the default), the chosen value is escaped
with `conditional_escape()`: already-safe strings stay safe, while an unsafe
string is escaped even if the other argument was marked safe. Inside
`{% autoescape off %}`, the chosen value is returned unescaped.

## Admin integration { #bilingual-admin-mixin }

Add `BilingualAdminMixin` to a `ModelAdmin` to edit, validate, search, display,
and order bilingual pairs by their logical name:

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, BilingualAdminMixin

from .models import Product


@admin.register(Product)
class ProductAdmin(BilingualAdminMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("title", "sku")
    search_fields = ("title", "sku")
    ordering = ("title",)
```

`BilingualAdminMixin` works with or without `BidiSafeAdminMixin` (in either MRO
order) and adds the following behavior:

- **Grouped form rows.** Each `(<name>_ar, <name>_en)` pair is placed in one
  labelled admin `.form-row`, whether `fields`/`fieldsets` are auto-generated
  or list the logical name (`"title"`) or both column names. Listing a logical
  name in `exclude` excludes both columns; listing it in `readonly_fields`
  makes both columns read-only, so a POST cannot change them.
- **Explicit direction, language, and labels.** The Arabic input receives
  `dir="rtl" lang="ar"` with the translated label `"%(field)s (Arabic)"`; the
  English input receives `dir="ltr" lang="en"` with `"%(field)s (English)"`.
- **Required-side validation.** When `required="ar"` or `required="en"`, the
  required input enforces a non-empty value with a translated message
  (`"The Arabic value is required."` / `"The English value is required."`) in
  all six shipped locales, while the optional side stays blankable.
- **Search expansion.** Logical names in `search_fields` — including lookup
  prefixes (`^`, `=`, `@`) and foreign-key paths such as `category__name` —
  expand to both `<name>_ar` and `<name>_en`.
- **Changelist display and logical ordering.** Logical names in `list_display`,
  `list_display_links`, and `sortable_by` expand to both columns so both
  values remain visible and individually sortable. Logical names in `ordering`
  (ascending `"title"` or descending `"-title"`) pass Django's admin checks and
  sort by `<name>_ar` first in Arabic and `<name>_en` first in English.
- **Overridden hooks and declaration order.** Logical names returned by
  your own `get_ordering`, `get_exclude`, `get_readonly_fields`, `get_fields`,
  `get_fieldsets`, `get_search_fields`, `get_list_display`,
  `get_list_display_links`, or `get_sortable_by` are expanded too, with or
  without calling `super()`; the hooks stay ordinary bound methods. The two
  columns of a `BilingualField` sit at the field's declaration position in
  `_meta.fields`, migrations, and the default admin form, including in
  abstract base models.

## System check { #system-check }

Running `python manage.py check` validates every installed model declaring a
`BilingualField` and reports `rtl_admin.E007` when:

- `required` is not `"ar"`, `"en"`, or `None` (including booleans or other
  strings).
- The logical name or either generated column (`<name>_ar`, `<name>_en`)
  clashes with an existing field on the model or an ancestor model, whether
  declared before or after the `BilingualField`.

See [System checks](system-checks.md#rtl_admine007-invalid-bilingual-field) for
examples.
