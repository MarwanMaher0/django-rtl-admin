---
title: فحوصات النظام | django-rtl-admin
description: شخّص أخطاء rtl_admin.E001 إلى E019 وتحذيرات W001 إلى W008 المرتبطة بالإعدادات وحقول النماذج والرومنة والبحث العربي واستيراد CSV وتصدير XLSX ولوحات المركبات والحقول ثنائية اللغة والبحث عن التكرارات والتفرّد العربي وحقول الأسماء الشخصية العربية والعدد والمعدود وإعداد حقول الرسائل القصيرة وترتيب التطبيقات وإعداد مبدّل اللغة.
---

# فحوصات النظام { #system-checks }

قد تصدر الحزمة ستة عشر معرّفًا للأخطاء وثمانية للتحذيرات. شغّل الفحوصات بأمر
Django المعتاد:

```sh
python manage.py check
```

تمثّل E001 إلى E010 وE012 إلى E016 وE019 كائنات `Error` في Django، وتمثّل W001 إلى W008 كائنات
`Warning`؛ وتبدأ المعرّفات جميعًا بـ`rtl_admin` لا `django_rtl_admin`. تسجّل
`RTLAdminConfig.ready()` دوال الفحص التسع عشرة في وحدة الفحوصات. أما E004 وE006 فيصدران
عن فحص حقول في نموذج البيانات: يستدعي Django الطريقتين `ArabicSlugField.check()`
و`PlateField.check()` عند فحص النموذج.

تقرأ الفحوصات التي تفحص الإعدادات قيمها الخام بدلًا من دالة الوصول إلى الإعدادات
أثناء التشغيل، لذا تُبلَّغ الإعدادات غير الصالحة دون أن تثير هذه الفحوصات
`ImproperlyConfigured`. يظل التحقق أثناء التشغيل قائمًا.

