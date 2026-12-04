---
title: Arabic slugs | django-rtl-admin
description: Generate Unicode or Latin URL slugs from Arabic titles. Populate a blank ArabicSlugField, preserve a published URL and enforce uniqueness per model or per category.
---

# Arabic slugs { #arabic-slugs }

A title such as `مُحَمَّد ١٢` can appear in a URL as `محمد-12` or `muhammad-12`.
Use `django_rtl_admin.slugs.arabic_slugify` to generate the text, or declare
`ArabicSlugField` on a Django model to generate it when saving. Neither option
requires changing the title itself.

## Choose a script { #choose-a-script }

`arabic_slugify(text, *, mode="unicode", max_length=None)` returns plain text.
Choose `mode="latin"` for an ASCII URL; an unknown mode or invalid length
raises `ValueError`.

```python
from django_rtl_admin.slugs import arabic_slugify

assert arabic_slugify("مُحَمَّد ١٢", mode="unicode") == "محمد-12"
assert arabic_slugify("مُحَمَّد ١٢", mode="latin") == "muhammad-12"
assert arabic_slugify("باب البيت", mode="unicode", max_length=5) == "باب"
```

**Unicode** keeps the Arabic letters. It applies NFKC compatibility
normalization (including Arabic presentation forms), strips harakat
(U+064B–U+065F and U+0670), tatweel (`ـ`) and Unicode `Bidi_Control`
characters, and converts Arabic-Indic and Persian digits to `0`–`9`.

| Letters in the title | Letters in the Unicode slug |
| --- | --- |
| `أ`, `إ`, `آ`, `ٱ` | `ا` |
| `ؤ`, `ئ` | `و`, `ي` respectively |
| `ء`, `ة`, `ى` | Unchanged: `ء`, `ة`, `ى` |

Letters are lowercased. Runs of characters other than letters or numbers
(including spaces, punctuation and `_`) become a single hyphen; there is no
leading or trailing hyphen. For example, `أَبْواب__القِراءة ۱۲` becomes
`ابواب-القراءة-12`.

**Latin** starts with the original title, not with the Unicode slug. It calls
`romanize_arabic(text, scheme="simple")` and then Django's ASCII `slugify()`.
This preserves information in written short vowels and shadda: `مُحَمَّد` gives
`muhammad`, while unvocalized `محمد` gives `mhmd`. See the
[simple romanization rules](romanize.md#simple-scheme) for other examples.

In either mode, `None`, empty or whitespace-only input gives `""`. If Arabic input
would otherwise produce no slug, the fallback is `arabic`: for example, a
string containing only tatweel, or `ء` on its own in Latin mode.
`max_length=None` means no limit; otherwise pass a positive integer. Shortening
keeps complete hyphen-separated segments when possible (`باب-البيت` at length
5 becomes `باب`). If the first segment is too long, it is cut to fit.

The helper exported as `django_rtl_admin.arabic_slugify` (also in
`django_rtl_admin.formatting`) is a **different, unchanged API**. It takes
`allow_unicode` and uses a fixed transliteration table by default. Keep using
it for existing URLs; see its [API reference](api.md#arabic-slugify).

## Populate an empty model field { #arabic-slug-field }

```python
from django.db import models

from django_rtl_admin import ArabicSlugField


class Book(models.Model):
    title = models.CharField(max_length=200)
    slug = ArabicSlugField(populate_from="title", unique=True, blank=True)
```

`ArabicSlugField` is a `models.SlugField`. Select the script with `mode`
(default `"unicode"`, or `"latin"`), not `allow_unicode`. Standard field
options such as `max_length` and `blank` still apply. Here `blank=True` lets an
editor leave the field empty on a form.

`populate_from` names the field that supplies the title. Generation runs when
the slug is empty, not every time the title changes. A nonblank slug, whether
entered by hand or generated on an earlier save, is not overwritten. Without
`populate_from`, supply the slug yourself. Django migrations preserve the field
options. As with any new model field, create and apply a migration. Run
`python manage.py check` to catch a misspelled source
field: `rtl_admin.E004` means that `populate_from` names a field that does not
exist on the model.

For Unicode URLs use a route that accepts Unicode, such as
`path("books/<str:slug>/", book_detail)`. Django's built-in `<slug:slug>` path
converter matches ASCII, even if the model field accepts Unicode.

## Global or scoped uniqueness { #slug-uniqueness }

`unique=True` makes a slug unique across the model. The first book titled
`طبعة` gets `طبعة`; subsequent books with that title get `طبعة-2`, `طبعة-3`, and
so on, skipping occupied values. The base is shortened to leave room for the
whole suffix within `max_length`. If even one character plus the suffix cannot
fit, saving raises `ValueError`. When regenerating a slug on an existing row,
that row is not a collision with itself. With neither `unique=True` nor
`unique_with`, repeated titles can generate identical slugs.

To let the same slug exist
in two categories, **omit `unique=True`** and set `unique_with=("category",)`.
The field then looks for collisions only among rows with the same category.
Pair that lookup with a database `UniqueConstraint` on the same columns:

```python
class Article(models.Model):
    category = models.CharField(max_length=40)
    title = models.CharField(max_length=200)
    slug = ArabicSlugField(populate_from="title", unique_with=("category",), blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("category", "slug"), name="article_category_slug_uniq"),
        ]
```

`unique_with` does not create a database constraint, and adding it to a field
with `unique=True` does not relax global uniqueness. A lookup cannot reserve a
slug: concurrent saves can choose the same candidate. Keep the constraint and
handle `IntegrityError` at the transaction boundary if writers can race. A
manually supplied duplicate is not renamed to satisfy a constraint.

## Admin preview { #admin-preview }

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin

from .models import Book


@admin.register(Book)
class BookAdmin(BidiSafeAdminMixin, admin.ModelAdmin):
    prepopulated_fields = {"slug": ("title",)}
```

Use `prepopulated_fields` for a preview while typing; `populate_from` is the
model setting and does not require an admin form or JavaScript. The browser
previews the slug before any uniqueness check. A submitted preview is a
nonblank value: edit it to resolve a collision, or clear it before saving to
let `populate_from` choose an available slug. Ordinary `models.SlugField` targets keep their
[existing admin behavior](admin-mixin.md#arabic-slug-prepopulation).
