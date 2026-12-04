---
title: حمولات رمز QR لهيئة الزكاة والضريبة والجمارك | django-rtl-admin
description: بناء وفك حمولة رمز QR بصيغة TLV المشفرة بـBase64 وفق المرحلة الأولى من الفوترة الإلكترونية (فاتورة) للفواتير الضريبية المبسطة في السعودية، مع التحقق من أرقام التسجيل الضريبي ومن حساب الضريبة.
---

# حمولات رمز QR للفواتير الضريبية المبسطة { #zatca-qr }

يجب على المتاجر السعودية التي تستخدم Django طباعة رمز QR على الفواتير
الضريبية المبسطة. في مرحلة الإصدار (المرحلة الأولى) من برنامج الفوترة
الإلكترونية لدى هيئة الزكاة والضريبة والجمارك (فاتورة)، يحمل رمز QR نصًا
مشفرًا بـBase64 مبنيًا من خمسة سجلات بصيغة «الوسم والطول والقيمة» (TLV).
تبني وحدة `django_rtl_admin.zatca` نص هذه الحمولة وتقرأه بلغة Python خالصة.
لا ترسم الوحدة صورة QR ولا تضيف أي اعتمادية: تمرّر أنت نص Base64 إلى مكتبة
QR التي تختارها.

## ما الذي يحمله رمز QR { #what-the-qr-holds }

يتكوّن كل سجل من بايت واحد للوسم، وبايت واحد للطول، ثم القيمة بترميز UTF-8.
يعدّ الطول **البايتات** لا المحارف، فالحرف العربي يُحسب بايتين. وبايت طول
واحد يعني ألا تتجاوز أي قيمة 255 بايت بترميز UTF-8. تُضم السجلات بلا فواصل
ثم تُشفّر مصفوفة البايتات كاملة بـBase64.

| الوسم | الحقل | ملاحظات |
| --- | --- | --- |
| 1 | اسم البائع | كما هو مسجّل لدى الهيئة؛ العربية مقبولة. |
| 2 | رقم التسجيل الضريبي | 15 خانة، أولاها وأخراها `3` (BR-KSA-40 / BR-KSA-44). |
| 3 | الطابع الزمني للفاتورة | بصيغة ISO 8601، مثل `2022-04-25T15:30:00Z`. |
| 4 | إجمالي الفاتورة شامل الضريبة | خانتان عشريتان بأرقام لاتينية. |
| 5 | إجمالي ضريبة القيمة المضافة | خانتان عشريتان بأرقام لاتينية. |

أما الوسوم 6–9 (بصمة الفاتورة والتواقيع والمفاتيح العامة) فتخص المرحلة
الثانية (الربط والتكامل) ولا تُنتَج هنا؛ يبلّغ عنها فاكّ الترميز بوصفها
وسومًا غير معروفة.

## ترميز الحمولة { #encoding-a-payload }

تعيد `encode_zatca_qr(*, seller_name, vat_number, timestamp, total, vat)`
نص الحمولة المشفر بـBase64. تقبل المبالغ `Decimal` أو `int` أو `float` أو
سلاسل رقمية، وتُقرّب إلى خانتين عشريتين بأسلوب `ROUND_HALF_UP` (فيصبح
`0.005` مثلًا `0.01`) وتُكتب بأرقام لاتينية؛ وتُقبل المبالغ السالبة الخاصة
بإشعارات الدائن. يقبل الطابع الزمني `date` أو `datetime` ساذجًا أو واعيًا
بالمنطقة الزمنية (يُكتب بـ`isoformat()` مع الحفاظ على إزاحته الزمنية) أو
سلسلة ISO 8601 (يُتحقق منها وتُبقى كما هي، فيبقى الحرف `Z` في نهايتها).
يقبل رقم التسجيل الضريبي الأرقام العربية الهندية والمسافات، ويُكتب كأرقام
لاتينية متراصّة. أي مدخل غير صالح يرفع `ValueError`.

```python
from django_rtl_admin import decode_zatca_qr, encode_zatca_qr

payload = encode_zatca_qr(
    seller_name="مؤسسة الكتب السعودية",
    vat_number="310122393500003",
    timestamp="2022-04-25T15:30:00Z",
    total="1150.00",
    vat="150.00",
)
decoded = decode_zatca_qr(payload)
assert decoded.seller_name == "مؤسسة الكتب السعودية"
assert decoded.total == "1150.00"
assert decoded.problems == []
```

