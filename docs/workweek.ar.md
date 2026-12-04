---
title: أيام العمل | django-rtl-admin
description: احسب أيام العمل وفق عطلة نهاية الأسبوع في الدول العربية — get_weekend وis_business_day وadd_business_days وbusiness_days_between ويوم العمل التالي والسابق، وإعداد RTL_ADMIN_WEEKEND، والعطل التي يوفرها مشروعك، والتحقق والمزيج ومرشّح add_business_days.
---

# أيام العمل { #business-days }

تحسب مواقع الإدارة في الدول العربية أيام العمل: المواعيد النهائية، وأهداف
اتفاقيات مستوى الخدمة، والإجازات. عطلة نهاية الأسبوع ليست موحدة: الجمعة
والسبت في السعودية ومصر والأردن والكويت والقطر والبحرين وعُمان، والسبت
والأحد في دولة الإمارات منذ عام 2022 وفي المغرب. ولا تقدّم Django أي دالة
تعرف ذلك، أما وحدة `django_rtl_admin.workweek` فتعرفه، بلغة Python خالصة
دون أي اعتمادية وقت التشغيل جديدة.

```python
from datetime import date

from django_rtl_admin import add_business_days, business_days_between

assert add_business_days(date(2024, 1, 4), 1, country="SA") == date(2024, 1, 7)
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
```

