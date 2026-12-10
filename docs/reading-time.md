---
title: Reading time | django-rtl-admin
description: Estimate reading time for Arabic, English, and mixed text or HTML in Python, Django templates, and the Django admin.
---

# Reading time { #reading-time }

Use `django_rtl_admin.readtime` to count words and estimate reading time for an
article, description, or other text. The same counting rules apply in Python,
Django templates, and the admin. The estimate does not change the stored text.

## How words are counted { #word-counting }

- Words consist of Unicode letters or numbers. Combining marks (including
  Arabic diacritics), tatweel (`ـ`), and join and bidi controls do not add
  words or break them. Attached prefixes stay attached: `وبالكتاب` counts as
  one word. Text may mix scripts.
- Whitespace, symbols, and punctuation usually separate words. A period or
  underscore between letters or digits keeps the run together: `U.S.A.`,
  `v2.0`, `snake_case`, and `example.com` each count as one word. A straight
  or curly apostrophe between letters also stays inside the word, as in `don't`.
  A number with decimal (`.` or `٫`) or three-digit grouping (`,` or `٬`)
  separators counts as one word: `3.14`, `1,234`, and `١٬٢٣٤٫٥`.
- URLs starting with `http://`, `https://`, `ftp://`, or `www.` and email
  addresses with a dotted domain each count as one word. These rules count
  words; they do not validate addresses.
- By default, the HTML parser counts text, not tags, comments, or the contents
  of `script` and `style` elements, and decodes recognized entities once.
  Unknown entity names stay literal. Block tags and line breaks separate words;
  inline tags do not, so `read<strong>ing</strong>` counts as one word. Pass
  `strip_html=False` to count plain text without HTML parsing. HTML parsing here
  is for counting, not for sanitizing markup for display.

## Python and reading speed { #python }

`count_words(text, *, strip_html=True)` returns the word count. Pass a string or
`None`; `None` counts as zero.
`reading_time(text, *, wpm=None, strip_html=True)` returns a frozen `ReadingTime`
with integer fields `words`, `minutes` (whole minutes), and `seconds` (the
remainder, 0–59). The calculation uses integer division: `words * 60 // wpm`
total seconds, with a minimum of one second if there is at least one word.
Zero words yield zero minutes and seconds.

An explicit `wpm` (words per minute) takes precedence over the top-level Django
setting `RTL_ADMIN_READING_WPM`. If neither is set, the rate is
`DEFAULT_READING_WPM` (200). An invalid explicit `wpm` raises `ValueError`;
an invalid `RTL_ADMIN_READING_WPM` raises `ImproperlyConfigured`. Both must be
positive integers, so values such as `0`, `200.0`, and `True` are not accepted.

```python
# settings.py
RTL_ADMIN_READING_WPM = 240
```

`format_reading_time(minutes, *, language=None)` displays only the whole
minutes, using Django's active language unless you pass a language explicitly.
Zero minutes displays **less than a minute** in English or **أقل من دقيقة** in
Arabic. Arabic labels for positive minutes use [`count_phrase()`](counting.md),
so they use the singular, dual, or other appropriate form. Read `seconds` from
the result if the display needs finer precision.

```python
from django_rtl_admin.readtime import count_words, format_reading_time, reading_time

assert count_words("<p>مُقَدِّمَة&nbsp;Django</p><script>ignored text</script>") == 2
assert count_words("وبالكتاب، ١٬٢٣٤٫٥ reader@example.com") == 3

short = reading_time("كلمة " * 199, wpm=200)
assert (short.words, short.minutes, short.seconds) == (199, 0, 59)
assert format_reading_time(short.minutes, language="ar") == "أقل من دقيقة"

estimate = reading_time("word " * 205, wpm=200)
assert (estimate.words, estimate.minutes, estimate.seconds) == (205, 1, 1)
assert format_reading_time(estimate.minutes, language="en") == "1 minute"
```

## Templates { #templates }

Load `rtl_readtime` where you use the filter. It returns a localized time label;
the optional argument sets the rate for that value only. A missing or invalid
argument uses the project setting or, if unset, the default rate.

```django
{% load rtl_readtime %}
{{ article.body|reading_time }}
{{ article.body|reading_time:240 }}
```

## Django admin { #admin }

Put `ReadingTimeAdminMixin` before `admin.ModelAdmin` and list the concrete
`CharField` or `TextField` fields to count on the model. The mixin sums the word
counts before estimating time and skips empty and non-string values. List only
the fields that a reader would read for this estimate; if you list both
language versions of a body, both count.

```python
from django.contrib import admin

from django_rtl_admin.readtime import ReadingTimeAdminMixin

from .models import Article


@admin.register(Article)
class ArticleAdmin(ReadingTimeAdminMixin, admin.ModelAdmin):
    list_display = ("title",)
    reading_time_fields = ("summary", "body")
```

The mixin adds the **Reading time** column once to the changelist and adds a
read-only row to the standard change form. Both use saved text, not live edits,
and stay blank if the configured fields contain no words. The output combines the time with the word count, for example
`2 minutes (400 words)` or `دقيقتان (٤٠٠ كلمة)` at 200 words per minute. Arabic
word counts also use `count_phrase()`, so one, two, and three words appear as
`كلمة`, `كلمتان`, and `٣ كلمات`. To control the placement, include
`reading_time_display` in `list_display` or in an explicit `fields` or
`fieldsets` definition. An empty `reading_time_fields` adds neither display
automatically.

## System check { #system-check }

[`rtl_admin.E016`](system-checks.md#reading-time-field-check) checks that
`reading_time_fields` is a sequence of names of concrete `CharField` or
`TextField` fields. Use field names on the registered model, not properties or
paths through relations. See the [Python API](api.md#reading-time) for the
public functions and types.
