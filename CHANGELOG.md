# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/).

## [Unreleased]

### Added

- **XLSX export.** New `django_rtl_admin.xlsx` module, written with `zipfile`
  and plain XML and adding no dependency. The `export_as_xlsx` admin action
  and `make_xlsx_export_action(fields=None, *, filename=None,
  header="verbose", digits="latn", rtl=None, max_rows=50000)` export the
  selected changelist rows as a workbook, with the column, header, filename
  and view-permission rules of the CSV export. The sheet is right-to-left when
  the active language is, row 1 is frozen and filterable, and values are
  written by type: numbers with at most 15 significant digits as numbers
  (longer ones, NaN and infinity as text), dates, datetimes and times as Excel
  serial numbers in the current time zone (dates before 1900-03-01 as ISO
  text), and text as text that can never become a formula. Identical input
  gives a byte-identical file. Selecting more than `max_rows` rows shows an
  admin error and sends no file. `XlsxExportAdminMixin` adds the action and
  reads `xlsx_export_fields`; `build_xlsx()` returns workbook bytes outside
  the admin. System check `rtl_admin.E019` validates `xlsx_export_fields` and
  `xlsx_export_max_rows`. Documented in `docs/xlsx-export.md` and
  `docs/xlsx-export.ar.md`.
- **Reading time.** `django_rtl_admin.readtime` counts Unicode words in plain
  text or HTML, including mixed Arabic and Latin scripts, and estimates reading
  time at `RTL_ADMIN_READING_WPM` (200 by default). `reading_time()` returns a
  frozen `ReadingTime` (`words`, `minutes`, `seconds`); `format_reading_time()`
  and the `reading_time` filter from `rtl_readtime` provide localized labels.
  `ReadingTimeAdminMixin` adds a reading-time column and read-only change-form
  row based on `reading_time_fields`; system check `rtl_admin.E016` validates
  the field names. Documented in `docs/reading-time.md` and
  `docs/reading-time.ar.md`.
- **Arabic counted nouns.** `ArabicNoun`, `count_phrase()`, `register_noun()`,
  and the `arabic_count` filter render count phrases with the correct gender
  and noun form in Arabic-Indic digits, Western digits, or words (Python).
  `ArabicCountMessagesMixin` updates the stock Arabic bulk-delete success
  message and supplies `message_count()` for custom bulk actions. System check
  `rtl_admin.E015` validates model `arabic_noun` declarations. No new dependency.
- **Arabic personal names.** New pure-Python `django_rtl_admin.names` module
  with no new dependency and no raw SQL. `split_arabic_name(text, *, style=)`
  returns the frozen `ArabicName` dataclass (`given`, `father`,
  `grandfather`, `family`, `kunya`, `prefix`, `raw`, `ambiguous`) and never
  guesses: kunya markers (`أبو` / `أم` / `Abu` / `Umm`) are confirmed only
  when a real name follows, `عبد الله`-style laqabs and `… الدين` suffixes
  stay one element, connectors (`بن`, `ابن`, `إبن`, `بنت`, `bin`, `ibn`,
  `bint`) are matched through `normalize_arabic` so hamza, tashkeel and
  tatweel spellings all work, and everything that does not fit stays in
  `raw` with `ambiguous` set. `format_arabic_name` renders five styles —
  `full`, `quad`, `triple`, `short` and `formal-letter` — joining linked
  parts with `بن` (or `bin` for Latin-only names) and returning `raw` for
  ambiguous names so no renderer drops a part; `transliterate_name` renders
  the same parts in Latin through `romanize_arabic`, and `is_laqab` /
  `is_nisba` classify a compound or family name. `ArabicNameField` stores
  the original string untouched and exposes a read-only `<field>_parts`
  attribute, while `ArabicNameWidget` lists the parsed parts under the
  input, server-side, with labels translated into the active language and
  `dir="rtl"`. `ArabicNameAdminMixin` merges `arabic_name_fields` into the
  normalized admin search and appends a `<field>_short` list column; system
  check `rtl_admin.E014` reports a malformed `arabic_name_fields`
  configuration. The six widget messages are translated in all six shipped
  locales. Documented in `docs/names.md` and `docs/names.ar.md`.
- **SMS segment counting for GSM-7 and UCS-2.** New pure-Python
  `django_rtl_admin.sms` module with no new dependency and no raw SQL.
  `sms_info(text)` never raises and returns the frozen `SmsInfo` dataclass
  (`encoding`, `length`, `segments`, `per_segment_limit`, `remaining`,
  `ucs2_characters`): GSM-7 holds 160 units in one segment and 153 per split
  segment with extension characters counting as 2, while Arabic, Persian,
  emoji or curly-quote text switches to UCS-2 at 70 UTF-16 units and 67 per
  split segment with astral characters counting as 2. `SmsSegmentsValidator`
  raises a translated error naming the segment count and the characters that
  forced UCS-2. `SmsTextField` (model) and `SmsTextFormField` take a
  `max_segments` option, and `SmsTextarea` renders a server-side initial count
  updated live by the dependency-free `sms-counter.js`, mirrored with logical
  CSS in RTL. `SmsAdminMixin` adds the counter to `sms_fields` and a
  **Preview SMS segment counts** admin action; system check `rtl_admin.E012`
  reports a missing or non-text `sms_fields` entry or a `max_segments` below
  1. New messages are translated in all six shipped locales. Documented in
  `docs/sms.md` and `docs/sms.ar.md`.
- **Arabic collation and letter index.** New `django_rtl_admin.collation`
  module, with no new dependency and no raw SQL. `arabic_sort_key(text)`
  returns a stable, hashable key in Arabic dictionary order: hamza forms of
  alef fold onto alef with a deterministic tie-break (ا, then أ, إ, آ, ٱ),
  ta marbuta onto ha, alef maqsura and yeh-with-hamza onto ye, waw-with-hamza
  onto waw; tashkeel, tatweel and bidi controls are ignored; Persian and Urdu
  letters sort right after their base letters (ب پ, ج چ, ز ژ, ك ک گ, ي ی);
  Latin sorts after the whole Arabic alphabet and everything else follows by
  code point. `first_letter(text, *, skip_article=False)` returns the index
  letter of a name, optionally skipping a leading `al-` article.
  `ArabicLetterListFilter` is a changelist sidebar listing the whole alphabet
  plus Latin and Other groups with per-bucket counts from one aggregate
  query; selecting a letter filters in the database with `istartswith` on the
  folded forms. `ArabicOrderingAdminMixin` orders the changelist by the key
  on `arabic_ordering_fields`: PostgreSQL with the documented `ar-x-icu` ICU
  collation, detected at runtime with a probe query, sorts in SQL via
  `Collate`; other backends sort in Python up to `ARABIC_ORDERING_ROW_LIMIT`
  (2000) rows, overridable per admin with `arabic_ordering_row_limit`; above
  the limit the default ordering stays and one translated admin warning is
  shown. System check `rtl_admin.E013` reports `arabic_ordering_fields` or
  letter-filter fields naming a missing or non-text field. The package-root
  `arabic_sort_key` from the formatting helpers is unchanged; the new names
  `first_letter`, `ArabicLetterListFilter` and `ArabicOrderingAdminMixin` are
  exported from the package root. New messages are translated in all six
  shipped locales. Documented in `docs/collation.md` and `docs/collation.ar.md`.
- **Arabic-aware uniqueness.** New `django_rtl_admin.uniqueness` module, with
  no new dependency and no raw SQL, exporting four names from the package root.
  `arabic_unique_key(value)` is `normalize_arabic(strip_isolates(value))`: it
  ignores tashkeel, tatweel, alef/hamza forms, ta marbuta versus ha, alef
  maqsura versus ya, Arabic-Indic and Persian digits, and every Unicode bidi
  control, so `محمد`/`مُحَمَّد` or `أحمد`/`احمد` can no longer both be saved.
  `ArabicUniqueValidator` works on model fields (comparing against
  `_base_manager` and excluding the row being edited) and on form fields given a
  `queryset`, with optional `scope` (e.g. per tenant) and `condition`; its
  translated error names the conflicting stored spelling, isolated with
  FSI/PDI. `ArabicUniqueConstraint(field_name, *, name, scope=(), condition=None)`
  is a `UniqueConstraint` over a functional unique index that serializes by
  field name, so a second `makemigrations` finds no changes. PostgreSQL computes
  the full key with one `TRANSLATE()`; SQLite folds the 24 most common
  characters with nested `REPLACE()` (the parser stack of SQLite before 3.46
  allows no more), listed in `uniqueness.SQL_NORMALIZED_CHARS`, and the
  constraint's `validate()` and the validator apply the rest in Python.
  `ArabicUniqueAdminMixin` turns an `IntegrityError` from a concurrent
  equivalent save into a form error (or a changelist message) instead of a
  server error. System check `rtl_admin.E010` reports either one on a non-text
  field. New messages are translated in all six shipped locales. Documented in
  `docs/uniqueness.md` and `docs/uniqueness.ar.md`.