لا يقارن المرمّز بين المبلغين؛ استخدم `check_vat_consistency` لذلك.

## فك الحمولة وفحصها { #decoding }

تقبل `decode_zatca_qr(value)` نص Base64 (أو النص نفسه كبايتات) وتعيد صنف
بيانات مجمّدًا من نوع `ZatcaQR` يضم الحقول الخمسة كسلاسل خام (`None` عند
غياب الوسم أو تعذّر قراءته) مع قائمة `problems`. وقيم `total` و`vat` المفكوكة
سلاسل نصية عادية كما رُمّزت تمامًا — نص بخانتين عشريتين وليس قيم `Decimal`؛
حلّلها بـ`Decimal(decoded.total)` عند الحاجة إلى الحساب. لا ترفع الدالة أي
استثناء أبدًا: تُسجَّل مشاكل Base64 غير الصالح والسجلات المبتورة وترميز UTF-8
غير الصالح والوسوم غير المعروفة والوسوم المكررة والوسوم المطلوبة الناقصة
(`missing tag 3` وهكذا) في `problems`، ويُعاد مع ذلك كل ما أمكن قراءته. وعند
تكرار الوسم تُعتمد القيمة الأولى. ويُبلَّغ عن Base64 غير الصالح وحده، إذ لا
يمكن قراءة شيء منه.

```python
from django_rtl_admin import decode_zatca_qr

# The worked example from ZATCA's published QR-code guide.
guide = "AQxCb2JzIFJlY29yZHMCDzMxMDEyMjM5MzUwMDAwMwMUMjAyMi0wNC0yNVQxNTozMDowMFoEBzEwMDAuMDAFBjE1MC4wMA=="
decoded = decode_zatca_qr(guide)
assert decoded.seller_name == "Bobs Records"
assert decoded.vat_number == "310122393500003"
assert decoded.timestamp == "2022-04-25T15:30:00Z"
assert decoded.total == "1000.00"
assert decoded.vat == "150.00"
assert decoded.problems == []
```

## التحقق من رقم التسجيل الضريبي السعودي { #saudi-vat-validator }

يتحقق `SaudiVatNumberValidator` من الصيغة السعودية الموثقة: 15 خانة رقمية
أولاها وأخراها `3`. يمكن أن يستخدم المدخل الأرقام العربية الهندية والمسافات
ومحارف ضبط الاتجاه، وتُسوّى قبل الفحص. يرفع المدقق
`django.core.exceptions.ValidationError` بالرموز `invalid_characters` و
`invalid_length` و`invalid_prefix` و`invalid_suffix`. الرسائل موسومة للترجمة
ومرفقة في الكتالوجات الستة جميعها. المدقق قابل للتسلسل في ملفات الترحيل
ويمكن ربطه بحقل `CharField` في النموذج. هذا فحص صيغة لا إثبات تسجيل.

```python
from django.core.exceptions import ValidationError
from django_rtl_admin import SaudiVatNumberValidator

SaudiVatNumberValidator()("٣١٠ ١٢٢ ٣٩٣ ٥٠٠ ٠٠٣")
try:
    SaudiVatNumberValidator()("12345")
except ValidationError as error:
    assert error.code == "invalid_length"
```

## التحقق من حساب الضريبة { #vat-consistency }

تعيد `check_vat_consistency(total, vat, rate=Decimal("0.15"))` القيمة `True`
حين يطابق إجمالي الضريبة نصيب الضريبة من إجمالي شامل لها، أي
`total * rate / (1 + rate)`. يُقرّب المبلغان إلى خانتين عشريتين
(`ROUND_HALF_UP`) ويُقرّب الناتج المتوقع بالطريقة نفسها. ولأن تقريب الضريبة
سطرًا سطرًا قد يختلف عن تقريب الفاتورة مرة واحدة، يُقبل فرق لا يتجاوز هللة
واحدة (`0.01`). النسبة الافتراضية هي النسبة السعودية القياسية 15%، ويجب أن
تكون منتهية وغير سالبة. هذا فحص حسابي إرشادي وليس فتوى ضريبية.

