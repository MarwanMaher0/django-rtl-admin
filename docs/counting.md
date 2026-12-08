---
title: Arabic counted nouns
description: Format Arabic counts in digits or words, and use them in Django admin action messages and templates.
---

# Arabic counted nouns { #arabic-counted-nouns }

Arabic counts need more than a singular and a plural. For example, the same
noun appears as `مستخدم`, `مستخدمان`, `٣ مستخدمين`, and `١١ مستخدمًا`.
`count_phrase()` returns a standalone phrase, independent of the active Django
language. No additional dependency is needed.

## Define and count a noun { #define-and-count }

```python
from django_rtl_admin import ArabicNoun, count_phrase, register_noun

page = ArabicNoun("صفحة", "صفحتان", "صفحات", gender="feminine")
register_noun("page", page)

count_phrase(0, "page")  # ٠ صفحة
count_phrase(2, page)  # صفحتان
count_phrase(3, "user", digits="words")  # ثلاثة مستخدمين
count_phrase(3, page, digits="words")  # ثلاث صفحات
count_phrase(11, page, digits="western")  # 11 صفحةً
```

`ArabicNoun` is frozen. Supply an unvocalized `singular`, a nominative `dual`
(such as `مستخدمان`), a genitive `plural` (such as `مستخدمين`, not `مستخدمون`),
and the noun's `gender` (`masculine`, the default, or `feminine`). For a
regular single word, the singular accusative adds fatḥatan and a supporting
alif where needed. Set `accusative=` for irregular or multiword forms, or to
supply your own vocalization. The built-in keys are `user`, `item`, `record`,
`file`, and `order`. Register project-specific keys during startup, for
example in `AppConfig.ready()`. Registration replaces that key; keys are
case-insensitive and surrounding whitespace is ignored.

## How numbers are rendered { #number-rules }

| Count | Noun form | Examples in words |
| --- | --- | --- |
| 0 | Bare singular | صفر مستخدم، صفر صفحة |
| 1 or 2 | Singular or dual alone | مستخدم، مستخدمان |
| 3–10 | Genitive plural; numeral uses the opposite gender | ثلاثة مستخدمين، ثلاث صفحات |
| 11 or 12 | Accusative singular; both numeral parts agree in gender | أحد عشر مستخدمًا، اثنتا عشرة صفحةً |
| 13–19 | Accusative singular; the unit takes the opposite gender, the ten agrees | ثلاثة عشر مستخدمًا، ثلاث عشرة صفحةً |
| 20–99 | Accusative singular; in compounds, 1/2 agree and 3–9 take the opposite gender | عشرون مستخدمًا، واحدة وعشرون صفحةً |
| Exact hundreds, thousands, millions, etc. | Genitive singular, typically without a written case ending | مائتا مستخدم، ألفا مستخدم، أحد عشر ألف مستخدم، مليون صفحة |
| Other compounds | The last part governs the noun | مائة ومستخدم، مائة وصفحتان، مائة وثلاث صفحات، مائة وإحدى عشرة صفحةً |

With `digits="arabic-indic"` (the default) or `digits="western"`, the entire
number is shown unless the absolute count is exactly 1 or 2. For example,
`١٠٢ صفحتان` keeps the full count and uses the dual for its last part. In
`words` mode, 101 is `مائة وصفحة`: the singular alone supplies the last
unit. `words` uses the public number and amount spelling APIs. At magnitudes
of `10**15` or above it uses Arabic-Indic digits instead.

Negative counts inflect like their absolute value. The sign is `-` for
numerals and `سالب` for words or for the bare singular/dual (`سالب صفحتان`).
A nonintegral count uses the singular accusative. In words mode, trailing
fractional zeros are dropped and the remaining digits are read one by one
after `فاصلة`. For `page`, `Decimal("3.50")` gives `ثلاث فاصلة خمسة صفحةً`,
while `Decimal("0.05")` gives `صفر فاصلة صفر خمسة صفحةً`. Numeric modes
preserve fractional trailing zeros supplied in a string or `Decimal` and use
`٫` for Arabic-Indic digits or `.` for Western digits. Integral values such
as `2.00` are treated as integers, and signed zero is just zero.

Inputs may be integers, finite floats or `Decimal` values, or numeric strings
(including Arabic-Indic or Persian digits). Invalid inputs, unknown noun keys,
and invalid digit modes raise `ValueError`. Exponents that would require more
than 10,000 places of fixed-point expansion are also rejected.

## Admin action messages { #admin-action-messages }

Set `arabic_noun` on the model class (not inside `Meta`), then put the mixin
before `ModelAdmin`. The stock `delete_selected` action keeps Django's
confirmation, permission checks, deletion, and logging. The mixin rewrites its
Arabic success message (for example, `اكتمل الحذف: ٣ طلبات.`) when an Arabic
noun is available. This also works for custom actions that send Django's exact
translated `Successfully deleted %(count)d %(items)s.` wording with this model's
verbose name at the success level through `message_user()`. Other languages and
other `message_user()` wording are unchanged.

```python
from django.contrib import admin
from django.db import models
from django_rtl_admin import ArabicCountMessagesMixin, ArabicNoun


class Order(models.Model):
    arabic_noun = ArabicNoun("طلب", "طلبان", "طلبات")
    archived = models.BooleanField(default=False)


@admin.register(Order)
class OrderAdmin(ArabicCountMessagesMixin, admin.ModelAdmin):
    actions = ("archive",)

    @admin.action(description="Archive selected orders")
    def archive(self, request, queryset):
        updated = queryset.filter(archived=False).update(archived=True)
        self.message_count(request, updated)
```

For custom wording, call `message_count()` with the number of rows the action
actually changed. The default says the count was updated. You can pass a
different translated message with a `%(count)s` placeholder for the whole
phrase (e.g. `٣ طلبات` or `3 orders`). Outside Arabic, or if no Arabic noun is
available, the phrase uses Western digits and Django's verbose names.

If the model has no `arabic_noun`, the mixin looks up the `Meta` verbose names
in the registry (including the English singular). Otherwise it uses single-word,
unvocalized Arabic singular and plural labels and derives a regular dual, treating
`ة` as feminine. If neither source supplies an Arabic noun (for example, for
unregistered `widget` / `widgets` labels), the stock deletion message is left
unchanged. Set `arabic_noun` explicitly for irregular or compound labels. The system check
[`rtl_admin.E015`](system-checks.md#rtl_admine015-invalid-arabic_noun) rejects
an `arabic_noun` attribute that is not an `ArabicNoun` instance.

## Templates { #templates }

```django
{% load arabic_count %}
{{ total|arabic_count:"user" }}
{{ total|arabic_count:page_noun }}
```

Pass a registered key or an `ArabicNoun` from the context. The filter uses
Arabic-Indic digits and renders an empty string for an invalid count or noun.
Like `count_phrase()`, it always outputs Arabic; apply it only where wanted.