- **Saudi (`SA`) and Egyptian (`EG`) vehicle registration plates.** New
  pure-Python `django_rtl_admin.plates` module exported from the package root
  with no new runtime dependencies and no raw SQL: `normalize_plate(value, *,
  country="SA")` returns a frozen `Plate(country, letters, latin_letters,
  digits, display)` dataclass accepting Arabic or Latin letters from each
  country's documented 17-letter set, ASCII, Arabic-Indic and Persian digits,
  letters before or after digits, and arbitrary spaces, dashes, tatweel or bidi
  controls; `format_plate(value, country, style)` formats `"arabic"`, `"latin"`
  or `"both"`; `PlateField` (a `CharField` subclass) stores one canonical form
  and normalizes ORM exact/iexact/contains/icontains lookups so Arabic and
  Latin queries find the same row; `PlateFormField` validates input with
  translated error messages across all six shipped locales; `{% load rtl_admin %}`
  adds the `|plate` filter rendering a bidi-safe `<span>` with `dir` and `lang`;
  and system check `rtl_admin.E006` reports any `PlateField` `country` other
  than `"SA"` or `"EG"`. Documented in `docs/plates.md` and
  `docs/plates.ar.md`.
- **Bilingual (Arabic/English) model fields, template helper, and admin mixin.**
  New `django_rtl_admin.bilingual` module exporting `BilingualField`,
  `bilingual()`, and lazy `BilingualAdminMixin` from the package root.
  `BilingualField` contributes plain, migration-stable `<name>_ar` and
  `<name>_en` (`CharField` or `TextField`) columns through
  `contribute_to_class()` and installs a read-only descriptor resolving active
  language → other column → `""`. `bilingual(value_ar, value_en)` and the new
  `|bilingual` template filter in `{% load rtl_admin %}` apply the same
  fallback with safe autoescaping. `BilingualAdminMixin` groups each pair into
  one labelled admin form row with `dir="rtl" lang="ar"` and
  `dir="ltr" lang="en"`, enforces `required="ar"` / `required="en"` with
  translated validation messages across all six shipped locales, expands
  logical names in `search_fields`, `list_display`, `list_display_links`,
  `sortable_by`, and `exclude`, and supports logical-name `ordering`. System
  check `rtl_admin.E007` reports invalid `required` values and field name
  clashes. Documented in `docs/bilingual.md` and `docs/bilingual.ar.md`.
- **Bilingual fields keep declaration order and expand overridden admin hooks.**
  The two columns of a `BilingualField` now sit at the field's declaration
  position (also in abstract bases) instead of after later fields.
  `BilingualAdminMixin` expands logical names returned by overridden
  `get_ordering`, `get_exclude`, `get_readonly_fields`, `get_fields`,
  `get_fieldsets`, `get_search_fields`, `get_list_display`,
  `get_list_display_links` and `get_sortable_by`; a logical name in
  `readonly_fields` makes both columns read-only.
- **Possible duplicate names across Arabic and Latin spellings.**
  `name_key()`, `name_similarity()`, and `find_duplicates()` compare name aliases
  across direct text fields, grouping connected matches from a bounded queryset
  scan. The keys preserve vowel cues that distinguish names like محمد and محمود,
  and candidate selection handles leading digraph variants such as `kh`/`k`.
  The opt-in `DuplicateFinderAdminMixin` adds **Find possible duplicates**,
  a read-only action with match scores and record links, model and per-object
  change checks, and a hard limit of 500 rows. `rtl_admin.E009` reports invalid
  `duplicate_fields` configurations. No data is changed and no dependencies are
  added. See `docs/duplicates.md` and `docs/duplicates.ar.md`.
  Arabic and Latin spellings that differ only by a medial ya (`كريم`/`Karim`)
  or a `kh`/`sh`/`th`/`dh`/`gh` digraph (`Khaled`/`Kaled`) score at least `0.85`;
  `عمرو` (Amr) does not match `عمر` (Omar).
- **Arabic CSV import.** `django_rtl_admin.imports.read_arabic_csv()` detects
  UTF-8 (with or without a BOM) or Windows-1256 and comma, semicolon, tab, or
  Arabic comma delimiters. It returns cleaned text rows without changing digit
  shapes. The opt-in `CsvImportAdminMixin` accepts explicit header aliases
  through `csv_import_fields`, folds Arabic-Indic and Persian digits in mapped
  values, and checks add permission throughout. Preview writes no records;
  confirmation uses a signed, compressed payload that expires after 15 minutes
  and needs no server-side cache for preview data. A per-preview signing salt is
  stored in the session and consumed on confirmation. The payload is not
  encrypted, and deployments may need to configure POST body limits in Django
  and their reverse proxy. Confirmation revalidates eligible rows and logs each
  successful creation to Django admin history in the same transaction as the
  import. If the database rejects a write, both the records and the history
  entries are rolled back. The default upload limits are 1,000 data rows and
  1 MiB. System check `rtl_admin.E008` reports invalid configured model fields.
  See `docs/imports.md` and `docs/imports.ar.md`.
- **Arabic URL slugs on models.** `django_rtl_admin.slugs.arabic_slugify()`
  generates Unicode slugs or Latin slugs using the simple romanization scheme.
  The opt-in `ArabicSlugField` populates a blank slug from a source field and
  can disambiguate generated slugs globally or within a `unique_with` scope
  with suffixes `-2`, `-3`, etc. `rtl_admin.E004` reports a missing source
  field. The admin can preview the slug with `prepopulated_fields`.
  Existing nonblank values, ordinary `SlugField` behavior, and the package-root
  `arabic_slugify()` are unchanged. See `docs/slugs.md` and `docs/slugs.ar.md`.
- **Business days for Arab country weekends.** New pure-Python
  `django_rtl_admin.workweek` module exported from the package root:
  `get_weekend(country)` returns weekend weekday numbers (Python `0` =
  Monday) for a documented table covering `SA`, `EG`, `JO`, `KW`, `QA`, `BH`
  and `OM` (Friday–Saturday) and `AE` (Saturday–Sunday since 2022) and `MA`
  (Saturday–Sunday), with a Saturday–Sunday fallback for every other
  country; `is_business_day()`, `add_business_days()` for positive and
  negative counts (`n = 0` is the identity), `business_days_between()` with
  an `inclusive` flag, and `next_business_day()` / `previous_business_day()`
  — all accepting `date` or aware `datetime` values, the latter read in the
  active time zone without shifting the calendar day. Weekends are
  overridable per country through the new `RTL_ADMIN_WEEKEND` setting,
  rejected when a country code is unknown or a value is malformed by new
  system check `rtl_admin.E003`. `BusinessDayValidator` validates `DateField`
  values and `BusinessDayFieldMixin` validates any Django form field, both
  rejecting weekend and holiday dates with a single translated message — an
  English msgid with entries in all six shipped catalogs, resolved through
  `gettext_lazy` under the message code `business_day` — and
  `{% load rtl_admin %}` gains the `|add_business_days` filter
  (existing filters unchanged). Holidays stay project-supplied — dates,
  inclusive `(start, end)` ranges, or a `day -> bool` predicate — because the
  package deliberately ships no lunar holiday data. Documented in
  `docs/workweek.md` and `docs/workweek.ar.md`.

