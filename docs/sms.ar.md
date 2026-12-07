---
title: عدّ مقاطع الرسائل القصيرة | django-rtl-admin
description: عدّ مقاطع الرسائل القصيرة بترميز GSM-7 وUCS-2 للنصوص العربية والفارسية والمختلطة والرموز التعبيرية، مع مدقّق وحقول للنموذج والاستمارة وعدّاد مباشر في لوحة الإدارة وإجراء معاينة وفحص النظام rtl_admin.E012.
---

# عدّ مقاطع الرسائل القصيرة { #sms }

لا تُحاسَب الرسالة القصيرة بعدد الحروف. فالنص الذي يلائم أبجدية GSM-7 يحمل
160 وحدة في رسالة واحدة، أو 153 وحدة في كل مقطع عندما تُقسَّم رسالة أطول.
وحرف واحد خارج تلك الأبجدية — نص عربي أو فارسي أو رمز تعبيري أو حتى علامة
اقتباس منحنية (`’`) في نص لاتيني — ينقل الرسالة كلها إلى ترميز UCS-2، حيث
تحمل الرسالة الواحدة 70 وحدة UTF-16 فقط، أو 67 وحدة في كل مقطع عند التقسيم.
لذلك قد يكلّف إعلان عربي قصير عدة رسائل دون أي تحذير في لوحة الإدارة. تعدّ
الوحدة `django_rtl_admin.sms` ذلك بلغة Python خالصة، دون أي اعتماديات جديدة
ودون استعلامات SQL خام.

## كيف يجري العدّ { #how-counting-works }

| النص | الترميز | رسالة واحدة | كل مقطع عند التقسيم |
| --- | --- | --- | --- |
| أحرف GSM-7 الأساسية والإضافية | `gsm7` | 160 | 153 |
| أي نص آخر (عربي أو فارسي أو رموز تعبيرية أو `’`) | `ucs2` | 70 | 67 |

- تُرسَل أحرف GSM-7 الإضافية (`^ { } \ [ ~ ] | €` وتغذية الصفحة) برمز هروب
  ورمز حرف، لذلك يُحسَب كل منها وحدتين.
- في UCS-2، تُحسَب الأحرف خارج المستوى الأساسي متعدد اللغات (معظم الرموز
  التعبيرية) وحدتَي UTF-16، وكل حرف آخر وحدة واحدة.
- `remaining` هو عدد الوحدات الحرة في المقطع الحالي (الأخير)، وتسرد
  `ucs2_characters` الأحرف المميزة التي فرضت UCS-2 بترتيب ظهورها الأول.

## دالة Python المساعدة { #python-helper }

لا ترفع `sms_info(text)` أي خطأ أبدًا: تُحسَب `None` نصًا فارغًا، وتُحوَّل
القيم غير النصية باستخدام `str()`. وتعيد كائن البيانات المجمّد `SmsInfo`.

```python
from django_rtl_admin import sms_info

assert sms_info("Hello").encoding == "gsm7"
assert sms_info("Hello").per_segment_limit == 160
assert sms_info("a" * 161).segments == 2
assert sms_info("€" * 80).length == 160
info = sms_info("مرحبا بالعالم")
assert info.encoding == "ucs2"
assert info.per_segment_limit == 70
assert sms_info("م" * 71).segments == 2
assert sms_info("Hi 😀").length == 5
assert sms_info("it’s").ucs2_characters == ("’",)
```

## حقول النموذج والاستمارة والمدقّق { #fields-and-validator }

الحقل `SmsTextField` هو حقل نموذج من نوع `TextField`، ونظيره في الاستمارات
هو `SmsTextFormField`. يقبل كلاهما الخيار `max_segments` (الافتراضي 3)
ويفرضانه بالمدقّق `SmsSegmentsValidator`، الذي تسمّي رسالته المترجمة عدد
المقاطع الفعلي، وللنصوص بترميز UCS-2 الأحرف التي فرضت ذلك الترميز.

```python
from django import forms
from django.db import models

from django_rtl_admin import SmsSegmentsValidator, SmsTextField, SmsTextFormField


class Announcement(models.Model):
    body = SmsTextField(max_segments=3, blank=True)


class AnnouncementForm(forms.Form):
    body = SmsTextFormField(max_segments=2, required=False)


SmsSegmentsValidator(1)("Hello")
```

## عدّاد لوحة الإدارة والمعاينة { #admin }

ضع `SmsAdminMixin` قبل `admin.ModelAdmin` واسرد الحقول النصية في
`sms_fields`. تعرض عناصر إدخالها عدّادًا مباشرًا (الترميز والمقاطع والوحدات
المتبقية) يُرسَم على الخادم أولًا فيُقرأ دون JavaScript، ويُحدَّث مع كل
ضغطة مفتاح بالملف `django_rtl_admin/js/sms-counter.js` الخالي من
الاعتماديات. وتعكس خصائص CSS المنطقية العدّاد بصورة صحيحة في صفحات RTL.
ويضيف المزيج أيضًا إجراء **معاينة عدد مقاطع الرسائل القصيرة**، الذي يعرض
ترميز الصفوف المحددة وطولها ومقاطعها ووحداتها المتبقية.

```python
from django.contrib import admin

from django_rtl_admin import SmsAdminMixin


@admin.register(Announcement)
class AnnouncementAdmin(SmsAdminMixin, admin.ModelAdmin):
    list_display = ("body",)
    sms_fields = ("body",)
    sms_max_segments = 3
```

وعند تعريف `SmsTextFormField` مباشرةً يستخدم عنصر العدّاد نفسه
(`SmsTextarea`) في أي استمارة Django.

## فحص النظام { #system-check }

يبلّغ فحص النظام [`rtl_admin.E012`](system-checks.md) عن عنصر في
`sms_fields` يسمّي حقلًا مفقودًا أو حقلًا ليس من نوع `CharField` أو
`TextField`، وعن حد `max_segments` أقل من 1.

::: django_rtl_admin.sms
    options:
      heading_level: 2
      members:
        - SmsInfo
        - sms_info
        - SmsSegmentsValidator
        - SmsTextField
        - SmsTextFormField
        - SmsTextarea
        - SmsAdminMixin
        - check_sms_admin