| المعرّف | الشرط | الإصلاح الأساسي |
| --- | --- | --- |
| `rtl_admin.E001` | قيمة غير مدعومة لإعداد ذي خيارات محددة. | استخدم أحد الخيارات المقبولة للإعداد الذي أُبلغ عنه. |
| `rtl_admin.E002` | يحدّد `ModelAdmin` مدخلًا غير معروف أو غير مادي أو غير صالح في `romanized_fields`، أو قيمة غير مدعومة في `romanize_scheme`. | اضبط `romanized_fields` على تسلسل من أسماء حقول النموذج المادية واضبط `romanize_scheme` على `"icao"` أو `"simple"`. |
| `rtl_admin.E003` | ليس `RTL_ADMIN_WEEKEND` كائن ربط، أو يذكر دولة خارج الجدول المضمّن، أو يحمل قيمة عطلة نهاية الأسبوع غير صالحة. | اربط رمز دولة من الجدول المضمّن بأرقام أيام الأسبوع من `0` (الاثنين) إلى `6` (السبت)، أو احذف المدخل. |
| `rtl_admin.E004` | يشير `ArabicSlugField.populate_from` إلى حقل غير موجود في النموذج. | استخدم اسم حقل النموذج (مثل `populate_from="title"`)، أو احذف `populate_from` لإدخال المعرّف يدويًا. راجع [معرّفات الروابط العربية](slugs.md#arabic-slug-field). |
| `rtl_admin.E005` | قيمة `arabic_search_fields` أو أحد مداخلها غير صالح. | حدّد تسلسلًا من المسارات التي تنتهي بحقول نصية، ببادئة `^` أو `=` أو دونها؛ لا تستخدم `@` أو لواحق الاستعلام. |
| `rtl_admin.E006` | قيمة `PlateField.country` ليست `"SA"` ولا `"EG"`. | اضبط `country="SA"` أو `country="EG"`. راجع [لوحات المركبات](plates.md#model-and-form-fields). |
| `rtl_admin.E007` | يضبط `BilingualField` الخيار `required` على قيمة غير `"ar"` أو `"en"` أو `None`، أو يتعارض اسمه المنطقي أو أحد العمودين `<name>_ar` / `<name>_en` مع حقل موجود في النموذج. | اضبط `required` على `"ar"` أو `"en"` أو `None`، وأعِد تسمية الحقل المتعارض أو احذفه. راجع [الحقول ثنائية اللغة](bilingual.md#system-check). |
| `rtl_admin.E008` | يتضمّن `csv_import_fields` في فئة إدارة تستخدم `CsvImportAdminMixin` اسم حقل غير معروف أو غير قابل للتحرير أو يمثّل المفتاح الأساسي. | استخدم أسماء حقول النموذج القابلة للتحرير مفاتيحَ في هذا الإعداد، ولا تُدرج المفتاح الأساسي. راجع [استيراد CSV](imports.md#enable-import). |
| `rtl_admin.E009` | قيمة `duplicate_fields` أو أحد عناصرها غير صالح. | اكتب تسلسلًا من أسماء حقول `CharField` أو `TextField` الموجودة في النموذج مباشرةً، مثل `("name",)` للحقل الواحد. راجع [تفعيل البحث عن التكرارات](duplicates.md#admin-action). |
| `rtl_admin.E010` | يستهدف `ArabicUniqueConstraint` أو `ArabicUniqueValidator` حقلًا ليس من نوع `CharField` أو `TextField`. | وجّهه إلى حقل نصي أو احذفه. راجع [التفرّد مع مراعاة الإملاء العربي](uniqueness.md#system-check). |
| `rtl_admin.E012` | يسمّي `sms_fields` حقلًا مفقودًا أو غير نصي، أو يكون `max_segments` أقل من 1. | استخدم أسماء حقول `CharField`/`TextField` مباشرة وحدًّا موجبًا لـ`max_segments`. راجع [عدّ مقاطع الرسائل القصيرة](sms.md#system-check). |
| `rtl_admin.E013` | يسمّي مدخل في `arabic_ordering_fields` أو `ArabicLetterListFilter.field_name` حقلًا مفقودًا أو ينتهي إلى حقل غير نصي. | استخدم تسلسلًا من مسارات الحقول النصية، مثل `("title",)`. راجع [الترتيب الأبجدي العربي](collation.md#system-check). |
| `rtl_admin.E014` | ليس `arabic_name_fields` في لوحة إدارة مسجَّلة تسلسلًا من أسماء الحقول، أو يسمّي حقلًا مفقودًا، أو يسمّي حقلًا ليس من نوع `CharField` أو `TextField`. | اضبط `arabic_name_fields` على تسلسل من أسماء الحقول النصية، مثل `("full_name",)`. راجع [الأسماء الشخصية العربية](names.md#system-check). |
| `rtl_admin.E015` | يحدّد نموذجٌ `arabic_noun` بقيمة ليست كائنًا من `ArabicNoun`. | استخدم كائن `ArabicNoun` على صنف النموذج نفسه أو احذف السمة. راجع [العدد والمعدود](counting.md#admin-action-messages). |
| `rtl_admin.E016` | ليست قيمة `reading_time_fields` تسلسلًا من الأسماء، أو أن أحد عناصرها لا يسمّي حقلًا فعليًا من نوع `CharField` أو `TextField` في النموذج. | استخدم أسماء حقول نصية فعلية في النموذج، مثل `("body",)`. راجع [مدة القراءة](reading-time.md#admin). |
| `rtl_admin.E019` | أحد عناصر `xlsx_export_fields` لا يسمّي حقلًا ولا سمة في النموذج أو في صنف الإدارة، أو أن `xlsx_export_max_rows` خارج المجال من 1 إلى 1,048,575. | اكتب الأعمدة كما في `list_display` واضبط حدًّا للصفوف تتسع له الورقة. راجع [تصدير XLSX](xlsx-export.md#system-check). |
| `rtl_admin.W001` | تطبيق لوحة إدارة RTL مُدرج بعد تطبيق الإدارة المرفق مع Django. | ضع `django_rtl_admin` قبل `django.contrib.admin`. |
| `rtl_admin.W002` | يحتوي `RTL_ADMIN` على مفاتيح غير مدعومة. | صحّح المفاتيح التي أُبلغ عنها أو احذفها. |
| `rtl_admin.W003` | المبدّل مفعّل ولا يمكن توليد عنوان `set_language`. | أضف مسار نقطة نهاية اللغة في Django أو عطّل المبدّل. |
| `rtl_admin.W004` | المبدّل مفعّل والمسار الدقيق لـ`LocaleMiddleware` غير موجود. | أضف البرمجية الوسيطة أو عطّل المبدّل. |
| `rtl_admin.W005` | ليس `RTL_ADMIN` كائن ربط ولا `None`، أو نوع أحد الخيارات المفحوصة غير صالح. | استخدم كائن ربط أو `None` وأنواع الخيارات الموثَّقة. |
| `rtl_admin.W006` | أحد الرموز في `EXTRA_RTL_LANGUAGES` غير موجود في `settings.LANGUAGES_BIDI`. | أضف الرمز إلى `LANGUAGES_BIDI` أو احذفه من `EXTRA_RTL_LANGUAGES`. |
| `rtl_admin.W007` | المبدّل مفعّل وترتيب `LocaleMiddleware` غير صحيح. | ضعها بعد `SessionMiddleware` وقبل `CommonMiddleware` عند وجودهما. |
| `rtl_admin.W008` | المبدّل مفعّل وبعض رموز لغاته لا تطابق `settings.LANGUAGES`. | أضف الرموز إلى `LANGUAGES` أو أزلها من المبدّل. |

## `rtl_admin.E001`: خيارات إعدادات غير صالحة { #rtl_admine001-invalid-setting-choices }

يصدر `check_settings_values` خطأ E001 مستقلًا لكل خيار غير صالح في هذا الجدول:

| الإعداد | القيم المقبولة |
| --- | --- |
| `ISOLATION_DIRECTION` | `"auto"`, `"ltr"`, `"rtl"` |
| `NUMERALS` | `"auto"`, `"latn"`, `"arab"`, `"arabext"` |
| `LANGUAGE_SWITCHER_LABELS` | `"native"`, `"translated"`, `"both"` |

صحّح القيمة التي أُبلغ عنها أو احذف الخيار لاستخدام قيمته الافتراضية. يُبلّغ
الفحص الخيارات غير الصالحة قبل الوصول إليها أثناء التشغيل؛ ويظل الوصول إلى خيار
غير صالح أثناء التشغيل يثير `ImproperlyConfigured`.

## `rtl_admin.E002`: قيمة غير صالحة في `romanized_fields` { #rtl_admine002-invalid-romanized_fields }

يفحص `check_romanized_fields` كل `ModelAdmin` مسجَّل يستخدم
`RomanizedNameMixin` (أو يعرّف `romanized_fields` أو `romanize_scheme`) ويصدر
خطأ E002 في الحالات الآتية:

- لم تكن قيمة `romanize_scheme` إحدى القيمتَين `"icao"` أو `"simple"`.
- لم تكن `romanized_fields` تسلسلًا من أسماء الحقول (مثل سلسلة نصية مفردة بدلًا
  من صف أو قائمة).
- احتوت على مدخل ليس سلسلة نصية.
- لم يكن اسم الحقل موجودًا في النموذج المسجَّل.
- أشار اسم الحقل إلى علاقة غير مادية (مثل علاقة مفتاح أجنبي عكسية).

صحّح اسم الحقل أو نظام الرومنة في `ModelAdmin`:

```python
from django.contrib import admin

from django_rtl_admin import RomanizedNameMixin


class PersonAdmin(RomanizedNameMixin, admin.ModelAdmin):
    romanized_fields = ("name_ar",)
    romanize_scheme = "icao"
```

راجع [رومنة الأسماء العربية](romanize.md) لمعرفة طريقة استخدام `RomanizedNameMixin`.

## `rtl_admin.E003`: قيمة غير صالحة في `RTL_ADMIN_WEEKEND` { #rtl_admine003-invalid-rtl_admin_weekend }

يقرأ `check_weekend_settings` الإعداد الخام `RTL_ADMIN_WEEKEND` — تعديل
عطلة نهاية الأسبوع لكل دولة الذي تعتمد عليه دوال أيام العمل في
`django_rtl_admin.workweek` — ويصدر خطأ E003 عندما:

- ليس الإعداد كائن ربط من رمز دولة إلى أيام العطلة؛
- أو أن المفتاح ليس إحدى الدول في الجدول المضمّن (`AE` و`BH` و`EG` و`JO`
  و`KW` و`MA` و`OM` و`QA` و`SA`)؛
- أو أن القيمة ليست مجموعة غير خالية من أرقام أيام الأسبوع من `0`
  (الاثنين) إلى `6` (السبت) تُبقي يوم عمل واحدًا على الأقل. فتُرفض السلسلة
  المجردة والمجموعة الفارغة وأي رقم أسبوع خارج النطاق و«عطلة نهاية الأسبوع»
  المكوّنة من الأيام السبعة.

صحّح المدخل أو احذفه:

```python
RTL_ADMIN_WEEKEND = {
    "EG": (5, 6),
}
```

أما وقت التشغيل فيُهمَل المدخل غير الصالح مع تسجيل تحذير، فهذا الفحص وحده
يخبرك بأن الخطأ المطبعي لم يُطبَّق قط. الدول خارج الجدول غير قابلة للتعديل
عن قصد: تتشارك عطلة نهاية الأسبوع الافتراضية الموثَّقة. راجع
[أيام العمل](workweek.md#rtl-admin-weekend) لواجهة الدوال.
## `rtl_admin.E005`: قيمة غير صالحة في `arabic_search_fields` { #arabic-search-field-check }

يعرض الفحص E005 رسالة وتلميحًا خاصّين بكل حالة من الحالات الآتية:

| المشكلة | مثال | التصحيح |
| --- | --- | --- |
| قيمة الإعداد ليست تسلسلًا من المسارات | `arabic_search_fields = "title"` | اكتب `("title",)` للحقل الواحد. |
| أحد عناصر التسلسل ليس سلسلة نصية | `("title", 42)` | احذف العدد أو استبدله بمسار حقل بين علامتي اقتباس. |
| بادئة البحث النصّي الكامل غير مدعومة | `@title` | استخدم `title` للمطابقة في أي موضع، أو `^title` لمطابقة البداية، أو `=title` لمطابقة القيمة كاملةً. |
| اسم الحقل غير موجود | `publisher__nmae` | تحقّق من اسم الحقل في النموذج المرتبط: `publisher__name`. |
| الحقل الأخير ليس نصّيًا | `price` (عدد عشري) أو `publisher` (علاقة) | أنهِ المسار بحقل `CharField` أو `TextField`، كما في `publisher__name`. |
| محاولة عبور حقل لا يمثّل علاقة | `title__name` أو `title__icontains` | توقّف عند `title`؛ تُستخدم `__` لعبور العلاقات، لا لإضافة لواحق الاستعلام. |

راجع [دليل البحث العربي](search.md) لأمثلة على أنواع المطابقة الثلاثة.

## `rtl_admin.E006`: دولة غير صالحة لحقل اللوحة { #rtl_admine006-invalid-plate-country }

تصدر `PlateField.check()` خطأ E006 عندما يعرّف النموذج حقل `PlateField` بقيمة
`country` غير `"SA"` أو `"EG"` (بعد إزالة المسافات وتحويل الأحرف إلى كبيرة).

اضبط `country` على أحد الرمزين المدعومين:

```python
from django.db import models

from django_rtl_admin import PlateField


class Vehicle(models.Model):
    plate = PlateField(country="SA")
```

راجع [لوحات المركبات](plates.md) للاطّلاع على جداول حروف السعودية ومصر وسلوك
الحقل.

## `rtl_admin.E007`: تعريف غير صالح في `BilingualField` { #rtl_admine007-invalid-bilingual-field }

يفحص `check_bilingual_fields` كل نموذج مثبّت يعرّف `BilingualField` ويصدر خطأ
E007 عندما:

- لا تكون قيمة `required` إحدى القيم `"ar"` أو `"en"` أو `None` (تُرفض القيم
  المنطقية والأعداد الصحيحة والسلاسل الفارغة ورموز اللغات الأخرى).
- يتعارض الاسم المنطقي أو أحد العمودين المُضافين (`<name>_ar` و`<name>_en`) مع
  حقل آخر في النموذج نفسه أو في نموذج أب، سواء عُرّف قبل `BilingualField` أو
  بعده.

صحّح وسيط `required` أو أزِل العمود المتعارض:

```python
from django.db import models

from django_rtl_admin import BilingualField


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")
```

راجع [الحقول ثنائية اللغة](bilingual.md) لمعرفة طريقة استخدام `BilingualField`
و`BilingualAdminMixin`.

## `rtl_admin.E008`: مفاتيح غير صالحة في `csv_import_fields` { #csv-import-field-check }

يفحص `check_csv_import_fields` فئات إدارة النماذج المسجَّلة التي تستخدم
`CsvImportAdminMixin`. صحّح اسم الحقل المذكور في رسالة الخطأ، أو احذفه من
الإعداد إذا كان غير قابل للتحرير أو كان المفتاح الأساسي. لا يتحقّق هذا الفحص
من عناوين الأعمدة المقبولة أو عناصر الإدخال في نموذج الاستيراد؛ راجع
[دليل استيراد CSV](imports.md#enable-import) لمعرفة المتطلّبات.

## `rtl_admin.E010`: تفرّد عربي على حقل غير نصي { #rtl_admine010-arabic-uniqueness-on-a-non-text-field }

يفحص `check_arabic_unique` كل نموذج مثبّت ويصدر خطأ E010 عندما:

- يسمّي `ArabicUniqueConstraint` في `Meta.constraints` حقلًا ليس من نوع
  `CharField` أو `TextField` (ولا صنفًا فرعيًا من أيٍّ منهما)؛
- يكون `ArabicUniqueValidator` ضمن `validators` لحقل كهذا.

أما القيد الذي لا وجود لحقله `field_name` فيُترك لفحص Django `models.E012`. وجّه
القيد أو المدقّق إلى حقل نصي:

```python
from django.db import models

from django_rtl_admin import ArabicUniqueConstraint, ArabicUniqueValidator


class Author(models.Model):
    name = models.CharField(max_length=100, validators=[ArabicUniqueValidator()])

    class Meta:
        constraints = [ArabicUniqueConstraint("name", name="author_name_arabic_unique")]
```

راجع [التفرّد مع مراعاة الإملاء العربي](uniqueness.md) لمعرفة المفتاح والمدقّق
والقيد ومزيج لوحة الإدارة.

## `rtl_admin.E012`: قيمة غير صالحة في `sms_fields` { #rtl_admine012-invalid-sms_fields }

يفحص `check_sms_fields` كل `ModelAdmin` مسجَّل يستخدم `SmsAdminMixin`
ويصدر خطأ E012 عندما لا يكون عنصر `sms_fields` سلسلة تسمّي حقلًا ماديًا من
نوع `CharField` أو `TextField` في النموذج، أو عندما يكون `max_segments`
الفعّال (`sms_max_segments` في لوحة الإدارة أو حد `SmsTextField` نفسه) أقل
من 1 أو ليس عددًا صحيحًا.

صحّح اسم الحقل أو الحد في `ModelAdmin`:

```python
from django.contrib import admin

from django_rtl_admin import SmsAdminMixin


class AnnouncementAdmin(SmsAdminMixin, admin.ModelAdmin):
    sms_fields = ("body",)
    sms_max_segments = 3
```

راجع [عدّ مقاطع الرسائل القصيرة](sms.md) لمعرفة العدّاد والمدقّق وإجراء
المعاينة.

## `rtl_admin.E013`: ترتيب أبجدي عربي على حقل غير نصي { #rtl_admine013-arabic-collation-on-a-non-text-field }

يفحص `check_arabic_collation_fields` كل `ModelAdmin` مسجّل ويصدر خطأ E013 عندما:

- لا يكون `arabic_ordering_fields` تسلسلًا من سلاسل أسماء الحقول (مثل سلسلة
  مجردة بدل صف أو قائمة)؛
- لا يكون أحد المداخل سلسلة؛
- يسمّي مسار حقل حقلًا مفقودًا من النموذج أو من نموذج مرتبط؛
- ينتهي مسار حقل إلى حقل ليس من نوع `CharField` أو `TextField` (ولا صنف فرعي
  من أيٍّ منهما)، أو يعبر حقلًا ليس علاقة؛
- يعاني `field_name` لصنف فرعي من `ArabicLetterListFilter` في `list_filter`
  من أي من هذه المشكلات.

وجّه الإعدادين إلى حقول نصية؛ تعبر `__` العلاقات وتدل البادئة `-` على الترتيب
التنازلي:

```python
from django.contrib import admin

from django_rtl_admin import ArabicLetterListFilter, ArabicOrderingAdminMixin


class TitleLetterFilter(ArabicLetterListFilter):
    field_name = "title"


class BookAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
    arabic_ordering_fields = ("title",)
    list_filter = (TitleLetterFilter,)
```

راجع [الترتيب الأبجدي العربي والفهرس الهجائي](collation.md) لمعرفة مفتاح الفرز
والفهرس الهجائي واستراتيجيات الترتيب.

## `rtl_admin.E014`: قيمة غير صالحة في `arabic_name_fields` { #rtl_admine014-invalid-arabic_name_fields }

يجري `check_arabic_name_fields` على كل `ModelAdmin` مسجَّل ويصدر خطأ E014 عن
كل مشكلة يجدها في `arabic_name_fields`، وتُبلَّغ جميعها معًا في تشغيل واحد:

- `arabic_name_fields must be a sequence of field names.` — القيمة ليست صفًّا
  ولا قائمة، مثل سلسلة مفردة `"full_name"`.
- `arabic_name_fields entry {name!r} names a missing field on {label}.` — المدخل
  ليس نصًا، أو يسمّي حقلًا غير موجود في النموذج.
- `arabic_name_fields entry {name!r} is not a text field on {label}.` — يسمّي
  المدخل حقلًا ليس من نوع `CharField` أو `TextField`.

وجّه `arabic_name_fields` إلى الحقول النصية التي تحمل أسماء الأشخاص كاملة:

```python
from django.contrib import admin

from django_rtl_admin import ArabicNameAdminMixin


class ResidentAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
    arabic_name_fields = "full_name"  # a bare string, not ("full_name",)


class ReportAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
    arabic_name_fields = ("age",)  # an IntegerField, not a text field
```

رسائل الثلاثة سلاسل إنجليزية كرسائل فحوصات الإدارة الأخرى؛ لا تُترجم. راجع
[الأسماء الشخصية العربية](names.md#system-check) لمعرفة قواعد التحليل وطرق
العرض وسلوك لوحة الإدارة خلف هذا الإعداد.

## `rtl_admin.E015`: قيمة غير صالحة في `arabic_noun` { #rtl_admine015-invalid-arabic_noun }

يشمل الفحص النماذج المثبّتة ولو لم تُسجَّل في لوحة الإدارة. ضع كائنًا من
`ArabicNoun` على صنف النموذج نفسه، أو احذف السمة للرجوع إلى الأسماء المعروضة.
ولا تصلح `None` ولا السلاسل النصية ولا القواميس قيمًا لهذه السمة.

## `rtl_admin.E016`: قيمة غير صالحة في `reading_time_fields` { #reading-time-field-check }

استخدم مجموعة مرتّبة (`tuple`) أو قائمة بأسماء الحقول الفعلية من نوع
`CharField` أو `TextField` في النموذج. صحّح الاسم أو احذفه إذا كان غير موجود،
أو أشار إلى علاقة عكسية أو خاصية، أو سمّى حقلًا من نوع آخر. راجع
[مدة القراءة](reading-time.md) لمعرفة طريقة تفعيل الميزة في لوحة الإدارة.

## `rtl_admin.E019`: خيارات غير صالحة لتصدير XLSX { #xlsx-export-check }

يفحص هذا الفحص كل `ModelAdmin` مسجَّل في موقع إدارة. ويقرأ سمات `xlsx_export_*`
سواء استخدم صنف الإدارة المزيج `XlsxExportAdminMixin` أو أدرج `export_as_xlsx`
بنفسه، ويصدر خطأً واحدًا لكل مشكلة:

- `xlsx_export_fields` ليست `None` ولا تسلسلًا، أو أحد عناصرها ليس دالة عرض
  قابلة للاستدعاء ولا اسم حقل في النموذج، ولا مسارًا إلى حقل مرتبط بصيغة
  `field__subfield`، ولا سمة في النموذج أو في صنف الإدارة.
- `xlsx_export_max_rows` ليست عددًا صحيحًا من 1 إلى 1,048,575. تتسع الورقة
  لـ1,048,576 صفًا، ويشغل صف العناوين أولها.
- `xlsx_export_header` ليست `"verbose"` ولا `"name"`، أو `xlsx_export_digits`
  ليست `"latn"` ولا `"native"`.

```python
class BookAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
    xlsx_export_fields = ("title", "isbm")  # no field or attribute named "isbm"
    xlsx_export_max_rows = 2_000_000  # more rows than a sheet holds
```

يُتتبَّع المسار إلى الحقل المرتبط عبر المفاتيح الأجنبية الأمامية وحقول واحد لواحد،
فيُبلَّغ عن `category__nam` إذا لم يكن في `Category` حقل اسمه `nam`. واسم الاستعلام
لعلاقة عكسية، مثل `chapter`، ليس سمة في النموذج فيُبلَّغ عنه أيضًا. الرسائل
سلاسل إنجليزية ولا تُترجم. راجع [تصدير XLSX](xlsx-export.md#options) لمعرفة
الخيارات.

## `rtl_admin.W001`: ترتيب التطبيقات { #rtl_adminw001-app-order }

يستخدم الفحص `django.apps.apps.get_app_configs()` ويقرأ `name` لكل إعداد تطبيق
بحسب ترتيب السجل. إذا وُجد كل من `django_rtl_admin` و`django.contrib.admin`،
فيجب أن يظهر الأول قبله. إذا غاب أحدهما، فلا يصدر هذا الفحص شيئًا.

أدرج التطبيق قبل تطبيق الإدارة المرفق مع Django في قائمة تطبيقاتك الحالية،
مع الاحتفاظ بتطبيقات المشروع الأخرى واعتمادياته. يوضح هذا المقطع الترتيب:

```python
INSTALLED_APPS = [
    "django_rtl_admin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
```

يتبع البحث عن قوالب التطبيقات هذا الترتيب، لتتمكن الحزمة من تقديم قالب يحلّ محل
`admin/base_site.html`. يُتعرَّف على كل من المسارات المعتادة مثل
`django_rtl_admin.apps.RTLAdminConfig` والفئات الفرعية المخصصة مثل
`myproject.apps.MyAdminConfig` من خلال `name` المسجَّل لها
(مثل `django.contrib.admin`)، لا من خلال مسار استيرادها.

لا تثبت نتيجة W001 الخالية من التحذيرات أن القالب المستخدم فعليًا يأتي من الحزمة:
قد تظل قوالب مستوى المشروع ومحمّلات القوالب المخصصة ذات أولوية. إذا كنت تحتفظ بقالب
بديل، فليَرث `django_rtl_admin/base_site.html` كما هو موضح في
[التثبيت](installation.md).

## `rtl_admin.W002`: إعدادات غير معروفة { #rtl_adminw002-unknown-settings }

يقارن الفحص مفاتيح `RTL_ADMIN` بالقيم الافتراضية المدعومة. يسرد تحذير واحد جميع
المفاتيح غير المعروفة بترتيب مفروز، ويسرد تلميحه المفاتيح المدعومة.
تُتجاهل المفاتيح غير المعروفة، لذا لا يعطّل الخطأ الإملائي ميزةً ولا يضبط إعداداتها.

على سبيل المثال، استخدم `ENABLE_CSS`، لا `ENABEL_CSS`:

```python
RTL_ADMIN = {
    "ENABLE_CSS": False,
}
```

راجع [الإعدادات](configuration.md) للاطلاع على الإعدادات المدعومة
جميعها. يفحص W002 أسماء المفاتيح فقط؛ ويُبلّغ E001 الخيارات غير الصالحة،
ويُبلّغ W005 مشكلات الأنواع المذكورة أدناه.

## `rtl_admin.W003`: غياب نقطة نهاية اللغة { #rtl_adminw003-missing-language-endpoint }

عندما تكون `LANGUAGE_SWITCHER` ذات قيمة تُقيَّم منطقيًا إلى صحيح، يستدعي الفحص
`reverse("set_language")`. ينتج W003 عن أي استثناء عادي من ذلك الاستدعاء،
بما في ذلك غياب مسار أو وجود خطأ آخر في URLconf. يجب أن يكون الاسم متاحًا دون نطاق أسماء.

أضف نقطة نهاية اللغة في Django إلى URLconf الرئيسي إلى جانب مساراتك الأخرى:

```python
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
]
```

إذا كان المسار موجودًا بالفعل، فابحث عن خطأ URLconf أو توليد العنوان الكامن وراءه.
إذا لم تكن تتيح تبديل اللغة، فاضبط `RTL_ADMIN["LANGUAGE_SWITCHER"] = False`.

يخفي وسم تضمين المبدّل النموذج عند `NoReverseMatch` فقط. يلتقط الفحص استثناءات
أكثر، لذا لا يُخفى أثناء العرض كل خطأ في URLconf يسبب W003.
لا يثبت مجرد توفير مسار باسم معيّن أن دالة العرض البديلة المخصصة تنفّذ سلوك
ملف تعريف الارتباط الخاص باللغة في Django.

## `rtl_admin.W004`: غياب البرمجية الوسيطة للإعدادات المحلية { #rtl_adminw004-missing-locale-middleware }

عندما تكون `LANGUAGE_SWITCHER` ذات قيمة تُقيَّم منطقيًا إلى صحيح، يجب أن تكون
السلسلة النصية الدقيقة `django.middleware.locale.LocaleMiddleware` موجودةً في
`MIDDLEWARE`. وإلا يحذّر الفحص من أن اللغة المختارة لن تبقى ساريةً.

أضفها بعد `SessionMiddleware` وقبل `CommonMiddleware`، مع الاحتفاظ ببقية
البرمجيات الوسيطة لديك. هذا ترتيب قياسي:

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
```

يتحقق W004 من الوجود، ويتحقق W007 أدناه من الترتيب. لا يُتعرَّف على فئة فرعية
مخصصة متوافقة تحت مسار استيراد مختلف. لا يخفي غياب البرمجية الوسيطة نموذج
المبدّل؛ فهي متطلب مستقل أثناء التشغيل. اتبع [البدء السريع](quick-start.md)
لإعداد اختيار اللغة كاملًا.

## `rtl_admin.W005`: أنواع إعدادات غير صالحة { #rtl_adminw005-invalid-setting-types }

يصدر `check_settings_types` تحذير W005 مستقلًا لكل نوع غير صالح يكتشفه:

| الإعداد | متطلب النوع |
| --- | --- |
| `RTL_ADMIN` | كائن من نوع `collections.abc.Mapping` (مثل `dict` أو `types.MappingProxyType`)، أو `None` لاستخدام القيم الافتراضية. |
| `EXTRA_RTL_LANGUAGES` | يجب ألا يكون سلسلة نصية مفردة؛ استخدم مجموعةً من رموز اللغات بدلًا منها. |
| `FONT_STACK` | `None`، أو سلسلة نصية، أو تسلسل من السلاسل النصية مثل قائمة أو صف. |
| `LANGUAGE_SWITCHER_LANGUAGES` | `None` أو تسلسل من رموز اللغات أو أزواج `(code, label)`. |
| `CURRENCY` | سلسلة من ثلاثة أحرف ASCII. |
| `FIRST_DAY_OF_WEEK` | `None` أو عدد صحيح من `0` (الأحد) إلى `6` (السبت)، لا قيمة منطقية. |
| `WEEKEND_DAYS` | `None` أو مجموعة من الأعداد الصحيحة من `0` (الأحد) إلى `6` (السبت)، لا سلسلة نصية أو قاموسًا أو عناصر منطقية. |
| `ENABLE_CSS`, `ISOLATE_CHANGELIST`, `ISOLATE_READONLY_FIELDS`, `ISOLATE_TABLE_CELLS`, `PLAINTEXT_FORM_FIELDS`, `NORMALIZE_INPUT_DIGITS`, `USE_BABEL`, `LANGUAGE_SWITCHER` | قيمة `bool` حقيقية (`True` أو `False`)، لا بديلًا يُقيَّم منطقيًا إلى صحيح أو خطأ. |

على سبيل المثال، استخدم `False`، لا `"false"` أو `0`، لمفتاح تفعيل.
يؤدي حذف `RTL_ADMIN` أو ضبطه على `None` إلى استخدام القيم الافتراضية.
تُفحص قيم كائن الربط كالمعتاد، بما في ذلك المفاتيح غير المعروفة والخيارات غير
الصالحة وإعداد مبدّل اللغة. يستهدف تشخيص `EXTRA_RTL_LANGUAGES` السلاسل النصية
المفردة، لا صحة رموز اللغات. لا تمثّل فحوصات الأنواع هذه تحققًا شاملًا من جميع
محتويات الإعدادات.

## `rtl_admin.W006`: لغة RTL إضافية غائبة عن `LANGUAGES_BIDI` { #rtl_adminw006-extra-rtl-language-missing-from-languages_bidi }

يصدر `check_extra_rtl_languages_bidi` تحذير W006 عندما يغيب رمز من
`RTL_ADMIN["EXTRA_RTL_LANGUAGES"]` عن `settings.LANGUAGES_BIDI` في Django.
يضبط Django قيمة `<html dir>` انطلاقًا من ذلك الإعداد، باستخدام الرمز الأساسي
للغة كما تفعل `get_language_bidi()`. دون المدخل المقابل، يعرض Django مستندًا
باتجاه LTR بينما تضيف الحزمة `rtl-admin--rtl` إلى عنصر body، فلا يُحمَّل
`admin/css/rtl.css` المرفق مع Django ويختلف الاتجاهان.

يقارن الفحص الرموز الأساسية بالطريقة نفسها: يكفي وجود `"ps"` في `LANGUAGES_BIDI`
لرمز إضافي هو `ps-AF`. يتجاوز الفحص القيمة التي تكون سلسلة نصية مفردة، إذ يُبلّغ
عنها W005 بالفعل، ولا يفعل شيئًا عند حذف `EXTRA_RTL_LANGUAGES` أو تركه فارغًا.
تقرأ دوال الاتجاه المساعدة في الحزمة أيضًا `LANGUAGES_BIDI` — وتتجاهل علامة
`bidi` الخاصة بكل لغة في `LANG_INFO` — لذا يظل الرمز المعلَّم بأنه ثنائي الاتجاه
هناك فقط بحاجة إلى هذا المدخل. وحّد الإعدادين عند اعتماد لغة جديدة:

```python
from django.conf.global_settings import LANGUAGES_BIDI

LANGUAGES = [..., ("ps", "Pashto")]
LANGUAGES_BIDI = [*LANGUAGES_BIDI, "ps"]
RTL_ADMIN = {"EXTRA_RTL_LANGUAGES": ("ps",)}
```

تكفي إضافة الرمز إلى `LANGUAGES_BIDI` وحده لدوال الاتجاه المساعدة في الحزمة.
يُستخدم `EXTRA_RTL_LANGUAGES` للإعدادات المحلية التي لا يعرفها Django بعد؛
أدرج كل رمز أيضًا في `LANGUAGES_BIDI` عندما ينبغي أن يكون اتجاه المستند RTL كذلك.
هذا الاقتران هو الحالة المعتادة، ويفرضه W006.

## `rtl_admin.W007`: ترتيب البرمجية الوسيطة للإعدادات المحلية { #rtl_adminw007-locale-middleware-order }

ضع `LocaleMiddleware` بعد `SessionMiddleware` لتتمكن من قراءة الجلسة التي تهيّئها،
وقبل `CommonMiddleware` لأن عمليات إعادة التوجيه فيها تعتمد على اللغة النشطة.
إذا غابت `SessionMiddleware` أو `CommonMiddleware`، يتجاوز W007 المقارنة
الخاصة بالبرمجية الغائبة فقط.

## `rtl_admin.W008`: رموز لغات المبدّل الغائبة عن `LANGUAGES` { #rtl_adminw008-switcher-languages-missing-from-languages }

أضف الرموز المذكورة إلى `settings.LANGUAGES` أو أزلها من `LANGUAGE_SWITCHER_LANGUAGES`.
يقارن W008 الرمز الكامل أو رمز اللغة الأساسي دون اعتبار حالة الأحرف. يتجاوز الفحص
القيمة `None` لأن المبدّل يستخدم `settings.LANGUAGES` مباشرةً، ويتجاوز أيضًا
القيم غير الصالحة التي يبلغ عنها W005.

مثال على ضبط القائمتين بالرموز نفسها:

```python
LANGUAGES = [("en", "English"), ("ar", "Arabic")]
RTL_ADMIN = {"LANGUAGE_SWITCHER_LANGUAGES": ["en", "ar"]}
```

## تعطيل فحوصات المبدّل { #disabling-the-switcher-checks }

إذا لم تكن تريد المبدّل، فعطّل ميزته بدلًا من الاكتفاء بإخفاء التحذيرات:

```python
RTL_ADMIN = {
    "LANGUAGE_SWITCHER": False,
}
```

يتجاوز هذا W003 وW004 وW007 وW008 ويمنع ظهور النموذج وسكربته. تظل E001 وE002 وE003 وE004 وE005 وE006 وE007 وE008 وE009 وE010 وE012 وW001 وW002
وW005 وW006 تعمل. يمكن أن يحدث W003 وW004 معًا، ويظلان يعملان حتى عند ضبط لغة
واحدة فقط، رغم أن النموذج يختفي في تلك الحالة.

## ما لا تضمنه نتيجة خالية من المشكلات { #what-a-clean-result-does-not-guarantee }

لا تتحقق الفحوصات من `USE_I18N`، أو سياق القالب الخاص بالطلب وCSRF، أو تقديم الملفات الثابتة، أو توفر Babel، أو وراثة القوالب الفعلية.
تغطي الفحوصات إعدادات الحقول المذكورة أعلاه، ومنها الرومنة والبحث العربي واستيراد CSV،
لا جميع خصائص المزائج.
استخدم [وسوم القوالب ومرشحاتها](template-tags.md) لمعرفة متطلبات العرض،
و[مزيج لوحة الإدارة](admin-mixin.md) لمعرفة عزل الأعمدة وخيارات تعطيله.