- **ZATCA (Fatoora) phase 1 QR payloads for Saudi simplified tax invoices.**
  New pure-Python `django_rtl_admin.zatca` module exporting
  `encode_zatca_qr(*, seller_name, vat_number, timestamp, total, vat)`,
  `decode_zatca_qr(value)`, the frozen `ZatcaQR` dataclass,
  `SaudiVatNumberValidator`, `check_vat_consistency(total, vat, rate=Decimal("0.15"))`
  and `zatca_payload_display(**field_map)` from the package root. The encoder
  builds the documented TLV records (tag 1 seller name, 2 VAT registration
  number, 3 ISO 8601 timestamp, 4 invoice total with VAT, 5 VAT total) with
  UTF-8 byte lengths and returns the Base64 payload text; amounts use
  `Decimal` quantized to two decimals with `ROUND_HALF_UP` and ASCII digits,
  and timestamps accept a `date`, a naive or aware `datetime` (offset kept)
  or an ISO string (kept verbatim, so a trailing `Z` survives). The decoder
  never raises: unknown tags, truncated records, invalid UTF-8, bad Base64
  and missing required tags are reported in `ZatcaQR.problems`; the decoded
  fields, including the two amounts, are plain strings. `SaudiVatNumberValidator`
  checks the documented Saudi format (15 digits, first and last both `3`,
  BR-KSA-40 / BR-KSA-44), accepts Arabic-Indic digits and spaces, and its
  Arabic and English messages are translated in all six shipped catalogs.
  `check_vat_consistency` compares the VAT total with `total * rate / (1 +
  rate)` and documents a one-halala (`0.01`) rounding tolerance. Adds the
  autoescape-safe `|zatca_qr` template filter (dict or object input) and the
  `zatca_payload_display` callable for `list_display` and `readonly_fields`.
  No QR image is rendered and no dependency is added: the Base64 string is
  passed to a QR library such as `qrcode` or `segno`, as documented in the
  new `docs/zatca.md` / `docs/zatca.ar.md` guide. Phase 2 cryptographic
  stamping and reporting are out of scope.

- **Normalized Arabic search.** `ArabicSearchMixin` adds `arabic_search_fields`
  to a `ModelAdmin` without requiring `search_fields`. A plain path uses
  normalized `icontains` (`مكتبه 12` finds `مَكْتَبَة ١٢`); `^author` matches
  the start of the name (`istartswith`), and `=publisher__name` matches the
  whole name (`iexact`). The stored text is unchanged. Use `normalize_arabic()`
  in Python and `arabic_search_expression()` for ORM queries or a PostgreSQL
  trigram index. System check `rtl_admin.E005` explains how to fix invalid
  field lists, prefixes, and paths.
- **Arabic personal name romanization.** New pure-Python
  `django_rtl_admin.romanize` module exporting `romanize_arabic(text, *, scheme="icao")`
  and `RomanizedNameMixin` from the package root. Arabic presentation forms
  (`U+FB50`–`U+FDFF` and `U+FE70`–`U+FEFC`, including `U+FDF2` and lam-alef
  ligatures `U+FEF5`–`U+FEFC`) are folded to base Arabic letters before
  transliteration without applying NFKC to non-Arabic text. `"icao"` (default)
  implements the ICAO Doc 9303 Part 3 (8th edition) Standard Arabic MRZ table
  (uppercase `A`–`Z` with `X`-escapes, final `ة` → `XAH` / non-final `XTA`,
  alef forms and hamza carriers, alef maqsura `XAY`, shadda doubling with
  `اللّه` non-tripling, no sun-letter assimilation, and
  tashkeel/tanween/tatweel removal); `"simple"` provides a readable mixed-case
  UI form that uses written fatha/damma/kasra (`a`/`u`/`i`) without guessing
  unwritten vowels, renders medial hamza as `'`, and hyphenates `al-` with
  sun-letter assimilation. Non-Arabic text passes through unchanged and
  Arabic-Indic / Persian digits become ASCII. Adds the `|romanize` template
  filter to `rtl_admin`, `RomanizedNameMixin` using real column functions and
  class methods to append read-only `'<field> (Latin)'` columns for
  `romanized_fields` in `list_display` and `readonly_fields`, and Django system
  check `rtl_admin.E002` rejecting unknown or invalid `romanized_fields`
  entries and unsupported `romanize_scheme` values.
- **Postal addresses for nine Arab countries.** New `django_rtl_admin.address`
  module exporting `format_address(address, *, country, language=None)`,
  `parse_saudi_short_address()`, `SaudiShortAddress`,
  `SaudiShortAddressValidator`, `SaudiShortAddressFormField`, and
  `PostalCodeValidator(country)` from the package root, plus the
  `{{ address|address_lines:"SA" }}` template filter in `{% load rtl_admin %}`.
  `format_address()` returns display lines in the documented national order of
  `SA`, `AE`, `EG`, `JO`, `KW`, `QA`, `BH`, `OM`, and `MA`, with a documented
  generic fallback for any other country; missing optional parts never leave
  empty lines or stray separators. Labels are Arabic or English, chosen by the
  `language` argument or the active language, and every line passes through
  `isolate_runs()` so mixed Arabic/Latin street names keep their reading order
  on RTL pages. The Saudi National Address short address (4 Latin letters +
  4 digits, e.g. `RRRD2929`) parses from lower case, spaces, bidi controls, and
  Arabic-Indic digits; the form field cleans to compact uppercase and the
  validator is migration-serializable. `PostalCodeValidator` checks five digits
  for `SA`, `EG`, `JO`, `KW`, `MA` — `SA` also accepts the National Address 5+4
  form with the four-digit additional number (`13337-1234`) — three for `OM`,
  and accepts empty only for `AE`, `QA`, `BH`, which have no postal-code
  system. Oman's labelled three-digit code is written on its own line after
  the P.O. Box line, so no comma is glued to a box number. The filter escapes
  each line before joining with `<br>` and accepts an optional label language
  (`"SA,en"`). Pure Python: no new runtime dependency, no network lookup.
  Documented in `docs/address.md` and `docs/address.ar.md`.
- **Hijri date list filter for the changelist.** New
  `django_rtl_admin.hijri_filters` module exporting `HijriDateListFilter` and
  `hijri_date_filter(field_name, *, title=None, years=None)` from the package
  root. Use `list_filter = [("created", HijriDateListFilter)]`, or put the
  factory's result straight into `list_filter` to set the sidebar title and
  the number of years. For a `DateField` or `DateTimeField` the sidebar offers
  any date, today, this Hijri month, last Hijri month, this Hijri year, and the
  newest Hijri years that have rows (five by default); a chosen year lists its
  twelve months, named in Arabic, Persian, or Urdu for those languages and
  transliterated otherwise. Year labels and facet counts use the active
  locale's digits or the `NUMERALS` override. Each choice becomes a Gregorian
  half-open range built with `to_hijri()` and `from_hijri()` and compared with
  `>=` and `<` on the stored column, so an index on it can be used;
  `DateTimeField` bounds are midnights in the current time zone when
  `USE_TZ=True` and naive otherwise. The query string carries two parameters,
  `<field>__hijri_year` and `<field>__hijri_month`. Year and month entries
  link to their numbers and stay fixed. *Today*, *This Hijri month*, *Last
  Hijri month*, and *This Hijri year* link to the reserved year values `today`,
  `this-month`, `last-month`, and `this-year`, which are resolved on each
  request, so a bookmark of one of them follows the calendar. A value that is
  not a year in 1343–1500 AH, a reserved word, or a month in 1–12 is ignored
  without an error, the last value of a repeated parameter wins, and neither
  an ignored nor a repeated value appears in the filter's labels or links.
  The year list takes one query: one index lookup per year of the table when
  the model declares an index that starts with the column and the admin's
  queryset is not narrowed, and a single pass over the column otherwise. The
  five fixed labels are translated in all six shipped catalogs (`ar`, `ckb`,
  `fa`, `he`, `ug`, `ur`).
- **Tax-number input and display for Saudi Arabia, the UAE, Bahrain, Oman and Egypt.**
  `normalize_tax_id()`, `validate_tax_id()`, and `parse_tax_id()` accept Arabic-Indic
  and Persian digits and check documented lengths and fixed digits, without
  assuming an unpublished checksum. Oman support covers the numeric part of
  the VATIN. `TaxIDField` cleans to ASCII digits without an HTML `maxlength`;
  `TaxIDValidator` is migration-serializable. `|tax_id_display` groups valid
  numbers in an LTR isolate and escapes invalid values without regrouping them.
  Error messages are localized and never repeat the submitted number.
