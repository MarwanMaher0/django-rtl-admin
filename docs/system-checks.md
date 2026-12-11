---
title: System checks | django-rtl-admin
description: Diagnose rtl_admin.E001 through E019 and W001 through W008 for invalid settings, model field, romanization, Arabic search, CSV import, XLSX export, vehicle plate, bilingual, duplicate finder, Arabic uniqueness, Arabic personal name fields, counted nouns and SMS field configuration, app order, and language-switcher configuration.
---

# System checks

The package can report sixteen error IDs and eight warning IDs. Run the checks
with Django's standard command:

```sh
python manage.py check
```

E001 through E010, E012 through E016 and E019 are Django `Error` objects; W001 through
W008 are `Warning` objects. Their prefix is `rtl_admin`, not `django_rtl_admin`.
`RTLAdminConfig.ready()` registers the nineteen check functions in the checks
module. E004 and E006 are model field checks instead: Django calls
`ArabicSlugField.check()` and `PlateField.check()` when checking the model.

The checks that inspect configuration read raw settings rather than the runtime
configuration accessor, so invalid configuration is reported without those
checks raising `ImproperlyConfigured`. Runtime validation remains in place.

| ID | Condition | Primary fix |
| --- | --- | --- |
| `rtl_admin.E001` | A choice setting has an unsupported value. | Use one of the accepted choices for the reported option. |
| `rtl_admin.E002` | A `ModelAdmin` declares an unknown, non-concrete, or malformed `romanized_fields` entry, or an unsupported `romanize_scheme`. | Set `romanized_fields` to a sequence of concrete model field names and `romanize_scheme` to `"icao"` or `"simple"`. |
| `rtl_admin.E003` | `RTL_ADMIN_WEEKEND` is not a mapping, names a country outside the built-in table, or holds a malformed weekend value. | Map a built-in country code to weekday numbers `0` (Monday) to `6` (Sunday), or remove the entry. |
| `rtl_admin.E004` | `ArabicSlugField.populate_from` names a field missing from the model. | Use the model field name (e.g. `populate_from="title"`), or omit `populate_from` for a manual slug. See [Arabic slugs](slugs.md#arabic-slug-field). |
| `rtl_admin.E005` | Invalid `arabic_search_fields` setting or entry. | Use a sequence of text field paths, optionally prefixed with `^` or `=`; omit `@` and lookup suffixes. |
| `rtl_admin.E006` | `PlateField.country` is not `"SA"` or `"EG"`. | Set `country="SA"` or `country="EG"`. See [Vehicle plates](plates.md#model-and-form-fields). |
| `rtl_admin.E007` | A `BilingualField` sets `required` to something other than `"ar"`, `"en"`, or `None`, or its logical or generated `<name>_ar` / `<name>_en` column clashes with an existing model field. | Set `required` to `"ar"`, `"en"`, or `None`, and rename or remove the clashing field. See [Bilingual fields](bilingual.md#system-check). |
| `rtl_admin.E008` | A `CsvImportAdminMixin` admin names an unknown field, a non-editable field, or a primary key in `csv_import_fields`. | Use editable model field names other than the primary key as keys. See [CSV import](imports.md#enable-import). |
| `rtl_admin.E009` | Invalid `duplicate_fields` setting or entry. | Use a sequence of direct `CharField` or `TextField` names, such as `("name",)` for one field. See [Finding possible duplicate names](duplicates.md#admin-action). |
| `rtl_admin.E010` | An `ArabicUniqueConstraint` or `ArabicUniqueValidator` targets a field that is not a `CharField` or `TextField`. | Point it at a text field, or remove it. See [Arabic-aware uniqueness](uniqueness.md#system-check). |
| `rtl_admin.E012` | `sms_fields` names a missing or non-text field, or a `max_segments` below 1. | Use direct `CharField`/`TextField` names and a positive `max_segments`. See [SMS segment counting](sms.md#system-check). |
| `rtl_admin.E013` | An `arabic_ordering_fields` or `ArabicLetterListFilter.field_name` entry names a missing field or ends at a non-text field. | Use a sequence of text field paths, such as `("title",)`. See [Arabic collation](collation.md#system-check). |
| `rtl_admin.E014` | A registered admin's `arabic_name_fields` is not a sequence of field names, names a missing field, or names a field that is not a `CharField` or `TextField`. | Set `arabic_name_fields` to a sequence of text field names, such as `("full_name",)`. See [Arabic personal names](names.md#system-check). |
| `rtl_admin.E015` | A model declares `arabic_noun`, but its value is not an `ArabicNoun` instance. | Set `arabic_noun` to an `ArabicNoun` on the model class or remove the attribute. See [Arabic counted nouns](counting.md#admin-action-messages). |
| `rtl_admin.E016` | `reading_time_fields` is not a sequence of names, or an entry does not name a concrete `CharField` or `TextField` on the model. | Use direct names of concrete text fields, such as `("body",)`. See [Reading time](reading-time.md#admin). |
| `rtl_admin.E019` | An `xlsx_export_fields` entry names no field or attribute of the model or the admin, or `xlsx_export_max_rows` is outside 1 to 1,048,575. | List columns as in `list_display` and set a row limit a sheet can hold. See [XLSX export](xlsx-export.md#system-check). |
| `rtl_admin.W001` | The RTL admin app is listed after contrib admin. | Put `django_rtl_admin` before `django.contrib.admin`. |
| `rtl_admin.W002` | `RTL_ADMIN` contains unsupported keys. | Correct or remove the reported keys. |
| `rtl_admin.W003` | The switcher is enabled and `set_language` cannot be reversed. | Route Django's language endpoint or disable the switcher. |
| `rtl_admin.W004` | The switcher is enabled and the exact `LocaleMiddleware` path is absent. | Add the middleware or disable the switcher. |
| `rtl_admin.W005` | `RTL_ADMIN` is neither a mapping nor `None`, or a checked option has an invalid type. | Use a mapping or `None` and the documented option types. |
| `rtl_admin.W006` | An `EXTRA_RTL_LANGUAGES` code is missing from `settings.LANGUAGES_BIDI`. | Add the code to `LANGUAGES_BIDI` or remove it from `EXTRA_RTL_LANGUAGES`. |
| `rtl_admin.W007` | The switcher is enabled and `LocaleMiddleware` is out of order. | Put it after `SessionMiddleware` and before `CommonMiddleware` when present. |
| `rtl_admin.W008` | The switcher is enabled and some switcher codes do not match `settings.LANGUAGES`. | Add the codes to `LANGUAGES` or remove them from the switcher. |

## `rtl_admin.E001`: invalid setting choices

`check_settings_values` emits a separate E001 for each invalid option in this
table:

| Setting | Accepted values |
| --- | --- |
| `ISOLATION_DIRECTION` | `"auto"`, `"ltr"`, `"rtl"` |
| `NUMERALS` | `"auto"`, `"latn"`, `"arab"`, `"arabext"` |
| `LANGUAGE_SWITCHER_LABELS` | `"native"`, `"translated"`, `"both"` |

Correct the reported value or omit the option to use its default. The check
reports invalid choices before runtime access; accessing an invalid choice at
runtime still raises `ImproperlyConfigured`.

## `rtl_admin.E002`: invalid `romanized_fields`

`check_romanized_fields` inspects every registered `ModelAdmin` using
`RomanizedNameMixin` (or defining `romanized_fields` or `romanize_scheme`) and
emits an E002 error when:

- `romanize_scheme` is not `"icao"` or `"simple"`.
- `romanized_fields` is not a sequence of field names (for example, a bare
  string instead of a tuple or list).
- An entry is not a string.
- A field name does not exist on the registered model.
- A field name refers to a non-concrete relation (such as a reverse foreign
  key).

Fix the field name or scheme on the `ModelAdmin`:

```python
from django.contrib import admin

from django_rtl_admin import RomanizedNameMixin


class PersonAdmin(RomanizedNameMixin, admin.ModelAdmin):
    romanized_fields = ("name_ar",)
    romanize_scheme = "icao"
```

See [Arabic name romanization](romanize.md) for `RomanizedNameMixin` usage.

## `rtl_admin.E003`: invalid `RTL_ADMIN_WEEKEND` { #rtl_admine003-invalid-rtl_admin_weekend }

`check_weekend_settings` reads the raw `RTL_ADMIN_WEEKEND` setting — the
per-country weekend override behind the business-day helpers in
`django_rtl_admin.workweek` — and emits an E003 error when:

- the setting is not a mapping of country code to weekend days;
- a key is not one of the countries in the built-in table (`AE`, `BH`, `EG`,
  `JO`, `KW`, `MA`, `OM`, `QA`, `SA`);
- a value is not a non-empty collection of weekday numbers `0` (Monday) to
  `6` (Sunday) that leaves at least one working day. A bare string, an empty
  collection, an out-of-range weekday and a seven-day "weekend" are all
  rejected.

Correct or remove the entry:

```python
RTL_ADMIN_WEEKEND = {
    "EG": (5, 6),
}
```

At runtime an invalid entry is ignored with a logged warning, so this check
is what tells you a typo never took effect. Country codes outside the table
are not configurable on purpose: they share the documented fallback weekend.
See [Business days](workweek.md#rtl-admin-weekend) for the helper API.
## `rtl_admin.E005`: invalid `arabic_search_fields` { #arabic-search-field-check }

E005 gives a different message and hint for each of these configuration errors:

| Problem | Example | Fix |
| --- | --- | --- |
| The setting is not a sequence of entries | `arabic_search_fields = "title"` | Use `("title",)` for one field. |
| A member is not a string | `("title", 42)` | Remove the number or replace it with a field path in quotes. |
| Unsupported full-text prefix | `@title` | Use `title` for substring, `^title` for prefix, or `=title` for exact matching. |
| Unknown field | `publisher__nmae` | Check the field name on the related model: `publisher__name`. |
| Final field is not text | `price` (a decimal) or `publisher` (a relation) | End the path at a `CharField` or `TextField`, such as `publisher__name`. |
| Traversal through a non-relation | `title__name` or `title__icontains` | Stop at `title`; `__` follows relations, not lookup suffixes. |

For working examples of all three match modes, see the [Arabic search guide](search.md).

## `rtl_admin.E006`: invalid plate country { #rtl_admine006-invalid-plate-country }

`PlateField.check()` emits an E006 error when a model declares a `PlateField`
whose `country` option is anything other than `"SA"` or `"EG"` (after trimming
and uppercasing).

Set `country` to one of the two supported codes:

```python
from django.db import models

from django_rtl_admin import PlateField


class Vehicle(models.Model):
    plate = PlateField(country="SA")
```

See [Vehicle plates](plates.md) for the Saudi and Egyptian letter tables and
field behavior.

## `rtl_admin.E007`: invalid `BilingualField` { #rtl_admine007-invalid-bilingual-field }

`check_bilingual_fields` inspects every installed model that declares a
`BilingualField` and emits an E007 error when:

- `required` is not `"ar"`, `"en"`, or `None` (booleans, integers, empty
  strings, and other language codes are all rejected).
- The logical attribute name or either contributed column (`<name>_ar`,
  `<name>_en`) clashes with another field on the same model or an ancestor
  model, whether declared before or after the `BilingualField`.

Fix the `required` argument or remove the clashing column:

```python
from django.db import models

from django_rtl_admin import BilingualField


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")
```

See [Bilingual fields](bilingual.md) for `BilingualField` and
`BilingualAdminMixin` usage.

## `rtl_admin.E008`: invalid `csv_import_fields` keys { #csv-import-field-check }

`check_csv_import_fields` checks registered model admins that use
`CsvImportAdminMixin`. For each reported key, correct the field name or remove
it if the field cannot be edited or is the primary key. The check does not
validate header aliases or the import form's widgets; see the
[CSV import guide](imports.md#enable-import) for those requirements.

## `rtl_admin.E010`: Arabic uniqueness on a non-text field { #rtl_admine010-arabic-uniqueness-on-a-non-text-field }

`check_arabic_unique` inspects every installed model and emits an E010 error
when:

- an `ArabicUniqueConstraint` in `Meta.constraints` names a field that is not a
  `CharField` or `TextField` (or a subclass of either);
- an `ArabicUniqueValidator` is in the `validators` of such a field.

A constraint whose `field_name` does not exist is left to Django's
`models.E012`. Point the constraint or the validator at a text field:

```python
from django.db import models

from django_rtl_admin import ArabicUniqueConstraint, ArabicUniqueValidator


class Author(models.Model):
    name = models.CharField(max_length=100, validators=[ArabicUniqueValidator()])

    class Meta:
        constraints = [ArabicUniqueConstraint("name", name="author_name_arabic_unique")]
```

See [Arabic-aware uniqueness](uniqueness.md) for the key, the validator, the
constraint and the admin mixin.

## `rtl_admin.E012`: invalid `sms_fields` { #rtl_admine012-invalid-sms_fields }

`check_sms_fields` inspects every registered `ModelAdmin` using
`SmsAdminMixin` and emits an E012 error when an `sms_fields` entry is not a
string naming a concrete `CharField` or `TextField` on the model, or when the
effective `max_segments` (`sms_max_segments` on the admin, or the
`SmsTextField`'s own limit) is below 1 or not an integer.

Fix the field name or limit on the `ModelAdmin`:

```python
from django.contrib import admin

from django_rtl_admin import SmsAdminMixin


class AnnouncementAdmin(SmsAdminMixin, admin.ModelAdmin):
    sms_fields = ("body",)
    sms_max_segments = 3
```

See [SMS segment counting](sms.md) for the counter, validator and preview
action.

## `rtl_admin.E013`: Arabic collation on a non-text field { #rtl_admine013-arabic-collation-on-a-non-text-field }

`check_arabic_collation_fields` inspects every registered `ModelAdmin` and
emits an E013 error when:

- `arabic_ordering_fields` is not a sequence of field name strings (for
  example, a bare string instead of a tuple or list);
- an entry is not a string;
- a field path names a field missing from the model or a related model;
- a field path ends at a field that is not a `CharField` or `TextField` (or a
  subclass of either), or crosses a non-relation field;
- the `field_name` of an `ArabicLetterListFilter` subclass in `list_filter`
  has any of these problems.

Point both settings at text fields; `__` follows relations and a `-` prefix
marks descending ordering:

```python
from django.contrib import admin

from django_rtl_admin import ArabicLetterListFilter, ArabicOrderingAdminMixin


class TitleLetterFilter(ArabicLetterListFilter):
    field_name = "title"


class BookAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
    arabic_ordering_fields = ("title",)
    list_filter = (TitleLetterFilter,)
```

See [Arabic collation and letter index](collation.md) for the sort key, the
letter index and the ordering strategies.

## `rtl_admin.E014`: invalid `arabic_name_fields` { #rtl_admine014-invalid-arabic_name_fields }

`check_arabic_name_fields` runs over every registered `ModelAdmin` and emits an
E014 error for each problem it finds in `arabic_name_fields`, reporting all of
them together in one run:

- `arabic_name_fields must be a sequence of field names.` — the value is not a
  tuple or list, for example a bare string such as `"full_name"`.
- `arabic_name_fields entry {name!r} names a missing field on {label}.` — the
  entry is not a string, or names a field the model does not have.
- `arabic_name_fields entry {name!r} is not a text field on {label}.` — the
  entry names a field that is not a `CharField` or `TextField`.

Point `arabic_name_fields` at the text fields that hold whole personal names:

```python
from django.contrib import admin

from django_rtl_admin import ArabicNameAdminMixin


class ResidentAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
    arabic_name_fields = "full_name"  # a bare string, not ("full_name",)


class ReportAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
    arabic_name_fields = ("age",)  # an IntegerField, not a text field
```

The three messages are English strings like the messages of the other admin
checks; they are not translated. See
[Arabic personal names](names.md#system-check) for the parsing, rendering and
admin behavior behind the setting.

## `rtl_admin.E015`: invalid `arabic_noun` { #rtl_admine015-invalid-arabic_noun }

The check inspects installed models, even if they are not registered in an
admin site. Assign an `ArabicNoun` instance on the model class or remove the
attribute to fall back to the verbose names. `None`, strings, and dictionaries
are not valid declarations.

## `rtl_admin.E016`: invalid `reading_time_fields` { #reading-time-field-check }

Use a tuple or list of concrete `CharField` or `TextField` names on the model.
Replace or remove a name that does not exist, refers to a reverse relation or
property, or names another field type. See [Reading time](reading-time.md)
for the admin setup.

## `rtl_admin.E019`: invalid XLSX export options { #xlsx-export-check }

The check inspects every `ModelAdmin` registered on an admin site. It reads
the `xlsx_export_*` attributes whether the admin uses `XlsxExportAdminMixin`
or lists `export_as_xlsx` itself, and reports one error for each problem:

- `xlsx_export_fields` is not `None` or a sequence, or an entry is not a
  display callable or the name of a model field, a related `field__subfield`
  path, a model attribute or an admin attribute.
- `xlsx_export_max_rows` is not an integer from 1 to 1,048,575. A sheet holds
  1,048,576 rows and the header takes the first.
- `xlsx_export_header` is not `"verbose"` or `"name"`, or
  `xlsx_export_digits` is not `"latn"` or `"native"`.

```python
class BookAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
    xlsx_export_fields = ("title", "isbm")  # no field or attribute named "isbm"
    xlsx_export_max_rows = 2_000_000  # more rows than a sheet holds
```

A related path is followed through forward foreign keys and one-to-one
fields, so `category__nam` is reported when `Category` has no `nam`. A reverse
relation's query name, such as `chapter`, is not an attribute of the model and
is reported too. The messages are English strings and are not translated. See
[XLSX export](xlsx-export.md#options) for the options.

## `rtl_admin.W001`: app order

The check uses `django.apps.apps.get_app_configs()` and reads each config's
`name` in registry order. If both `django_rtl_admin` and `django.contrib.admin`
are present, the former must appear first. If either is absent, this check is
silent.

Insert the app before contrib admin in your existing app list, retaining the
project's other apps and dependencies. This fragment illustrates the order:

```python
INSTALLED_APPS = [
    "django_rtl_admin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
```

App-template resolution follows this order so the package can shadow
`admin/base_site.html`. Both usual paths such as
`django_rtl_admin.apps.RTLAdminConfig` and custom subclasses such as
`myproject.apps.MyAdminConfig` are recognized through their registered `name`
(for example, `django.contrib.admin`), not their import path.

A clean W001 result does not prove the effective template comes from the package:
project-level templates and custom loaders can still take precedence. If you
maintain an override, extend `django_rtl_admin/base_site.html` as described in
[Installation](installation.md).

## `rtl_admin.W002`: unknown settings

The check compares the keys in `RTL_ADMIN` with the supported defaults. A single
warning lists all unknown keys in sorted order and its hint lists supported keys.
Unknown keys are ignored, so a typo does not disable or configure a feature.

For example, use `ENABLE_CSS`, not `ENABEL_CSS`:

```python
RTL_ADMIN = {
    "ENABLE_CSS": False,
}
```

See [Configuration](configuration.md) for all supported settings. W002 checks
key names only; E001 reports invalid choices and W005 reports the type problems
listed below.

## `rtl_admin.W003`: missing language endpoint

When `LANGUAGE_SWITCHER` is truthy, the check calls `reverse("set_language")`.
Any ordinary exception from that call produces W003, including a missing route
or another URLconf error. The name must be available without a namespace.

Add Django's language endpoint to the root URLconf alongside your other routes:

```python
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
```

If the route already exists, investigate the underlying URLconf/reversal error.
If you do not offer switching, set `RTL_ADMIN["LANGUAGE_SWITCHER"] = False`.

The switcher inclusion tag hides the form for `NoReverseMatch` only. The check
catches more exceptions, so not every W003-causing URLconf error is also hidden
at render time. Routing a name alone does not prove a custom replacement view
implements Django's language-cookie behavior.

## `rtl_admin.W004`: missing locale middleware

When `LANGUAGE_SWITCHER` is truthy, the exact string
`django.middleware.locale.LocaleMiddleware` must be in `MIDDLEWARE`. Otherwise
the check warns that the selected language will not stick.

Add it after `SessionMiddleware` and before `CommonMiddleware`, retaining the
rest of your middleware. A standard arrangement is:

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
```

W004 checks for presence; W007 below checks the order. A compatible custom
subclass under a different import path is not recognized. Missing middleware
does not hide the switcher form; it is a separate runtime requirement. Follow
[Quick start](quick-start.md) for the complete language-selection setup.

## `rtl_admin.W005`: invalid setting types

`check_settings_types` emits a separate W005 for each invalid type it detects:

| Setting | Type requirement |
| --- | --- |
| `RTL_ADMIN` | A `collections.abc.Mapping` (such as `dict` or `types.MappingProxyType`), or `None` to use the defaults. |
| `EXTRA_RTL_LANGUAGES` | Must not be a bare string; use a collection of language codes instead. |
| `FONT_STACK` | `None`, a string, or a sequence of strings such as a list or tuple. |
| `LANGUAGE_SWITCHER_LANGUAGES` | `None` or a sequence of language codes or `(code, label)` pairs. |
| `CURRENCY` | A three-letter ASCII string. |
| `FIRST_DAY_OF_WEEK` | `None` or an integer from `0` (Sunday) to `6` (Saturday), not a boolean. |
| `WEEKEND_DAYS` | `None` or a collection of integers from `0` (Sunday) to `6` (Saturday), not a string, mapping, or boolean entry. |
| `ENABLE_CSS`, `ISOLATE_CHANGELIST`, `ISOLATE_READONLY_FIELDS`, `ISOLATE_TABLE_CELLS`, `PLAINTEXT_FORM_FIELDS`, `NORMALIZE_INPUT_DIGITS`, `USE_BABEL`, `LANGUAGE_SWITCHER` | A real `bool` (`True` or `False`), not a truthy or falsy substitute. |

For example, use `False`, not `"false"` or `0`, for a switch. Omitting
`RTL_ADMIN` or setting it to `None` uses the defaults. Mapping values are checked
normally, including unknown keys, invalid choices and language-switcher setup.
The `EXTRA_RTL_LANGUAGES` diagnostic targets bare strings, not language-code
validity. These type checks are not comprehensive validation of all
configuration contents.

## `rtl_admin.W006`: extra RTL language missing from `LANGUAGES_BIDI`

`check_extra_rtl_languages_bidi` emits W006 when a code in
`RTL_ADMIN["EXTRA_RTL_LANGUAGES"]` is absent from Django's
`settings.LANGUAGES_BIDI`. Django sets `<html dir>` from that setting, using the
language's base code as `get_language_bidi()` does. Without the corresponding
entry, Django renders an LTR document while the package adds
`rtl-admin--rtl` to the body, so contrib `admin/css/rtl.css` is not loaded and
the two directions disagree.

The check compares base codes the same way: an extra `ps-AF` is satisfied by
`"ps"` in `LANGUAGES_BIDI`. It skips a bare-string value, which W005 already
reports, and it does nothing when `EXTRA_RTL_LANGUAGES` is omitted or empty.
The package's direction helpers also read `LANGUAGES_BIDI` -- they ignore the
per-language `bidi` flag in `LANG_INFO` -- so a code marked bidi only there
still needs the entry. Align both settings when promoting a new language:

```python
from django.conf.global_settings import LANGUAGES_BIDI

LANGUAGES = [..., ("ps", "Pashto")]
LANGUAGES_BIDI = [*LANGUAGES_BIDI, "ps"]
RTL_ADMIN = {"EXTRA_RTL_LANGUAGES": ("ps",)}
```

Adding the code to `LANGUAGES_BIDI` alone is enough for the package's direction
helpers. `EXTRA_RTL_LANGUAGES` is for locales that Django does not know yet;
mirror each code in `LANGUAGES_BIDI` when the document should be RTL too. That
pairing is the usual case, and W006 enforces it.

## `rtl_admin.W007`: locale middleware order

Place `LocaleMiddleware` after `SessionMiddleware` so it can read the session
that `SessionMiddleware` sets up. Place it before `CommonMiddleware` because
`CommonMiddleware` redirects depend on the active language. W007 skips each
comparison if the corresponding middleware is absent.

## `rtl_admin.W008`: switcher languages missing from `LANGUAGES`

Add the listed codes to `settings.LANGUAGES` or remove them from
`LANGUAGE_SWITCHER_LANGUAGES`. W008 accepts an exact or base language code
match, ignoring case. It skips `None` because the switcher uses `settings.LANGUAGES`
directly, and it skips malformed values, which W005 reports.

For example, use the same codes in both settings:

```python
LANGUAGES = [("en", "English"), ("ar", "Arabic")]
RTL_ADMIN = {"LANGUAGE_SWITCHER_LANGUAGES": ["en", "ar"]}
```

## Disabling the switcher checks

If the switcher is not wanted, disable its feature rather than merely hiding
warnings:

```python
RTL_ADMIN = {
    "LANGUAGE_SWITCHER": False,
}
```

This skips W003, W004, W007, and W008 and suppresses the form and its script.
It does not disable other checks. W003 and W004 can occur together, and they
still run with only one configured language even though the form hides in that
case.

## What a clean result does not guarantee

The checks do not validate `USE_I18N`, request/CSRF template context,
asset delivery, Babel availability, or effective template inheritance. Checks
cover the field options above, including romanization, Arabic search, and CSV import, not
every mixin attribute.
Use [Template tags and filters](template-tags.md) for rendering requirements and
[Admin mixin](admin-mixin.md) for column isolation and its opt-outs.
