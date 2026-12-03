---
title: العناوين البريدية | django-rtl-admin
description: تنسيق العناوين البريدية بالترتيب الوطني لتسع دول عربية، وتحليل العنوان المختصر السعودي، والتحقق من الرموز البريدية بتسميات ثنائية اللغة وأسطر آمنة اتجاهيًا.
---

# العناوين البريدية { #postal-addresses }

تخزّن لوحات الإدارة في المنطقة العربية العناوين البريدية وتطبعها، ولكل دولة
ترتيب مختلف للأسطر: العنوان الوطني السعودي يضع الحي قبل المدينة والرمز
البريدي، والمغرب يكتب الرمز البريدي قبل المدينة، أما الإمارات وقطر والبحرين
فلا تستخدم نظام رموز بريدية أصلًا وتوجَّه مراسلاتها إلى صندوق بريد. تهيّئ
الوحدة `django_rtl_admin.address` العناوين بالترتيب الوطني الموثّق لكل دولة،
وتحلّل العنوان المختصر السعودي (`RRRD2929`)، وتتحقق من الرموز البريدية. وهي
Python خالصة: بلا اعتماديات تشغيل جديدة ولا اتصال بالشبكة. هذه فحوص صيغة وليست
فحوص قابلية تسليم.

## تنسيق العناوين { #format-address }

تعيد `format_address(address, *, country, language=None)` قائمة بأسطر العرض.
الوسيط `address` تخطيط (mapping)؛ كل جزء اختياري وتُتجاهل المفاتيح غير
المعروفة:

| المفتاح | المعنى |
| --- | --- |
| `name` | سطر المستلم (شخص أو شركة). |
| `short_address` | العنوان المختصر السعودي؛ يُعرض للدولة `SA` فقط. |
| `building` | رقم المبنى أو اسمه، ويُضم إلى الشارع في سطر واحد. |
| `street` | اسم الشارع بأي كتابة. |
| `district` | الحي أو المنطقة، يُكتب كما أُدخل. |
| `city` | المدينة أو البلدة. |
| `postal_code` | الرمز البريدي؛ يُكتب مجردًا بجانب مدينته، وبتسمية في غير ذلك. |
| `po_box` | **رقم** صندوق البريد فقط — تُضاف تسمية `P.O. Box` / `ص.ب` نيابة عنك. |

لا تترك الأجزاء المفقودة سطرًا فارغًا ولا فاصلًا زائدًا. تكون التسميات بالعربية
عندما يكون المقطع الأساسي من `language` هو `ar` (مثل `ar` و`ar-eg` و`AR_SA`…)؛
وأي لغة أخرى — بما فيها لغات RTL الأخرى مثل العبرية — تختار الإنجليزية. وعند
حذف `language` تحسم اللغة النشطة في Django الاختيار. تُعرض الأرقام كما أُدخلت
تمامًا: لا تُعاد كتابة الأرقام العربية الهندية.