```python
from django_rtl_admin import check_vat_consistency

assert check_vat_consistency("1000.00", "130.43")
assert check_vat_consistency("115.00", "15.00")
assert not check_vat_consistency("1000.00", "150.00")
```

## في القوالب: مرشح `|zatca_qr` { #template-filter }

يأخذ `{{ invoice|zatca_qr }}` قاموسًا أو كائنًا يحمل الحقول `seller_name` و
`vat_number` و`timestamp` و`total` و`vat` ويعيد نص الحمولة. المخرجات Base64
خالص — أحرف ASCII بلا أي محارف خاصة بـHTML — لذا تُوسم بأنها آمنة ولا تحتاج
إلى تهريب؛ ويُدخل اسم البائع في الحمولة كما كُتب، بما في ذلك أي HTML. الحقول
الناقصة أو القيم غير الصالحة تُعرض كنص فارغ. مرّر الناتج إلى مُصيّر QR لديك:

```django
{% load rtl_admin %}
<img src="{% url 'invoice-qr' invoice.pk %}" alt="QR">
{# or pass the payload text straight to a client-side QR renderer: #}
<div class="invoice-qr" data-qr="{{ invoice|zatca_qr }}"></div>
```

## في لوحة الإدارة { #admin-helper }

تعيد `zatca_payload_display(**field_map)` دالة عرض تصلح لـ`list_display` و
`readonly_fields`. تسمّي كل كلمة مفتاحية أحد حقول الحمولة الخمسة وتربطه بحقل
في النموذج أو خاصية أو دالة بلا معاملات؛ وتعمل مسارات العلاقات `__` وتسميات
`choices` كما في `truncated_display`. الكلمات المحذوفة تفترض حقلًا بالاسم
نفسه. العمود غير قابل للفرز، والصف الذي تتعذر ترميز قيمه يعرض
`empty_value_display` الخاص بلوحة الإدارة.

```python
from django.contrib import admin
from django_rtl_admin import zatca_payload_display


class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "seller",
        zatca_payload_display(
            seller_name="seller",
            vat_number="vat_id",
            timestamp="issued_at",
            total="total",
            vat="vat_amount",
        ),
    )
```

## رسم صورة QR { #rendering-the-qr }

هذه الحزمة لا ترسم شيئًا عمدًا. مرّر نص Base64 إلى أي مكتبة QR؛ فالحمولة نص
عادي، وكل مكتبات QR تتعامل معه. مع تثبيت
[`qrcode`](https://pypi.org/project/qrcode/) في مشروعك:

```python
import qrcode
from django_rtl_admin import encode_zatca_qr

payload = encode_zatca_qr(
    seller_name="مؤسسة الكتب السعودية",
    vat_number="310122393500003",
    timestamp="2022-04-25T15:30:00Z",
    total="1150.00",
    vat="150.00",
)
image = qrcode.make(payload)  # a PIL image; save it or inline it as a data URI
```

وتعمل [`segno`](https://pypi.org/project/segno/) بالطريقة نفسها
(`segno.make(payload).save("qr.svg")`)، وفي قالب الطباعة يمكن لمُصيّر في
المتصفح قراءة الحمولة من سمة `data-qr` كما سبق. لا تُشفّر الحمولة بـBase64
مرة ثانية: النص الذي تعيده `encode_zatca_qr` هو نفسه النص الذي يجب أن يحمله
رمز QR تمامًا.

## النطاق والحدود { #scope-and-limits }

- المرحلة الأولى (الإصدار) فقط: خمسة حقول، بلا بصمة للفاتورة ولا ختم تشفيري
  ولا إبلاغ أو فسح لدى الهيئة. رمز QR من المرحلة الأولى وحده لا يجعل الفاتورة
  متوافقة.
- Python خالصة، بلا اعتماديات تشغيل جديدة وبلا أي وصول إلى الشبكة.
- فحوص الصيغة والحساب فحوص إرشادية، وليست إثبات تسجيل أو حالة ضريبية سارية.
- المصادر: الدليل التفصيلي للفوترة الإلكترونية ودليل رمز QR الصادران من
  الهيئة، ومعيار تنفيذ XML للفاتورة الإلكترونية (BR-KSA-40 وBR-KSA-44).
  انظر أيضًا [الأرقام الضريبية](api.md#tax-numbers) لدوال الأرقام الضريبية
  الإقليمية.
