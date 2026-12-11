# django-rtl-admin

[English README](README.md) · [التوثيق بالعربية](https://marwanmaher0.github.io/django-rtl-admin/ar/)

حزمة تجعل لوحة إدارة Django ثنائية اللغة: تخطيط من اليمين إلى اليسار، وعزل
النصوص المختلطة الاتجاه، وتنسيق الأرقام والتواريخ، ومبدّل للغة.

```sh
pip install django-rtl-admin
```

أضف `django_rtl_admin` قبل `django.contrib.admin` في `INSTALLED_APPS`، ثم اتبع
[دليل البدء السريع](https://marwanmaher0.github.io/django-rtl-admin/ar/quick-start/).

## البحث العربي في حقول محددة

| الأداة | الاستخدام |
| --- | --- |
| `ArabicSearchMixin` | في `arabic_search_fields`، يبحث `title` في أي موضع (`icontains`)، ويطابق `^author` بداية الاسم (`istartswith`)، ويطابق `=publisher__name` اسم الناشر كاملًا (`iexact`)، بعد تطبيع النص في الحالات الثلاث. |
| `normalize_arabic` | وحّد كتابة عبارة البحث في Python؛ مثلًا يتحوّل `مَكْتَبَة ١٢` إلى `مكتبه 12` دون تغيير العنوان الأصلي. |
| `arabic_search_expression` | طبّق قواعد التطبيع الافتراضية على عمود نصي في استعلام Django أو في فهرس على تعبير. |

ضع `ArabicSearchMixin` قبل `admin.ModelAdmin`. مثلًا، مع `^author` يجد البحث عن
`احمد` اسم `أحمد شوقي`، لا `محمد أحمد`. ويمكن إضافة حقول `search_fields` المعتادة
أو الاكتفاء بالحقول العربية. يُبلّغ فحص النظام `rtl_admin.E005` عن الإعداد غير
الصالح، مثل بادئة `@` أو لاحقة استعلام أو مسار لا ينتهي بحقل نصّي.
راجع [دليل البحث العربي](https://marwanmaher0.github.io/django-rtl-admin/ar/search/) لفهرسة البحث الجزئي في PostgreSQL أو تخزين مفتاح البحث في عمود مستقل.

## البحث بتخطيط لوحة المفاتيح الآخر

إذا نسي القارئ تبديل لوحة المفاتيح وكتب `lvpfh` وهو يقصد `مرحبا`، يمكن البحث
بالعبارتين معًا. أضف `WrongLayoutSearchMixin` أولًا في فئة الإدارة التي تحدّد
حقول البحث. أما `BidiSafeAdminMixin` فاختياري.

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, WrongLayoutSearchMixin

from .models import Book


@admin.register(Book)
class BookAdmin(WrongLayoutSearchMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    search_fields = ("title_ar", "title_en", "isbn")
```

يبقى ما كتبه القارئ في مربع البحث. يجرّب المزيج التخطيط الآخر إذا لم يجد البحث
الأصلي أي نتائج أو بدت العبارة مكتوبة بالتخطيط الخطأ. ولتحويل النص خارج لوحة
الإدارة، تعيد `swap_layout("lvpfh")` كلمة `مرحبا`، وتعيد `swap_layout("سنع-42")`
رمز الصنف `sku-42`. راجع [مرجع تخطيطات لوحة المفاتيح](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#keyboard-layouts)
لخيارات التخطيط وقواعد البحث بالعبارة البديلة.

## توليد معرّف الرابط من عنوان عربي أو فارسي

لإصلاح معرّفات الروابط الفارغة في نموذج الإضافة، استخدم `BidiSafeAdminMixin`
قبل `admin.ModelAdmin` واضبط `prepopulated_fields = {"slug": ("title",)}`.
يولّد المزيج المعاينة عند الكتابة ويملأ `SlugField` الفارغ قبل التحقق من النموذج
حتى عند تعطيل JavaScript. يعمل أيضًا مع الصفوف الجديدة في النماذج المضمّنة
التي تستخدم المزيج. لا يغيّر معرّفًا غير فارغ ولا يضمن تفرّد المعرّفات.

```python
from django_rtl_admin import arabic_slugify

assert arabic_slugify("مُقَدِّمَة ١٢") == "mqdmh-12"
assert arabic_slugify("مُقَدِّمَة ١٢", allow_unicode=True) == "مقدمة-12"
assert arabic_slugify("پژوهش ۱۴۰۳") == "pzhwhsh-1403"
```

الميزة مفعّلة افتراضيًا. لتعطيلها على مستوى المشروع، استخدم
`RTL_ADMIN["TRANSLITERATE_SLUGS"] = False`، أو اضبط
`bidi_transliterate_slugs = False` في فئة إدارة أو نموذج مضمّن بعينه.
انظر [مرجع المزيج](https://marwanmaher0.github.io/django-rtl-admin/ar/admin-mixin/#arabic-slug-prepopulation)
و[جدول النقحرة وقواعد تحديد الطول](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#arabic-slugify).

## اختيار طريقة توليد معرّف الرابط

| المطلوب | الطريقة |
| --- | --- |
| توليد معرّف بحروف Unicode أو بحروف لاتينية دون نموذج بيانات | استورد `arabic_slugify` من `django_rtl_admin.slugs`. |
| ملء معرّف الرابط الفارغ عند حفظ السجل | عرّف `slug = ArabicSlugField(populate_from="title", unique=True)`؛ واستخدم `unique_with` بدلًا من `unique=True` إذا أردت التفرّد ضمن فئة أو موقع فقط. |
| الاحتفاظ بالنقحرة الثابتة المستخدمة مع `SlugField` العادي | استمر في استيراد `arabic_slugify` من `django_rtl_admin`. |

راجع [معرّفات الروابط العربية](https://marwanmaher0.github.io/django-rtl-admin/ar/slugs/)
للأمثلة وقيود التفرّد ضمن نطاق معيّن ومعاينة المعرّفات في لوحة الإدارة.

## تصفية عناوين الكتب بحسب الحرف الأول

استورد `arabic_initial_filter` من `django_rtl_admin` واضبط
`list_filter = (arabic_initial_filter("title_ar"),)` في فئة `ModelAdmin`.
عند اختيار `ا` تظهر معًا العناوين التي تبدأ بـ`أ` أو `إ` أو `آ`، ولا يحتاج
المرشّح إلى مزيج. راجع [التصفية بحسب الحرف الأول](https://marwanmaher0.github.io/django-rtl-admin/ar/admin-mixin/#filter-by-arabic-initial)
لمعرفة خيارات الشريط الجانبي، و[مرجع `ArabicInitialListFilter`](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#arabic-initial-list-filter)
لتعريف فئة فرعية وضبط خياراتها.

## تصفّح الأسماء العربية بحسب الحرف، بترتيب معجمي

تضيف وحدة `django_rtl_admin.collation` فهرسًا هجائيًا كاملًا وفرزًا معجميًا
لقائمة التغيير. يسرد `ArabicLetterListFilter` الأبجدية العربية كلها (مع الحروف
الفارسية) ومجموعة لاتينية ومجموعة «أخرى»، ومع كلٍّ عددها؛ واختيار حرف يصفّي في
قاعدة البيانات عبر `istartswith` على الصور المطوية، دون SQL خام. ويرتّب
`ArabicOrderingAdminMixin` قائمة التغيير بحسب `arabic_sort_key` من
`django_rtl_admin.collation`: تُطوى صور الهمزة على الألف مع كسر تعادل حتمي،
والتاء المربوطة على الهاء، والألف المقصورة على الياء، ويُهمَل التشكيل والتطويل،
وتأتي الحروف الفارسية والأردية بعد حروفها الأساسية، وتُفرز اللاتينية بعد
العربية.

```python
from django.contrib import admin

from django_rtl_admin import ArabicLetterListFilter, ArabicOrderingAdminMixin


class TitleLetterFilter(ArabicLetterListFilter):
    field_name = "title_ar"


class BookAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
    arabic_ordering_fields = ("title_ar",)
    list_display = ("title_ar", "isbn")
    list_filter = (TitleLetterFilter,)
```

يرتّب PostgreSQL ذو الترتيب `ar-x-icu` (المكتشف وقت التشغيل) في SQL؛ وتفرز
الخوادم الأخرى في Python حتى `ARABIC_ORDERING_ROW_LIMIT` (2000) صف، وفوق الحد
يبقى الترتيب الافتراضي مع تحذير واحد في لوحة الإدارة. وتفهرس
`first_letter(text, skip_article=True)` كلمة `الكتاب` تحت `ك`. ويرفض فحص
النظام `rtl_admin.E013` الحقول المفقودة أو غير النصية. راجع
[الترتيب الأبجدي العربي والفهرس الهجائي](https://marwanmaher0.github.io/django-rtl-admin/ar/collation/)
و[مرجع Python](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#arabic-collation).

## كتابة إجمالي الفواتير والإيصالات بالحروف العربية

```django
{% load rtl_admin %}
<p lang="ar" dir="rtl">{{ invoice.total|amount_in_words:"SAR" }}</p>
```

إذا كان الإجمالي `2.05` فالناتج «ريالان اثنان وخمس هللات فقط».
استخدم `EGP` للجنيه المصري، أو اختر عملة أخرى من العملات المدعومة. في Python
استخدم `amount_to_arabic_words()` للمبالغ و`number_to_arabic_words()` للأعداد
الصحيحة والترتيبية. يشرح [مرجع الكتابة بالحروف](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#arabic-words)
قواعد التقريب وتخصيص العملات وإدخال الأرقام العربية الهندية والفارسية.

## اقتطاع العناوين العربية دون إتلافها

قد يفصل `truncatechars` و`truncatewords` الحرف عن حركاته، أو يقطعان اللام ألف
أو تسلسل الإيموجي من منتصفه، أو يُسقطان محرف `PDI` الذي يغلق العزل، أو يرسمان
علامة الحذف عند بداية العنوان العربي لا عند نهايته. تعدّ `truncate_text()`
العناقيد الكتابية أو الكلمات، وتُبقي محارف التحكم في الاتجاه متوازنة، وتحيط
النص المقتطع بـ`FSI`…`PDI` لتتبع علامة الحذف اتجاه النص. ويُعاد النص الذي لا
يتجاوز الطول المطلوب كما هو.

```python
from django.contrib import admin

from django_rtl_admin import truncate_text, truncated_display
from django_rtl_admin.bidi import FSI, PDI

title = "مُقَدِّمَة ابن خلدون"
assert truncate_text(title, 6) == FSI + "مُقَدِّمَة…" + PDI
assert truncate_text(title, 2, unit="words") == FSI + "مُقَدِّمَة ابن…" + PDI
assert truncate_text(title, 40) == title


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = (truncated_display("title_ar", 40), "isbn")
```

تعيد `truncated_display(field_name, length)` كائنًا قابلًا للاستدعاء يوضع في
`list_display`، ويبقى العمود قابلًا للفرز (`admin_order_field`) ومعنونًا
(`short_description`)؛ مرّر `description=` لاستخدام `verbose_name` مترجم.
واستخدم في القوالب `{{ book.title_ar|bidi_truncatechars:30 }}`
و`{{ book.summary_ar|bidi_truncatewords:12 }}`، وهما يهرّبان النص بعد قطعه.
تُحدَّد العناقيد الكتابية بالحزمة الاختيارية `regex` إن كانت مثبتة
(`pip install "django-rtl-admin[graphemes]"`)، وبآلية بديلة مدمجة إن لم تكن.
راجع [مرجع الاقتطاع](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#bidi-safe-truncation).

## التواريخ الهجرية بتقويم أم القرى

تحتاج مواقع الإدارة في السعودية والخليج إلى تقويم أم القرى، وهو تقويم لا توفّره
Babel. تتضمن الحزمة جدولًا مضمّنًا للسنوات 1343–1500 هـ (من 1924-08-01 إلى
2077-11-16 م)، لذلك لا يحتاج التحويل إلى أي اعتماد إضافي وقت التشغيل:

```python
from datetime import date

from django_rtl_admin import format_hijri_date, from_hijri, to_hijri

hijri = to_hijri(date(2024, 3, 11))
assert (hijri.year, hijri.month, hijri.day) == (1445, 9, 1)
assert from_hijri(1445, 9, 1) == date(2024, 3, 11)
assert format_hijri_date(date(2024, 3, 11), language="ar-eg") == "١ رمضان ١٤٤٥ هـ"
assert format_hijri_date(date(2024, 3, 11), language="en", suffix=False) == "1 Ramadan 1445"
```

تعيد `to_hijri()` فئة `HijriDate` المجمّدة (`year` و`month` و`day`
و`month_length`)، وتقبل التواريخ المجرّدة أو قيم `datetime`؛ وتُحوّل القيم
الواعية بالمنطقة الزمنية إلى المنطقة النشطة عند ضبط `USE_TZ=True`. وترفع
التواريخ خارج النطاق `ValueError`. وتعرض `format_hijri_date()` أسماء الأشهر
العربية الكاملة لـ`ar`، والفارسية لـ`fa`، والأردية لـ`ur`، وبالنقحرة
الإنجليزية لغيرها. وتقبل `long` أو `medium` أو `short`، وتتبع الأرقام
`NUMERALS` ونظام ترقيم اللغة، وتضيف لاحقة العصر الهجري ما لم تُضبط
`suffix=False`. واستخدم في القوالب `{{ book.published_on|hijri_date }}` أو
`{{ book.published_on|hijri_date:"short" }}`.

## إدخال التواريخ الهجرية في لوحة الإدارة

أبقِ حقل تاريخ النشر `published_on` من النوع `models.DateField`. لإتاحة تحرير
التواريخ بتقويم أم القرى في صفحة إدارة الكتب، مرّر الدالة إلى `form_class`.
تستبدل الدالة أيضًا أداة التاريخ الميلادي الافتراضية، بخلاف تمرير فئة الحقل وحدها:

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import hijri_date_formfield

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    formfield_overrides = {models.DateField: {"form_class": hijri_date_formfield}}
```

عند إدخال `١٤٤٥/٠٩/٠١` (أول رمضان ١٤٤٥ هـ)، يُحفظ التاريخ الميلادي `2024-03-11`،
ويظهر بالتقويم الهجري عند فتح النموذج مجددًا. لا تتغيّر صفحات إدارة النماذج
الأخرى. وفي نموذج إدخال عادي في Django، يكفي تعريف `published_on = HijriDateField()`.
وخارج النماذج، تقبل `parse_hijri_date()` النصّ نفسه بدءًا بالسنة، سواء كُتب
بالأرقام اللاتينية أم العربية الهندية أم الفارسية. راجع
[مرجع حقول التاريخ الهجري](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#hijri-date-forms)
لصيغ الإدخال وقواعد التحقق وطريقة تخصيص حقل واحد دون غيره.

## تصفية قائمة السجلات بالشهر أو السنة الهجرية

لا يعرف مرشّح التاريخ في Django ولا `date_hierarchy` إلا الفترات الميلادية.
لتصفّح حقل `DateField` أو `DateTimeField` بفترات تقويم أم القرى، أضف
`HijriDateListFilter` إلى `list_filter`:

```python
from django.contrib import admin

from django_rtl_admin import HijriDateListFilter, hijri_date_filter

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_filter = [
        ("published_on", HijriDateListFilter),
        hijri_date_filter("created_at", title="Added", years=10),
    ]
```

يعرض الشريط الجانبي الخيارات: أي تاريخ، اليوم، الشهر الهجري الحالي، الشهر الهجري
الماضي، السنة الهجرية الحالية، ثم أحدث السنوات الهجرية التي فيها صفوف (خمس سنوات
افتراضيًا). وعند اختيار سنة تظهر شهورها الاثنا عشر، مثل `رمضان ١٤٤٥` بالعربية
أو `Ramadan 1445` بالإنجليزية. تعيد `hijri_date_filter()` الزوج
`(field, filter class)` بعنوان `title` خاص في الشريط الجانبي وحدّ `years` لعدد
السنوات، فيوضع ناتجها في القائمة كما هو.

يتحوّل كل خيار إلى نطاق ميلادي، مثل `published_on >= 2024-03-11`
و`published_on < 2024-04-10` لرمضان ١٤٤٥؛ فتبقى القيم المخزّنة ميلادية، وتستطيع
قاعدة البيانات استخدام فهرس العمود. ويُقارَن حقل `DateTimeField` بمنتصف الليل في
المنطقة الزمنية الحالية عند ضبط `USE_TZ=True`.

يحمل الرابط معاملين: `published_on__hijri_year` و`published_on__hijri_month`.
يضع خيار السنة أو الشهر أرقامه فيهما، فيدلّ رابطه على الفترة نفسها دائمًا. أما
الخيارات الأربعة التي تعتمد على تاريخ اليوم فتضع في معامل السنة كلمة محجوزة
(`today` أو `this-month` أو `last-month` أو `this-year`) يتحدّد معناها في كل
طلب: فرابط «الشهر الهجري الحالي» المحفوظ في المفضّلة يعرض الشهر الجاري دائمًا.
وتُهمَل كل قيمة أخرى. راجع
[مرجع مرشّح التاريخ الهجري](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#hijri-date-list-filter)
للتسميات ومعاملات الرابط والمناطق الزمنية.

## الإعدادات

تُضبط الحزمة عبر القاموس `RTL_ADMIN` في إعدادات Django، ويمكن تعطيل كل ميزة على حدة. راجع [مرجع الإعدادات الكامل](https://marwanmaher0.github.io/django-rtl-admin/ar/configuration/) لجميع الخيارات.

| المفتاح | القيمة الافتراضية | التأثير |
| --- | --- | --- |
| `ENABLE_CSS` | `True` | ربط ورقة الأنماط الداعمة للاتجاهين داخل وسم `<head>` في لوحة الإدارة. |
| `PRINT_STYLES` | `True` | ربط ورقة أنماط الطباعة (`django_rtl_admin/css/print.css`) بالسمة `media="print"` بعد ورقة الأنماط الرئيسة لطباعة نظيفة بالاتجاهين RTL وLTR. يجب أن تكون القيمة منطقية. |
| `TRANSLITERATE_SLUGS` | `True` | ملء معرّفات الروابط الفارغة تلقائيًا من النص العربي أو الفارسي في نماذج الإضافة والصفوف المضمّنة الجديدة. يجب أن تكون القيمة منطقية. |
| `FIRST_DAY_OF_WEEK` | `None` | أول عمود لأيام الأسبوع في تقويم أداة التاريخ بلوحة الإدارة (`0` = الأحد .. `6` = السبت)؛ وتتبع `None` تنسيقات اللغة النشطة والقيم المضمّنة. |
| `WEEKEND_DAYS` | `None` | قائمة أرقام أيام الأسبوع (`0` = الأحد .. `6` = السبت) المظلّلة كعطلة نهاية أسبوع بالفئة `.rtl-admin-weekend`؛ وتستخدم `None` جدول اللغات المضمّن. |
| `LANGUAGE_SWITCHER` | `True` | عرض مبدّل اللغة في ترويسة لوحة الإدارة وصفحة تسجيل الدخول. |

## تصدير قائمة السجلات إلى CSV يفتحه Excel بشكل صحيح

`export_as_csv` إجراء إدارة يعمل مع أي `ModelAdmin`، ولا يتطلب المزيج. يصدّر
الصفوف المحددة بترتيب `list_display` إلى ملف UTF-8 مع بادئة BOM، ويزيل محارف
التحكم في الاتجاهين، ويحوّل الأرقام العربية-الهندية والفارسية إلى ASCII،
ويكتب التواريخ بصيغة ISO 8601 في المنطقة الزمنية الحالية، ويُضيف فاصلة عليا
بادئة إلى الخلايا التي تبدأ كصيغ جدولية، ويبث الصفوف فلا تُحمَّل التصديرات
الكبيرة إلى الذاكرة دفعة واحدة:

```python
from django.contrib import admin

from django_rtl_admin import export_as_csv, make_csv_export_action


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title_ar", "isbn", "price")
    actions = (export_as_csv,)
```

استخدم `make_csv_export_action(fields=None, *, filename=None, digits="latn",
header="verbose", bom=True, delimiter=",")` لتخصيص الأعمدة أو اسم الملف
(تُرمَّز الأسماء العربية وفق RFC 6266) أو الأرقام المحلية أو رؤوس الأعمدة
أو الفاصل. صلاحية العرض مطلوبة. انظر
[تصدير CSV](https://marwanmaher0.github.io/django-rtl-admin/ar/admin-mixin/#csv-export).

## تصدير قائمة السجلات إلى مصنّف Excel من اليمين إلى اليسار

يفتح Excel ملف CSV من اليسار إلى اليمين ويخمّن نوع كل خلية. أما `export_as_xlsx`
فيكتب مصنّف `.xlsx` حقيقيًا بالاعتماد على المكتبة القياسية وحدها:

```python
from django.contrib import admin

from django_rtl_admin import XlsxExportAdminMixin


@admin.register(Book)
class BookAdmin(XlsxExportAdminMixin, admin.ModelAdmin):
    list_display = ("title_ar", "isbn")
    xlsx_export_fields = ("title_ar", "isbn", "published_on", "price")
```

| الأداة | الاستخدام |
| --- | --- |
| `export_as_xlsx` | تصدير الصفوف المحددة من أي `ModelAdmin` بإضافة `actions = (export_as_xlsx,)`. تكون الورقة من اليمين إلى اليسار في اللغات التي تُكتب كذلك، وصف العناوين مثبّت وقابل للتصفية. صلاحية العرض مطلوبة. |
| `XlsxExportAdminMixin` | إضافة الإجراء تلقائيًا واختيار الأعمدة عبر `xlsx_export_fields`. ويبلّغ فحص النظام `rtl_admin.E019` عن عمود غير موجود وعن حد للصفوف لا تتسع له الورقة. |
| `make_xlsx_export_action(fields=None, *, filename=None, header="verbose", digits="latn", rtl=None, max_rows=50000)` | بناء إجراء له أعمدته أو اسم ملفه أو اتجاه ورقته أو حد صفوفه. وإذا حُدّد أكثر من `max_rows` صفًا ظهرت رسالة خطأ في لوحة الإدارة ولم يُرسل أي ملف. |
| `build_xlsx(rows, *, headers, sheet_name="Sheet1", rtl=True)` | الحصول على بايتات المصنّف في Python خارج لوحة الإدارة. |

الأرقام والتواريخ والأوقات خلايا رقمية حقيقية، والأعداد التي تزيد خاناتها
المعنوية على 15 تبقى نصًا فلا تضيع أي خانة، ولا يُنفَّذ النص صيغةً أبدًا. راجع
[تصدير XLSX](https://marwanmaher0.github.io/django-rtl-admin/ar/xlsx-export/).

## استيراد ملفات CSV العربية

| الأداة | الاستخدام |
| --- | --- |
| `CsvImportAdminMixin` | أضف رفع ملفات CSV إلى `ModelAdmin` وحدّد أسماء الأعمدة المقبولة بالعربية أو الإنجليزية. راجع أخطاء الصفوف قبل تأكيد استيراد الصفوف الصالحة. يتطلّب الاستيراد صلاحية الإضافة. |
| `read_arabic_csv()` | اقرأ صفوف CSV في Python مع التعرّف التلقائي على الترميز والفاصل، بما في ذلك ترميز Windows-1256 والفاصلة العربية، مع الإبقاء على أشكال الأرقام الأصلية. |

الأداتان متاحتان في `django_rtl_admin.imports`. راجع
[دليل استيراد ملفات CSV العربية](https://marwanmaher0.github.io/django-rtl-admin/ar/imports/).

## تطبيع أرقام الهاتف والتحقق منها

يدخل مستخدمو لوحة الإدارة في دول الخليج ومصر والأردن أرقام الهاتف بأرقام
عربية هندية أو فارسية مع مسافات وشرطات ونقاط وأقواس وبادئات `00` أو `+`
وأصفار محلية ومحارف تحكم ثنائية الاتجاه. تتضمن الحزمة قواعد مضمّنة للسعودية
(`SA`) والإمارات (`AE`) والكويت (`KW`) وقطر (`QA`) والبحرين (`BH`) وعُمان
(`OM`) ومصر (`EG`) والأردن (`JO`) دون أي اعتماد إضافي وقت التشغيل، وتستخدم
حزمة `phonenumbers` الاختيارية تلقائيًا عند تثبيتها:

```python
from django import forms

from django_rtl_admin import (
    PhoneNumberField,
    format_phone_display,
    normalize_phone,
    validate_phone,
)

assert normalize_phone("٠٥٠ ١٢٣-٤٥٦٧") == "+966501234567"
assert normalize_phone("00971 50 123 4567") == "+971501234567"
validate_phone("+20 10 1234 5678", regions=("EG", "SA"), mobile_only=True)


class CustomerForm(forms.Form):
    phone = PhoneNumberField(default_region="SA")
```

ينظّف الحقل `PhoneNumberField` المدخلات الصالحة إلى صيغة E.164، ويعرض حقل
الإدخال بالسمات `dir="ltr"` و`inputmode="tel"` و`autocomplete="tel"`. وفي
القوالب، يجمّع المرشح `{{ customer.phone|phone_display }}` أرقام E.164 بحسب
الدولة ويحيطها بعزل LTR لتظهر صحيحةً داخل النص العربي. راجع
[أرقام الهاتف](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#phone-numbers).

## إدخال أرقام الهوية بالأرقام المحلية

استخدم `NationalIDField` في نموذج إدخال أو في `ModelForm` للوحة الإدارة لقبول
الهوية السعودية (`SA`) أو الرقم القومي المصري (`EG`) أو الهوية الإماراتية
(`AE`). يتحقق الحقل من الرقم وفق قواعد الدولة المحددة، ويعيد في `cleaned_data`
سلسلة من أرقام ASCII بلا فواصل. مثلًا، لقبول رقم الإقامة دون رقم هوية المواطن:

```python
from django import forms

from django_rtl_admin import NationalIDField


class ResidencyForm(forms.Form):
    iqama = NationalIDField(country="SA", kinds=("resident",))
```

أضف `NationalIDValidator` إلى حقل `CharField` في نموذج البيانات لفحص الرقم عند
التحقق من النموذج؛ لا تغيّر أداة التحقق وحدها النص المخزّن. وفي القالب، يحافظ
`{{ value|national_id_display:"AE" }}` على ترتيب مجموعات الرقم من اليسار إلى
اليمين. للرقم المصري، يُفحص تاريخ الميلاد ورمز المحافظة ووجود خانة التحقق
الأخيرة فقط، لأن طريقة حسابها غير منشورة. راجع [مرجع أرقام الهوية](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#national-ids)
للبيانات المستخرجة وجدول المحافظات ومصادره.

## إدخال أرقام الآيبان (IBAN) بالأرقام المحلية

استخدم `IBANField` في نماذج الإدخال أو نماذج `ModelForm` بلوحة الإدارة،
و`IBANValidator` في حقول `CharField` بنموذج البيانات، للتحقق من أرقام الآيبان
عبر الدول العربية الأربع عشرة المسجّلة في سجل SWIFT العام للمعيار ISO 13616
(`SA` و`AE` و`EG` و`JO` و`KW` و`BH` و`QA` و`LB` و`IQ` و`TN` و`LY` و`MR` و`SD`
و`PS`؛ مع استبعاد المغرب `MA` والجزائر `DZ` لعدم تسجيلهما في سجل ISO 13616):

```python
from django import forms

from django_rtl_admin import (
    IBANField,
    format_iban_display,
    normalize_iban,
    parse_iban,
    validate_iban,
)

assert normalize_iban("sa٦٩ ٠٠٠٠-٠٠٠٠.٠٠٠٠ ٠٠٠٠ ٠١٠٢") == "SA6900000000000000000102"
validate_iban("ae۲۵-۰۰۰۰-۰۰۰۰-۰۰۰۰-۰۰۰۰-۱۰۲", countries=("SA", "AE"))
info = parse_iban("SA69 0000 0000 0000 0000 0102")
display = format_iban_display(info.compact)


class BeneficiaryForm(forms.Form):
    iban = IBANField(countries=("SA", "AE"))
```

ينظّف الحقل `IBANField` المدخل الصالح إلى الصيغة المتراصّة بالحروف الكبيرة من
ASCII، ويعرض حقل الإدخال بالسمتين `dir="ltr"` و`autocomplete="off"` دون سمة
`maxlength` حتى لا يُقتطع الرقم عند لصقه بالمسافات أو الفواصل أو محارف العزل.
وفي القوالب، يقسّم المرشح `{{ beneficiary.iban|iban_display }}` الرقم إلى
مجموعات من أربع خانات داخل عزل Unicode من اليسار إلى اليمين (`U+2066`..`U+2069`).
راجع [أرقام الآيبان (IBAN)](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#ibans).

## إدخال الأرقام الضريبية بالأرقام المحلية

استخدم `TaxIDField` في `ModelForm` بلوحة الإدارة، و`TaxIDValidator` مع حقل
`CharField` في نموذج البيانات. تدعم الأداتان أرقام ضريبة القيمة المضافة في
السعودية (`SA`) والإمارات (`AE`)، وأرقام حساب ضريبة القيمة المضافة في البحرين
(`BH`)، والجزء الرقمي من أرقام تعريف ضريبة القيمة المضافة في عُمان (`OM`)،
وأرقام التسجيل الضريبي في مصر (`EG`).

```python
from django_rtl_admin import TaxIDField, parse_tax_id

# Declare this on a form or ModelForm:
tax_number = TaxIDField(country="EG")
# Synthetic input with a leading zero:
assert parse_tax_id("٠١٢ ٣٤٥ ٦٧٨", country="EG").compact == "012345678"
```

يقبل الحقل الأرقام العربية الهندية والفارسية والفواصل الشائعة ومحارف التحكم
في الاتجاه، ويعيد أرقام ASCII بلا فواصل. ولا يضع السمة `maxlength` في HTML.
استخدم `{{ value|tax_id_display:"EG" }}` لتجميع الخانات وعزلها في قالب ثنائي
اللغة. يتحقق الحقل من الصيغة لا من حالة التسجيل. للاطّلاع على القواعد المنشورة
ومعرفة الجزء المطلوب إدخاله من رقم VATIN العُماني، راجع
[الأرقام الضريبية](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#tax-numbers).

## تخزين العناوين البريدية وطباعتها

لكل دولة عربية ترتيب مختلف لأسطر العنوان، ولا تستخدم الإمارات وقطر والبحرين
رموزًا بريدية أصلًا. تعيد `format_address()` أسطر عرض بالترتيب الوطني الموثّق
للدول `SA` و`AE` و`EG` و`JO` و`KW` و`QA` و`BH` و`OM` و`MA` (مع تراجع عام موثّق)،
بتسميات عربية أو إنجليزية، وتعزل المقاطع المختلطة العربية/اللاتينية لصفحات RTL:

```python
from django_rtl_admin import format_address, parse_saudi_short_address
from django_rtl_admin.bidi import strip_isolates

lines = format_address(
    {
        "building": "8228",
        "street": "طريق الملك فهد",
        "district": "حي الملك فهد",
        "city": "الرياض",
        "postal_code": "12613",
    },
    country="SA",
    language="ar",
)
assert [strip_isolates(line) for line in lines] == [
    "8228 طريق الملك فهد",
    "حي الملك فهد",
    "الرياض 12613",
]
assert parse_saudi_short_address("rrrd ٢٩٢٩").normalized == "RRRD2929"
```

ينظّف `SaudiShortAddressFormField` العنوان المختصر السعودي (4 أحرف + 4 أرقام)
إلى الصيغة المضغوطة بأحرف كبيرة، ويتحقق `SaudiShortAddressValidator` من حقل
نموذج البيانات، ويفحص `PostalCodeValidator(country)` صيغة كل دولة الموثّقة —
خمس خانات لـ`SA` (ويجوز أن تتبعها `-` والرقم الإضافي من أربع خانات،
`13337-1234`) و`EG` و`JO` و`KW` و`MA`، وثلاث لـ`OM`، والفارغ فقط للدول
`AE` و`QA` و`BH`. وفي القوالب يضم `{{ customer.address|address_lines:"SA" }}`
الأسطر المهرّبة بـ`<br>`. راجع
[العناوين البريدية](https://marwanmaher0.github.io/django-rtl-admin/ar/address/).

## طباعة حمولة رمز QR (ZATCA) على الفواتير الضريبية المبسطة

يجب أن تحمل الفواتير الضريبية المبسطة في السعودية رمز QR حمولته بنية TLV
للمرحلة الأولى من برنامج فاتورة لدى هيئة الزكاة والضريبة والجمارك، مشفرة
بـBase64. تبني `encode_zatca_qr()` هذا النص وتقرأه `decode_zatca_qr()` دون
رفع استثناءات. يتحقق `SaudiVatNumberValidator` من صيغة الرقم الضريبي السعودي
المكوّن من 15 خانة (أولاها وأخراها `3`)، وتفحص `check_vat_consistency()`
حساب الضريبة مع سماحة تقريب قدرها هللة واحدة.

```python
from django_rtl_admin import decode_zatca_qr, encode_zatca_qr

payload = encode_zatca_qr(
    seller_name="مؤسسة الكتب السعودية",
    vat_number="310122393500003",
    timestamp="2022-04-25T15:30:00Z",
    total="1150.00",
    vat="150.00",
)
assert decode_zatca_qr(payload).total == "1150.00"
```

استخدم `{{ invoice|zatca_qr }}` في قالب الطباعة، و`zatca_payload_display(...)`
لعمود في لوحة الإدارة أو حقل للقراءة فقط. لا تُرسم أي صورة QR ولا تُضاف أي
اعتمادية: مرّر نص Base64 إلى `qrcode` أو `segno` أو أي مُصيّر QR. راجع الدليل
الكامل في
[حمولات رمز QR](https://marwanmaher0.github.io/django-rtl-admin/ar/zatca/).

## الأعداد الترتيبية العربية

لا توفّر Python ولا Django ألفاظًا للأعداد الترتيبية العربية، فتظهر أرقام
الفواتير والمراتب والخطوات والطوابق أرقامًا مجرّدة أو بالصيغة `1st`. تكتب
`ordinal_words()` العدد الترتيبي بالعربية الفصحى مطابقًا للاسم الذي يصفه في
التذكير والتأنيث والتعريف والتنكير، وتكتب `ordinal_short()` الصيغة المختصرة
التي ترافق الأرقام في كل لغة:

```python
from django.contrib import admin

from django_rtl_admin import ordinal_display, ordinal_short, ordinal_words

assert ordinal_words(3) == "الثالث"
assert ordinal_words(3, gender="feminine") == "الثالثة"
assert ordinal_words(2, definite=False) == "ثانٍ"
assert ordinal_words(11, gender="f") == "الحادية عشرة"
assert ordinal_words(21) == "الحادي والعشرون"
assert ordinal_words(125) == "المئة والخامس والعشرون"

assert ordinal_short(3, language="en") == "3rd"
assert ordinal_short(25, language="ar") == "الـ25"


class FloorAdmin(admin.ModelAdmin):
    list_display = ("building", ordinal_display("number", gender="masculine"))
```

الأعداد من 1 إلى 99 هي الأعداد الترتيبية نفسها، ومنها الصيغتان الخاصتان
بالعددين 1 و2 والأعداد المركبة من 11 إلى 19 وألفاظ العقود. وليس للمئة والألف
صيغة ترتيبية في العربية، فيُكتب ما زاد على 100 بالعدد الأصلي لمئاته وما فوقها
ثم الواو والعدد الترتيبي لخانتيه الأخيرتين، حتى 999,999,999,999. تُكتب الألفاظ
في حالة الرفع. والعلامة المختصرة في العربية هي أداة التعريف متبوعةً بتطويل،
أي `الـ`، قبل الأرقام. وتلتزم الأرقام بالإعداد الموجود
`LOCALIZE_CHANGELIST_DIGITS`: تبقى لاتينية ما دام معطّلًا، وتتبع أرقام اللغة
والإعداد `NUMERALS` عند تفعيله (`الـ٢٥` في `ar-eg`). ويرفع الصفر والأعداد
السالبة والقيم من نوع `bool` أو `float` والسلاسل النصية التي لا تمثل عددًا
صحيحًا `ValueError`. تعيد `ordinal_display()` دالة تصلح لـ`list_display` وتُبقي
العمود قابلًا للفرز عبر `admin_order_field`. وفي القوالب، استخدم
`{{ floor.number|ordinal_ar }}` و`{{ invoice.sequence|ordinal_ar:"f,indef" }}`
و`{{ ranking.position|ordinal_short }}`. راجع
[الأعداد الترتيبية العربية](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#arabic-ordinals).

## العدد والمعدود في العربية

| الأداة | الاستخدام |
| --- | --- |
| `ArabicNoun` و`count_phrase()` و`register_noun()` | اعرض العدد والمعدود بالأرقام أو بالكلمات: `مستخدمان`، `٣ مستخدمين`، `١١ مستخدمًا`. |
| `ArabicCountMessagesMixin` | صحّح رسالة نجاح الحذف الجماعي بالعربية، واستعمل `message_count()` للإجراءات المخصّصة. تبقى رسالة الحذف المدمجة كما هي في اللغات الأخرى. |
| `arabic_count` | حمّل `{% load arabic_count %}` واستخدم `{{ total\|arabic_count:"user" }}` في القالب. |

راجع [دليل العدد والمعدود](https://marwanmaher0.github.io/django-rtl-admin/ar/counting/).

## بداية الأسبوع وعطلة نهاية الأسبوع في تقويم لوحة الإدارة

يغفل تقويم أداة التاريخ في لوحة إدارة Django تعريف `FIRST_DAY_OF_WEEK` لعدد من
اللغات المكتوبة من اليمين إلى اليسار (`ar` و`he` و`ur`)، كما لا يميّز أعمدة عطلة
نهاية الأسبوع. تحمّل الحزمة الملف `django_rtl_admin/js/calendar-week.js` عبر
القالب `django_rtl_admin/calendar_week.html` (دون تعديل ملف `admin/js/calendar.js`
في Django) لضبط `CalendarNamespace.firstDayOfWeek` وتظليل خلايا العطلة بالفئة
`.rtl-admin-weekend` بتباين يحقق معيار WCAG AA في الوضعين الفاتح والداكن.

افتراضيًا (`FIRST_DAY_OF_WEEK=None` و`WEEKEND_DAYS=None`)، يغطي الجدول المضمّن
(المستند إلى بيانات Unicode CLDR 46+ ‏`supplementalData` ‏`weekData`) اللغتين `ar` و`ar-eg` (بداية بالسبت وعطلة الجمعة والسبت)،
و`ar-sa` و`he` (بداية بالأحد وعطلة الجمعة والسبت)، و`ar-ae` (بداية بالاثنين
وعطلة السبت والأحد وفق CLDR 46+)، و`fa` (بداية بالسبت وعطلة الجمعة)، و`ur` (بداية
بالأحد وعطلة السبت والأحد)، مع احترام وحدات تنسيق Django النشطة
(`FORMAT_MODULE_PATH`). ويمكن تخصيص أيٍّ منهما على مستوى المشروع (`0` = الأحد ..
`6` = السبت):

```python
RTL_ADMIN = {
    "FIRST_DAY_OF_WEEK": 6,
    "WEEKEND_DAYS": [5, 6],
}
```

مرّر `"WEEKEND_DAYS": []` لإلغاء تظليل أيام العطلة. راجع
[بداية الأسبوع وعطلة نهاية الأسبوع في التقويم](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#calendar-week).

## حساب أيام العمل والمواعيد النهائية

تحسب مواقع الإدارة في الدول العربية أيام *العمل*، وعطلة نهاية الأسبوع تختلف
بالدولة: الجمعة والسبت في السعودية ومصر والأردن والكويت والقطر والبحرين
وعُمان، والسبت والأحد في الإمارات منذ عام 2022 وفي المغرب. وتعرف وحدة
`django_rtl_admin.workweek` ذلك الجدول، بلغة Python خالصة دون أي اعتمادية
وقت تشغيل جديدة:

```python
from datetime import date

from django_rtl_admin import (
    add_business_days,
    business_days_between,
    get_weekend,
    is_business_day,
    next_business_day,
)

assert get_weekend("SA") == (4, 5)  # weekday numbers: 0 = Monday .. 6 = Sunday
assert get_weekend("AE") == (5, 6)
assert is_business_day(date(2024, 1, 5), country="SA") is False  # a Friday
assert add_business_days(date(2024, 1, 4), 1, country="SA") == date(2024, 1, 7)
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
assert next_business_day(date(2024, 1, 5), country="SA") == date(2024, 1, 7)
```

الدول خارج الجدول تعود إلى السبت والأحد، ويعدّل الإعداد المنفصل
`RTL_ADMIN_WEEKEND` أي دولة من الجدول (انتبه: أرقامه `0` = الاثنين، بخلاف
`RTL_ADMIN["WEEKEND_DAYS"]` التي `0` = السبت ولا تزيّن سوى تقويم لوحة
الإدارة):

```python
RTL_ADMIN_WEEKEND = {"EG": (5, 6)}
```

بيانات العطل مقصود ألا تشحن مع الحزمة: فالعيد والأعياد القمرية الأخرى
تعلنها لجنة رؤية الهلال في كل دولة قبل موعدها بقليل ويتراجع تاريخها
الميلادي نحو أحد عشر يومًا كل عام، لذا يكون الجدول المضمن خاطئًا كل عام
بعد العام الذي كُتب فيه. مرِّر عطلك أنت بدلًا منه —
`holidays=[date(2024, 1, 4)]` أو `holidays=[(start, end)]` أو دالة
`day -> bool`. وفي القوالب ينقل `{{ due_on|add_business_days:"3,SA" }}`
التاريخ ثلاثة أيام عمل. وتقبل الدوال قيمة `date` أو `datetime` مدرَّة
(تُقرأ في المنطقة الزمنية النشطة مع حفظ الوقت والإزاحة)، وترفض نماذج
البيانات ونماذج الإدخال تواريخ العطلة نهاية أسبوع والعطل عبر
`BusinessDayValidator("SA")` و`BusinessDayFieldMixin` برسالة واحدة تتبع لغة
الصفحة — بالعربية على صفحة عربية وبالإنجليزية على صفحة إنجليزية — تحت رمز
الخطأ `business_day`. وإعداد `RTL_ADMIN_WEEKEND` غير الصالح يبلّغ عنه فحص النظام
`rtl_admin.E003`. راجع
[أيام العمل](https://marwanmaher0.github.io/django-rtl-admin/ar/workweek/).

## رومنة الأسماء الشخصية العربية

نقحِر الأسماء الشخصية العربية إلى الحروف اللاتينية دون أي اعتماديات خارجية
باستخدام الدالة `romanize_arabic()` ومرشّح القوالب `|romanize` ومزيج لوحة
الإدارة `RomanizedNameMixin`:

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, RomanizedNameMixin, romanize_arabic

assert romanize_arabic("فاطمة الزهراء") == "FAXTTMXAH ALZHRAXE"
assert romanize_arabic("فاطمة الزهراء", scheme="simple") == "Fatma az-Zhra"
assert romanize_arabic("عبد الرحمن", scheme="simple") == "Abd ar-Rhmn"


class PersonAdmin(RomanizedNameMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("name_ar",)
    romanized_fields = ("name_ar",)
    romanize_scheme = "simple"  # defaults to "icao"
```

ينفّذ النظام `"icao"` (الافتراضي) جدول ICAO Doc 9303 Part 3 القياسي لجوازات
السفر (أحرف `A`–`Z` كبيرة مع بادئات `X`، والتاء المربوطة `XAH` في آخر الكلمة
و`XTA` في غير ذلك، ومضاعفة الحرف المشدّد، دون إدغام شمسي)؛ بينما ينتج النظام
`"simple"` صيغة لاتينية مقروءة لواجهة المستخدم مع أداة التعريف `al-` وإدغام
الحروف الشمسية. تمرّ النصوص غير العربية كما هي وتتحوّل الأرقام العربية الهندية
إلى ASCII. وفي القوالب استخدم `{{ person.name_ar|romanize }}` أو
`{{ person.name_ar|romanize:"simple" }}`. ويضيف المزيج `RomanizedNameMixin`
عمودًا محسوبًا للقراءة فقط بعنوان `<field> (Latin)` في قائمة السجلات ونموذج
التعديل، مع التحقق من صحة أسماء الحقول عبر فحص النظام `rtl_admin.E002`. راجع
[رومنة الأسماء العربية](https://marwanmaher0.github.io/django-rtl-admin/ar/romanize/).

## تطبيع لوحات المركبات السعودية والمصرية والبحث فيها

استخدم `PlateField` (فئة فرعية من `CharField`) و`PlateFormField`
و`normalize_plate()` و`format_plate()` لتخزين صيغة عربية قياسية واحدة للوحة
بحيث تطابق الاستعلامات وبحث لوحة الإدارة الحروف العربية أو اللاتينية والأرقام
العربية الهندية أو الفارسية وأي ترتيب أو مسافات:

```python
from django.db import models

from django_rtl_admin import PlateField, format_plate, normalize_plate

plate = normalize_plate("1234-abj", country="SA")
assert plate.display == "ا ب ح 1234"
assert format_plate(plate, country="SA", style="both") == "ا ب ح 1234 / ABJ 1234"


class Vehicle(models.Model):
    plate = PlateField(country="SA")
```

في القوالب، يعرض `{{ vehicle.plate|plate }}` و`{{ vehicle.plate|plate:"latin" }}`
و`{{ vehicle.plate|plate:"SA,both" }}` وسم `<span>` آمنًا ثنائي الاتجاه يحمل
السمتين `dir` و`lang` حتى لا ينقلب ترتيب الحروف والأرقام في صفحات RTL. كما
يبلّغ فحص النظام `rtl_admin.E006` عن أي `PlateField` بدولة غير `"SA"` أو
`"EG"`. راجع
[لوحات المركبات](https://marwanmaher0.github.io/django-rtl-admin/ar/plates/)
للاطّلاع على جداول الحروف الرسمية للسعودية (`SA`) ومصر (`EG`).

## عدّ مقاطع الرسائل القصيرة قبل أن تتضاعف الفاتورة

| الأداة | الاستخدام |
| --- | --- |
| `sms_info(text)` | عدّ مقاطع GSM-7 (160/153) أو UCS-2 (70/67)، مع احتساب الأحرف الإضافية وحدتين والأحرف خارج المستوى الأساسي وحدتَي UTF-16، وتسمية الأحرف التي تفرض UCS-2. |
| `SmsTextField` / `SmsTextFormField` | فرض `max_segments` بالمدقّق `SmsSegmentsValidator` وعرض عدّاد مباشر معكوس بصورة صحيحة في صفحات RTL داخل لوحة الإدارة. |
| `SmsAdminMixin` | إضافة العدّاد إلى حقول `sms_fields` ومعاينة عدد مقاطع الصفوف المحددة؛ ويتحقق فحص `rtl_admin.E012` من الإعداد. |

```python
from django_rtl_admin import sms_info

assert sms_info("Hello").segments == 1
assert sms_info("مرحبا بالعالم").encoding == "ucs2"
assert sms_info("م" * 71).segments == 2
```

راجع [عدّ مقاطع الرسائل القصيرة](https://marwanmaher0.github.io/django-rtl-admin/ar/sms/).

## تقدير مدة قراءة مقال

| الأداة | الاستخدام |
| --- | --- |
| `count_words()` و`reading_time()` | عدّ الكلمات في نص عادي أو HTML، بما في ذلك النص الذي يجمع العربية والإنجليزية. غيّر السرعة الافتراضية (٢٠٠ كلمة في الدقيقة) بضبط `RTL_ADMIN_READING_WPM` على عدد صحيح موجب. |
| `format_reading_time()` ومرشّح `reading_time` | اعرض المدة بلغة الواجهة، مثل «أقل من دقيقة». استخدم `{% load rtl_readtime %}` في القالب. |
| `ReadingTimeAdminMixin` | اضبط `reading_time_fields` لإضافة عمود **مدة القراءة** وصف للقراءة فقط في نموذج التعديل، يعرضان مجموع الكلمات ومدة قراءتها. ويفحص `rtl_admin.E016` أسماء الحقول. |

استورد دوال Python والمزيج من `django_rtl_admin.readtime`. راجع
[دليل مدة القراءة](https://marwanmaher0.github.io/django-rtl-admin/ar/reading-time/) للأمثلة.

## تحليل الاسم العربي الكامل إلى أجزاءه

حلّل الاسم العربي الكامل إلى أجزاءه، وأعد عرضه بأي أسلوب، وحوّله إلى الحروف
اللاتينية:

| الأداة | الاستخدام |
| --- | --- |
| `split_arabic_name(text, *, style=...)` | حلّل الاسم الكامل إلى أجزاء `ArabicName` المجمّدة — `kunya` و`given` و`father` و`grandfather` و`family` و`prefix` و`raw` و`ambiguous` — دون تخمين: كل جزء لا يمكن إسناده يبقى في `raw` ويضبط `ambiguous`. |
| `format_arabic_name(name, style)` | اعرض الأجزاء المحلّلة بأحد الأساليب `full` و`quad` و`triple` و`short` و`formal-letter`، تربط الأجزاء المترابطة بـ`بن` (`bin` في الاسم اللاتيني). |
| `transliterate_name(name)` / `is_laqab` / `is_nisba` | اعرض الأجزاء نفسها بالحروف اللاتينية عبر `romanize_arabic`، وميّز اللقب مثل `عبد الله` والنسب مثل `المصري`. |
| `ArabicNameField` / `ArabicNameAdminMixin` | خزّن عمودًا نصيًا واحدًا مع سمة `<field>_parts` للقراءة فقط وواجهة تعرض الأجزاء أسفل حقل الإدخال، إضافة إلى بحث إداري مطابَق وعمود قائمة `<field>_short`؛ ويتحقق فحص `rtl_admin.E014` من إعداد `arabic_name_fields`. |

```python
from django_rtl_admin import format_arabic_name, split_arabic_name

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert (name.given, name.family) == ("محمد", "الشمري")
assert format_arabic_name(name, "short") == "محمد الشمري"
```

راجع [الأسماء الشخصية العربية](https://marwanmaher0.github.io/django-rtl-admin/ar/names/) و[مرجع Python](https://marwanmaher0.github.io/django-rtl-admin/ar/api/#arabic-personal-names).

## الحقول ثنائية اللغة (العربية والإنجليزية)

خزّن أزواج العربية والإنجليزية في عمودَين عاديَّين مستقرَّين في الترحيلات
(`<name>_ar` و`<name>_en`) تحت اسم منطقي واحد باستخدام `BilingualField`
والدالة `bilingual()` ومرشّح القالب `|bilingual` والمزيج `BilingualAdminMixin`:

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import BilingualAdminMixin, BilingualField


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")
    description = BilingualField(field_class=models.TextField, required=None)

    def __str__(self):
        return self.title


@admin.register(Product)
class ProductAdmin(BilingualAdminMixin, admin.ModelAdmin):
    list_display = ("title",)
    search_fields = ("title",)
    ordering = ("title",)
```

تعيد قراءة `product.title` قيمة اللغة النشطة ثم تتراجع إلى العمود الآخر عند
الفراغ ثم إلى `""`. يجمّع `BilingualAdminMixin` كل زوج في صف نموذج واحد بالسمات
`dir="rtl" lang="ar"` و`dir="ltr" lang="en"`، ويفرض الجانب المطلوب برسالة تحقق
مترجمة، ويوسّع الأسماء المنطقية في `search_fields` و`list_display` و`ordering`.
ويكشف فحص النظام `rtl_admin.E007` القيم غير الصالحة للخيار `required` وتعارض
أسماء الحقول. وفي القوالب استخدم
`{{ product.title_ar|bilingual:product.title_en }}`. راجع
[الحقول ثنائية اللغة](https://marwanmaher0.github.io/django-rtl-admin/ar/bilingual/).

## البحث عن السجلات المحتمل تكرارها

| الأداة | الاستخدام |
| --- | --- |
| `DuplicateFinderAdminMixin` | ضع المزيج قبل `admin.ModelAdmin` واضبط `duplicate_fields = ("name", "name_ar")`، ثم شغّل إجراء **البحث عن التكرارات المحتملة** على السجلات المحدّدة. الإجراء للقراءة فقط، ويتحقّق من صلاحية تعديل النموذج وكل سجل، ويفحص ٥٠٠ سجل على الأكثر. |
| `find_duplicates` | افحص `QuerySet` بحثًا عن سجلات تتشابه أسماؤها المكتوبة بحروف عربية أو لاتينية، دون دمج السجلات أو تعديلها. |
| `name_key` و`name_similarity` | قارن صيغ كتابة الأسماء في Python؛ تطابق المفتاحين لا يثبت أن الاسمين يعودان للشخص نفسه. |

راجع [دليل البحث عن التكرارات المحتملة](https://marwanmaher0.github.io/django-rtl-admin/ar/duplicates/) لطريقة التفعيل وحدود المقارنة.
## منع تكرار الأسماء العربية التي لا تختلف إلا في الإملاء

يسمح `unique=True` بحفظ `محمد` و`مُحَمَّد`، أو `أحمد` و`احمد`، أو `فاطمة`
و`فاطمه` جنبًا إلى جنب. قارن مفتاحًا مُطبَّعًا بدلًا من ذلك، في النموذج وفي
قاعدة البيانات:

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import (
    ArabicUniqueAdminMixin,
    ArabicUniqueConstraint,
    ArabicUniqueValidator,
)


class Author(models.Model):
    name = models.CharField(max_length=100, validators=[ArabicUniqueValidator()])

    class Meta:
        constraints = [ArabicUniqueConstraint("name", name="author_name_arabic_unique")]

    def __str__(self):
        return self.name


@admin.register(Author)
class AuthorAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    list_display = ("name",)
```

تتجاهل `arabic_unique_key()` التشكيل والتطويل وصور الألف والهمزة والفرق بين
التاء المربوطة والهاء وبين الألف المقصورة والياء والأرقام الهندية وعلامات
الاتجاه الخفية. فإضافة `مُحَمَّد` بجوار `محمد` تعرض على الحقل خطأً يذكر الإملاء
المخزّن «محمد»، ويبقى تعديل الصف نفسه مسموحًا. ومرّر
`scope=("tenant",)` لجعل التفرّد لكل مستأجر. القيد فهرس تفرّد دالّي مستقر عبر
`makemigrations`، ويحوّل المزيج خطأ `IntegrityError` الناتج عن حفظين متزامنين إلى
خطأ النموذج نفسه، ويرفض فحص النظام `rtl_admin.E010` الحقول غير النصية. راجع
[التفرّد مع مراعاة الإملاء العربي](https://marwanmaher0.github.io/django-rtl-admin/ar/uniqueness/)
لمعرفة ما يحسبه PostgreSQL وSQLite في SQL.
