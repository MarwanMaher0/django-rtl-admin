---
title: Template tags and filters | django-rtl-admin
description: Use django-rtl-admin template filters and tags for bidi isolation, locale-aware numbers and dates, direction classes, static assets, and language switching.
---

# Template tags and filters

Load the library in each Django template that uses it:

```django
{% load rtl_admin %}
```

The library contains 34 filters and 10 tags. Examples below assume it is loaded
and that variables come from the template context. Number examples use numeric
values or numeric strings; date/time examples use Python date, datetime, or time
objects. See [Configuration](configuration.md) for shared defaults and the
[Python API](api.md) for use outside templates.

## Bidirectional text filters

### `bidi_isolate`

Wrap the whole value in a Unicode isolate. The optional direction is `"auto"`,
`"ltr"`, or `"rtl"`; omitting it uses `ISOLATION_DIRECTION` (default `"auto"`).
Use LTR isolation for opaque identifiers:

```django
{{ book.isbn|bidi_isolate:"ltr" }}
```

`None` and empty text render empty. Ordinary HTML is escaped under autoescape;
already-safe HTML is trusted. `{% autoescape off %}` disables escaping. Isolation
adds Unicode characters, not an HTML element, and strips any existing Unicode
`Bidi_Control` characters inside the value before wrapping (returning empty if
only bidi controls were present).

### `bidi_runs`

Isolate only embedded opposite-direction runs in prose. The optional base is
`"ltr"` or `"rtl"`; when omitted it follows the active language, not
`ISOLATION_DIRECTION`. For a context string such as `note = "مرحبا v1.0"`:

```django
{{ note|bidi_runs:"rtl" }}
```

In RTL prose, punctuated numbers such as dates and versions are isolated too;
bare numbers are left alone. On plain text, existing Unicode `Bidi_Control`
characters are stripped before scanning runs, and isolation precedes escaping so
HTML entities stay intact. Already-safe strings and objects exposing `__html__`
are returned untouched to avoid damaging markup. Use an ordinary context string,
not a safe template literal, when demonstrating run isolation. `None` renders
empty.

### `bidi_strip`

Remove all twelve Unicode `Bidi_Control` characters (`ALM`, `LRM`, `RLM`,
`LRE`, `RLE`, `PDF`, `LRO`, `RLO`, `LRI`, `RLI`, `FSI`, and `PDI`):

```django
{{ reference|bidi_isolate:"ltr"|bidi_strip }}
```

`None` renders empty. This removes Unicode bidirectional controls only and is
not an HTML sanitizer. Safe-input status is preserved.

### `bidi_dir`

Return `"rtl"` or `"ltr"` from the first strong character. The optional fallback
is `"ltr"` by default; numbers, punctuation, empty text, and `None` use it:

```django
<span dir="{{ reference|bidi_dir:"rtl" }}">{{ reference }}</span>
```

The fallback is not validated; use `"ltr"` or `"rtl"`. This is content direction,
not the active language's direction.

### `bidi_truncatechars`

Shorten the value to at most the given number of characters, ellipsis included.
Use it where you would use Django's `truncatechars` on Arabic, Persian, or
Hebrew text, such as a changelist cell, a breadcrumb, or a dashboard list:

```django
{{ book.title_ar|bidi_truncatechars:30 }}
```

Characters are grapheme clusters, so a letter keeps its harakat or points, and
a lam-alef, an emoji sequence, or a flag is never cut in half. Bidi controls do
not count; an isolate that the cut leaves open is closed, and a stray `PDI` or
`PDF` is removed. The shortened text is wrapped in `FSI`…`PDI`, so the
ellipsis is drawn at the end of the text in the text's own direction: on the
left of an Arabic title and on the right of an English one, in either page
direction. For `title_ar = "مُقَدِّمَة ابن خلدون"` and an argument of `6`, the
output is `مُقَدِّمَة…` inside one isolate.

A value that already fits is not changed. `None` renders empty, `0` or a
negative argument renders empty for text that does not fit, and an argument
that is not a number leaves the value as it is.