- **Arab-region IBAN normalization, validation, parsing, form field, model
  validator, and display filter.** New `django_rtl_admin.ibans` module exporting
  `normalize_iban()`, `validate_iban()`, `parse_iban()`,
  `format_iban_display()`, `IBANInfo`, `IBANField`, and `IBANValidator` from the
  package root, plus the `{{ value|iban_display }}` template filter in
  `{% load rtl_admin %}`. Normalization maps Arabic-Indic and Persian digits via
  `transliterate_digits()`, strips Unicode `Bidi_Control` characters,
  whitespace, dashes, and dots, uppercases ASCII Latin letters, and rejects
  other characters. Validation checks the two-letter country prefix, optional
  `countries` allowlist, exact country length from the public SWIFT ISO 13616
  IBAN Registry (`SA`, `AE`, `EG`, `JO`, `KW`, `BH`, `QA`, `LB`, `IQ`, `TN`,
  `LY`, `MR`, `SD`, and `PS`; `MA` and `DZ` are omitted because neither is
  registered in the SWIFT ISO 13616 registry), two numeric check digits, and the
  ISO 13616 / ISO 7064 MOD 97-10 remainder (`1`). `ValidationError` messages are
  translated across all six shipped locales (`ar`, `ckb`, `fa`, `he`, `ug`,
  `ur`) and English, name the failed rule, and never echo the submitted IBAN.
  `IBANField` subclasses `forms.CharField`, cleans to compact uppercase ASCII,
  renders `dir="ltr"` and `autocomplete="off"`, and omits HTML `maxlength`;
  `IBANValidator` is `@deconstructible` with value equality and hashing.
  `format_iban_display()` and `|iban_display` group valid IBANs into
  four-character blocks inside Unicode LTR isolation (`U+2066`..`U+2069`).
- **National IDs for Saudi Arabia (`SA`), Egypt (`EG`), and the UAE (`AE`).**
  `normalize_national_id()` converts input to ASCII digits without checking
  validity. `validate_national_id()` returns `None` on success and raises
  Django's `ValidationError` for an invalid ID; `parse_national_id()` returns a `NationalIDInfo`
  dataclass. `NationalIDField` cleans form input to ASCII; the migration-safe
  `NationalIDValidator` checks a model `CharField` without rewriting it. Both
  accept a `kinds` restriction. The `national_id_display` helper and template
  filter group the digits and isolate them from surrounding text. Saudi and
  Emirates IDs are checked with Luhn. Egyptian validation checks the encoded
  date, governorate code, and presence of digit 14, not an issuer checksum:
  the calculation is unpublished.
- **Arabic ordinal words and short ordinals.** New `django_rtl_admin.ordinals`
  module exporting `ordinal_words()`, `ordinal_short()`, and `ordinal_display()`
  from the package root, plus the `{{ value|ordinal_ar }}` and
  `{{ value|ordinal_short }}` template filters in `{% load rtl_admin %}`.
  `ordinal_words(value, *, gender="masculine", definite=True)` spells Fusha
  ordinals for 1 to 100 in both genders, with and without the article: the
  special forms for 1 and 2 (`الأول`, `الأولى`, `ثانٍ`), the 11 to 19 compounds
  (`الحادية عشرة`), the tens, and compounds such as `الحادي والعشرون` and
  `التاسعة والتسعون`. Above 100 it writes the cardinal of the hundreds and
  above followed by `و` and the ordinal of the last two digits
  (`المئة والخامس والعشرون`), in the nominative case, up to 999,999,999,999.
  `ordinal_short(value, *, language=None)` returns `1st`/`2nd`/`3rd` for
  English and the digits after the `الـ` marker for Arabic (`الـ25`); other
  languages get the digits alone. Its digits honour the existing
  `LOCALIZE_CHANGELIST_DIGITS` setting, which is imported and not changed:
  Latin while it is off, and `numbering_system()` with `NUMERALS` when it is
  on (`الـ٢٥` in `ar-eg`). Zero, negative numbers, `bool`, `float`, and
  non-integer strings raise `ValueError`. `|ordinal_ar` takes the gender and definiteness
  as an argument such as `"f"` or `"f,indef"`; both filters return invalid
  input unchanged and stay escaped under autoescape.
  `ordinal_display(field_name, gender=...)` returns a `ModelAdmin.list_display`
  callable that shows an integer field as ordinal words and keeps the column
  sortable through `admin_order_field`.
- **Bidi-safe truncation.** New `django_rtl_admin.truncate` module with
  `truncate_text(value, length, *, unit="chars", ellipsis="…", isolate=True)`,
  exported from the package root. `unit="chars"` counts grapheme clusters (a
  letter with its harakat or Hebrew points, an emoji ZWJ or flag sequence, and
  a lam with its alef each count as one) with the ellipsis included in
  `length`; `unit="words"` keeps whole words split on Unicode whitespace, so a
  Persian word containing a ZWNJ stays whole. Paired bidi controls (`LRI`,
  `RLI`, `FSI`, `PDI`, `LRE`, `RLE`, `PDF`, `LRO`, `RLO`) are not counted and
  the result is always balanced: stray closers are stripped and whatever the
  cut leaves open is closed. With `isolate=True` the shortened text is wrapped
  in `FSI`…`PDI` so the ellipsis follows the direction of the text, and input
  already wrapped in one isolate keeps it. Text that already fits is returned
  unchanged. Grapheme clusters come from the optional `regex` package (`\X`,
  new `django-rtl-admin[graphemes]` extra) when it is installed and from a
  documented built-in fallback otherwise.
- `{{ value|bidi_truncatechars:30 }}` and `{{ value|bidi_truncatewords:12 }}`
  template filters. They cut the text before escaping it and mark only escaped
  output as safe, return unescaped, unmarked text inside
  `{% autoescape off %}`, and leave already-safe markup untouched.
- `truncated_display(field_name, length, *, unit="chars", ellipsis="…",
  isolate=True, description=None, ordering=None)` returns a
  `ModelAdmin.list_display` callable that truncates a field, property, method,
  or related lookup. The column keeps `admin_order_field`, `short_description`,
  and the `field-<name>` CSS class, and `export_as_csv` still exports the full
  value. No mixin is required.
- Recover search terms typed on the wrong keyboard layout with `swap_layout()`
  (`lvpfh` → `مرحبا`, `سنع-42` → `sku-42`). The helper supports US, Windows
  Arabic 101 and macOS Arabic – PC layouts. Opt in on a `ModelAdmin` with
  `WrongLayoutSearchMixin` to keep original matches and also try the other
  layout when the original has no matches or `detect_wrong_layout()` flags it. Only
  the changelist shows the translated search notice.
- **Locale-aware first-day-of-week and weekend shading for the admin date widget
  calendar.** New `RTL_ADMIN["FIRST_DAY_OF_WEEK"]` (`None` follows active Django
  locale format modules and built-in CLDR `supplementalData` `weekData` defaults,
  or an integer `0`–`6` for Sunday–Saturday) and `RTL_ADMIN["WEEKEND_DAYS"]`
  (`None` uses the built-in locale table, or a collection of weekday integers
  `0`–`6`) settings in `django_rtl_admin.conf`, backed by
  `django_rtl_admin.calendar` (`LOCALE_WEEK_DEFAULTS`, `locale_week_defaults()`,
  `get_first_day_of_week()`, `get_weekend_days()`, and `calendar_week_config()`)
  covering `ar`, `ar-sa`, `ar-eg`, `ar-ae`, `fa`, `he`, and `ur`.
  `django_rtl_admin/base_site.html` includes
  `django_rtl_admin/calendar_week.html` (`{% rtl_admin_calendar_week %}`),
  loading `django_rtl_admin/js/calendar-week.js` to patch
  `CalendarNamespace.firstDayOfWeek` and mark weekend date cells with
  `.rtl-admin-weekend` without modifying Django's `admin/js/calendar.js`.
  `rtl-admin.css` styles `.rtl-admin-weekend` for both light and dark admin
  themes with WCAG AA contrast, and the settings-type system check
  `rtl_admin.W005` (`check_settings_types`) warns when `FIRST_DAY_OF_WEEK` or
  `WEEKEND_DAYS` has an invalid value.

