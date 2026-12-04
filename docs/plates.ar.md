---
title: لوحات المركبات | django-rtl-admin
description: تطبيع لوحات تسجيل المركبات في السعودية (SA) ومصر (EG) وتخزينها والبحث فيها وعرضها عبر الحروف العربية واللاتينية والأرقام المحلية.
---

# لوحات المركبات { #vehicle-plates }

يكتب المستخدمون رقم لوحة المركبة نفسه بطرق شتى: حروف عربية أو لاتينية، أرقام
ASCII أو عربية هندية (`٠–٩`) أو فارسية (`۰–۹`)، حروف قبل الأرقام أو بعدها،
مسافات أو شرطات مختلفة، تطويل (`هـ`)، أو محارف تحكم ثنائية الاتجاه منسوخة من
مواقع أخرى. عند تخزين اللوحة في `CharField` عادي تُعامَل كل صيغة كقيمة
مختلفة، فتفوت عمليات البحث والاستعلام في لوحة الإدارة النتائج المطابقة.

تطبّع الوحدة `django_rtl_admin.plates` لوحات المملكة العربية السعودية (`SA`)
ومصر (`EG`) بلغة Python خالصة دون أي اعتماديات تشغيل إضافية ودون استعلامات SQL
خام.

## تطبيع اللوحات وتنسيقها { #normalize-and-format }

تحلّل الدالة `normalize_plate(value, *, country="SA")` النص الخام للوحة وتعيد
كائن بيانات مجمّدًا `Plate(country, letters, latin_letters, digits, display)`.
وعند إدخال قيمة غير صالحة أو رمز دولة غير مدعوم ترفع الدالة `ValueError` برسالة
واضحة.

```python
from django_rtl_admin import format_plate, normalize_plate

plate = normalize_plate("1234-abj", country="SA")
assert plate.country == "SA"
assert plate.letters == "ابح"
assert plate.latin_letters == "ABJ"
assert plate.digits == "1234"
assert plate.display == "ا ب ح 1234"

assert normalize_plate("أ ب ح ١٢٣٤", country="SA") == plate
assert format_plate("1234-abj", country="SA", style="arabic") == "ا ب ح 1234"
assert format_plate("ابح ١٢٣٤", country="SA", style="latin") == "ABJ 1234"
assert format_plate("1234-abj", country="SA", style="both") == "ا ب ح 1234 / ABJ 1234"

eg = normalize_plate("١٢٣ أ ب ج", country="EG")
assert eg.display == "أ ب ج 123"
assert format_plate(eg, country="EG", style="both") == "أ ب ج 123 / ABG 123"
```

قواعد التطبيع:

- تُزال محارف التحكم في الاتجاهين في Unicode (`strip_isolates`)، والمسافات،
  والشرطات في Unicode (الفئة `Pd` وعلامة الطرح `−` ‏U+2212)، والتطويل (`ـ`
  ‏U+0640 بحيث تصبح `هـ` حرف `ه`).
- تُحوَّل الأرقام العربية الهندية (`٠–٩`) والفارسية (`۰–۹`) إلى أرقام ASCII
  ‏(`0`–`9`).
- تُقبل الحروف قبل الأرقام أو الأرقام قبل الحروف، بشرط أن تشكّل الحروف والأرقام
  مجموعتين متصلتين منفصلتين (وتُرفض القيم المتداخلة مثل `ا 1 ب 2`).
- يشترط وجود حرف واحد إلى 3 أحرف، ورقم واحد إلى 4 أرقام.
- يُرفض الخلط بين الحروف العربية واللاتينية في اللوحة الواحدة، كما يُرفض أي حرف
  خارج مجموعة الأحرف السبعة عشر المعتمدة للدولة.

## جداول الحروف الرسمية والمصادر { #letter-tables }

### المملكة العربية السعودية (`SA`) { #saudi-letter-table }

تستخدم لوحات المركبات السعودية مجموعة ثابتة من 17 حرفًا عربيًا لكل منها مقابل
لاتيني رسمي ثابت يُطبع على اللوحة. تُحوَّل أشكال الألف (`أ`، `إ`، `آ`، `ٱ`) إلى
`ا`، وتُحوَّل الياء المنقوطة (`ي`، `ی`) إلى `ى`.

المصدر: الإدارة العامة للمرور (وزارة الداخلية، المملكة العربية السعودية)، موثّق
في
[Vehicle registration plates of Saudi Arabia](https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Saudi_Arabia).

| العربي | اللاتيني | العربي | اللاتيني | العربي | اللاتيني |
| --- | --- | --- | --- | --- | --- |
| `ا` | `A` | `ص` | `X` | `م` | `Z` |
| `ب` | `B` | `ط` | `T` | `ن` | `N` |
| `ح` | `J` | `ع` | `E` | `ه` | `H` |
| `د` | `D` | `ق` | `G` | `و` | `U` |
| `ر` | `R` | `ك` | `K` | `ى` | `V` |
| `س` | `S` | `ل` | `L` | | |