The text is cut first and escaped afterwards, so an HTML entity is never cut
in half, and only escaped output is marked safe. Inside `{% autoescape off %}`
the shortened text is returned unescaped and unmarked. An already-safe value
without tags, such as the output of `bidi_runs`, is cut between its entities
and escaped again. An already-safe value that contains tags is returned
untouched, because cutting markup by characters could split a tag; shorten the
text before you build the HTML. See
[`truncate_text`](api.md#bidi-safe-truncation) for the Python helper and the
grapheme rules.

### `bidi_truncatewords`

Keep the given number of words, then add a space and an ellipsis, as Django's
`truncatewords` does:

```django
{{ book.summary_ar|bidi_truncatewords:12 }}
```

Words are separated by Unicode whitespace, so a Persian word that contains a
ZWNJ counts as one word. The spacing between the words that are kept is not
changed. The ellipsis is not counted. Bidi controls, isolation, escaping,
safe values, and invalid arguments are handled as in `bidi_truncatechars`.

### `bilingual`

Pick the Arabic or English value for Django's active language, falling back to
the other side when the preferred value is empty or whitespace-only, and to
`""` when both are empty:

```django
{{ product.title_ar|bilingual:product.title_en }}
{{ title_pair|bilingual }}
{{ title_dict|bilingual }}
```

Accepts two values piped together, a 2-tuple/list `(value_ar, value_en)`, or a
mapping `{"ar": ..., "en": ...}`. Under autoescape, the chosen value is escaped
with `conditional_escape()`: already-safe strings stay safe, while an unsafe
fallback is always escaped even if the first argument was marked safe. Inside
`{% autoescape off %}`, the chosen value is returned unescaped. See
[Bilingual fields](bilingual.md#bilingual-filter).

## Locale-aware formatting filters

These filters use the active language, `NUMERALS`, and `USE_BABEL`. To select a
language for a block, also load `i18n` and use Django's `{% language %}` tag.
Formatting does not itself add Unicode isolates; chain `bidi_isolate` if needed.
Like Django's built-in filters, they fail silently: numeric filters return
nonnumeric or non-finite input as text, invalid dates and times render empty,
and a malformed decimal-position argument is ignored. Numeric strings, including
exponent notation and surrounding whitespace, are normalized before formatting.
The Python `format_currency()` helper is strict instead, raising `ValueError` for
nonempty, nonnumeric, or non-finite input.

### `l10n_number`

Format a number with grouping and locale digits. The optional argument selects
decimal positions; omitting it leaves precision to the backend:

```django
{{ amount|l10n_number:"2" }}
```

For `amount = 2.5` in English, this renders `2.50`. A nonempty precision argument
that is not an integer is ignored. `None` or empty input renders empty.
Nonnumeric text passes through unchanged. This filter does not expose a grouping
argument.

### `l10n_currency`

Format money using an optional currency code; the default is `CURRENCY` (`"USD"`):

```django
{{ book.price|l10n_currency:"EGP" }}
```

Babel supplies locale-specific patterns. Fallback output is a localized number
with two decimal places, a nonbreaking space, and the currency code. `None` or
empty input renders empty; an empty currency argument uses the configured default.
Nonnumeric input renders unchanged rather than producing a malformed amount.

### `l10n_percent`

Format a ratio as a percentage, with no filter argument:

```django
{{ ratio|l10n_percent }}
```

For `ratio = 0.256`, English output begins with `26`. Input is normally a `0..1`
ratio, but that range is not enforced. The Django fallback multiplies by 100,
rounds half up to a whole number, and appends `%`. Empty input renders empty;
nonnumeric input renders unchanged.

### `l10n_timedelta`

Format a duration given as a `timedelta` or a number of seconds. The optional
argument selects the lowest unit, which defaults to `"second"`:

```django
{{ elapsed|l10n_timedelta }}
```

Babel supplies CLDR unit patterns and direction wording. Without Babel, Django's
translated `timesince` unit strings are used, including translated second forms
for the shipped RTL locales; Arabic uses the package's own unit and direction
wording, so singulars and duals carry no number (`ثانيتان`, `خلال ثانيتين`). Digits follow `NUMERALS` and the active language.
`None` and empty input render empty; nonnumeric or non-finite input passes
through as text.

### `l10n_timesince`

Show a date or datetime relative to now, with past and future wording:

```django
{{ book.published_on|l10n_timesince }}
```

Dates are measured in whole days; datetimes are measured against the current
time. The filter registers `expects_localtime=True`, so aware datetimes follow
Django's active time zone and `{% localtime off %}`. `None` and invalid values
render empty.

### `l10n_filesize`

Format a byte count with locale-aware digits and an optional binary argument:

```django
{{ upload.size|l10n_filesize }}
```

The default uses powers of 1000; pass `"binary"` for 1024-step sizes with
Django's `KB`, `MB`, and later unit labels. Only `True` and the strings `"1"`,
`"true"`, `"yes"`, and `"binary"` (case-insensitive) select binary sizes;
anything else uses decimal steps. Unit names come from the package's catalogs
for the six shipped languages, under their own context so Django's own
`filesizeformat` output is unchanged, and from Django's translations otherwise.
Negative sizes use the locale's minus sign.
`None` and empty input render empty; nonnumeric or non-finite input passes
through as text.

### `l10n_date`

Format a date. The optional style defaults to `"medium"`:

```django
{{ book.published_on|l10n_date:"long" }}
```

Use `"short"`, `"medium"`, `"long"`, or `"full"`. Custom patterns depend on the
backend. `None` and invalid date values render empty; localized digits follow
`NUMERALS`.

### `l10n_datetime`

Format a datetime. The optional style defaults to `"medium"`:

```django
{{ updated_at|l10n_datetime:"short" }}
```

Styles and custom-pattern behavior match `l10n_date`. `None` and invalid datetime
values render empty. Both `l10n_datetime` and `l10n_time` register
`expects_localtime=True`, so
Django converts aware `datetime` values to the active time zone when `USE_TZ`
is enabled and leaves them as given inside `{% localtime off %}` (or when
`USE_TZ=False`).

### `l10n_time`

Format a time or datetime. The optional style defaults to `"medium"`:

```django
{{ opening_time|l10n_time:"short" }}
```

Without Babel, all four named styles use the locale's `TIME_FORMAT`. Pass a
custom Django format string such as `H:i:s` to include seconds explicitly.
Babel still honors its own styles and custom CLDR patterns. `None` and invalid
time values render empty.

### `hijri_date`

Format a date or datetime as an Umm al-Qura Hijri date. The optional style is
`"long"` (the default), `"medium"`, or `"short"`:

```django
{{ book.published_on|hijri_date }}
{{ book.published_on|hijri_date:"short" }}
```

Month names follow the active language (Arabic, Persian, Urdu, or an English
transliteration), digits follow `NUMERALS`, and the Hijri era suffix is added.
Aware datetimes are converted to the current time zone first. `None`, non-date
values, and dates outside 1343–1500 AH render empty; an unknown style falls back
to `"long"`. See [`format_hijri_date`](api.md) for the Python helper.

### `local_digits`

Rewrite digit shapes in an already-formatted string, without changing punctuation:

```django
{{ "REF-2024"|local_digits }}
```

With automatic numerals in `ar-eg`, this renders `REF-٢٠٢٤`. Conversion recognizes
Latin, Arabic-Indic, and extended Arabic-Indic input digits. `None` renders empty;
nonnumeric text passes through unchanged, as does the original value if conversion
fails.

### `phone_display`

Format an E.164 phone number grouped by country and wrapped in Unicode LTR
isolation (`U+2066` ... `U+2069`) so the leading `+` and digit groups stay in
left-to-right order inside Arabic text:

```django
{{ customer.phone|phone_display }}
{{ local_phone|phone_display:"SA" }}
```

For `"+966501234567"`, this renders `⁦+966 50 123 4567⁩`. Built-in grouping
covers Saudi Arabia (`SA`), the UAE (`AE`), Kuwait (`KW`), Qatar (`QA`), Bahrain
(`BH`), Oman (`OM`), Egypt (`EG`), and Jordan (`JO`), and delegates to the
optional `phonenumbers` package when installed. Pass an optional region code to
normalize a local number before grouping. `None` and empty input render empty;
unrecognized text is escaped under autoescape and returned wrapped in LTR
isolation. See [Phone numbers](api.md#phone-numbers) for `normalize_phone()`,
`validate_phone()`, `format_phone_display()`, and `PhoneNumberField`.

### `national_id_display`

Pass the issuing country, not the page language. The filter groups the digits
and wraps the whole ID in LRI (U+2066) and PDI (U+2069) so its groups stay in
left-to-right order inside Arabic prose:

```django
{{ value|national_id_display:"AE" }}
```

For `AE`, the layout is `XXX-XXXX-XXXXXXX-X`; for `SA` it is `X XXXX XXXX X`,
and for `EG` it is `X XXXXXX XX XXXX X`. Each `X` represents one visible digit:
the filter **does not mask** the ID. `None` and blank strings render empty.
Unrecognized input is not regrouped: its existing bidi controls are stripped,
and the remaining text is isolated and escaped under autoescape. Store the
ungrouped ASCII string, not this display text. See [National IDs](api.md#national-ids)
for input validation.

### `iban_display`

Format a valid IBAN in four-character space-separated blocks wrapped in Unicode
LTR isolation (`U+2066` ... `U+2069`) so the two-letter country prefix and
character groups stay in left-to-right order inside Arabic prose:

```django
{{ account.iban|iban_display }}
```

For `"SA6900000000000000000102"` (synthetic), this renders
`⁦SA69 0000 0000 0000 0000 0102⁩`. Arabic-Indic and Persian digits, lowercase
letters, spaces, dashes, dots, and existing bidi controls are normalized before
validation and grouping; **no characters are masked**. `None` and blank strings
render empty. Unrecognized or invalid input is not regrouped: its existing bidi
controls are stripped, and the remaining text is escaped under autoescape and
wrapped in LTR isolation. Store the compact uppercase ASCII string, not this
display text. See [IBANs](api.md#ibans) for `normalize_iban()`,
`validate_iban()`, `parse_iban()`, `format_iban_display()`, `IBANValidator`, and
`IBANField`.

### `tax_id_display`

Group a tax number in blocks of three digits, starting from the left. Unicode
LTR isolation (`U+2066` … `U+2069`) keeps the groups in order in Arabic prose.
Pass the issuing country when known; without it, the filter groups the number
if it matches any supported format. The filter does not identify the country.

```django
{{ taxpayer.tax_number|tax_id_display:"EG" }}
{{ taxpayer.tax_number|tax_id_display }}
```

For the synthetic input `٠١٢ ٣٤٥ ٦٧٨`, the isolated text is `012 345 678`.
Invalid values are not normalized, regrouped, or isolated; they are always
HTML-escaped, even if marked safe or used with autoescape off. `None` renders
empty. See [Tax numbers](api.md#tax-numbers) for supported formats and form fields.

### `plate`

Format a Saudi (`SA`) or Egyptian (`EG`) vehicle registration plate inside a
bidi-safe `<span>` carrying `dir` and `lang` attributes so letters and digits
never reorder inside RTL or bilingual pages:

```django
{{ vehicle.plate|plate }}
{{ vehicle.plate|plate:"latin" }}
{{ vehicle.plate|plate:"SA,both" }}
{{ vehicle.egypt_plate|plate:"EG,both" }}
```

The optional argument accepts a country (`"SA"` or `"EG"`), a style
(`"arabic"`, `"latin"` or `"both"`), or both separated by a comma (defaults:
`"SA"` and `"arabic"`, or the country of a `Plate` object). `None` and blank
strings render empty; unrecognized text is wrapped in
`<span class="rtl-admin-plate" dir="auto">`, escaped under autoescape and
unescaped inside `{% autoescape off %}`. See [Vehicle plates](plates.md).

### `address_lines`

Format a mapping of address parts as postal address lines in the country's
national order, escaped and joined with `<br>`. The argument is the country
code, optionally followed by a comma and a label language (`"SA,en"`);
without a language the active one decides. Labels are Arabic or English and
each line is bidi-isolated:

```django
{{ customer.address|address_lines:"SA" }}
{{ customer.address|address_lines:"SA,en" }}
```

Each line is escaped before the join, so HTML in the input stays inert;
`{% autoescape off %}` disables escaping. Values that are not mappings render
empty. See [Postal addresses](address.md) for the mapping keys, the national
line orders and the generic fallback.

### `zatca_qr`

Builds the Base64 ZATCA (Fatoora) phase 1 TLV payload for a simplified tax
invoice from a dict or object with `seller_name`, `vat_number`, `timestamp`,
`total` and `vat` fields. The output is pure Base64 — ASCII with no
HTML-special characters — so it is marked safe and needs no escaping; the
seller name goes into the payload as written. Missing fields or invalid
values render as an empty string. No QR image is rendered: pass the payload
text to a QR library.

```django
{{ invoice|zatca_qr }}
```

See [ZATCA QR payloads](zatca.md) for the encoder, decoder and admin helper.

### `ordinal_ar`

Spell a positive integer as an Arabic ordinal. The optional argument sets the
gender and the definiteness of the noun the ordinal follows:

```django
{{ floor.number|ordinal_ar }}
{{ invoice.sequence|ordinal_ar:"f" }}
{{ step.position|ordinal_ar:"f,indef" }}
```

For `3`, these render `الثالث`, `الثالثة`, and `ثالثة`. The argument is a
comma-separated list, in either order, of a gender (`"m"` or `"f"`, also
`"masculine"` and `"feminine"`) and a definiteness (`"def"` or `"indef"`, also
`"definite"` and `"indefinite"`); the default is the definite masculine. Unlike
the other filters in this section, the words are Arabic whatever the active
language. They are in the nominative case and cover 1 to 999,999,999,999; a
value above 100 is the cardinal of its hundreds and above followed by the
ordinal of its last two digits (`المئة والخامس والعشرون` for 125). `None` and
empty input render empty. A value that is not a positive integer, and any value
given an unknown argument, is returned unchanged and escaped under autoescape.
See [Arabic ordinals](api.md#arabic-ordinals) for the forms and for
`ordinal_words()`.

### `ordinal_short`

Write a positive integer as the short ordinal of the active language:

```django
{{ ranking.position|ordinal_short }}
```

For `3`, this renders `3rd` in English and `الـ3` in Arabic. English appends
`st`, `nd`, `rd`, or `th`; Arabic prefixes the digits with the article and a
tatweel, `الـ`; other languages get the digits alone. Digits are Latin unless
`LOCALIZE_CHANGELIST_DIGITS` is on; they then follow the active locale and
`NUMERALS`, giving `الـ٣` in `ar-eg`. The filter takes no argument. `None` and
empty input render empty; a value that is not a positive integer is returned
unchanged and escaped under autoescape. See
[`ordinal_short()`](api.md#arabic-ordinals) for the Python helper.

### Backend differences

When Babel is unavailable or `USE_BABEL=False`, the date and time filters read
the active language's locale format modules. Project modules in
`FORMAT_MODULE_PATH` take precedence over Django's built-in modules. For dates
and datetimes, `"short"` selects the short format; `"medium"`, `"long"`, and
`"full"` select the regular format. If no locale module defines `DATETIME_FORMAT`,
the fallback combines `DATE_FORMAT` with `TIME_FORMAT`; for a missing
`SHORT_DATETIME_FORMAT`, it combines `SHORT_DATE_FORMAT` with `TIME_FORMAT`.
The package supplies CLDR-derived patterns for Urdu (`ur`) and, on Django 4.2
where its format module is missing, Uyghur (`ug`).

Custom patterns use Django format strings on the fallback path and CLDR syntax
with Babel. On both paths, digit shapes still follow `NUMERALS`. These filters
have no language, timezone, or numbering-system argument; use settings, language
activation, or the [Python formatting API](api.md) where appropriate.

## Business day filters { #business-day-filters }

These filters count working days with the country's weekend and with the
holidays your project supplies. Weekday numbers are Python's (`0` = Monday ..
`6` = Sunday); see [Business days](workweek.md) for the country table, the
`RTL_ADMIN_WEEKEND` override and the shapes `holidays` accepts.

### `add_business_days`

Move a date forward (or backward) by whole business days:

```django
{{ due_on|add_business_days:"3,SA" }}
{{ due_on|add_business_days:"-1,EG" }}
```

The argument is `count[,country]`, or just `count`. Without a country the
filter uses the region of the active language (`ar-eg` → `EG`), falling back
to Saturday–Sunday when the language carries no region. **Because the country
then comes from the language, one `{{ due_on|add_business_days:"1" }}` can
render a different date on an `ar-eg` page than on an `ar-ae` page — and than
on an `ar-sa` page as soon as `RTL_ADMIN_WEEKEND` gives the two countries
different weekends — so pass the country explicitly when every page must
agree.** Aware datetimes are read in the active time zone and keep their
wall-clock time and UTC offset, so the result still chains onto the date
filters:

```django
{{ due_on|add_business_days:"3"|l10n_date:"long" }}
```

`None` and the empty string render empty. Any other unusable argument — a
non-count such as `"x,SA"` or `"1,SA,extra"`, a missing count — is returned
unchanged, with no error and no sign that anything was wrong, exactly like
Django's own argument-taking filters, and so is a value that is not a date or
a datetime. In Python, use
[`add_business_days()`](api.md#business-days).

## Arabic wording filters { #arabic-wording-filters }

### `arabic_words`

Spell an integer or an integer-valued numeric string in Arabic. The optional
argument is the counted noun's gender and defaults to `"masculine"`.

```django
{{ 3|arabic_words }}
{{ 3|arabic_words:"feminine" }}
```

These render `ثلاثة` and `ثلاث`, respectively. Invalid values or genders
render empty. To spell an ordinal, use the [Python API](api.md#arabic-words).

### `amount_in_words`

Spell a monetary total in Arabic with `فقط` at the end. If you omit the
currency argument, it defaults to `"SAR"`, irrespective of `CURRENCY`
or the active language. For example:

```django
{{ "٢٫٠٥"|amount_in_words:"SAR" }}
{{ "١١٫٠٢"|amount_in_words:"EGP" }}
```

These render `ريالان اثنان وخمس هللات فقط` and `أحد عشر جنيهًا وقرشان اثنان فقط`.
Invalid amounts or unknown currencies render empty. See the
[Python API](api.md#arabic-words) for supported currencies, rounding, and
how to customize the wording.

### `romanize`

Transliterate Arabic personal names or text to Latin script. The optional
argument selects the scheme: `"icao"` (default, ICAO Doc 9303 MRZ table) or
`"simple"` (readable mixed-case UI form):

```django
{{ person.name_ar|romanize }}
{{ person.name_ar|romanize:"simple" }}
```

`None` and empty strings render empty; unknown schemes return the original text
unchanged. Non-Arabic text passes through and Arabic-Indic digits become ASCII.
See [Arabic name romanization](romanize.md) for the full letter tables and rules.

## Direction and asset tags

All tags except `rtl_admin_language_switcher` are simple tags and support
`as variable` to capture their result. Context-taking tags receive context
automatically; do not pass it as a template argument.

### `rtl_admin_direction`

Return `"rtl"` or `"ltr"` for the active language, including extra RTL languages:

```django
<section dir="{% rtl_admin_direction %}">{{ content }}</section>
```

### `rtl_admin_body_class`

Return the stylesheet's body classes:

```django
<body class="{% rtl_admin_body_class %}">
  {{ content }}
</body>
```

The result starts with `rtl-admin rtl-admin--rtl` or `rtl-admin rtl-admin--ltr`.
Version-dependent classes follow, in either UI direction:

- `rtl-admin--pre-6-0` is added only before Django 6.0, for the legacy floating
  object-tools layout.
- `rtl-admin--pre-6-1` is added only before Django 6.1, for the legacy datetime
  margins and aligned help-text padding.

Thus Django 5.2 gets both classes, Django 6.0 gets only `rtl-admin--pre-6-1`,
and Django 6.1 or later gets neither. The tag then includes
`rtl-admin--isolate-cells` and `rtl-admin--plaintext-fields` when their settings
are enabled. All these classes are emitted even if `ENABLE_CSS=False`.

### `rtl_admin_site_name_tag`

Return the branding element name: `h1` before Django 5.0, otherwise `div`:

```django
{% rtl_admin_site_name_tag as site_name_tag %}
<{{ site_name_tag }} id="site-name">{{ site_header }}</{{ site_name_tag }}>
```

### `rtl_admin_styles`

Emit the stylesheet link and any `FONT_STACK` override:

```django
{% rtl_admin_styles %}
```

Output is empty with `ENABLE_CSS=False`. URLs use Django's static-file handling.
A `csp_nonce` supplied in context is attached to the link and optional style tag.
The font stack is serialized as CSS, not HTML-escaped; see
[Configuration](configuration.md#styling-and-direction) for quoting rules and
the values that are skipped.

### `rtl_admin_print_styles`

Emit the `media="print"` link for the direction-aware print stylesheet:

```django
{% rtl_admin_print_styles %}
```

Output is empty with `PRINT_STYLES=False`. URLs use Django's static-file
handling, and a `csp_nonce` supplied in context is attached to the link tag.
See [Configuration](configuration.md#printing) for what the print stylesheet
hides and preserves.

### `rtl_admin_scripts`

Emit the deferred language-switcher script:

```django
{% rtl_admin_scripts %}
```

Output is empty with `LANGUAGE_SWITCHER=False`; otherwise it can appear even
when the form is hidden because of its language count or missing URL. It also
uses the context's `csp_nonce` when available. The package does not create nonces.

### `rtl_admin_calendar_week`

Emit the deferred admin-calendar script (`django_rtl_admin/js/calendar-week.js`)
with the resolved `data-first-day-of-week` and `data-weekend-days` attributes
for the active locale:

```django
{% rtl_admin_calendar_week %}
```

`django_rtl_admin/calendar_week.html` wraps this tag and is included from
`django_rtl_admin/base_site.html`. A `csp_nonce` supplied in context is attached
to the `<script>` tag. See
[Calendar week and weekend defaults](api.md#calendar-week) for locale resolution
and overrides.

The shipped admin base already invokes the body-class, style, script, and
branding tags. Use these individually for custom templates rather than loading
assets twice. See [Installation](installation.md) for template inheritance.

## Language and collection tags

### `rtl_admin_language_switcher`

Render the switcher form:

```django
{% rtl_admin_language_switcher %}
```

This inclusion tag has no `as variable` form. It renders nothing when disabled,
when fewer than two language rows exist, or when reversing `set_language` raises
`NoReverseMatch`. Missing `LocaleMiddleware` does not hide the form.

The form POSTs the selected `language`, CSRF token, and `next` to `set_language`.
`next` is the current request's full path including query string, or empty without
a request. Use a normal request/CSRF-aware template context. JavaScript submits
on selection changes and hides the button; without it, the submit button works.
See [Quick start](quick-start.md) and [System checks](system-checks.md).

### `rtl_admin_language_links`

Return plain data for custom markup, not prebuilt hyperlinks:

```django
{% rtl_admin_language_links as languages %}
<ul>
  {% for language in languages %}
    <li lang="{{ language.code }}"
        dir="{% if language.bidi %}rtl{% else %}ltr{% endif %}">
      {{ language.label }}{% if language.is_active %} — active{% endif %}
    </li>
  {% endfor %}
</ul>
```

Each dictionary has `code`, `label`, `bidi`, and `is_active`; there is no URL key.
The tag returns data even when the switcher is disabled or its endpoint is absent.
Active selection compares lowercase codes exactly, without regional fallback.
Language order and duplicates are retained. See [Configuration](configuration.md)
for label modes and the source of the language list.

### `rtl_admin_isolated_join`

Join an iterable, isolating each value with `ISOLATION_DIRECTION`:

```django
{% rtl_admin_isolated_join references "; " %}
```

For example, `references` can be `["ISBN-123", "REF-456"]`. The optional separator
defaults to `", "`. An empty iterable or `None` renders empty; pass a collection,
not a string unless you intend to join individual characters. Ordinary values
and separators are escaped, while safe HTML is trusted. Value escaping remains
on even inside `{% autoescape off %}`. The separator itself is not isolated.