- Filter the changelist by the initial of a text field with `arabic_initial_filter()`
  or by subclassing `ArabicInitialListFilter`. The sidebar groups equivalent
  Arabic initials, offers Latin letters and digits by default, and lists only
  groups present in the admin's queryset for the current request. No mixin is
  required.
- **Regional phone number helpers, form field, and display filter.** New
  `django_rtl_admin.phones` module exporting `normalize_phone()`,
  `validate_phone()`, `format_phone_display()`, and `PhoneNumberField` from the
  package root, plus the `{{ value|phone_display }}` template filter in
  `{% load rtl_admin %}`. Converts Arabic-Indic and Persian digits via
  `transliterate_digits()`, strips Unicode bidi control characters, whitespace,
  dashes, dots, and parentheses, accepts `+` and `00` international prefixes
  and local trunk zeros, and rejects letters. Built-in numbering rules cover
  `SA`, `AE`, `KW`, `QA`, `BH`, `OM`, `EG`, and `JO` with no new runtime
  dependency, while delegating to the optional `phonenumbers` package when
  installed. `validate_phone()` raises `ValidationError` with translated error
  messages across all shipped locales (`ar`, `ckb`, `fa`, `he`, `ug`, `ur`) and
  English. `PhoneNumberField` subclasses `forms.CharField`, cleans to E.164,
  and renders inputs with `dir="ltr"`, `inputmode="tel"`, and
  `autocomplete="tel"`. `|phone_display` groups E.164 numbers by country and
  wraps them in Unicode LTR isolation for Arabic prose.
- Spell out Arabic invoice and receipt totals with `amount_to_arabic_words()`
  and integers with `number_to_arabic_words()`. Nine built-in currencies and
  custom noun forms are supported, with half-up rounding and Arabic-Indic and
  Persian digit input for amounts. `{% load rtl_admin %}` provides `arabic_words`
  and `amount_in_words`; `{{ "٢٫٠٥"|amount_in_words:"SAR" }}` renders
  `ريالان اثنان وخمس هللات فقط`.
- Opt in to Umm al-Qura date entry on a Django form or `ModelAdmin` with
  `HijriDateField` and `HijriDateWidget`. `parse_hijri_date()` accepts year-first
  input in Latin, Arabic-Indic, or Persian digits; `cleaned_data` contains a
  Gregorian `datetime.date` for the existing model `DateField`. Use `min_date`
  and `max_date` for inclusive Gregorian bounds. `hijri_date_formfield()`
  builds the form field from a model field or serves as the admin's
  `form_class` factory. No schema migration is needed.
- Umm al-Qura Hijri calendar support without a new runtime dependency.
  `to_hijri()` converts a Gregorian `date` or `datetime` to a frozen
  `HijriDate` (`year`, `month`, `day`, `month_length`) and `from_hijri()` goes
  back, using the official table for 1343–1500 AH (1924-08-01–2077-11-16 CE);
  values outside that range raise `ValueError`. `format_hijri_date()` renders
  full Arabic, Persian, or Urdu month names (English transliteration
  elsewhere), follows `NUMERALS`/`numbering_system()` and
  `transliterate_digits()` for digits, supports `long`, `medium`, and `short`
  formats, and appends the Hijri era suffix unless `suffix=False`. The
  `{{ value|hijri_date }}` template filter is available from
  `{% load rtl_admin %}`.