### مصر (`EG`) { #egypt-letter-table }

تستخدم لوحات المركبات المصرية في نظام اللوحات الصادر عام 2008 مجموعة موثّقة من
17 حرفًا عربيًا اختيرت لتجنّب تشابه النقاط بصريًا، مع مقابل لاتيني ثابت لكل
حرف. تُحوَّل أشكال الألف (`ا`، `إ`، `آ`، `ٱ`) إلى `أ`، وتُحوَّل الألف المقصورة
والياء الفارسية (`ى`، `ی`) إلى `ي`.

المصدر: الإدارة العامة للمرور (وزارة الداخلية، جمهورية مصر العربية؛ نظام
لوحات 2008)، موثّق في
[Vehicle registration plates of Egypt](https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Egypt).

| العربي | اللاتيني | العربي | اللاتيني | العربي | اللاتيني |
| --- | --- | --- | --- | --- | --- |
| `أ` | `A` | `ص` | `C` | `م` | `M` |
| `ب` | `B` | `ط` | `T` | `ن` | `N` |
| `ج` | `G` | `ع` | `E` | `ه` | `H` |
| `د` | `D` | `ف` | `F` | `و` | `W` |
| `ر` | `R` | `ق` | `K` | `ي` | `Y` |
| `س` | `S` | `ل` | `L` | | |

## حقول النموذج واستمارة الإدخال { #model-and-form-fields }

يرث `PlateField` الحقل `models.CharField` (القيمة الافتراضية `max_length=16`
و`country="SA"`). يخزّن صيغة عربية قياسية واحدة (`"ا ب ح 1234"` للسعودية
و`"أ ب ج 1234"` لمصر)، ويطبّع قيم الاستعلام بحيث تطابق استعلامات `exact`
و`iexact` و`in` و`contains` و`icontains` السجل نفسه سواء أدخل المستخدم حروفًا
عربية أو لاتينية أو أرقامًا محلية أو صيغة متراصّة أو معكوسة الترتيب.

```python
from django.db import models

from django_rtl_admin import PlateField


class Vehicle(models.Model):
    plate = PlateField(country="SA")
    egypt_plate = PlateField(country="EG", blank=True)


# Any accepted spelling saves as "ا ب ح 1234" and matches lookups:
Vehicle.objects.filter(plate="ABJ 1234")
Vehicle.objects.filter(plate="ابح ١٢٣٤")
Vehicle.objects.filter(plate__icontains="abj")
```

يُستخدم `PlateFormField(country="SA")` تلقائيًا عبر `PlateField.formfield()`،
كما يمكن تعريفه مباشرةً في أي نموذج `Form` أو `ModelForm` في Django. يضبط الحقل
السمتين `dir="auto"` و`autocomplete="off"`، ويزيل سمة `maxlength` في HTML حتى
لا تُقتطع اللوحات الملصقة مع مسافات أو محارف عزل، ويعرض رسائل تحقق مترجمة في
جميع اللغات الست المرفقة بالحزمة.

شغّل `python manage.py check` لاكتشاف أي رمز دولة غير مدعوم في حقل النموذج:
يبلّغ فحص النظام
[`rtl_admin.E006`](system-checks.md#rtl_admine006-invalid-plate-country) عن أي
`PlateField` ليست قيمة `country` فيه `"SA"` أو `"EG"`.

## مرشّح القوالب `|plate` { #template-filter }

حمّل `rtl_admin` واستخدم `|plate` لعرض اللوحة داخل وسم `<span>` آمن ثنائي
الاتجاه يحمل السمتين `dir` و`lang` حتى لا ينقلب ترتيب الحروف والأرقام في صفحات
RTL أو الصفحات ثنائية اللغة:

```django
{% load rtl_admin %}
{{ vehicle.plate|plate }}
{{ vehicle.plate|plate:"latin" }}
{{ vehicle.plate|plate:"SA,both" }}
{{ vehicle.egypt_plate|plate:"EG,both" }}
```

- يعرض النمط العربي `<span class="rtl-admin-plate" dir="rtl" lang="ar">ا ب ح 1234</span>`.
- يعرض النمط اللاتيني `<span class="rtl-admin-plate" dir="ltr" lang="en">ABJ 1234</span>`.
- يضع النمط `"both"` كل كتابة داخل وسم `<span>` مستقل بسمتَي `dir` و`lang`.
- تُعرض `None` والسلاسل الفارغة كمخرجات فارغة. أما النصوص غير الصالحة فتُحاط
  بوسم `<span class="rtl-admin-plate" dir="auto">` مع تهريب HTML عند تفعيل
  التهريب التلقائي وإبقائه دون تهريب داخل `{% autoescape off %}`.
