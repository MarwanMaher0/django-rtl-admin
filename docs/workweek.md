---
title: Business days | django-rtl-admin
description: Count working days for Arab country weekends — get_weekend, is_business_day, add_business_days, business_days_between, next and previous business day, the RTL_ADMIN_WEEKEND setting, project-supplied holidays, the validator, the form mixin and the add_business_days filter.
---

# Business days { #business-days }

Admin sites for Arab countries count working days: due dates, SLA targets,
leave. The weekend is not the same everywhere — Friday and Saturday in Saudi
Arabia, Egypt, Jordan, Kuwait, Qatar, Bahrain and Oman; Saturday and Sunday in
the United Arab Emirates since 2022 and in Morocco — and Django ships no
helper that knows this. `django_rtl_admin.workweek` does, in pure Python with
no new runtime dependencies.

```python
from datetime import date

from django_rtl_admin import add_business_days, business_days_between

assert add_business_days(date(2024, 1, 4), 1, country="SA") == date(2024, 1, 7)
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
```

Everything here is also exported from the package root, and the whole
reference lives in the [Python API](api.md#business-days).

## The weekend table { #weekend-table }

`get_weekend(country)` returns weekday numbers in **Python's convention**:
`0` = Monday through `6` = Sunday (`date.weekday()`).

| Code | Country | Weekend | `get_weekend()` |
| --- | --- | --- | --- |
| `SA` | Saudi Arabia | Friday, Saturday | `(4, 5)` |
| `EG` | Egypt | Friday, Saturday | `(4, 5)` |
| `JO` | Jordan | Friday, Saturday | `(4, 5)` |
| `KW` | Kuwait | Friday, Saturday | `(4, 5)` |
| `QA` | Qatar | Friday, Saturday | `(4, 5)` |
| `BH` | Bahrain | Friday, Saturday | `(4, 5)` |
| `OM` | Oman | Friday, Saturday | `(4, 5)` |
| `AE` | United Arab Emirates | Saturday, Sunday (since 2022) | `(5, 6)` |
| `MA` | Morocco | Saturday, Sunday | `(5, 6)` |
| anything else | fallback | Saturday, Sunday | `(5, 6)` |

Codes are normalized (`get_weekend(" sa ") == (4, 5)`), and every country
outside the table falls back to Saturday–Sunday — the same default the admin
calendar widget uses (CLDR territory `001`).

!!! warning

    This module counts working days with `0` = Monday. The admin calendar
    widget is configured by `RTL_ADMIN["WEEKEND_DAYS"]` and speaks `0` =
    Sunday (`Date.prototype.getDay()`). The two settings are independent and
    their numbers are **not** interchangeable; see
    [Calendar week and weekend defaults](api.md#calendar-week).

## Overriding a country: `RTL_ADMIN_WEEKEND` { #rtl-admin-weekend }

The separate `RTL_ADMIN_WEEKEND` setting overrides the table for a country it
lists:

```python
RTL_ADMIN_WEEKEND = {
    "EG": (5, 6),  # an Egyptian company on the international weekend
}
```

Keys are country codes, case-insensitive; values are non-empty collections of
weekday numbers `0` (Monday) to `6` (Sunday) that leave at least one working
day. An override is honoured only for a country in the table above: unknown
country codes and malformed values are reported by system check
[`rtl_admin.E003`](system-checks.md#rtl_admine003-invalid-rtl_admin_weekend)
at `manage.py check` time and ignored at runtime (with a logged warning), so a
typo cannot silently move a deadline.

## Holidays come from your project { #holidays }

**No holiday data ships with this package, and that is deliberate.** Eid
al-Fitr, Eid al-Adha, the Islamic New Year, the Prophet's Birthday and, in
some countries, the start of Ramadan follow a *lunar* calendar that each
country's moon-sighting authority announces shortly before the date, and the
Gregorian date slides back by about eleven days every year. A table baked
into a generic package would be wrong for every year after the one it was
written for, would disagree between neighbouring countries that begin the
month on different days, and would force a religious-calendar policy on
projects that must choose their own.

So `holidays` is yours — your leave calendar, the official gazette, or a
dedicated holiday package — in any of three shapes:

```python
from datetime import date

from django_rtl_admin import is_business_day

# 1. individual dates
assert is_business_day(date(2024, 1, 4), country="AE", holidays=[date(2024, 1, 4)]) is False

# 2. inclusive (start, end) ranges, wrapped in the iterable
assert (
    is_business_day(
        date(2024, 1, 5), country="AE", holidays=[(date(2024, 1, 1), date(2024, 1, 10))]
    )
    is False
)

# 3. a predicate: day -> bool (every Thursday is a company holiday)
assert (
    is_business_day(date(2024, 1, 4), country="SA", holidays=lambda day: day.weekday() == 3)
    is False
)
```

The first argument is always an iterable *of* dates and ranges, so pass a
list, a tuple or a set of items; a two-element tuple is read as **two dates**,
not as a range — wrap a range in a list (`[(start, end)]`). The predicate form
receives one `date` and returns a truthy value when that day is a holiday.

## The helpers { #helpers }

Every helper takes `country` as a keyword argument and the optional
`holidays` argument described above.

### `is_business_day` { #is-business-day }

```python
from datetime import date

from django_rtl_admin import is_business_day

assert is_business_day(date(2024, 1, 4), country="SA") is True  # Thursday
assert is_business_day(date(2024, 1, 5), country="SA") is False  # Friday
assert is_business_day(date(2024, 1, 5), country="AE") is True  # Friday in the UAE
```

### `add_business_days` { #add-business-days }

Moves a day forward (`n > 0`) or backward (`n < 0`). `n == 0` returns the
value unchanged, weekends and holidays included.

```python
from datetime import date

from django_rtl_admin import add_business_days

assert add_business_days(date(2024, 1, 4), 1, country="SA") == date(2024, 1, 7)  # skips Fri and Sat
assert add_business_days(date(2024, 1, 8), -2, country="SA") == date(
    2024, 1, 4
)  # skips Fri and Sat
assert add_business_days(date(2024, 1, 6), 1, country="AE") == date(
    2024, 1, 8
)  # starts on a weekend
assert add_business_days(date(2024, 12, 31), 1, country="AE") == date(2025, 1, 1)  # year boundary
```

### `business_days_between` { #business-days-between }

Counts the business days between two dates. By default the span is the
half-open range `[start, end)` — the start day counts when it is a business
day, the end day does not — and `inclusive=True` counts `[start, end]`
instead. When `end` precedes `start` the result is negative.

```python
from datetime import date

from django_rtl_admin import business_days_between

assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA", inclusive=True) == 3
assert business_days_between(date(2024, 1, 8), date(2024, 1, 4), country="SA") == -2
```

### `next_business_day` and `previous_business_day` { #next-and-previous }

Strictly after and strictly before the given day; both equal an
`add_business_days` step of `+1` and `-1`.

```python
from datetime import date

from django_rtl_admin import next_business_day, previous_business_day

assert next_business_day(date(2024, 1, 5), country="SA") == date(2024, 1, 7)
assert previous_business_day(date(2024, 1, 8), country="SA") == date(2024, 1, 7)
```

## Dates and aware datetimes { #dates-and-datetimes }

Every helper accepts a plain `date` or an aware `datetime`, and keeps the type
it was given — a `date` in, a `date` out; a `datetime` in, a `datetime` out
with the same wall-clock time and UTC offset.

A plain date is never shifted: the calendar day it names is the day that is
counted, in any time zone. An aware datetime is read in the **active** time
zone (`settings.TIME_ZONE`, or the zone activated by
`django.utils.timezone.override`), because that is the calendar the admins of
your project live in. Near midnight the two differ:

```python
from datetime import date, datetime, timezone

from django.utils import timezone as dj_timezone

from django_rtl_admin import add_business_days, is_business_day

# 21:30 UTC is 00:30 the next day in Riyadh: Friday, a weekend day for SA.
moment = datetime(2024, 1, 4, 21, 30, tzinfo=timezone.utc)

with dj_timezone.override("Asia/Riyadh"):
    assert is_business_day(moment, country="SA") is False
    assert dj_timezone.localtime(add_business_days(moment, 1, country="SA")).date() == date(
        2024, 1, 7
    )

with dj_timezone.override("UTC"):
    assert is_business_day(moment, country="SA") is True
```

Because the result keeps the input's time and offset, moving a datetime by a
number of business days moves its calendar day by exactly that many business
days in the active zone — no conversion ever shifts a day on its own, and
`n = 0` is the identity.

## Validating dates on models and forms { #validating-dates }

`BusinessDayValidator(country, holidays=None)` is a migration-serializable
model validator for `DateField` (it also works on any field carrying dates and
on form fields):

```python
from django.db import models

from django_rtl_admin import BusinessDayValidator


class Booking(models.Model):
    day = models.DateField(validators=[BusinessDayValidator("SA")])
```

`BusinessDayFieldMixin` is the form-field counterpart: put it ahead of any
Django form field and it appends the validator on construction. Give it a
country per field class (`business_day_country`) or per instance (`country=`),
plus optional `holidays`:

```python
from django import forms

from django_rtl_admin import BusinessDayFieldMixin


class BusinessDayDateField(BusinessDayFieldMixin, forms.DateField):
    business_day_country = "SA"


class BookingForm(forms.Form):
    day = BusinessDayDateField()  # uses "SA"
    rescheduled = BusinessDayDateField(country="AE")  # per instance
```

Both reject weekend and holiday values through one message that follows the
active language: the English msgid below on an English page, its Arabic
translation from the package's own `ar` catalog on an Arabic page (the other
five shipped catalogs work the same way, and English is what an unlisted
language falls back to):

```text
This date is a weekend day or a public holiday; choose a business day instead.
```

```text
هذا التاريخ عطلة نهاية أسبوع أو عطلة عامة؛ اختر يوم عمل بدلاً منه.
```

The message keeps its `code="business_day"`, so code-based handling still
works. Empty input is left to Django's own `required` validation, and the
value is never rewritten — validation only reports.

## The `add_business_days` filter { #add-business-days-filter }

`{% load rtl_admin %}` gains one filter, documented with the rest in
[Template tags and filters](template-tags.md#business-day-filters):

```django
{{ due_on|add_business_days:"3,SA" }}
```

The argument is `count[,country]`. Without a country the filter uses the
region of the active language (`ar-eg` → `EG`), falling back to the shared
weekend when the language carries no region. The country therefore comes from
the language: the same template can render one date on an `ar-eg` page and a
different one on an `ar-ae` page, and a different one on an `ar-sa` page too
once `RTL_ADMIN_WEEKEND` gives the two countries different weekends, so pass
the country when every page must show the same date. The result keeps its
type, so it chains onto the date filters:

```django
{{ due_on|add_business_days:"3"|l10n_date:"long" }}
```

Invalid input behaves like Django's own argument-taking filters: a bad
argument such as `"x,SA"` or a non-date value is returned unchanged, with no
error and no warning to say anything was wrong, and `None` and the empty
string render empty.

## See also { #see-also }

- [Python API — business days](api.md#business-days) for the full reference,
  including `::: django_rtl_admin.workweek`.
- [System checks](system-checks.md#rtl_admine003-invalid-rtl_admin_weekend)
  for `rtl_admin.E003`.
- [Configuration](configuration.md) for `RTL_ADMIN`, whose
  `WEEKEND_DAYS`/`FIRST_DAY_OF_WEEK` keys only style the admin calendar
  widget.