- **CSV export admin actions.** New `django_rtl_admin.actions` module with
  `export_as_csv`, a Django admin action usable on any `ModelAdmin`
  (`BidiSafeAdminMixin` is not required), and the
  `make_csv_export_action(fields=None, *, filename=None, digits="latn",
  header="verbose", bom=True, delimiter=",")` factory, both exported from the
  package root. The action exports only the selected rows in `list_display`
  order (callables, admin methods, properties and related `field__subfield`
  lookups included, the latter resolved on every supported Django) with
  translated `short_description`/verbose-name headers, writes UTF-8 with a BOM
  so Excel detects the encoding, strips Unicode bidi control characters,
  converts Arabic-Indic and Persian digits via `transliterate_digits()`
  (`"latn"` or the active locale's `"native"` system) while keeping ISO 8601
  date/datetime/time cells in ASCII, formats dates and datetimes as ISO 8601 in
  the current time zone, neutralises spreadsheet formula injection with a
  leading apostrophe, streams through `StreamingHttpResponse` and
  `QuerySet.iterator()` so 50,000-row exports never load into memory at once,
  and sends an RFC 6266 encoded `Content-Disposition` filename
  (`filename*=UTF-8`) so Arabic model names survive. The label is translated
  and the action is decorated with `admin.action(permissions=["view"])`, so the
  admin only offers it to users with the view permission and invoking it
  otherwise raises `PermissionDenied`. Each factory action gets a distinct
  `__name__` derived from its options, so several can share one `ModelAdmin`.
- `BidiSafeAdminMixin` can sort selected text columns by folded Arabic spelling,
  for ascending and descending header sorts and `ModelAdmin.ordering`. Opt in
  with `bidi_arabic_ordering` or disable it globally with
  `RTL_ADMIN["ARABIC_ORDERING"] = False`. Use `arabic_sort_key()` in Python and
  `arabic_sort_expression()` in querysets without changing stored text.
- **Direction-aware print stylesheet (`django_rtl_admin/css/print.css`).**
  Loaded with `media="print"` from `django_rtl_admin/base_site.html` right
  after `rtl_admin_styles` and controlled by the new boolean setting
  `RTL_ADMIN["PRINT_STYLES"]` (default `True`, validated in `conf.py` and
  covered by the generic boolean system check). Uses CSS logical properties exclusively with `@page` margins
  suitable for A4 and Letter, hides the navigation sidebar, header and header
  tools, breadcrumbs, object-tools buttons, changelist action bar and selection
  checkboxes, filters, search bar, paginator controls, submit rows and inline
  add/delete controls, and keeps the page title, object fields, read-only
  values, inline tables and changelist results with repeating table headers
  (`thead { display: table-header-group; }`), unbroken rows and fieldsets,
  wrapped Arabic and mixed-direction text, readable links without printed URLs,
  screen-matching RTL/LTR column order and preserved `unicode-bidi` cell
  isolation.
- `BidiSafeAdminMixin` optionally localizes digits in changelist cells of
  integer, decimal, float, date, datetime, time, and duration model fields
  (including related lookups on Django 5.1+) for the active language via
  `transliterate_digits(text, numbering_system())`, keeping Django's rendered
  separators, `latn` locales, text/choice/foreign-key/callable columns, and
  `list_editable` inputs, filters, paginator, and action counter untouched.
  Enable globally with `RTL_ADMIN["LOCALIZE_CHANGELIST_DIGITS"] = True` or per
  admin with `bidi_local_digits = True`; opt one admin out with
  `bidi_local_digits = False`, and `RTL_ADMIN["NUMERALS"]` forces the
  numbering system.
- `BidiSafeAdminMixin` generates blank `prepopulated_fields` slugs from
  Arabic-script titles on add forms and new inline rows, respecting the
  `SlugField` Unicode and length options without rewriting existing slugs or
  making them unique. Use `arabic_slugify()` directly, or opt out with
  `RTL_ADMIN["TRANSLITERATE_SLUGS"] = False` or `bidi_transliterate_slugs = False`
  on the admin or inline.
- `BidiSafeAdminMixin` folds equivalent Arabic letter forms, harakat, tatweel,
  and digits in changelist and autocomplete search across text `search_fields`
  while keeping ASCII and Hebrew queries untouched. Use `arabic_search_regex()`
  in custom `iregex` queries, or disable the mixin behavior with
  `RTL_ADMIN["FOLD_ARABIC_SEARCH"] = False` globally or
  `bidi_fold_search = False` on one admin.
- `BidiSafeAdminMixin` accepts Arabic-Indic and Persian digits in numeric, date,
  and time fields in any UI language, including `list_editable` and mixin-enabled
  inlines. Use `normalize_numeric_input()` in custom parsers, or disable the
  mixin behavior with `RTL_ADMIN["NORMALIZE_INPUT_DIGITS"] = False` globally or
  `bidi_normalize_input = False` on one admin.
- **Plain-text related and protected entries on delete confirmation pages are isolated.**
  When `bidi_isolation_enabled(request)` is true, `BidiSafeAdminMixin.get_deleted_objects()`
  wraps the object name in plain-text `deleted_objects` and `protected` entries with `isolate()`;
  linked entries, nesting, counts, permissions and escaping are unchanged.
- **Read-only field isolation on the change form ([#1](https://github.com/MarwanMaher0/django-rtl-admin/issues/1)).**
  `BidiSafeAdminMixin` now isolates embedded opposite-direction runs inside
  `readonly_fields` display values on the change form (and in view-only mode and
  mixin-enabled inlines) via `render_change_form` and `mark_isolated_runs()`,
  without overriding `admin/includes/fieldset.html`. Each paragraph line's first
  strong character sets the base direction (falling back to the active UI
  direction), so paths, version strings and hyphenated dates inside Arabic prose
  render in left-to-right order in both RTL and LTR admins while field labels,
  help text, CSS classes, boolean icons and `SafeString` HTML stay unchanged.
  Opt out globally with `RTL_ADMIN["ISOLATE_READONLY_FIELDS"] = False`, per
  admin with `bidi_isolate_readonly = False`, or per field/callable with
  `bidi_isolate_exclude`.
- **Object names in admin sentences are isolated ([#2](https://github.com/MarwanMaher0/django-rtl-admin/issues/2)).**
  The admin quotes an object's `__str__` in messages, headings and the delete
  page, where an identifier such as `978-0-262-03561-3` or `v1.2.3` was
  reordered in an RTL admin.
    - `BidiSafeAdminMixin` wraps the name with `isolate()` where Django prints
      it as plain text: the delete confirmation question and breadcrumb
      (`render_delete_form`), the "deleted successfully" message
      (`response_delete`) and the "added successfully" message for a user
      without change permission (`response_add`). These follow
      `RTL_ADMIN["ISOLATE_CHANGELIST"]` and `bidi_isolate_changelist`.
    - `rtl-admin.css` sets `unicode-bidi: isolate`, under the existing
      `.rtl-admin--isolate-cells` switch (`RTL_ADMIN["ISOLATE_TABLE_CELLS"]`),
      on the linked name in the "added" and "changed" messages
      (`ul.messagelist li a`), on the change-form subtitle `<h2>` (a child of
      `#content` up to Django 6.0, inside `.titles-and-tools > .titles` on 6.1)
      and on the object links in the lists of the delete and delete-selected
      confirmation pages.
    - The same CSS switch isolates dashboard Recent actions links and
      related-object labels beside `raw_id_fields`. Object history table cells
      and selected names, choice chips and dropdown options in Select2
      autocompletes get `unicode-bidi: plaintext` instead, so each value takes
      its own base direction, while their text stays aligned with the UI
      direction. Deleted names in Recent actions are bare text; CSS cannot
      isolate them individually.
    - The linked messages, popup responses, redirects and `LogEntry.object_repr`
      stay exactly as Django makes them, HTML in `__str__` stays escaped, and
      with the switch off the output matches a stock `ModelAdmin`.
    - Django 4.2 to 6.1 link the name in the "changed" message whatever the
      user's permissions, and refuse the change view without change
      permission, so that message has no plain-text form. The mixin's
      `response_change` only acts when a base class sends Django's "changed"
      message with a plain name. The history page has no subtitle.
- Computed-style browser coverage for README defects 1, 2, 3, 4, 5, 6, 8 and
  selected rules from 10, reusing the existing e2e suite at 1280px in `ar-eg`
  and `en` with package CSS enabled and disabled. All measured English computed
  properties must match stock. Explicit stock-parity cases cover already-mirrored
  sidebar chevrons, Django 6.0+ object-tools items and Django 6.1+ help padding,
  rather than claiming a negative control for every case. Defect 8 covers outer
  and inner help text and fieldset descriptions.
  ([#3](https://github.com/MarwanMaher0/django-rtl-admin/issues/3))

### Changed

- The nox/CI e2e matrix now covers Django 5.2 and the newest series (currently
  6.1) on Python 3.14, with CI deriving sessions from nox and uploading
  session-specific screenshot artifacts. `CONTRIBUTING.md` documents both
  sessions and a one-defect command; the English and Arabic RTL-defect guides
  map README numbers to tests and document version-specific stock-parity cases
  and coverage limits. ([#3](https://github.com/MarwanMaher0/django-rtl-admin/issues/3))
- The code base is formatted with `ruff format`, with no behaviour change, and
  `nox -s lint` (the CI `ruff` job) now runs `ruff format --check .` after
  `ruff check .`. The check covers the Python code blocks in the Markdown
  files, so a few README examples were reformatted too. ruff is bounded to
  `>=0.16,<0.18` in `noxfile.py` and is part of the `test` extra, and a test
  runs the same format check in every test cell.
- Every job in `ci.yml`, `docs.yml` and `release.yml` runs on `ubuntu-24.04`
  instead of `ubuntu-latest`; a test fails if a `-latest` runner comes back.
- `release.yml` calls `ci.yml` (now a reusable `workflow_call` workflow) and
  builds the sdist and wheel only after every CI job has passed, for a tag
  push and for a TestPyPI rehearsal alike. `ci.yml` no longer triggers on
  `v*` tags itself, so a release tag runs CI and the Coveralls upload once,
  inside the Release workflow, instead of twice.
- The workflow tests parse the workflow files with PyYAML instead of matching
  indentation. The nox test cells install PyYAML so the tests run in CI, and
  it is in the `test` extra so they also run with a plain `pytest` in a
  checkout.
- The README and the installation guide (English and Arabic) say that
  `collectstatic` needs `STATIC_ROOT`, in the same paragraph as the
  instruction; a test checks that paragraph.
- `CONTRIBUTING.md` documents the one-time Settings → Pages → Source: GitHub
  Actions step that the docs workflow needs, and the `ruff format` check.

### Fixed

- Without Babel, missing datetime patterns now combine the locale's regular or
  short date with its time instead of inheriting English defaults. CLDR-derived
  patterns cover Urdu and, on Django 4.2, Uyghur. Project `FORMAT_MODULE_PATH`
  overrides still take precedence. The time fallback now accepts custom Django
  format strings; named time styles still use `TIME_FORMAT`.
- **Five unmirrored form-control gaps in RTL.** `rtl-admin.css` now resets
  physical horizontal sides and restates with logical properties the 4px end
  margin on `form div.radiolist input[type="radio"]`, the 10px end padding on
  all aligned labels (`.aligned label`, now gated to `.rtl-admin--pre-6-1` with
  10px instead of `1em` so stock vertical padding and LTR parity stay intact
  before 6.1 and Django 6.1+ keeps zero padding) and on Django 6.1+ radio
  labels (`form div.radiolist label`), the 5px start padding on
  `.aligned .vCheckboxLabel` above 767px, the 10px start margin on
  `.delete-confirmation form .cancel-link` across both delete confirmation
  pages, and the `filter_vertical` chooser's 40% start margin (scoped to
  `.rtl-admin--rtl` so Django 4.2 English keeps `margin: 15px auto` below
  1024px) and 5px start item padding (`.stacked ul.selector-chooser` and
  `.stacked .selector-chooser li`, preserving the 3px responsive reset at or
  below 1024px), with computed-style coverage in `test_defect_10_unmirrored_rules`.
- **CSS parity with stock English admin ([#3](https://github.com/MarwanMaher0/django-rtl-admin/issues/3)).**
  The object-tools `li` float/margin fix, including its CSS media-query rule, is
  gated by the `rtl-admin--pre-6-0` body class. Before Django 6.0, RTL items float
  right with a 5px right margin while LTR keeps the stock left float and 5px left
  margin. Django 6.0+ (including 6.1) retains stock inline-block/no-float items in
  both languages, with zero margins on the first item. The `rtl-admin--pre-6-1`
  gate preserves stock LTR datetime left/right margins of 5px/2px before 6.1 and
  0/2px on 6.1+, with exact RTL mirrors of 2px/5px and 2px/0. Aligned help text
  keeps stock LTR padding of 10px/3px before 6.1 and mirrors it to 3px/10px in RTL;
  on 6.1+ padding remains zero on both sides in both languages. Help text (outer
  and inner elements) and fieldset descriptions now use `unicode-bidi: plaintext`
  only in RTL; English keeps stock `isolate`. Label, legend, read-only-value and
  input safety nets are unchanged. Sidebar chevrons remain stock in both states;
  the README corrects its earlier claim that their literals need swapping.

### Removed

- `docs/robots.txt`. The documentation is a GitHub Pages project site under
  `/django-rtl-admin/`, and crawlers only read `robots.txt` at the root of the
  host, so the file was never fetched. Pages keep their `robots` meta tag,
  every page now links the sitemap with `<link rel="sitemap">`, and `llms.txt`
  lists it.
- The unused `seo_en_path`, `seo_ar_path`, `seo_title_only` and
  `seo_is_landing` page metadata from the docs build hook; a test now fails if
  the hook sets a value that no template reads.

## [0.2.0] - 2026-11-12

### Added

- **Arabic documentation.** Installation, deployment, configuration, template tags,
  the admin mixin, system checks, locale contributions and stock admin RTL defects
  now have Modern Standard Arabic pages and navigation titles, with a bilingual
  glossary in the locale guide. Code examples and heading anchors match English;
  a docs build hook rejects code-block or heading-count drift. Translated pages
  use Arabic SEO metadata and reciprocal hreflang links, while the Python API
  and changelog remain English.
- **CI and packaging hygiene.** Every GitHub Action in `.github/workflows/ci.yml`
  is now pinned to a full commit SHA with a `# vX.Y.Z` version comment, matching
  `release.yml`, and `.github/dependabot.yml` opens grouped weekly pull requests
  for `github-actions` and `pip`. The sdist now ships `noxfile.py`,
  `CONTRIBUTING.md` and `SECURITY.md`, and a new CI `sdist` job builds the
  source tarball, unpacks it in a temporary directory, installs it and runs
  `pytest` (excluding `e2e`) from the unpacked archive. Coverage reporting now
  enforces `fail_under = 95` (`--fail-under=91` on the no-Babel cell).
- **Type information.** The package now ships a `py.typed` marker
  ([PEP 561](https://peps.python.org/pep-0561/)), so type checkers read its
  annotations in your project. Every public function in `bidi`, `formatting`,
  `conf`, `mixins` and the `rtl_admin` template tags is fully annotated, the
  `RTL_ADMIN` keys read through `rtl_settings` have declared types, and
  `BidiSafeAdminMixin` type-checks when mixed into `admin.ModelAdmin`. The
  source passes `mypy --strict` with django-stubs: `nox -s typecheck` runs it,
  and CI runs that session on every push. No runtime behaviour changes.
- System checks now report `rtl_admin.E001` for invalid setting choices and
  `rtl_admin.W005` for invalid configuration types, reading raw settings without
  triggering runtime `ImproperlyConfigured`; runtime validation remains in place.
- **Full test matrix.** `noxfile.py` defines a test cell for every
  Python/Django pair Django supports — Python 3.10 to 3.14 against Django 4.2,
  5.0, 5.1, 5.2, 6.0 and 6.1 — plus a no-Babel cell, each run under coverage.
  CI reads the cells from the noxfile and runs them all, prints the coverage
  table in each job summary, publishes one cell's report to Coveralls, and the
  README carries the coverage badge. Python 3.14 is now declared in the
  classifiers.
- **Release workflow.** `.github/workflows/release.yml` builds the sdist and
  wheel once, checks them with `twine check`, and publishes that same build
  to PyPI with trusted publishing (OIDC, no API tokens) when a `v*` tag is
  pushed. Running the workflow by hand publishes to TestPyPI instead, so a
  release can be rehearsed first. The build fails if the tag does not match
  the version in `pyproject.toml`. The one-time setup and the release steps
  are in `CONTRIBUTING.md`.
- **Browser tests.** `tests/e2e/` drives a real Chromium through Playwright
  against the admin in Arabic (RTL) and English (LTR), in the light and dark
  schemes, at 360px and 1280px: login, the changelist (search, filters,
  actions, pagination), the change form (fieldsets, collapse, help text,
  validation errors), tabular and stacked inlines, the calendar and clock
  popups and the autocomplete. Every page is checked for horizontal overflow,
  for icons and arrows pointing the right way and for mirrored layout, and a
  screenshot is saved to `test-artifacts/e2e/`. Run them with `nox -s e2e`;
  CI runs them on the newest Python/Django pair only and uploads the
  screenshots as a build artifact.
- **Automated accessibility checks.** The browser suite also runs axe-core
  against the changelist, change form and delete confirmation in Arabic and
  English, in light and dark schemes and at both viewport widths. It checks
  WCAG 2 A/AA, 2.1 AA and 2.2 AA rules and saves a JSON report for each
  failing scan.
- **Complete translation catalogs.** The package now ships six locales —
  Arabic (`ar`), Kurdish Sorani (`ckb`), Hebrew (`he`), Persian (`fa`),
  Uyghur (`ug`) and Urdu (`ur`) — and every catalog translates the full
  message set: the switcher labels, the app's verbose name, the changelist
  sorting and action labels and the inline row labels. Messages shared with
  Django's admin mirror the wording of Django's own admin catalog for the
  same language, so overridden and stock templates render identically;
  entries written without a native reviewer carry a `TRANSLATORS` note in
  the `.po` asking for corrections.
- **Translation integrity tests.** `tests/test_translations.py` extracts the
  marked messages from the package's Python and templates, asserts every
  shipped locale translates all of them with intact placeholders and no fuzzy
  flags, and verifies each committed `.mo` matches its `.po` and is
  reproduced by recompiling it (Babel or `msgfmt`, skipped when neither is
  installed). The packaging test and the CI wheel check now require the
  compiled catalogs of all six locales.

### Fixed

- Number formatting without Babel now renders from built-in CLDR tables
  instead of Django's locale files. `format_number()`, `format_currency()` and
  `format_percent()` use each supported locale's own group and decimal
  separators — `ar-eg` shows `١٬٢٣٤٬٥٦٧٫٨٩١`, `ar-ma` shows `1.234.567,891`
  and `kk` groups with a nonbreaking space — and its grouping convention
  (Indian-style `12,34,567` for `dv` and `en-in`). Rounding matches Babel:
  half-to-even, at most three fraction digits by default with trailing zeros
  stripped, or exactly `decimal_pos` digits when given; `grouping=False` still
  drops group separators and a sign survives rounding to zero. Decimals with
  more than 28 significant digits keep every digit (Babel's quantize raises on
  those, so the fallback renderer handles them at full precision). The fallback
  numbering-system table was corrected against CLDR 46 as well: `ar-ae` and
  `dv` use Latin digits, while `ar-dj`, `ar-er`, `ar-il`, `ar-km`, `ar-mr`,
  `ar-so`, `ar-ss` and `ar-td` use Arabic-Indic digits. Locales the tables do
  not cover keep using Django's formatter. When Babel is installed, tests
  assert the two paths agree exactly.
- `FONT_STACK` with a quoted family no longer breaks the override.
  `rtl_admin_styles` used to HTML-escape the value inside `<style>`, where
  entities are not decoded, so `'"Noto Naskh Arabic", serif'` reached the
  browser as `&quot;Noto Naskh Arabic&quot;` and the rule was dropped. The
  stack is now serialized as CSS: a string is read as a `font-family` list,
  each sequence entry is one family name, family names become CSS strings with
  `\` and `"` escaped, pre-quoted names are accepted, and generic keywords
  (`serif`, `system-ui`, ...) plus `-apple-system` and `BlinkMacSystemFont`
  stay bare. A malformed value, or one containing `<`, `>`, `{`, `}`, `;` or a
  control character, is skipped with a warning on the `django_rtl_admin`
  logger and the shipped stack applies. A sequence entry containing a comma is
  now one family name rather than a list.
- Direction detection now follows `settings.LANGUAGES_BIDI` exactly as Django's
  `get_language_bidi()` does -- the base subtag against the raw entries -- with
  `EXTRA_RTL_LANGUAGES` as the additive escape hatch. The per-language `bidi`
  flag in `LANG_INFO` is no longer consulted, so for codes in `LANGUAGES_BIDI`
  the body class agrees with the document's `dir` attribute. `EXTRA_RTL_LANGUAGES`
  codes can still turn the body RTL without the document, and the new
  `rtl_admin.W006` check warns about exactly that when a code is missing from
  `LANGUAGES_BIDI`, where Django reads the document direction.
- The `l10n_*` and `local_digits` filters now fail silently like Django's
  built-ins: numeric filters accept and normalize finite numeric strings,
  including exponent notation and surrounding whitespace, and return invalid
  values as text. Non-finite values are rejected instead of formatted, an invalid `l10n_number` precision argument is
  ignored, and invalid dates or times—including integer timestamps—render
  empty. The Python `format_currency()` helper validates its input and raises
  `ValueError` for nonempty, nonnumeric, or non-finite values instead of
  rendering malformed amounts.
- `rtl_admin.W001` now uses ordered app-registry names to recognize custom
  AppConfig subclasses, including project-defined admin configurations.
- `format_datetime()`, `format_time()`, `l10n_datetime` and `l10n_time` now
  convert aware `datetime` values to Django's active time zone (`TIME_ZONE` or
  `timezone.override()`) with `django.utils.timezone.localtime()` on both the
  Babel and Django fallback paths, and register `l10n_datetime` and `l10n_time`
  with `expects_localtime=True`; naive `datetime`/`time` values and plain
  `date` values are left untouched.
- On Django 5.1+ `BidiSafeAdminMixin` no longer drops sorting for related
  lookups such as `publisher__name` in `list_display`: the lookup is resolved
  with `get_fields_from_path()`, used as the column's `admin_order_field`, and
  the final field's display value is isolated (a lookup ending in a
  `BooleanField` is left alone). Django 4.2/5.0 behaviour is unchanged.
- Three stylesheet rules scoped `dashboard` and `change-list` as descendants of
  `.rtl-admin`, but stock templates put those classes on the same `<body>`, so
  the rules never matched. They are compound selectors now. Dashboard action
  links restate the stock spacing logically (16px of icon room at inline-start,
  the stock 0.6em gap at inline-end, dropped below 1024px like the stock
  responsive sheets); filtered changelists restate the stock border resets and
  mirror `changelists.css`'s unmirrored `padding-right: 1em` header-cell
  widening to the logical end while keeping the stock padding at the start —
  8px, or the 10px `responsive.css` applies at or below 1024px.
  The browser suite verifies the rendered geometry in both languages, both
  colour schemes and at both viewport widths.

Defects found by the browser tests:

- Accessibility checks now cover and fix missing names and labels on the
  language switcher, action checkboxes, tabular-inline controls and split
  date/time inputs; disabled mobile zoom; insufficient color contrast; links
  distinguished only by color; and undersized filter, pagination and related
  object link targets. These fixes include older Django releases whose stock
  admin predates the equivalent upstream accessibility improvements.

- The navigation sidebar's collapse toggle pointed the wrong way in RTL: the
  stylesheet swapped the `«`/`»` characters the browser already mirrors.
- A collapsed changelist filter showed `→`, pointing away from its content,
  in RTL; it now shows `←` (and `↓` when open).
- On Django 6.1 help text and error lists in aligned forms were indented by
  the old label column, leaving them detached from their field in both
  directions.
- The calendar's previous/next arrows were restated with Django 6.1's sprite
  offsets, which showed the wrong slices on Django 4.2; contrib's own RTL
  swap is now left in charge.
- Tabular inline rows with an existing object were padded so their object
  label overlapped the inputs below it.
- The "Add another" inline link kept its icon on the left in RTL on Django
  4.2/5.0, and on phones the icon overlapped the link text in both
  directions.
- Between 768px and 1024px the side column (`#content-related`, e.g. the
  dashboard's "Recent actions") kept its full-width margins and overflowed
  the page; on phones it now stacks at full width.
- On phones the RTL calendar and clock popups were pinned off-screen instead
  of being centred.
- On phones a stacked inline's labels and long text inputs were wider than the
  inline and were clipped: the end of each label in English, the start of
  each label and input in Arabic, where the first characters typed were
  hidden. Rows, labels and controls now size to the inline (`width: 100%`,
  `min-width: 0`, `box-sizing: border-box`). The page never scrolled, so the
  overflow check missed it; the browser tests now check every inline label
  and control against the viewport.
- On phones a tabular inline's text inputs kept their 20em width and pushed
  the table, and the delete checkbox, off-screen; they now share the row.
- On Django 6.0 phones the split date/time fields of a form or stacked inline
  collapsed to nothing beside their floated legend.
- On Django 4.2–5.2 the icon of a success, warning or error message (after a
  save, a delete or an admin action) stayed on the left of RTL text; the
  message list is now mirrored at every width.
- Form labels and fieldset legends followed the direction of their own text,
  so an untranslated English label sat on the wrong side of an Arabic form;
  they now align with the form, while legends still isolate their text.
- `isolate()`, `isolate_runs()`, `mark_isolated()`, `mark_isolated_runs()` and
  `strip_isolates()` (together with `bidi_isolate`, `bidi_runs`, `bidi_strip`
  and `BidiSafeAdminMixin`) now strip all twelve Unicode `Bidi_Control`
  characters — including `ALM` (`U+061C`), directional embeddings and overrides
  (`LRE`, `RLE`, `PDF`, `LRO`, `RLO`) and existing `LRI`/`RLI`/`FSI`/`PDI`
  isolates — before wrapping, so an embedded `PDI` or override cannot escape an
  isolate and reorder surrounding text. `is_isolated()` now checks that the
  string forms a balanced isolate without embedded directional overrides.
- Narrowed `nox` test runs (for example `nox -s "tests(py3.12-django5.2)" -- -k bidi`)
  now pass `--fail-under=0` to `coverage`, keeping the full-suite coverage
  threshold intact when no `posargs` are supplied.

### Changed

- Packaging prepared for PyPI: the licence is declared as the SPDX expression
  `MIT` (PEP 639), the project URLs include Documentation, Changelog and
  Issues, README images use absolute URLs so they render on PyPI, and the
  install instructions use `pip install django-rtl-admin`.
- Documentation is now built and deployed to GitHub Pages
  (`https://marwanmaher0.github.io/django-rtl-admin/`) by
  `.github/workflows/docs.yml` instead of Read the Docs.

## [0.1.0] - 2026-09-15

First release.

Supported on Python 3.10+ and Django 4.2, 5.x and 6.x. CI covers Python 3.10
and 3.12 against Django 4.2 and 5.2, and Python 3.12 and 3.13 against Django
6.1, each with and without Babel installed.

### Added

- **Direction-aware admin styling.** A template override of
  `admin/base_site.html` plus a stylesheet that restates the contrib admin's
  physical spacing with CSS logical properties, so the whole interface flips
  correctly in an RTL locale. Covers the navigation sidebar, the changelist,
  the filter column, the object-tools bar, the action bar, the paginator,
  aligned forms, inlines, the date/time widgets, the many-to-many selector,
  select2 autocompletes and the login page.
- **Bidirectional text safety.** `isolate()`, `isolate_runs()`,
  `mark_isolated()`, `mark_isolated_runs()`, `strip_isolates()`,
  `text_direction()` and `has_mixed_direction()`, plus the `bidi_isolate`,
  `bidi_runs`, `bidi_strip` and `bidi_dir` template filters.
- **`BidiSafeAdminMixin`**, which isolates every changelist cell while keeping
  column labels, sort links, CSS classes and change-form links intact.
- **Locale-aware formatting.** `numbering_system()`, `transliterate_digits()`,
  `format_number()`, `format_currency()`, `format_percent()`, `format_date()`,
  `format_datetime()` and `format_time()`, built on Babel when it is installed
  and on `django.utils.formats` when it is not, plus the matching `l10n_*` and
  `local_digits` template filters.
- **A language switcher** in the admin header and on the login page, posting to
  `set_language` and preserving the current admin URL.
- **An `RTL_ADMIN` settings namespace** with thirteen opt-out keys.
- **Four system checks** covering app ordering, unknown settings keys, the
  `set_language` route and `LocaleMiddleware`.
- Compiled translations for Arabic, Hebrew, Persian and Urdu.
- An example project under `example/`.

[Unreleased]: https://github.com/MarwanMaher0/django-rtl-admin/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/MarwanMaher0/django-rtl-admin/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/MarwanMaher0/django-rtl-admin/releases/tag/v0.1.0