كل ما في هذه الصفحة مُصدَّر أيضًا من جذر الحزمة، والمرجع الكامل في
[واجهة Python البرمجية](api.md#business-days).

## جدول عطلة نهاية الأسبوع { #weekend-table }

تعيد `get_weekend(country)` أرقام أيام الأسبوع وفق اصطلاح بايثون نفسه:
`0` = الاثنين حتى `6` = السبت (`date.weekday()`).

| الرمز | الدولة | عطلة نهاية الأسبوع | `get_weekend()` |
| --- | --- | --- | --- |
| `SA` | السعودية | الجمعة والسبت | `(4, 5)` |
| `EG` | مصر | الجمعة والسبت | `(4, 5)` |
| `JO` | الأردن | الجمعة والسبت | `(4, 5)` |
| `KW` | الكويت | الجمعة والسبت | `(4, 5)` |
| `QA` | قطر | الجمعة والسبت | `(4, 5)` |
| `BH` | البحرين | الجمعة والسبت | `(4, 5)` |
| `OM` | عُمان | الجمعة والسبت | `(4, 5)` |
| `AE` | الإمارات | السبت والأحد (منذ 2022) | `(5, 6)` |
| `MA` | المغرب | السبت والأحد | `(5, 6)` |
| أي رمز آخر | الافتراضي | السبت والأحد | `(5, 6)` |

تُطبَّع رموز الدول (`get_weekend(" sa ") == (4, 5)`)، وكل دولة خارج الجدول
تعود إلى السبت والأحد — الافتراضي نفسه الذي يستخدمه تقويم لوحة الإدارة
(CLDR ‏`001`).

!!! warning

    هذه الوحدة تحسب أيام العمل بـ `0` = الاثنين. أما تقويم أداة التاريخ في
    لوحة الإدارة فتضبطه `RTL_ADMIN["WEEKEND_DAYS"]` ويستعمل `0` = السبت
    (`Date.prototype.getDay()`). الإعدادان مستقلان ورقمان **غير** قابلين
    للتبادل؛ راجع [بداية الأسبوع وعطلة نهاية الأسبوع في التقويم](api.md#calendar-week).

## تخصيص دولة: `RTL_ADMIN_WEEKEND` { #rtl-admin-weekend }

يعدّل إعداد `RTL_ADMIN_WEEKEND` — وهو إعداد منفصل — الجدول للدولة التي
يذكرها:

```python
RTL_ADMIN_WEEKEND = {
    "EG": (5, 6),  # an Egyptian company on the international weekend
}
```

مفاتيحه رموز دول بحالة غير محسومة، وقيمته مجموعات غير خالية من أرقام أيام
الأسبوع من `0` (الاثنين) إلى `6` (السبت) تُبقي يوم عمل واحدًا على الأقل.
ولا يُستجاب لتعديل إلا لدولة موجودة في الجدول أعلاه؛ أما رموز الدول
المجهولة والقيم غير السليمة فيبلغ عنها فحص النظام
[`rtl_admin.E003`](system-checks.md#rtl_admine003-invalid-rtl_admin_weekend)
عند تنفيذ `manage.py check`، وتُهمَل وقت التشغيل مع تسجيل تحذير، فلا
يستطيع خطأ مطبعي أن ينقل موعدًا نهائيًا بصمت.

## العطل يحدّدها مشروعك { #holidays }

**لا تشحن الحزمة أي بيانات عن العطل، وهذا مقصود.** فعيد الفطر والأضحى
والعام الهجري الجديد وميلاد النبي ومعظمات يُعلنها في البلاد التي يبدأ
فيها رمضان هلال رؤيةٍ محلية قبل الموعد بقليل، ويتراجع تاريخهما الميلادي
نحو أحد عشر يومًا كل عام. وجدول محفور في حزمة عامة سيكون خاطئًا لكل عام
بعد العام الذي كُتب فيه، وسيختلف بين دول جارّة تبدأ الشهر في أيام مختلفة،
وسيفرض سياسة تقويم ديني على مشاريع يجب أن تختارها بنفسها.

لذلك يعود `holidays` إلى مشروعك — تقويم الإجازات، أو الجريدة الرسمية، أو
حزمة عطل متخصصة — بإحدى ثلاث صور:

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

المعامل الأول دائمًا قابل للتكرار *من* تواريخ ومجالات، فمرِّره على صيغة
قائمة أو مجموع أو صفٍّ من العناصر. أما المكوّن ذو العنصرين فيُقرأ كتاريخين
لا كمجال، لذا أحِط المجال بقائمة (`[(start, end)]`). أما صيغة الدالة
`callable` فتستقبل `date` واحدة وتعيد قيمة صدقية عندما يكون ذلك اليوم
عطلة.

## الدوال { #helpers }

تستقبل كل دالة `country` كمعامل مفتاحي، ومعامل `holidays` الاختياري
الموضّح أعلاه.

### `is_business_day` { #is-business-day }

```python
from datetime import date

from django_rtl_admin import is_business_day

assert is_business_day(date(2024, 1, 4), country="SA") is True  # Thursday
assert is_business_day(date(2024, 1, 5), country="SA") is False  # Friday
assert is_business_day(date(2024, 1, 5), country="AE") is True  # Friday in the UAE
```

### `add_business_days` { #add-business-days }

تنقل اليوم إلى الأمام (`n > 0`) أو إلى الخلف (`n < 0`). أما `n == 0` فتعيد
القيمة كما هي، بما فيها أيام العطلة نهاية أسبوع والعطل.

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

تعدّ أيام العمل بين تاريخين. افتراضيًا يكون النطاق نصف مفتوحًا
`[start, end)`: يُحتسب يوم البداية إن كان يوم عملًا ولا يُحتسب يوم النهاية،
ومع `inclusive=True` يُحتسب `[start, end]` بدلًا منه. وعندما يسبق `end`
قيمة `start` تكون النتيجة سالبة.

```python
from datetime import date

from django_rtl_admin import business_days_between

assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA", inclusive=True) == 3
assert business_days_between(date(2024, 1, 8), date(2024, 1, 4), country="SA") == -2
```

### `next_business_day` و`previous_business_day` { #next-and-previous }

اليوم التالي بصرامة واليوم السابق بصرامة؛ وكلاهما يعادل نقلًا بمقدار `+1`
و`-1` عبر `add_business_days`.

```python
from datetime import date

from django_rtl_admin import next_business_day, previous_business_day

assert next_business_day(date(2024, 1, 5), country="SA") == date(2024, 1, 7)
assert previous_business_day(date(2024, 1, 8), country="SA") == date(2024, 1, 7)
```

## التواريخ والتواريخ المدرَّة بالمنطقة الزمنية { #dates-and-datetimes }

تقبل كل دالة تاريخًا عاديًا أو `datetime` مدرَّة، وتحافظ على نوع المُدخل:
تاريخ يدخل ويخرج تاريخًا، و`datetime` تدخل وتخرج `datetime` بالوقت المحلي
نفسه وبإزاحة UTC نفسها.

أما التاريخ العادي فلا يُزيح أبدًا: اليوم الذي يسميه هو اليوم المحسوب، في
أي منطقة زمنية. أما `datetime` المدرَّة فتُقرأ في المنطقة الزمنية
**النشطة** (`settings.TIME_ZONE`، أو المنطقة التي يفعّلها
`django.utils.timezone.override`)، لأنها التقويم الذي يعيش عليه مديرو
مشروعك. وقرب منتصف الليل يختلف الحالان:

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

ومادامت النتيجة تحافظ على وقت المُدخل وإزاحته، فإن نقل `datetime` بعدد من
أيام العمل ينقل يومها التقويمي بعدد أيام العمل نفسه في المنطقة النشطة؛ لا
تحويل يزيح يومًا من تلقاء نفسه، و`n = 0` عملية هوية تعيد القيمة ذاتها.

## التحقق من التواريخ في النماذج ونماذج الإدخال { #validating-dates }

`BusinessDayValidator(country, holidays=None)` محقّق صالح للتضمين في
الهجرات لحقل `DateField` (ويعمل أيضًا مع أي حقل يحمل تواريخ ومع حقول
النماذج):

```python
from django.db import models

from django_rtl_admin import BusinessDayValidator


class Booking(models.Model):
    day = models.DateField(validators=[BusinessDayValidator("SA")])
```

أما `BusinessDayFieldMixin` فهي نظيرة حقل النموذج: ضعها قبل أي حقل في
Django فتضيف المحقّق أثناء الإنشاء. أعطها الدولة إما في صنف الحقل
(`business_day_country`) أو في نداء الإنشاء (`country=`)، مع `holidays`
اختيارية:

```python
from django import forms

from django_rtl_admin import BusinessDayFieldMixin


class BusinessDayDateField(BusinessDayFieldMixin, forms.DateField):
    business_day_country = "SA"


class BookingForm(forms.Form):
    day = BusinessDayDateField()  # uses "SA"
    rescheduled = BusinessDayDateField(country="AE")  # per instance
```

يرفض الاثنان قيم العطلة نهاية أسبوع والعطل برسالة واحدة تتبع اللغة النشطة:
النص الإنجليزي أدناه على صفحة إنجليزية، وترجمتها العربية من حزمة `ar`
المرافقة للحزمة على صفحة عربية (وكذلك بقية الحزم الست المُصدَّرة، والإنجليزية
هي المآل لكل لغة غير مترجمة):

```text
This date is a weekend day or a public holiday; choose a business day instead.
```

```text
هذا التاريخ عطلة نهاية أسبوع أو عطلة عامة؛ اختر يوم عمل بدلاً منه.
```

وتحتفظ الرسالة برمزها `code="business_day"`، فيبقى التعامل برمزها سليمًا.
أما الإدخال الفارغ فيتركه Django لتحقق نفسه من `required`، ولا تُعاد كتابة
القيمة أبدًا — التحقق يبلّغ فقط.

## المرشّح `add_business_days` { #add-business-days-filter }

يكسب `{% load rtl_admin %}` مرشّحًا واحدًا، موثّقًا مع بقية المرشحات في
[وسوم القوالب ومرشحاتها](template-tags.md#business-day-filters):

```django
{{ due_on|add_business_days:"3,SA" }}
```

المعامل هو `count[,country]`. وبدون دولة يستخدم المرشّح منطقة اللغة النشطة
(`ar-eg` ← `EG`)، مع العودة إلى عطلة نهاية الأسبوع المشتركة حين لا تحمل
اللغة منطقة. فيأتي الدولة من اللغة نفسها: فالقالب ذاته قد يعرض تاريخًا على
صفحة `ar-eg` وتاريخًا آخر على صفحة `ar-ae`، وكذلك على صفحة `ar-sa` متى
أعطى `RTL_ADMIN_WEEKEND` الدولتين عطلتَي نهاية أسبوع مختلفتين، فمرِّر الدولة
صراحةً متى كان الصفحات كلها أن تتفق. وتُبقي النتيجة نوعها، فتُسلسل مع
مرشحات التاريخ:

```django
{{ due_on|add_business_days:"3"|l10n_date:"long" }}
```

أما المدخل غير الصالح فيسلك سلوك مرشحات Django ذات المعاملات: تُعاد القيمة
كما هي عند سوء المعامل — مثل `"x,SA"` — أو حين لا تكون تاريخًا، بلا خطأ
ولا تنبيه يخبر بأن شيئًا قد فشل، ويُعرض الفراغ لـ `None` وللسلسلة الفارغة.

## انظر أيضًا { #see-also }

- [واجهة Python البرمجية — أيام العمل](api.md#business-days) للمراجعة
  الكاملة، بما فيها `::: django_rtl_admin.workweek`.
- [فحوصات النظام](system-checks.md#rtl_admine003-invalid-rtl_admin_weekend)
  لـ `rtl_admin.E003`.
- [الإعدادات](configuration.md) لـ `RTL_ADMIN`، إذ يخصّ صنفا `WEEKEND_DAYS`
  و`FIRST_DAY_OF_WEEK` تزيين تقويم لوحة الإدارة وحده.