يمرّ كل سطر عبر [`isolate_runs`](api.md#choosing-an-isolation-helper) باتجاه
لغة التسميات أساسًا، فيحافظ اسم شارع لاتيني داخل سطر عربي (أو اسم عربي داخل
سطر إنجليزي) على ترتيب قراءته في صفحات RTL. الأسطر نص عادي بمحارف عزل Unicode
وليست HTML؛ استخدم [مرشّح `address_lines`](#address-lines-filter) أو هرّبها
بنفسك عند إنتاج وسوم.

```python
from django_rtl_admin import format_address
from django_rtl_admin.bidi import strip_isolates

address = {
    "name": "شركة النور",
    "building": "8228",
    "street": "طريق الملك فهد",
    "district": "حي الملك فهد",
    "city": "الرياض",
    "postal_code": "12613",
    "short_address": "RRRD2929",
}
lines = format_address(address, country="SA", language="ar")
assert [strip_isolates(line) for line in lines] == [
    "شركة النور",
    "RRRD2929",
    "8228 طريق الملك فهد",
    "حي الملك فهد",
    "الرياض 12613",
]
assert format_address({"po_box": "61461", "city": "الرياض"}, country="SA", language="ar") == [
    "ص.ب 61461",
    "الرياض",
]
```

## الترتيبات الوطنية للأسطر { #line-orders }

الوسيط `country` رمز ISO 3166-1 alpha-2 لا يتأثر بحالة الأحرف. تستخدم الدول
المدعومة هذه الترتيبات، وهي تتبع اصطلاحات التوجيه لدى مشغّلي البريد الوطنيين
(العنوان الوطني من سبل، بريد الإمارات، البريد المصري، البريد الأردني، بريد
الكويت، بريد قطر، بريد البحرين، بريد عُمان وبريد المغرب):

| الدولة | ترتيب الأسطر |
| --- | --- |
| `SA` | الاسم · العنوان المختصر · المبنى + الشارع · الحي · صندوق البريد · المدينة + الرمز البريدي |
| `AE` | الاسم · صندوق البريد · المبنى + الشارع · الحي · المدينة |
| `EG` | الاسم · المبنى + الشارع · الحي · صندوق البريد · المدينة + الرمز البريدي |
| `JO` | الاسم · المبنى + الشارع · الحي · صندوق البريد · المدينة + الرمز البريدي |
| `KW` | الاسم · المبنى + الشارع · الحي · صندوق البريد · الرمز البريدي + المدينة |
| `QA` | الاسم · المبنى + الشارع · الحي · صندوق البريد · المدينة |
| `BH` | الاسم · المبنى + الشارع · الحي · صندوق البريد · المدينة |
| `OM` | الاسم · المبنى + الشارع · الحي · صندوق البريد · الرمز البريدي بتسمية · المدينة |
| `MA` | الاسم · المبنى + الشارع · الحي · صندوق البريد · الرمز البريدي + المدينة |

تكتب الكويت والمغرب الرمز البريدي **قبل** المدينة (`13055 الكويت`،
`20000 الدار البيضاء`)؛ أما الرمز العُماني المكوّن من ثلاث خانات فيُسمّى
ويُكتب في سطر مستقل بعد سطر صندوق البريد، فلا تلتصق فاصلة برقم الصندوق أبدًا.
ولا توجد رموز بريدية في الإمارات وقطر والبحرين، لذا لا تُعرض قيمة `postal_code`
لها.

**التراجع العام.** أي رمز دولة آخر (أو رمز فارغ) يستخدم الترتيب العام الموثّق:
الاسم · المبنى + الشارع · الحي · صندوق البريد · المدينة + الرمز البريدي.
وسطر العنوان المختصر خاص بالسعودية وحدها.

```python
from django_rtl_admin import format_address
from django_rtl_admin.bidi import strip_isolates

kw = {"po_box": "5454", "postal_code": "13055", "city": "الكويت"}
assert [strip_isolates(line) for line in format_address(kw, country="KW", language="ar")] == [
    "ص.ب 5454",
    "13055 الكويت",
]
om = {"po_box": "3", "postal_code": "112", "city": "مسقط"}
assert [strip_isolates(line) for line in format_address(om, country="OM", language="en")] == [
    "P.O. Box 3",
    "Postal code 112",
    "مسقط",
]
```

## العناوين المختصرة السعودية { #saudi-short-address }

العنوان المختصر في العنوان الوطني السعودي أربعة أحرف لاتينية تتبعها أربعة
أرقام، مثل `RRRD2929`. تقبل `parse_saudi_short_address(value)` الأحرف الصغيرة
والمسافات في أي موضع ومحارف التحكم في الاتجاه `Bidi_Control` والأرقام العربية
الهندية (أو الفارسية)، وتعيد صنف البيانات المجمّد `SaudiShortAddress` بالحقول
`normalized` (الصيغة المضغوطة بأحرف كبيرة) و`letters` و`digits`. وتثير القيمة
الفارغة أو الطول الخاطئ أو أي محرف آخر الاستثناء
`django.core.exceptions.ValidationError` بالرموز `empty` أو `invalid_length`
أو `invalid_characters`؛ وتتبع الرسائل اللغة النشطة (العربية تحت `ar`
والإنجليزية في غير ذلك).

`SaudiShortAddressValidator` مدقّق نماذج بيانات قابل للتسلسل في الترحيلات؛
يتحقق دون إعادة كتابة القيمة المخزنة. أما `SaudiShortAddressFormField` فهو حقل
نموذج **يطبّع عند التنظيف**: تُنظَّف `"rrrd ٢٩٢٩"` إلى `"RRRD2929"`. وتُعرض
أداة الإدخال الخاصة به بالسمة `dir="ltr"` ومن دون `maxlength` في HTML، فلا
تُقتطع أبدًا اللصقات ذات المسافات أو محارف الاتجاه.

```python
from django import forms

from django_rtl_admin import (
    PostalCodeValidator,
    SaudiShortAddressFormField,
    SaudiShortAddressValidator,
    parse_saudi_short_address,
)

info = parse_saudi_short_address("rrrd ٢٩٢٩")
assert info.normalized == "RRRD2929"
assert (info.letters, info.digits) == ("RRRD", "2929")


class DeliveryForm(forms.Form):
    short_address = SaudiShortAddressFormField()
    postal_code = forms.CharField(validators=[PostalCodeValidator("SA")], required=False)


form = DeliveryForm({"short_address": "rrrd ٢٩٢٩"})
assert form.is_valid()
assert form.cleaned_data["short_address"] == "RRRD2929"
```

## الرموز البريدية { #postal-codes }

يتحقق `PostalCodeValidator(country)` من صيغة الرمز البريدي الموثّقة لدولة
واحدة. يجوز أن يستخدم المدخل الأرقام العربية الهندية (أو الفارسية) والمسافات
ومحارف التحكم في الاتجاه `Bidi_Control`؛ وبعد تحويل الأرقام وإزالة المسافات
يجب أن تبقى الصيغة الموثّقة بالضبط.

| الدولة | الصيغة |
| --- | --- |
| `SA` | خمس خانات بالضبط، ويجوز أن تتبعها `-` و**الرقم الإضافي** المكوّن من أربع خانات في العنوان الوطني (`13337-1234`). |
| `EG`، `JO`، `KW`، `MA` | خمس خانات بالضبط. |
| `OM` | ثلاث خانات بالضبط. |
| `AE`، `QA`، `BH` | **لا نظام رموز بريدية.** تُقبل القيمة الفارغة وتُرفض غير الفارغة برسالة توضيحية. |

تتطلب الصيغة السعودية 5+4 شرطة ASCII وأربع خانات إضافية بالضبط؛ فتُرفض
`13337-123` و`133371234` وسائر الأشكال. ولا يُقبل الرقم الإضافي لأي دولة أخرى.

بالنسبة إلى دول الخمس خانات والثلاث خانات تُرفض القيمة الفارغة
(`code="empty"`) — دع راية `required` في حقل النموذج تقرر وجوب إدخال الرمز.
ويثير الطول الخاطئ `invalid_length` والمحارف الأخرى `invalid_characters`.
أما الدولة غير المدعومة فخطأ إعداد (`ValueError`). المدقّق قابل للتسلسل في
الترحيلات، وهو كسائر مدقّقات Django لا يعيد كتابة القيمة التي يفحصها.

```python
from django.core.exceptions import ValidationError

from django_rtl_admin import PostalCodeValidator

PostalCodeValidator("SA")("١٢٦١٣")
PostalCodeValidator("SA")("13337-1234")
PostalCodeValidator("OM")("112")
PostalCodeValidator("AE")("")
try:
    PostalCodeValidator("EG")("1234")
except ValidationError as exc:
    assert exc.code == "invalid_length"
```

## مرشّح address_lines { #address-lines-filter }

في القوالب، ينسّق `{{ address|address_lines:"SA" }}` تخطيطًا بواسطة
`format_address` ويعيد الأسطر مهرّبة ومضمومة بـ`<br>`. الوسيط هو رمز الدولة،
ويجوز أن تتبعه فاصلة ولغة للتسميات؛ ومن دون لغة تحسم اللغة النشطة الاختيار.
يُهرَّب كل سطر قبل الضم، فيبقى HTML في المدخل خامدًا؛ ويعطّل
`{% autoescape off %}` التهريب. والقيم التي ليست تخطيطات لا تُعرض.

```django
{% load rtl_admin %}
{{ customer.address|address_lines:"SA" }}
{{ customer.address|address_lines:"SA,en" }}
```

::: django_rtl_admin.address
    options:
      heading_level: 3
      members:
        - format_address
        - SaudiShortAddress
        - parse_saudi_short_address
        - SaudiShortAddressValidator
        - SaudiShortAddressFormField
        - PostalCodeValidator
