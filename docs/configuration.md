---
title: Configuration reference | django-rtl-admin
description: Configure RTL_ADMIN settings for logical styling, Unicode isolation, input digits, numeral systems, Babel formatting, and admin language-switcher behavior.
---

# Configuration

Configure the package through the `RTL_ADMIN` dictionary in Django settings.
Every key is optional; omitted keys retain their defaults. Start with
[Installation](installation.md) and [Quick start](quick-start.md) before changing
individual features.

```python
RTL_ADMIN = {
    "CURRENCY": "EGP",
    "LANGUAGE_SWITCHER_LABELS": "both",
}
```

## Complete settings reference

The supported keys are defined in `django_rtl_admin.conf.DEFAULTS`.

| Key | Default | Effect |
| --- | --- | --- |
| `ENABLE_CSS` | `True` | Emit the package stylesheet link and any inline font override through `rtl_admin_styles`. |
| `PRINT_STYLES` | `True` | Emit the logical-property `media="print"` stylesheet link (`django_rtl_admin/css/print.css`) from `base_site.html` after the main stylesheet hook. |
| `FONT_STACK` | `None` | Override `--rtl-admin-font-stack` with a string or sequence of family names; `None` retains the shipped stack. |
| `EXTRA_RTL_LANGUAGES` | `()` | Add language codes to the RTL languages already in Django's `LANGUAGES_BIDI`. |
| `ISOLATION_DIRECTION` | `"auto"` | Default whole-value isolate: `"auto"` (FSI), `"ltr"` (LRI), or `"rtl"` (RLI). |
| `ISOLATE_CHANGELIST` | `True` | Enable changelist isolation in admins that explicitly use `BidiSafeAdminMixin`, unless overridden per admin. The same switch covers object names on the delete confirmation page and in plain-text messages. |
| `ISOLATE_READONLY_FIELDS` | `True` | Enable run-level isolation for change-form `readonly_fields` in admins that explicitly use `BidiSafeAdminMixin`, unless overridden per admin. |
| `ISOLATE_TABLE_CELLS` | `True` | Enable CSS isolation for changelist cells and related navigation and data, including dashboard Recent actions links and related-object labels beside `raw_id_fields`. Object history table cells and Select2 autocomplete values get `unicode-bidi: plaintext` with their alignment kept. |
| `PLAINTEXT_FORM_FIELDS` | `True` | Add the body class enabling first-strong plaintext direction for text-like inputs and textareas. |
| `NORMALIZE_INPUT_DIGITS` | `True` | Normalize Arabic-Indic and Persian digits when parsing numeric, date, and time fields on mixin-enabled admins and inlines. |
| `LOCALIZE_CHANGELIST_DIGITS` | `False` | Rewrite digits in eligible numeric and temporal changelist cells on mixin-enabled admins for the active locale's numbering system, keeping Django's separators. [`ordinal_short()`](api.md#arabic-ordinals) and the `ordinal_short` filter localize their digits under the same switch. |
| `FOLD_ARABIC_SEARCH` | `True` | Fold equivalent Arabic letter forms, diacritics, tatweel, and digits when searching text fields and autocompletes on mixin-enabled admins. |
| `TRANSLITERATE_SLUGS` | `True` | Prepopulate blank slugs from Arabic-script text on mixin-enabled add forms and new inline rows. |
| `ARABIC_ORDERING` | `True` | Allow folded ordering for text fields explicitly listed in a mixin-enabled admin's `bidi_arabic_ordering`; an empty list changes nothing. |
| `NUMERALS` | `"auto"` | Follow the locale's numbering system, or force `"latn"`, `"arab"`, or `"arabext"` in the formatting helpers. |
| `USE_BABEL` | `True` | Use Babel when installed; otherwise render numbers from built-in CLDR tables, with Django as a last resort. |
| `CURRENCY` | `"USD"` | Default currency for `format_currency` and `l10n_currency` when no truthy currency argument is supplied. |
| `FIRST_DAY_OF_WEEK` | `None` | First weekday column (`0` = Sunday .. `6` = Saturday) in the admin date widget calendar; `None` follows the active locale's format module or built-in CLDR defaults. |
| `WEEKEND_DAYS` | `None` | Collection of weekday numbers (`0` = Sunday .. `6` = Saturday) shaded with `.rtl-admin-weekend` in the admin calendar; `None` uses the built-in locale table. |
| `LANGUAGE_SWITCHER` | `True` | Enable the switcher form, its progressive-enhancement script, and checks W003/W004. |
| `LANGUAGE_SWITCHER_LANGUAGES` | `None` | Use `settings.LANGUAGES`, or provide a sequence of codes or `(code, label)` pairs. |
| `LANGUAGE_SWITCHER_LABELS` | `"native"` | Choose native labels, configured/English labels with `"translated"`, or both with `"both"`. |

## Styling and direction

`ENABLE_CSS=False` suppresses both the stylesheet link and the `FONT_STACK`
override. It does not disable Unicode isolation, formatting, body-class output,
or the switcher script. Existing Django admin styles remain independent.

`FONT_STACK` applies to RTL bodies and their inputs, textareas, selects, and
buttons. The tag serializes it as a CSS `font-family` list inside a `<style>`
element:

- A string is read as a CSS family list, for example
  `'"Noto Naskh Arabic", Tahoma, serif'`. Unquoted names may contain spaces;
  a quote or backslash belongs inside a quoted name.
- A sequence holds one family name per entry, raw (`"Noto Naskh Arabic"`) or
  already quoted (`'"Noto Naskh Arabic"'`). An entry containing a comma is a
  single name.
- Every family name is emitted as a double-quoted CSS string, with `\` and `"`
  escaped. Generic keywords (`serif`, `sans-serif`, `monospace`, `cursive`,
  `fantasy`, `system-ui`, `ui-serif`, `ui-sans-serif`, `ui-monospace`,
  `ui-rounded`, `math`, `emoji`, `fangsong`) and the `-apple-system` and
  `BlinkMacSystemFont` system-font keywords stay bare unless you quote them.

```python
RTL_ADMIN = {
    "FONT_STACK": ("Noto Naskh Arabic", "Tahoma", "sans-serif"),
    "EXTRA_RTL_LANGUAGES": ("tzm",),
}
```

This emits
`:root { --rtl-admin-font-stack: "Noto Naskh Arabic", "Tahoma", sans-serif; }`,
and so does the string `'"Noto Naskh Arabic", Tahoma, sans-serif'`.

Falsy values emit no override. A value that is malformed, for example an
unterminated quote, or a family containing `<`, `>`, `{`, `}`, `;` or a control
character, could close the `<style>` element or the CSS rule. The tag then
skips the override, logs a warning on the `django_rtl_admin` logger, and the
shipped stack applies.

Extra RTL languages affect the direction tag, body classes, switcher option
`dir`, and the default base of `bidi_runs`. Direction detection also reads
Django's `LANGUAGES_BIDI` with the same base-code matching as
`get_language_bidi()`, so a code added to `LANGUAGES_BIDI` gets matching
`rtl-admin--rtl` body classes. Codes in `EXTRA_RTL_LANGUAGES` that are missing
from `LANGUAGES_BIDI` trigger `rtl_admin.W006`: Django would leave `<html dir>`
at LTR while the package turns the body RTL. Prefer lowercase, hyphenated codes;
regional codes can inherit their base language's direction. These settings do
not add languages to `LANGUAGES`, install translations, or change Babel data.
The stylesheet supplies body direction for extra languages; it does not rewrite
Django's `<html dir>` attribute. See [System checks](system-checks.md#rtl_adminw006-extra-rtl-language-missing-from-languages_bidi).

`ISOLATE_TABLE_CELLS` gates `unicode-bidi: isolate` on changelist body cells,
tabular-inline cells, breadcrumbs, content headings, object-tool links,
changelist-filter links, the object link in "added" and "changed" messages, the
change-form subtitle, and object links in the lists on the delete confirmation
pages. The same setting isolates links in the dashboard's Recent actions list
and related-object labels beside `raw_id_fields` (`unicode-bidi: isolate`).
Object history table cells and the selected names, choice chips, and dropdown
options of Select2 autocompletes get `unicode-bidi: plaintext` instead, so each
value takes its own base direction, while their text stays aligned with the UI
direction (right in RTL, left in LTR) rather than following the value. A deleted object's
name in Recent actions is bare text with no element for CSS to target separately.
CSS isolation works in either UI direction and does not insert characters into values.

`PLAINTEXT_FORM_FIELDS` gates `unicode-bidi: plaintext; text-align: start` on
text, email, URL, search, and telephone inputs, inputs without a `type`, and
textareas. Each field or textarea paragraph resolves its own direction.

These two switches are not comprehensive bidi off-switches: while the stylesheet
is loaded, labels and read-only values always receive plaintext rules in either
UI direction. Help text and fieldset descriptions receive plaintext rules only
in an RTL admin. URL widgets, username/password inputs, UUID widgets, and code
also retain their dedicated LTR/isolation rules.

## Printing

`RTL_ADMIN["PRINT_STYLES"]` is a boolean and defaults to `True`. When enabled,
`django_rtl_admin/base_site.html` links `django_rtl_admin/css/print.css` with
`media="print"` right after `rtl_admin_styles`, independently of `ENABLE_CSS`.
Set it to `False` to omit the print stylesheet link:

```python
RTL_ADMIN = {
    "PRINT_STYLES": False,
}
```

Use an actual boolean: `manage.py check` reports `rtl_admin.W005` for other
types such as `"False"`, and reading an invalid value raises
`ImproperlyConfigured`.

The print stylesheet uses CSS logical properties only and applies to both RTL
and LTR admin pages. On paper it sets `@page` margins that fit A4 and Letter
paper, hides the navigation sidebar, header and header tools, breadcrumbs,
object-tools buttons, changelist action bar and selection checkboxes, filters,
search toolbar, paginator controls, submit rows, and inline add/delete controls,
while keeping the page title, object fields, read-only values, inline tables,
and changelist results. Table headers repeat on each page
(`thead { display: table-header-group; }`), table rows and fieldsets avoid
breaking across pages, long Arabic and mixed-direction text wraps instead of
clipping, links stay readable without printing raw URLs, column order matches
the screen in both RTL and LTR, and bidirectional cell isolation
(`unicode-bidi`) is preserved.

## Unicode isolation

`ISOLATION_DIRECTION` chooses the opener for whole-value isolation:

| Value | Opener | Meaning |
| --- | --- | --- |
| `"auto"` | FSI, U+2068 | Determine direction from the first strong character. |
| `"ltr"` | LRI, U+2066 | Force left-to-right direction inside the isolate. |
| `"rtl"` | RLI, U+2067 | Force right-to-left direction inside the isolate. |

All three end with PDI, U+2069, after stripping any existing Unicode
`Bidi_Control` characters from the wrapped text so embedded controls cannot
escape the isolate. The default is used by `bidi_isolate`, isolated joins, the
parenthesized half of `"both"` language labels, and mixin wrappers without a
per-admin direction. `bidi_runs` instead defaults to the active language's
direction.

`ISOLATE_CHANGELIST` and `ISOLATE_READONLY_FIELDS` do nothing to a plain
`ModelAdmin`: opt in with the [admin mixin](admin-mixin.md). Its
`bidi_isolate_changelist` and `bidi_isolate_readonly` attributes override the
global switches. CSS isolation and Unicode isolation are independent, so
disabling one does not disable the other.

## Input digits

`RTL_ADMIN["NORMALIZE_INPUT_DIGITS"]` defaults to `True`. Set it to `False` to
leave numeric, date, and time input to Django without normalization. Use a
boolean: `manage.py check` reports `rtl_admin.W005` for other types, including
strings such as `"False"`. Reading an invalid value raises `ImproperlyConfigured`.

On a [mixin-enabled admin or inline](admin-mixin.md#numeric-and-date-input),
`bidi_normalize_input = None` inherits this setting; `True` or `False` overrides
it for that class. This affects parsing in every UI language, independently of
`NUMERALS`, which controls output.

## Changelist digits

`RTL_ADMIN["LOCALIZE_CHANGELIST_DIGITS"]` defaults to `False`. Set it to `True`
to rewrite digits in changelist cells of `IntegerField`, `DecimalField`,
`FloatField`, `DateField`, `DateTimeField`, `TimeField`, and `DurationField`
model fields (including related lookups on Django 5.1+) on
[mixin-enabled admins](admin-mixin.md#changelist-digit-localization) using the
active locale's numbering system. Use a boolean: `manage.py check` reports
`rtl_admin.W005` for non-boolean values such as `"True"`, and reading an invalid
value raises `ImproperlyConfigured`.

On a mixin-enabled admin, `bidi_local_digits = None` inherits this setting;
`True` or `False` overrides it for that admin class. Plain `ModelAdmin` classes
are unaffected. Only digit characters change—separators stay as Django renders
them—and `NUMERALS` (`"latn"`, `"arab"`, or `"arabext"`) overrides the locale's
numbering system here too.

## Arabic search folding

`RTL_ADMIN["FOLD_ARABIC_SEARCH"]` defaults to `True`. Set it to `False` to keep
Django's exact substring/prefix search without folding equivalent Arabic letter
forms, diacritics, tatweel, or localized digits. Use a boolean: `manage.py check`
reports `rtl_admin.W005` for non-boolean values such as `"False"`, and reading
an invalid value raises `ImproperlyConfigured`.

On a [mixin-enabled admin](admin-mixin.md#arabic-search-folding),
`bidi_fold_search = None` inherits this setting; `True` or `False` overrides it
for that admin class, including its target autocomplete endpoint. Plain
`ModelAdmin` classes are unaffected.

## Arabic slug prepopulation

`RTL_ADMIN["TRANSLITERATE_SLUGS"]` is a boolean and defaults to `True`. Set
it to `False` to leave slug prepopulation to Django. Use an actual boolean,
not a string such as `"False"`.

On an [admin or inline that uses the mixin](admin-mixin.md#arabic-slug-prepopulation),
`bidi_transliterate_slugs = None` inherits the global setting. Set it to
`True` or `False` to override the setting for that class. An inline uses its
own override, not its parent's. The setting has no effect on direct calls to
[`arabic_slugify`](api.md#arabic-slugify).

## Arabic changelist ordering

`RTL_ADMIN["ARABIC_ORDERING"]` defaults to `True`, but no column uses a folded
sort key until you list it in `bidi_arabic_ordering` on a
[mixin-enabled admin](admin-mixin.md#arabic-changelist-ordering). Set the
switch to `False` to keep Django's normal ordering even for listed fields.
Use a boolean, not a string such as `"False"`; `manage.py check` reports
`rtl_admin.W005` for a non-boolean, and reading it raises `ImproperlyConfigured`.
This switch is independent of `FOLD_ARABIC_SEARCH` and does not disable the
[Python and ORM sort helpers](api.md#arabic-sort-keys).

## Numbers, currencies, and Babel

`NUMERALS` selects these digit shapes:

| Value | Digits |
| --- | --- |
| `"latn"` | `0123456789` |
| `"arab"` | `٠١٢٣٤٥٦٧٨٩` |
| `"arabext"` | `۰۱۲۳۴۵۶۷۸۹` |

With `"auto"`, the helpers use Babel's locale default when it names a supported
numbering system. An unsupported, nonempty Babel system name selects Latin
digits. Without a Babel locale or its numbering-system default, the helpers use
the package's fallback mapping. Plain `ar` uses Latin digits, `ar-eg` uses
Arabic-Indic digits, and `fa` uses extended Arabic-Indic digits.

Forcing `NUMERALS` changes digit characters, not every separator or currency
pattern. `USE_BABEL=False` skips Babel even when it is installed, and missing
Babel behaves the same way: numbers are then rendered from the package's
built-in CLDR tables — the same digit translation, separators, and grouping as
with Babel — and only locales those tables do not cover fall back to Django
plus digit transliteration. Currency fallback is a two-decimal number, a
nonbreaking space, and the currency code; percentage fallback uses a rounded
whole percentage. Date/time without Babel always uses Django; details are in
the [Python API](api.md).

These settings affect explicit formatting helpers and [filters](template-tags.md),
not every admin field. Even with `LOCALIZE_CHANGELIST_DIGITS` enabled, the mixin
keeps Django's normal field-display separators and patterns and only rewrites
digits according to `NUMERALS` / the active locale.

## Calendar week and weekends

`FIRST_DAY_OF_WEEK` and `WEEKEND_DAYS` both default to `None` and use Django and
JavaScript's weekday numbering (`0` = Sunday through `6` = Saturday):

```python
RTL_ADMIN = {
    "FIRST_DAY_OF_WEEK": 6,
    "WEEKEND_DAYS": [5, 6],
}
```

- When `FIRST_DAY_OF_WEEK` is `None`, the package inspects the active locale's
  Django format modules first (including `FORMAT_MODULE_PATH`), honours an
  explicitly overridden `settings.FIRST_DAY_OF_WEEK`, supplements missing RTL
  locale formats from `LOCALE_WEEK_DEFAULTS` (`6` for `ar`, `ar-eg`, and `fa`;
  `0` for `ar-sa`, `he`, and `ur`; `1` for `ar-ae`), and falls back to `0`
  (Sunday).
- When `WEEKEND_DAYS` is `None`, the package uses `LOCALE_WEEK_DEFAULTS`
  (sourced from Unicode CLDR 46+ `supplementalData` `weekData` and official
  government decrees) — `(5, 6)` (Friday–Saturday) for `ar`, `ar-sa`, `ar-eg`,
  and `he`, `(5,)` (Friday) for `fa`, and `(6, 0)` (Saturday–Sunday) for
  `ar-ae`, `ur`, and unlisted locales. Pass an empty list `[]` to disable
  weekend shading.

`django_rtl_admin/base_site.html` includes `django_rtl_admin/calendar_week.html`,
loading `django_rtl_admin/js/calendar-week.js` to patch
`CalendarNamespace.firstDayOfWeek` and add `.rtl-admin-weekend` to weekend date
cells without modifying Django's `calendar.js`. Invalid values are reported by
`rtl_admin.W005` during `manage.py check`, and fall back to the locale defaults
at runtime after logging a warning. See the
[Python API](api.md#calendar-week) for the full locale table and helpers.

## Language switcher

Configure the available Django languages first; the switcher's custom list only
controls which rows it offers. Codes-only and `(code, label)` entries are accepted:

```python
LANGUAGES = [("en", "English"), ("ar-eg", "Arabic (Egypt)")]
RTL_ADMIN = {
    "LANGUAGE_SWITCHER_LANGUAGES": ["en", ("ar-eg", "Arabic (Egypt)")],
    "LANGUAGE_SWITCHER_LABELS": "both",
}
```

`None` uses `LANGUAGES`; an empty sequence offers no languages. Order is retained.
The form hides when disabled, when fewer than two rows exist, or when
`set_language` cannot be reversed with `NoReverseMatch`. Missing middleware does
not hide it. Follow [Quick start](quick-start.md) for the endpoint and middleware.

Labels are selected as follows:

- `"native"`: Django's local language name, falling back to its name or code;
  configured labels are ignored for known codes.
- `"translated"`: the configured label, otherwise Django's English `name` or code.
  Plain strings are not automatically translated; use lazy-translated labels
  when needed.
- `"both"`: native plus an isolated parenthesized configured/English label, unless
  the two labels are equal. Unknown codes use their configured label or code.

Disabling `LANGUAGE_SWITCHER` also suppresses its script and checks
`rtl_admin.W003`/`rtl_admin.W004`. The data-only `rtl_admin_language_links` tag
remains available. With the switch enabled, the script and checks can remain
active even if the form hides because of the language count or URL routing.

## Validation and overrides

Only `ISOLATION_DIRECTION`, `NUMERALS`, and `LANGUAGE_SWITCHER_LABELS` have strict
choice validation; invalid values are reported by `rtl_admin.E001` during
`manage.py check` and raise `ImproperlyConfigured` when accessed. Use real
booleans for switches — the string `"False"` is truthy — and the documented
types for `RTL_ADMIN`, `EXTRA_RTL_LANGUAGES`, `FONT_STACK`, `FIRST_DAY_OF_WEEK`,
and `WEEKEND_DAYS` (`rtl_admin.W005`).
Unknown keys are ignored and reported by `rtl_admin.W002`; see
[System checks](system-checks.md).

Python callers can read `rtl_settings.CURRENCY` or `rtl_settings["CURRENCY"]`
after importing `rtl_settings` from `django_rtl_admin`. Values are cached lazily.
Django's `override_settings` resets the singleton cache when `RTL_ADMIN`,
`LANGUAGES`, or `LANGUAGE_CODE` changes; mutating a dictionary in place does not.
