---
title: واجهة Python البرمجية | django-rtl-admin
description: استخدم دوال Python لتحويل الأرقام عند الإدخال، وتوليد معرّفات الروابط من النص العربي، وعزل النص ثنائي الاتجاه، وتنسيق الأعداد والعملات والتواريخ بحسب اللغة.
---

# واجهة Python البرمجية { #python-api }

استخدم دوال العزل والتنسيق في طرائق العرض أو القوالب المخصصة. يمكن لهذه الدوال
الاستفادة من اللغة النشطة في Django ومن [الإعدادات](configuration.md). استخدم
`normalize_numeric_input` لمعالجة مدخلات النماذج، و`arabic_search_regex` لبناء
استعلامات `iregex` تراعي اختلاف صور الحروف العربية، و`arabic_slugify` لتوليد
معرّفات الروابط من نص مكتوب بالحرف العربي. تعيد هذه الدوال القيم دون حفظها.

## تحويل الأرقام عند الإدخال { #normalizing-numeric-input }

تُعيد الدالة `normalize_numeric_input(value, *, decimal_separator=".")` القيم غير
النصية كما هي. أما في النصوص فهي:

- تحوّل الأرقام العربية الهندية (`٠١٢٣٤٥٦٧٨٩`) والفارسية (`۰۱۲۳۴۵۶۷۸۹`) إلى الأرقام من `0` إلى `9`.
- تستبدل الفاصل العشري العربي `٫` (U+066B) بقيمة `decimal_separator`، وعلامة
  الطرح `−` (U+2212) بالعلامة `-` من ASCII.
- تحذف فاصل الآلاف العربي `٬` (U+066C). وتحذف داخل النص المسافة غير القابلة
  للكسر (U+00A0)، ونظيرتها الضيقة (U+202F)، والمسافة الرفيعة (U+2009) فقط إذا
  وقعت المسافة مباشرةً بين رقمين.
- تزيل محارف Unicode ذات الخاصية `Bidi_Control` والفراغات عند طرفَي النص.

```python
from django_rtl_admin import normalize_numeric_input

assert normalize_numeric_input("−١٬٢٣٤٫٥٠") == "-1234.50"
assert normalize_numeric_input("۱۲٫۵", decimal_separator=",") == "12,5"
assert normalize_numeric_input("١٢,٣ USD") == "12,3 USD"
```

لا تفسّر الدالة النص باعتباره عددًا ولا تتحقق من صحته، وتترك الحروف وبقية علامات
الترقيم دون تغيير. فمثلًا، لا تخمّن ما إذا كانت فاصلة ASCII فاصلةً عشرية أم فاصل
آلاف. يستدعيها [مزيج لوحة الإدارة](admin-mixin.md#numeric-and-date-input) قبل أن
يقرأ Django الحقل، ويمرّر إليها الفاصل العشري النشط في Django للحقول العددية
التي تستخدم التنسيق المحلي.

## مطابقة الصور المكافئة في البحث العربي { #arabic-search-folding }

تحوّل `arabic_search_regex(term)` مفردة البحث إلى تعبير نمطي قابل للاستخدام
مع SQLite وPostgreSQL وMySQL 8، لمطابقة الصور المكافئة للحروف العربية والتشكيل
والتطويل والأرقام:

- تزيل من `term` التشكيل (U+064B–U+065F وU+0670)، والتطويل (`ـ`، U+0640)،
  ومحارف Unicode ذات الخاصية `Bidi_Control`.
- تجمع في فئات محارف بين أقواس مربعة صور الألف (`آ` و`أ` و`إ` و`ا` و`ٱ`)، والتاء
  المربوطة والهاء (`ة` و`ه`)، والألف المقصورة والياء والياء الفارسية والياء بهمزة
  (`ئ` و`ى` و`ي` و`ی`)، والكاف العربية والفارسية (`ك` و`ک`)، والواو والواو بهمزة
  (`ؤ` و`و`)، وصور كل رقم في ASCII (`0`–`9`) والأرقام العربية الهندية (`٠`–`٩`)
  والفارسية (`۰`–`۹`).
- تضع `[\u0640\u064b-\u065f\u0670]*` بعد كل حرف عربي كي لا يمنع التشكيل أو
  التطويل في النص المخزّن حدوث المطابقة.
- تضع كل علامة ترقيم أو رمز في فئة محارف منفردة بين قوسين مربعين. ولا يتضمن
  التعبير الناتج إلا المحارف الحرفية وفئات المحارف وعلامة `*`.

```python
import re

from django_rtl_admin import arabic_search_regex

pattern = arabic_search_regex("احمد ١٤٤٦")
assert re.fullmatch(pattern, "أَحْمَدُ 1446")
```

يستخدم [مزيج لوحة الإدارة](admin-mixin.md#arabic-search-folding) هذه الدالة في
`get_search_results()` لمفردات البحث التي تحتوي على حرف عربي أو رقم عربي هندي
أو فارسي.

## البحث العربي بعد التطبيع { #normalized-arabic-search }

تُنتج `normalize_arabic()` مفتاح بحث في Python، وتُنتج `arabic_search_expression(field_name)`
تعبيرًا في Django ORM يطبّق الاستبدالات الافتراضية نفسها على حقل نصي. يُبقي التعبير
قيمة SQL ‏`NULL` كما هي، أما دالة Python فتعيد `""` عند تمرير `None`. يفترض المثال وجود نموذج `Book` بحقل نصي اسمه `title`. طبّق التطبيع على طرفَي المقارنة عند البحث
عن نص أدخله المستخدم:

```python
from django_rtl_admin import arabic_search_expression, normalize_arabic

assert normalize_arabic("مَكْتَبَة ١٢") == "مكتبه 12"
assert normalize_arabic("مَكْتَبَة ۱۲", digits="keep") == "مكتبه ۱۲"
assert normalize_arabic(None) == ""
books = Book.objects.alias(search_key=arabic_search_expression("title"))
matches = books.filter(search_key__icontains=normalize_arabic("مكتبة ۱۲"))
```

تأخذ دالة Python الوسائط المسماة `strip_tashkeel` و`strip_tatweel` و`fold_hamza`
و`fold_ta_marbuta` و`fold_alef_maqsura` (كلها `True` افتراضيًا)، إضافةً إلى
`digits` (`"ascii"` افتراضيًا، أو `"keep"`). تُحذف علامات المدّة والهمزة المنفصلة
(U+0653–U+0655) إذا فُعّل `fold_hamza` أو `strip_tashkeel`، ولا تبقى إلا بتعطيل
الخيارين معًا. وتبقى الحركات الأخرى عند ضبط `strip_tashkeel=False`. يستخدم التعبير
والمزيج القيم الافتراضية؛ للبحث بقواعد مخصّصة، طبّق الخيارات نفسها على المفتاح
المخزّن وعبارة البحث.

للبحث في لوحة الإدارة، ضع `ArabicSearchMixin` قبل `admin.ModelAdmin`. في
`arabic_search_fields`، يستخدم `title` المطابقة الجزئية (`icontains`)، و`^author`
مطابقة البداية (`istartswith`)، و`=publisher__name` مطابقة القيمة كاملةً (`iexact`).
تجري المقارنة بعد التطبيع، لا بالتعبير النمطي `iregex`. استخدم `__` لعبور العلاقات
فقط، لا لإضافة لواحق الاستعلام. البادئة `@` غير مدعومة. راجع [دليل البحث العربي](search.md)
لقواعد التطبيع و[التوافق مع إصدارات SQLite](search.md#database-expression) وتعريف الفهرس
وطريقة تخزين المفتاح في عمود مستقل.

## استعادة نص كُتب بتخطيط لوحة المفاتيح الخطأ { #keyboard-layouts }

تعيد `swap_layout(text, *, source="auto", target="auto")` النص الذي كانت ستنتجه
ضغطات المفاتيح نفسها لو استُخدم التخطيط الآخر. فهي لا تترجم الكلمات ولا تنقل نطقها إلى أبجدية أخرى.

```python
from django_rtl_admin import swap_layout

assert swap_layout("lvpfh") == "مرحبا"
assert swap_layout("سنع-42") == "sku-42"
assert swap_layout("مرحبا lvpfh!", source="en") == "مرحبا مرحبا!"
assert swap_layout("50%", target="ar-mac") == "٥٠٪"
assert swap_layout("لا", target="en") == "b"
```

يقبل كلٌّ من `source` و`target` القيم `"auto"` (الافتراضية)، و`"en"` (الأمريكي)،
و`"ar"` (العربية 101 في Windows)، و`"ar-mac"` (العربية – PC في macOS). إذا حدّدت
أحد التخطيطين فقط، تستنتج الدالة الآخر: تختار `ar` مقابل `en`، و`en` مقابل
أيٍّ من التخطيطين العربيين. يبقى النص كما هو إذا حدّدت التخطيط نفسه للطرفين، أو
حدّدت تخطيطين عربيين. ويؤدي تمرير اسم تخطيط غير مدعوم إلى رفع `ValueError`.
عند تركهما على `auto`، تحسب الدالة عدد المحارف التي لا تظهر في الجدول إلا في
التخطيط العربي، وتعدّ كذلك المحارف الخاصة بالتخطيط الأمريكي. لا تختار العربية
مصدرًا إلا إذا كان عدد محارفها أكبر؛ وعند التساوي ترجّح التخطيط الأمريكي، حتى
لو اقتصر النص على علامات ترقيم ASCII وتعادل العددان. يطبَّق اتجاه التحويل نفسه
على النص كاملًا، وتبقى المحارف غير المعروفة والحروف المكتوبة بالتخطيط المستهدف كما هي.

يتبع جدول المفاتيح في `django_rtl_admin/keyboard.py`
[تخطيط العربية 101 في Windows مع مفتاح Shift وبدونه](https://kbdlayout.info/kbda1/shiftstates).
في كل سطر سلسلة المفاتيح الأمريكية وما يقابلها على التخطيط العربي بالترتيب نفسه،
مع فراغ بين مخرجات المفاتيح. الأسطر الأربعة الأولى دون ضغط Shift، والأربعة التالية مع ضغطه.

```text
--8<-- "src/django_rtl_admin/keyboard.py:key-table"
```

أما [صف الأرقام في تخطيط العربية – PC في macOS](https://www.unicode.org/cldr/charts/43/keyboards/layouts/ar.html)
فينتج الأرقام العربية الهندية، وعلامة `٪` عند ضغط Shift مع 5، والتطويل `ـ` عند
ضغط Shift مع مفتاح الطرح. وعند التحويل من أيٍّ من التخطيطين العربيين إلى الأمريكي،
تقبل الدالة الأرقام العربية الهندية وعلامة `٪`، وتعيد `J` للتطويل (`ـ`). لا تعيد
عملية التحويل العكسي بالضرورة المفاتيح الأصلية: ينتج كلٌّ من `b` و`gh` النص `لا`،
لكن الدالة تطابق اللام والألف معًا وتعيد المفتاح الواحد `b`. وبالمثل تعيد `T`
مقابل `لإ`، و`G` مقابل `لأ`، و`B` مقابل `لآ`.

### تفعيل البحث بتخطيط بديل في لوحة الإدارة { #wrong-layout-search }

ضع `WrongLayoutSearchMixin` أولًا، قبل `admin.ModelAdmin` وقبل `BidiSafeAdminMixin`
إن كنت تستخدمه. يمرّ البحث بالعبارتين عبر `super().get_search_results()`، فتسري
عليهما إعدادات `search_fields` وقواعد مطابقة صور الحروف العربية إذا كانت مفعّلة.

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, WrongLayoutSearchMixin


class BookAdmin(WrongLayoutSearchMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    search_fields = ("title_ar", "title_en", "isbn")
```

يبحث المزيج بالعبارة الأصلية أولًا. ولا يضيف نتائج العبارة المحوّلة إلا إذا كانت
**مختلفة** عن الأصل، وكان البحث الأصلي بلا نتائج أو أعادت الدالة
`detect_wrong_layout(text)` القيمة `True`. تفصل هذه الدالة الكلمات عند المسافات
البيضاء وتبحث عن أيّ كلمة تطابق أحد الأنماط الآتية:

- كلمة تتألف حصرًا من خمسة أحرف ساكنة صغيرة أو أكثر من ASCII، مثل `lvpfh`.
  لا يُعدّ `y` حرفًا ساكنًا هنا.
- ثلاثة أحرف ساكنة أو أكثر من النوع نفسه تتخلّلها علامات ترقيم تنتج مفاتيحها
  حروفًا عربية دون ضغط Shift؛ مثل الفاصلة في `ghb,kd` التي تقابل `و`.
- كلمة عربية تتحوّل إلى رمز صنف: حرفان أو أكثر من أحرف ASCII، ثم شرطة، ثم أرقام؛
  مثل `سنع-42` التي تصبح `sku-42`.

```python
from django_rtl_admin import detect_wrong_layout

assert detect_wrong_layout("غلاف سنع-42")
assert detect_wrong_layout("ghb,kd")
assert not detect_wrong_layout("hello")
```

لا تكشف هذه الأنماط كل أخطاء الكتابة. تبقى العبارة الأصلية في مربع البحث، ولا
يظهر الإشعار المترجم الذي يذكر العبارة البديلة إلا في قائمة السجلات، لا في الإكمال التلقائي.

## توليد معرّفات الروابط باستخدام `arabic_slugify` { #arabic-slugify }

تولّد `arabic_slugify(value, *, allow_unicode=False, max_length=None)` معرّف رابط
من نص مكتوب بالحرف العربي. في كلا الوضعين، تزيل الدالة التشكيل (U+064B–U+065F
وU+0670)، والتطويل (`ـ`، U+0640)، ومحارف Unicode ذات الخاصية `Bidi_Control`،
وتحوّل الأرقام العربية الهندية والفارسية إلى أرقام ASCII.

- عند ضبط `allow_unicode=True`، تعالج `slugify()` في Django النص المنظّف في وضع
  Unicode، ويمكنها الاحتفاظ بالحروف العربية.
- في وضع ASCII الافتراضي، يعالج التطبيع التوافقي الأشكال العرضية للحروف العربية.
  ثم تستبدل الدالة بالحروف المقابلات المبيّنة أدناه قبل تطبيق `slugify()` في Django
  في وضع ASCII. هذا تحويل ثابت لكل حرف، لا نقلٌ لنطق الكلمة. إذا احتوى المدخل
  على محارف عربية ولم ينتج عنه أي معرّف ASCII، تُستخدم القيمة البديلة `arabic`.

| الحروف | ASCII | الحروف | ASCII | الحروف | ASCII |
| --- | --- | --- | --- | --- | --- |
| `ا أ إ آ ٱ ء ع ى` | `a` | `ز` | `z` | `ق` | `q` |
| `ب` | `b` | `س ص` | `s` | `ك ک` | `k` |
| `ت ط` | `t` | `ش` | `sh` | `ل` | `l` |
| `ث` | `th` | `ظ` | `z` | `م` | `m` |
| `ج` | `j` | `غ` | `gh` | `ن` | `n` |
| `ح ه ة ہ ۀ ە` | `h` | `ف` | `f` | `و ؤ` | `w` |
| `خ` | `kh` | `پ` | `p` | `ي ی ئ` | `y` |
| `د ض` | `d` | `چ` | `ch` | `گ` | `g` |
| `ذ` | `dh` | `ژ` | `zh` | `ر` | `r` |

إذا تجاوز طول المعرّف `max_length`، يُقتطع عند آخر شرطة تقع ضمن الحد أو عنده،
مع حذف الشرطة نفسها. وإذا تجاوز المقطع الأول الحد، يُقتطع عند الحد مباشرةً.
تعني `None` عدم وضع حد، ويؤدي الصفر أو أي حد سالب إلى إرجاع سلسلة فارغة.

```python
from django_rtl_admin import arabic_slugify

assert arabic_slugify("مُقَدِّمَة ١٢") == "mqdmh-12"
assert arabic_slugify("مُقَدِّمَة ١٢", allow_unicode=True) == "مقدمة-12"
assert arabic_slugify("پژوهش ۱۴۰۳") == "pzhwhsh-1403"
assert arabic_slugify("مقدمة الكتاب", max_length=9) == "mqdmh"
assert arabic_slugify("مقدمة الكتاب", max_length=3) == "mqd"
```

لا تتحقق الدالة من تفرّد المعرّف. راجع [ملء معرّفات الروابط من النص العربي](admin-mixin.md#arabic-slug-prepopulation)
للتعرّف على التكامل مع لوحة الإدارة وقواعد التحقق.

::: django_rtl_admin.arabic_slugify
    options:
      heading_level: 3
      show_root_full_path: false

## معرّفات الروابط العربية في نماذج البيانات { #arabic-slugs }

استورد `arabic_slugify` من **`django_rtl_admin.slugs`** لتوليد معرّف رابط بحروف
Unicode أو وفق [نظام الرومنة المبسّط](romanize.md#simple-scheme). تحتفظ
[الدالة المستوردة من جذر الحزمة](#arabic-slugify) بوسائطها وقواعد النقحرة
السابقة. ولا تستعلم أيّ من الدالتين من قاعدة البيانات.

استخدم `ArabicSlugField` (المتاح أيضًا من جذر الحزمة) في نموذج البيانات لملء
معرّف الرابط الفارغ وتمييز القيم المولّدة عند التكرار. راجع
[معرّفات الروابط العربية](slugs.md) للاطّلاع على أمثلة التطبيع وتعريف الحقل
وقيود التفرّد ضمن النطاق ومعاينة المعرّف في لوحة الإدارة.

::: django_rtl_admin.slugs
    options:
      heading_level: 3
      members:
        - arabic_slugify
        - ArabicSlugField

## مفاتيح الفرز العربية { #arabic-sort-keys }

استخدم `arabic_sort_key(value)` مفتاحًا (`key`) للدالة `sorted()` في بايثون. تعيد نصًا
بأحرف صغيرة، أو نصًا فارغًا (`""`) عند `None`. تحذف الحركات (U+064B–U+065F وU+0670)
والتطويل (`ـ`) ومحارف `Bidi_Control` في يونيكود، وتحوّل `آ` و`أ` و`إ` و`ٱ` إلى `ا`،
و`ة` إلى `ه`، و`ى` و`ئ` إلى `ي`، و`ؤ` إلى `و`، والأرقام العربية الهندية والفارسية إلى
أرقام ASCII. الناتج مفتاح نصي للمقارنة، لا قيمة عددية ولا بديل عن الكتابة الأصلية.

```python
from django_rtl_admin import arabic_sort_key

assert arabic_sort_key("مَكْتَبَة ١٢") == arabic_sort_key("مكتبه ۱۲") == "مكتبه 12"
assert arabic_sort_key(None) == ""
titles = ["آفاق العلم", "أبواب المدينة", "إدارة الوقت"]
assert sorted(titles, key=arabic_sort_key) == ["أبواب المدينة", "إدارة الوقت", "آفاق العلم"]
```

ولفرز `QuerySet`، تبني `arabic_sort_expression(field_name)` تعبيرًا في Django ORM يطبّق
الاستبدالات نفسها بـ`Replace` ثم يحوّل الناتج إلى أحرف صغيرة بـ`Lower`. مثلًا، لنموذج
`Book` فيه حقل نصي باسم `title_ar`:

```python
from django_rtl_admin import arabic_sort_expression

by_title = arabic_sort_expression("title_ar")
ascending = Book.objects.order_by(by_title.asc(), "pk")
descending = Book.objects.order_by(by_title.desc(), "pk")
```

يستخدم PostgreSQL وMySQL 8 استدعاءات `REPLACE` متداخلة ثم `LOWER`. أما SQLite فيستخدم
استعلامًا فرعيًا `WITH` لتفادي حد عمق المحلل في الإصدارات الأقدم: تمرّر سلاسل `REPLACE`
قصيرة نتائجها من مرحلة إلى التالية، ثم يطبّق `SELECT` الأخير `LOWER`.

لا تُثبَّت أي collation مخصّصة. يحسب الاستعلام المفتاح لكل صف، لذلك قد لا يسرّع فهرس
عادي على العنوان هذا الفرز، ويعطي `pk` الثانوي العناوين المتساوية ترتيبًا ثابتًا.
وتبقى قاعدة البيانات هي التي تحدد الـcollation وتحويل حالة الأحرف وموضع `NULL`: بخلاف
دالة بايثون، يترك التعبير `NULL` كما هي. لا تفترض ترتيبًا متطابقًا بين قواعد البيانات
المختلفة ولا فرزًا قاموسيًا كاملًا. ولا تحتاج أيٌّ من الدالتين
[مزيج الإدارة](admin-mixin.md#arabic-changelist-ordering) ولا تغيّر النص المخزّن.

## مرشّح قائمة السجلات بحسب الحرف الأول { #arabic-initial-list-filter }

تعيد `arabic_initial_filter(field_name, *, title=None, parameter_name=None, include_latin=True, include_digits=True)`
فئةً ترث `ArabicInitialListFilter` لاستخدامها في `ModelAdmin.list_filter`.
مرّر اسم حقل نصي أو مسارًا عبر علاقة مثل `publisher__name_ar`. يأخذ `title`
افتراضيًا قيمة `verbose_name` للحقل الأخير (أي تسمية `name_ar` في هذا المثال)،
أما القيمة الافتراضية لـ`parameter_name` فهي `field_name.replace("__", "_") + "__initial"`.
مثلًا، يصبح اسم المعامل `title__initial` للحقل `title`، و`publisher_name_ar__initial`
للمسار `publisher__name_ar`. يمنع استبدال فواصل المسار Django من تفسير المعامل
في الرابط على أنه استعلام عبر علاقة. حدّد `title` لتغيير عنوان المرشّح في الشريط
الجانبي، أو `parameter_name` لتغيير اسم معامل الاستعلام في الرابط.

يمكنك أيضًا تعريف فئة ترث `ArabicInitialListFilter` مباشرةً. اضبط `field_name`
في تعريف الفئة ومرّر الفئة نفسها إلى `list_filter`:

```python
from django.contrib import admin

from django_rtl_admin import ArabicInitialListFilter


class PublisherInitialFilter(ArabicInitialListFilter):
    field_name = "publisher__name_ar"
    include_digits = False


class BookAdmin(admin.ModelAdmin):
    list_filter = (PublisherInitialFilter,)
```

عند ضبط `include_digits=False`، تندرج الأسماء التي تبدأ برقم ضمن فئة **أخرى**.
وينطبق الأمر نفسه على الأسماء التي تبدأ بحرف لاتيني عند ضبط `include_latin=False`.
راجع [مثال قائمة السجلات](admin-mixin.md#filter-by-arabic-initial) لاستخدام الدالة
بدلًا من تعريف فئة، ولمعرفة مصدر الخيارات وترتيبها.

## اختيار دالة العزل { #choosing-an-isolation-helper }

- تزيل `isolate()` أي محارف Unicode موجودة من نوع `Bidi_Control` وتحيط القيمة
  النصية كاملةً بمحارف العزل. استخدم `direction="ltr"` لمعرّف ثابت مثل رقم ISBN.
- تزيل `isolate_runs()` محارف Unicode الموجودة من نوع `Bidi_Control` وتعزل
  المقاطع معاكسة الاتجاه داخل النص العادي.
- الدالتان `mark_isolated()` و`mark_isolated_runs()` تنتجان HTML. أبقِ
  `autoescape=True` للنص غير الموثوق. تزيل `mark_isolated()` محارف `Bidi_Control`
  الموجودة عند إحاطة القيمة، ولا تعيد تهريب HTML المعلّم مسبقًا بأنه آمن. أما
  `mark_isolated_runs()` فتترك HTML الآمن دون تغيير كي لا تتلف الوسوم.
- تزيل `strip_isolates()` محارف Unicode الاثني عشر من نوع `Bidi_Control`
  (`ALM` و`LRM` و`RLM` و`LRE` و`RLE` و`PDF` و`LRO` و`RLO` و`LRI` و`RLI` و`FSI`
  و`PDI`). ولا تزيل HTML ولا محارف التحكم غير المتعلقة بالاتجاه.

```python
from django.utils import translation

from django_rtl_admin.bidi import isolate, mark_isolated_runs
from django_rtl_admin.formatting import format_number

reference = isolate("978-0-13-468599-1", direction="ltr")
with translation.override("ar-eg"):
    description = mark_isolated_runs("الإصدار v1.2.3")
    amount = format_number(1234.5, decimal_pos=2)
```

يُدرج العزل محارف Unicode لا عناصر HTML. طبّقه عند العرض لا قبل حفظ المعرّفات،
فقد تبقى محارف التحكم عند النسخ واللصق.

::: django_rtl_admin.bidi
    options:
      heading_level: 2
      members:
        - rtl_languages
        - is_rtl_language
        - current_direction
        - text_direction
        - has_mixed_direction
        - isolate
        - is_isolated
        - strip_isolates
        - mark_isolated
        - isolate_runs
        - mark_isolated_runs

## اقتطاع النص الآمن للاتجاهين { #bidi-safe-truncation }

يعدّ المرشحان `truncatechars` و`truncatewords` في Django نقاط الترميز ولا
يراعيان الاتجاه. عند اقتطاع عنوان عربي أو فارسي أو عبري قد يفصلان الحرف عن
حركاته، أو يقطعان اللام ألف أو تسلسل الإيموجي من منتصفه، أو يُسقطان محرف `PDI`
الذي يغلق العزل، أو يرسمان علامة الحذف عند بداية النص لا عند نهايته.

تعيد `truncate_text(value, length, *, unit="chars", ellipsis="…", isolate=True)`
نصًا عاديًا وتتجنب هذه المشكلات الأربع:

- يعدّ `unit="chars"` العناقيد الكتابية (grapheme clusters)، ويعدّ اللام مع
  ألفها عنقودًا واحدًا، فلا يُقسم أي عنقود. تُحتسب علامة الحذف ضمن `length`
  كما في `truncatechars`.
- يُبقي `unit="words"` أول `length` كلمة، والكلمات تفصل بينها مسافات Unicode،
  ثم يضيف علامة الحذف دون احتسابها. تبقى الكلمة الفارسية التي تحتوي على ZWNJ
  كلمة واحدة، ولا تتغير المسافات بين الكلمات المُبقاة.
- لا تُحتسب محارف التحكم المزدوجة (`LRI` و`RLI` و`FSI` و`PDI` و`LRE` و`RLE`
  و`PDF` و`LRO` و`RLO`) ضمن `length`. تبقى الأزواج السليمة، ويُحذف كل `PDI` أو
  `PDF` لا يغلق شيئًا، ويُغلق قبل علامة الحذف كل ما تركه القطع مفتوحًا، فتكون
  النتيجة متوازنة دائمًا.
- عند ضبط `isolate=True` يُحاط النص المقتطع بـ`FSI`…`PDI`. فتتبع علامة الحذف
  اتجاه النص: إلى يسار العربية وإلى يمين الإنجليزية، أيًّا كان اتجاه الصفحة،
  حتى لو وقع القطع داخل مقطع لاتيني. والقيمة المحاطة أصلًا بعزل واحد تحتفظ به،
  وتوضع علامة الحذف داخله. يتجاوز `FSI` محتوى العزل المتداخل عند البحث عن أول
  محرف قوي الاتجاه، لذا يُضاف `RLM` بعد `FSI` مباشرةً إذا لم يكن النص من اليمين
  إلى اليسار إلا داخل عزل متداخل.
- يُعاد النص الذي لا يتجاوز الطول المطلوب كما هو، دون علامة حذف ودون عزل.
  الاستثناء الوحيد قيمة محارف التحكم فيها غير متوازنة، فتُعاد موازنتها.

```python
from django_rtl_admin import truncate_text
from django_rtl_admin.bidi import FSI, LRI, PDI

title = "مُقَدِّمَة ابن خلدون"
assert truncate_text(title, 6) == FSI + "مُقَدِّمَة…" + PDI
assert truncate_text(title, 2, unit="words") == FSI + "مُقَدِّمَة ابن…" + PDI
assert truncate_text(title, 6, isolate=False) == "مُقَدِّمَة…"
assert truncate_text(title, 40) == title
assert truncate_text("سلامة", 3) == FSI + "سلا…" + PDI

versioned = "كتاب " + LRI + "v1.2.3-beta" + PDI + " الجديد"
assert truncate_text(versioned, 9) == FSI + "كتاب " + LRI + "v1." + PDI + "…" + PDI
```

يجب أن يكون `length` عددًا صحيحًا غير سالب؛ وترفع القيمة السالبة أو قيمة `unit`
غير المعروفة `ValueError`. يعيد الطول `0` سلسلة فارغة للنص الذي يتجاوزه، ولا
يتسع الطول `1` إلا لعلامة الحذف. وتصبح `None` سلسلة فارغة. النتيجة غير مهرَّبة:
استخدم في القوالب
[المرشحين `bidi_truncatechars` و`bidi_truncatewords`](template-tags.md#bidi_truncatechars).

تُحدَّد العناقيد الكتابية بالنمط `\X` من الحزمة الاختيارية `regex` إن كانت
مثبتة، مثلًا عبر `pip install "django-rtl-admin[graphemes]"`. وبدونها تُستخدم
آلية بديلة مدمجة تُبقي العلامات المركّبة (الحركات العربية والنقاط العبرية
ومحدِّدات التنويع) و`ZWNJ` و`ZWJ` ومعدِّلات الإيموجي وتسلسلات الإيموجي المربوطة
بـ`ZWJ` وأزواج الأعلام ملتصقة بما قبلها. لا تطبّق الآلية البديلة قاعدة الحروف
المركبة في الخطوط الهندية؛ ثبّت `regex` إن كنت تقتطع نصوصًا بتلك الخطوط.

### الدالة `truncated_display` { #truncated-display }

تعيد `truncated_display(field_name, length, *, unit="chars", ellipsis="…",
isolate=True, description=None, ordering=None)` كائنًا قابلًا للاستدعاء يوضع في
`ModelAdmin.list_display` ويعرض الحقل بعد تمريره على `truncate_text()`.
`field_name` اسم حقل أو خاصية أو طريقة بلا وسائط، ويجوز أن يمرّ عبر العلاقات.
يُعرض للحقل ذي `choices` نصُّ الخيار، وتُترك `None` لتعرض لوحة الإدارة مكانها
`empty_value_display`.

```python
from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from django_rtl_admin import truncated_display


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = (
        truncated_display("title_ar", 40, description=_("العنوان")),
        truncated_display("publisher__name_ar", 3, unit="words"),
        "isbn",
    )
```

يتصرف العمود كالحقل الذي يعرضه:

- قيمة `admin_order_field` هي `field_name`، فيبقى الفرز من ترويسة العمود
  متاحًا. مرّر `ordering="other_field"` للفرز بحقل آخر، أو `ordering=False`
  لخاصية أو طريقة لا تستطيع قاعدة البيانات الفرز بها.
- قيمة `short_description` هي `description`. وعند حذفها يُستخدم الجزء الأخير
  من `field_name` مع وضع مسافات مكان الشرطات السفلية، وهي التسمية التي
  يشتقها Django لحقل بلا `verbose_name`. لا تعرف الدالة النموذج، فمرّر
  `description` لعرض `verbose_name` مترجم.
- قيمة `__name__` هي `field_name`. فتحتفظ الخلية بفئة CSS ‏`field-<name>`،
  ويصدّر [`export_as_csv`](#csv-export) القيمة الكاملة لا المقتطعة.

لا حاجة إلى مزيج. ويترك `BidiSafeAdminMixin` هذا الكائن كما هو.

::: django_rtl_admin.truncate
    options:
      heading_level: 3
      members:
        - truncate_text
        - truncated_display

## التنسيق بحسب الإعدادات المحلية { #locale-aware-formatting }

ثبّت `django-rtl-admin[babel]` لاستخدام فواصل CLDR وأنماطها للعملات والتواريخ.
في غياب Babel أو عند ضبط `USE_BABEL=False`، يستخدم تنسيق الأعداد جدول CLDR
مضمّنًا لتحديد فاصل الآلاف والفاصل العشري وطريقة تجميع الأرقام وأشكالها بما يطابق
مخرجات Babel للإعدادات المحلية المدعومة. ولا يستخدم تنسيق Django مع تحويل الأرقام
إلا للإعدادات التي لا يغطيها الجدول. ويظل تنسيق التاريخ والوقت من اختصاص Django
في هذا المسار البديل. تُراعى قيمة `language` الصريحة في جميع الحالات.

استخدم `short` أو `medium` أو `long` أو `full` لتحديد نمط التاريخ أو التاريخ
والوقت على نحو يعمل مع Babel وDjango. في المسار البديل يبحث Django عن الأنماط
في وحدات التنسيق الخاصة باللغة المطلوبة. وتسبق وحدات المشروع المحددة في
`FORMAT_MODULE_PATH` وحدات Django المضمّنة. للتواريخ ولقيم التاريخ والوقت،
يختار `short` التنسيق المختصر، وتختار `medium` و`long` و`full` التنسيق المعتاد.
إذا لم تُعرّف الإعدادات المحلية `DATETIME_FORMAT`، يُجمع `DATE_FORMAT` مع
`TIME_FORMAT`. وإذا غاب `SHORT_DATETIME_FORMAT`، يُجمع `SHORT_DATE_FORMAT` مع
`TIME_FORMAT`. تسدّ أنماط CLDR المضمّنة الفجوات للأردية (`ur`) وللأويغورية (`ug`)
عندما لا يتضمن Django وحدة تنسيق للأويغورية (في 4.2). وإذا لم تغطِّ وحدات اللغة
ولا الجدول اللغة المطلوبة، تبقى قيم Django الافتراضية ساريةً.

في المسار البديل، تستخدم `format_time()` قيمة `TIME_FORMAT` للإعدادات المحلية
في الأنماط الأربعة المسماة. لطلب تنسيق معيّن، مرّر سلسلة تنسيق من Django إلى
`fmt`، مثل `H:i:s` للساعات والدقائق والثواني. تظل Babel تستخدم أنماطها المسماة
وأنماط CLDR للتواريخ والأوقات، ولا يختلف تحويل الأرقام بين المسارين.

عند ضبط `USE_TZ=True`، تحوّل `format_datetime()` و`format_time()` قيم `datetime`
التي تتضمّن معلومات المنطقة الزمنية إلى المنطقة الزمنية النشطة في Django باستخدام
`django.utils.timezone.localtime()` في مسار Babel ومسار Django البديل. ويضبط
مرشّحا القوالب `l10n_datetime` و`l10n_time` الخاصية `expects_localtime=True`،
فيحترمان `{% localtime off %}`. تبقى قيم `datetime` و`time` التي لا تتضمّن
معلومات المنطقة الزمنية، وقيم `date` المجرّدة، دون تغيير.

يتحكم `NUMERALS` في أشكال الأرقام، لا في جميع الفواصل. تحوّل
`transliterate_digits()` الأرقام بين `latn` و`arab` و`arabext` دون تغيير علامات
الترقيم. ويستدعي [مزيج الإدارة](admin-mixin.md#changelist-digit-localization)
`transliterate_digits(text, numbering_system())` على خلايا قائمة السجلات العددية
والزمنية المؤهلة عند تفعيل `LOCALIZE_CHANGELIST_DIGITS` أو `bidi_local_digits`،
مع الإبقاء على فواصل Django كما هي. تعيد دوال التنسيق نصًا؛ طبّق العزل عليه بشكل مستقل عند الحاجة.

تنسّق `format_timedelta()` مدةً من نوع `timedelta` أو عددًا من الثواني وفق أنماط
الوحدات في CLDR. وفي غياب Babel تستخدم نصوص `timesince` المترجمة في Django.
تطابق وسائطها `granularity` و`threshold` و`add_direction` و`format` وسائط
`babel.dates.format_timedelta`. وتنسّق `format_filesize()` عدد البايتات باستخدام
قوى 1000 افتراضيًا أو قوى 1024 عند ضبط `binary=True`. وتُستخدم أسماء الوحدات
المترجمة في Django في كلا المسارين.

::: django_rtl_admin.formatting
    options:
      heading_level: 2
      members:
        - arabic_search_regex
        - arabic_sort_key
        - arabic_sort_expression
        - numbering_system
        - normalize_numeric_input
        - transliterate_digits
        - format_number
        - format_currency
        - format_percent
        - format_timedelta
        - format_filesize
        - format_date
        - format_datetime
        - format_time
        - format_hijri_date

## كتابة الأعداد والمبالغ بالحروف العربية { #arabic-words }

استخدم `amount_to_arabic_words()` لطباعة إجمالي الفاتورة أو الإيصال بالحروف
العربية، أيًّا كانت اللغة النشطة. تقبل الدالة قيمة `Decimal` أو عددًا صحيحًا أو
نصًّا بالأرقام الغربية أو العربية الهندية أو الفارسية. استخدم `.` أو `٫` فاصلًا
عشريًّا، و`٬` لتجميع الآلاف؛ لا تُقبل الفاصلة الإنجليزية. تُقرّب الدالة المبلغ
إلى عدد الخانات العشرية للعملة، وعند التعادل تُقرّب بعيدًا عن الصفر. يُحذف
الجزء الصحيح أو الكسري إذا كان صفرًا، إلا إذا كان كلاهما صفرًا؛ ففي الريال
السعودي مثلًا يكون الناتج «صفر ريال فقط». تُختَم العبارة بـ«فقط» ما لم تمرّر
`only=False`. وتبدأ المبالغ السالبة بكلمة «سالب» إلا إذا أصبح المبلغ صفرًا بعد التقريب.

الرموز المضمّنة هي `SAR` (الافتراضي) و`AED` و`KWD` و`QAR` و`BHD` و`OMR`
و`EGP` و`JOD` و`USD`، دون تمييز بين الحروف الكبيرة والصغيرة. تستخدم العملات
`KWD` و`BHD` و`OMR` و`JOD` ثلاث خانات عشرية، وتستخدم سائر العملات خانتين.
تتبع صيغة اسم العملة الجزء الأخير من العدد: «ثلاثة دنانير» و«أحد عشر دينارًا»
و«مائة دينار».

تقبل `number_to_arabic_words()` عددًا صحيحًا. وتشير `gender` إلى جنس
**الاسم المعدود**؛ فنقول «ثلاثة كتب» و«ثلاث فواتير». مرّر `ordinal=True`
لكتابة ترتيب مثل «الحادية والعشرون». وفي الوضع الترتيبي يُكتب الصفر «الصفر»
للمذكّر والمؤنّث. وتُكتب المئات والمراتب الأعلى بصيغة العدد الأصلي المعرّف.
تقبل الدالتان قيمًا مطلقة
أقل من `10**15` (بعد تقريب المبالغ)، وترفعان `ValueError` عند الإدخال غير الصالح.

```python
from decimal import Decimal

from django_rtl_admin import amount_to_arabic_words, number_to_arabic_words

assert number_to_arabic_words(3, gender="feminine") == "ثلاث"
assert number_to_arabic_words(21, gender="feminine", ordinal=True) == "الحادية والعشرون"
assert number_to_arabic_words(0, ordinal=True) == "الصفر"
assert number_to_arabic_words(0, gender="feminine", ordinal=True) == "الصفر"
assert amount_to_arabic_words("٠٫٥٠", "SAR") == "خمسون هللةً فقط"
assert amount_to_arabic_words(102_000, "SAR") == "مائة ألف وألفا ريال فقط"
assert amount_to_arabic_words("٢٫٠٥", "SAR") == "ريالان اثنان وخمس هللات فقط"
assert amount_to_arabic_words(Decimal("11.02"), "EGP") == "أحد عشر جنيهًا وقرشان اثنان فقط"
```

لتعريف عملة مخصّصة، مرّر قاموسًا بدلًا من الرمز. حدّد عدد الخانات العشرية
`minor_digits` (من 0 إلى 15)، وصيغ الوحدة الرئيسية `major` والفرعية `minor`.
اكتب المفرد النكرة والمثنّى المرفوع. تُشتقّ عادةً صيغة المفرد المنصوب من
المفرد، لكن يمكنك تحديد `accusative` لصيغة غير قياسية أو لاسم من أكثر من كلمة.

```python
syp = {
    "minor_digits": 2,
    "major": {"singular": "ليرة", "dual": "ليرتان", "plural": "ليرات", "gender": "feminine"},
    "minor": {"singular": "قرش", "dual": "قرشان", "plural": "قروش", "gender": "masculine"},
}
assert amount_to_arabic_words("1.03", syp, only=False) == "ليرة واحدة وثلاثة قروش"
```

راجع [مرشّحات الكتابة بالحروف العربية](template-tags.md#arabic-wording-filters)
لاستخدام الدالتين في القوالب.

## التواريخ الهجرية { #hijri-dates }

تحتاج مواقع الإدارة في السعودية والخليج عادةً إلى تقويم أم القرى، وهو تقويم
لا توفّره Babel. تحوّل الدالتان `to_hijri()` و`from_hijri()` بين التاريخ
الميلادي والجدول الرسمي لتقويم أم القرى للسنوات 1343–1500 هـ
(1 أغسطس 1924 إلى 16 نوفمبر 2077 م) دون إضافة أي اعتماد وقت التشغيل. وترفع
التواريخ خارج هذا النطاق `ValueError`، وتقبل `to_hijri()` أيضًا قيمة
`datetime`، فتحوّل القيم الواعية بالمنطقة الزمنية إلى المنطقة النشطة عند
ضبط `USE_TZ=True`.

`HijriDate` فئة بيانات مجمّدة تضم `year` و`month` و`day` و`month_length`.
وتعرض `format_hijri_date()` أسماء الأشهر كاملة: بالعربية لـ`ar`، والفارسية
لـ`fa`، والأردية لـ`ur`، وبالنقحرة الإنجليزية لغيرها. يكتب النمط `long`
اليوم والشهر والسنة، ويضيف `medium` صفرًا بادئًا لليوم، ويكتب `short`
بالصيغة `dd/mm/yyyy`. وتتبع الأرقام `NUMERALS` ونظام ترقيم اللغة، وتُضاف
لاحقة العصر (`هـ` أو `هجری قمری` أو `ہجری` أو `AH`) ما لم تُضبط
`suffix=False`.

```python
from datetime import date

from django_rtl_admin import format_hijri_date, from_hijri, to_hijri

hijri = to_hijri(date(2024, 3, 11))
assert (hijri.year, hijri.month, hijri.day) == (1445, 9, 1)
assert from_hijri(1445, 9, 1) == date(2024, 3, 11)
assert format_hijri_date(date(2024, 3, 11), language="ar-eg") == "١ رمضان ١٤٤٥ هـ"
assert format_hijri_date(date(2024, 3, 11), language="en", suffix=False) == "1 Ramadan 1445"
```

استخدم في القوالب المرشّح `hijri_date` بعد `{% load rtl_admin %}`:

```html
{% load rtl_admin %}
{{ book.published_on|hijri_date }}
{{ book.published_on|hijri_date:"short" }}
```

::: django_rtl_admin.hijri
    options:
      heading_level: 3
      members:
        - HijriDate
        - to_hijri
        - from_hijri

### إدخال التاريخ الهجري في النماذج { #hijri-date-forms }

استخدم `HijriDateField` عندما تريد أن **يُدخل** المستخدم تاريخًا هجريًا، لا أن
يرى التاريخ الميلادي معروضًا بالتقويم الهجري فحسب. هذا حقل لنموذج الإدخال في
Django؛ وتكون قيمته في `cleaned_data` تاريخًا ميلاديًا من النوع `datetime.date`
يصلح للحفظ في حقل `models.DateField` عادي. لا حاجة لتعديل نموذج البيانات أو
ترحيل قاعدة البيانات. مثلًا، إذا أدخل المستخدم أول رمضان ١٤٤٥ هـ تاريخًا للنشر،
يُحفظ ١١ مارس ٢٠٢٤ م ويظهر بالتقويم الهجري عند فتح نموذج التعديل.

```python
from datetime import date

from django import forms

from django_rtl_admin import HijriDateField, parse_hijri_date


class PublicationForm(forms.Form):
    published_on = HijriDateField(min_date=date(2024, 1, 1), max_date=date(2024, 12, 31))


form = PublicationForm({"published_on": "١٤٤٥/٠٩/٠١"})
assert form.is_valid()
assert form.cleaned_data["published_on"] == date(2024, 3, 11)
assert parse_hijri_date("۱۴۴۵-۹-۱") == date(2024, 3, 11)
```

تقرأ `parse_hijri_date(text)` التاريخ بترتيب **السنة ثم الشهر ثم اليوم**: أربع
خانات للسنة وخانة أو خانتان لكلٍّ من الشهر واليوم. استخدم الفاصل نفسه في الموضعين:
شرطة مائلة `/` أو شرطة `-` أو نقطة `.` أو مسافة واحدة أو أكثر. تُقبل الأرقام اللاتينية (`1445/09/01`)
والعربية الهندية (`١٤٤٥/٠٩/٠١`) والفارسية (`۱۴۴۵/۰۹/۰۱`) أيًّا كانت لغة
الواجهة. تُهمَل الفراغات عند طرفَي النص ومحارف التحكم في اتجاه الكتابة. لا تحاول
الدالة تخمين التقويم، ولا تقرأ أسماء الشهور، ولا تقبل ناتج
`format_hijri_date(..., fmt="short")` الذي يبدأ باليوم.

أداة الإدخال الافتراضية `HijriDateWidget` حقل نصي، لا أداة اختيار تاريخ من تقويم
المتصفح. يُكتب التاريخ من اليسار إلى اليمين (`dir="ltr"`)، مع طلب لوحة أرقام
(`inputmode="numeric"`) وإظهار `1447/03/15` مثالًا في الحقل الفارغ. يعرض الحقل
القيمة الميلادية الأولية أو التاريخ الهجري المُدخل بصيغة `YYYY/MM/DD` متى كان
صالحًا، بأرقام اللغة النشطة أو بالأرقام المحدّدة عبر `NUMERALS`. لا يُعدّ تبديل
شكل الأرقام وحده تعديلًا للتاريخ. وإذا تعذّرت قراءة النص، يبقى في الحقل لتصحيحه.

يعتمد الحقل جدول تقويم أم القرى السعودي، لا قاعدة حسابية تقريبية. يبدأ الجدول
في أول محرّم ١٣٤٣ هـ وينتهي في ٣٠ ذي الحجة ١٥٠٠ هـ، ويشمل اليومين (من
١ أغسطس ١٩٢٤ إلى ١٦ نوفمبر ٢٠٧٧ م). يتوقّف قبول اليوم على الشهر **والسنة**؛
فيصحّ إدخال ٣٠ رمضان لسنة ١٤٤٥ هـ، ولا يصحّ لسنة ١٤٤٦ هـ. لتضييق النطاق،
مرّر إلى `min_date` أو `max_date` أو كليهما تاريخًا **ميلاديًا** من النوع
`datetime.date`؛ يقارن الحقل التاريخ بالحدود بعد تحويله، ويقبل يومَي البداية والنهاية.

ترفع `parse_hijri_date()` عند رفض النص استثناء `ValueError`، وتبيّن خاصيته
`.code` السبب: `invalid_characters` أو `invalid_format` أو `year_range` أو `invalid_month` أو `invalid_day`.
أما الحقل فيرفع `ValidationError` الخاص بـDjango. لمعرفة سبب الخطأ في النموذج، اقرأ
`form.errors.as_data()["published_on"][0].code` بدلًا من مقارنة نصّ الرسالة المترجَم:

| رمز الخطأ | كيفية التصحيح |
| --- | --- |
| `required` | أدخل تاريخًا، أو اضبط `required=False` للسماح بترك الحقل فارغًا، فتكون قيمته `None`. |
| `invalid_characters` | استخدم الأرقام والفواصل المقبولة فقط. |
| `invalid_format` | اكتب السنة ثم الشهر ثم اليوم، واستخدم الفاصل نفسه في الموضعين. |
| `year_range` | اختر سنة يغطيها جدول أم القرى (من ١٣٤٣ إلى ١٥٠٠ هـ). |
| `invalid_month` | اختر شهرًا من ١ إلى ١٢. |
| `invalid_day` | اختر يومًا موجودًا في ذلك الشهر من تلك السنة الهجرية. |
| `min_date`، `max_date` | التاريخ صحيح لكنه أسبق من الحدّ الأدنى المحدّد للحقل أو بعد الحدّ الأقصى. |

لتفعيل الإدخال الهجري في فئة `ModelAdmin` بعينها، مرّر `hijri_date_formfield`
إلى `form_class`. لو مرّرت `HijriDateField` مباشرةً لبقيت أداة التقويم الميلادي
`AdminDateWidget` التي تورّثها لوحة الإدارة. أما الدالة فتضع `HijriDateWidget`
مكان الأداة الافتراضية وتُبقي أيّ أداة مخصّصة. لا تحتاج إلى مزيج.

```python
from django.contrib import admin
from django.db import models

from django_rtl_admin import hijri_date_formfield

from .models import Book


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    formfield_overrides = {models.DateField: {"form_class": hijri_date_formfield}}
```

لإنشاء حقل واحد، استدعِ `hijri_date_formfield(Book._meta.get_field("published_on"))`.
تعتمد الدالة على `db_field.formfield(**kwargs)`، فتحتفظ بتسمية الحقل والنص
الإرشادي وإعداد `blank` من نموذج البيانات. ويمكن تمريرها إلى `formfield_callback`
أيضًا؛ فهي تترك لـDjango إنشاء حقول الإدخال المعتادة للأنواع الأخرى.

### مرشّح قائمة السجلات بالتاريخ الهجري { #hijri-date-list-filter }

لا يتيح `DateFieldListFilter` و`date_hierarchy` في Django تصفّح قائمة السجلات
إلا بفترات ميلادية. أما `HijriDateListFilter` فيعرض فترات بتقويم أم القرى لحقل
من النوع `DateField` أو `DateTimeField`. تبقى القيم المخزّنة في العمود ميلادية،
فلا حاجة لتعديل نموذج البيانات أو ترحيل قاعدة البيانات.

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

يعرض الشريط الجانبي الخيارات التالية بهذا الترتيب:

| الخيار | الصفوف المعروضة | الرابط |
| --- | --- | --- |
| أي تاريخ | كل الصفوف؛ يلغي هذا الخيار المرشّح. | بلا أيٍّ من المعاملين |
| اليوم | تاريخ اليوم في المنطقة الزمنية الحالية. | `?published_on__hijri_year=today` |
| الشهر الهجري الحالي | الشهر الهجري الذي يقع فيه اليوم. | `?published_on__hijri_year=this-month` |
| الشهر الهجري الماضي | الشهر الذي يسبقه. وفي محرّم يكون شهر ذي الحجة من السنة السابقة. | `?published_on__hijri_year=last-month` |
| السنة الهجرية الحالية | السنة الهجرية التي يقع فيها اليوم، من أول محرّم إلى آخر يوم من ذي الحجة. | `?published_on__hijri_year=this-year` |
| سنة هجرية، مثل `١٤٤٥` | تلك السنة. وعند اختيارها تظهر تحتها شهورها الاثنا عشر. | `?published_on__hijri_year=1445` |
| شهر من السنة المختارة، مثل `رمضان ١٤٤٥` | ذلك الشهر. | `?published_on__hijri_year=1445&published_on__hijri_month=9` |

**الخيارات النسبية والثابتة.** الخيارات «اليوم» و«الشهر الهجري الحالي» و«الشهر
الهجري الماضي» و«السنة الهجرية الحالية» نسبية. تحمل روابطها كلمة محجوزة بدل
الأرقام، ويحدّد المرشّح معناها في كل طلب بحسب تاريخ اليوم في المنطقة الزمنية
الحالية. فإذا حفظت رابط «الشهر الهجري الحالي» في المفضّلة وفتحته في رمضان عرض
صفوف رمضان، وإذا فتحته بعد شهر عرض صفوف شوال. أما خيار السنة أو الشهر فثابت:
يحمل رابطه الأرقام، فيعرض `رمضان ١٤٤٥` الصفوف نفسها متى فُتح. والخيار المميَّز
في القائمة هو الخيار الذي يسمّيه الرابط. لذلك يبقى «الشهر الهجري الحالي» وخيار
الشهر الحالي نفسه خيارين مختلفين، حتى حين يعرضان الصفوف نفسها، ولا يفتح الخيار
النسبي قائمة الشهور.

السنوات المعروضة هي السنوات الهجرية التي فيها صف واحد على الأقل، من الأحدث إلى
الأقدم. تقف القائمة عند خمس سنوات، ويغيّر الوسيط `years` هذا الحدّ. ولا تظهر أي
سنة إذا كان الجدول فارغًا. وتظهر السنة الواردة في الرابط دائمًا، حتى لو خلت من
الصفوف أو تجاوزت الحدّ، ليبقى الاختيار الحالي وشهوره أمام المستخدم. وإذا وقع
تاريخ اليوم خارج نطاق جدول أم القرى، لا تظهر الخيارات النسبية الأربعة وتُهمَل
كلماتها المحجوزة.

يكفي استعلام واحد لمعرفة السنوات. إذا عرّف نموذج البيانات فهرسًا يبدأ بهذا
العمود (`db_index=True` أو `unique=True` أو أول حقل في أحد عناصر `Meta.indexes`)
ولم تُضِف `get_queryset()` في فئة الإدارة أي شرط، يبحث الاستعلام في الفهرس مرة
واحدة لكل سنة من سنوات الجدول، فلا تزيد تكلفته بزيادة عدد الصفوف. وفي غير ذلك
يقرأ العمود مرة واحدة، كما تفعل قائمة السنوات في `date_hierarchy`. أنشئ فهرسًا
للعمود إذا كان الجدول كبيرًا.

تعيد `hijri_date_filter(field_name, *, title=None, years=None)` الزوج
`(field_name, filter class)` الذي يقبله `list_filter`: ضع الناتج في القائمة كما
هو، لا داخل زوج آخر. الوسيط `field_name` اسم حقل أو مسار عبر علاقة مثل
`order__paid_at`. ويحلّ `title` محلّ `verbose_name` للحقل عنوانًا للمرشّح في
الشريط الجانبي. يجب أن يكون `years` عددًا صحيحًا موجبًا؛ وأي قيمة أخرى ترفع
`ImproperlyConfigured`، وكذلك الحقل الذي ليس `DateField` ولا `DateTimeField`.
ويمكنك أيضًا تعريف فئة ترث `HijriDateListFilter` وضبط `title` أو `years` فيها.

**التسميات.** التسميات الخمس الثابتة مترجمة في كل ملفات الترجمة المرفقة بالحزمة.
وتتبع أسماء الشهور ما تفعله `format_hijri_date()`: بالعربية لـ`ar`، والفارسية
لـ`fa`، والأردية لـ`ur`، وبالنقحرة الإنجليزية لغيرها. وتُكتب السنوات وأعداد
الصفوف بأرقام اللغة النشطة، أو بالأرقام المحدّدة عبر `NUMERALS`. وكما في بقية
الحزمة، تعطي `ar-eg` و`ar-sa` الصورة `١٤٤٥`، أما `ar` وحدها فتعطي `1445` ما لم
تضبط `NUMERALS` على `"arab"`.

**معاملات الرابط.** يقرأ المرشّح معاملين: `<field>__hijri_year`
و`<field>__hijri_month`. السنة أربع خانات بأرقام ASCII من 1343 إلى 1500، أو إحدى
الكلمات المحجوزة `today` و`this-month` و`last-month` و`this-year` مكتوبةً بهذا
الشكل تمامًا. والشهر عدد من 1 إلى 12 بأرقام ASCII، ولا يُعتدّ به إلا مع سنة
رقمية. وإذا كان الحقل مسارًا عبر علاقة، كان المسار كله بادئة الاسم:
`order__paid_at__hijri_year`. وكل قيمة أخرى تُهمَل: تُفتح الصفحة كالمعتاد بلا
رسالة خطأ ولا إعادة توجيه. وإذا تكرّر المعامل، أُخذت قيمته الأخيرة.

| معاملات الرابط | النتيجة |
| --- | --- |
| `?published_on__hijri_year=1445` | سنة ١٤٤٥. |
| `?published_on__hijri_year=1445&published_on__hijri_month=9` | رمضان ١٤٤٥. |
| `?published_on__hijri_year=1445&published_on__hijri_month=13` | سنة ١٤٤٥؛ يُهمَل الشهر. |
| `?published_on__hijri_year=this-month&published_on__hijri_month=9` | الشهر الهجري الحالي؛ يُهمَل الشهر المرافق لكلمة محجوزة. |
| `?published_on__hijri_year=1501` أو `?published_on__hijri_year=abc` | لا يُطبَّق المرشّح. |
| `?published_on__hijri_month=9` | لا يُطبَّق المرشّح: لا معنى للشهر دون سنة صالحة. |

يبني المرشّح روابطه من الكلمات المحجوزة والأرقام التي تحقّق منها فقط. فلا تظهر
القيمة المهمَلة أو المكرّرة في تسمياته ولا في روابطه. وإذا اجتمع في الصفحة
مرشّحان هجريان، لم تحمل روابط أحدهما من الآخر إلا اختياره الصالح. أما الروابط
التي ينشئها Django نفسه، كروابط الفرز والتنقل بين الصفحات والمرشّحات الأخرى،
فتكرّر معاملات الرابط الحالي كما تفعل مع أي معامل.

**استعلام قاعدة البيانات.** يتحوّل كل خيار إلى نطاق ميلادي نصف مفتوح
`[start, end)` يُحسب بالدالتين `to_hijri()` و`from_hijri()` وحدهما. نهاية الشهر
هي أول يوم من الشهر الذي يليه، فلا تحتاج الشهور ذات ٢٩ يومًا أو ٣٠ يومًا ولا
الانتقال إلى سنة جديدة إلى معالجة خاصة:

```python
from datetime import date

from django_rtl_admin import from_hijri

# ?published_on__hijri_year=1445&published_on__hijri_month=9
start, end = from_hijri(1445, 9, 1), from_hijri(1445, 10, 1)
assert (start, end) == (date(2024, 3, 11), date(2024, 4, 10))
# Book.objects.filter(published_on__gte=start, published_on__lt=end)
```

تجري المقارنة على العمود المخزّن نفسه، دون `__date` أو `__year` أو أي دالة
تاريخ في قاعدة البيانات، فتستطيع قاعدة البيانات استخدام فهرس ذلك العمود.

في حقل `DateTimeField` يكون حدّا النطاق منتصفَي ليل. عند ضبط `USE_TZ=True`
يُحسب منتصف الليل في المنطقة الزمنية الحالية في Django، ويكون «اليوم» هو
التاريخ الحالي في تلك المنطقة. فالكتاب المحفوظ في الساعة 21:30 بتوقيت UTC يوم
10 مارس 2024 يقع في رمضان ١٤٤٥ إذا كانت المنطقة الزمنية الحالية `Asia/Riyadh`،
حيث يكون التاريخ قد صار 11 مارس، ويقع في شعبان ١٤٤٥ إذا كانت `UTC`. وعند ضبط
`USE_TZ=False` يكون الحدّان قيمتَي `datetime` بلا منطقة زمنية. ويبدأ اليوم
الهجري عند منتصف الليل، كما في `to_hijri()`، لا عند غروب الشمس.

في Django 5.0 وما بعده يدعم المرشّح
[أعداد الصفوف بجوار الخيارات](https://docs.djangoproject.com/en/stable/ref/contrib/admin/filters/#facet-filters):
عند تفعيل `show_facets`، يظهر بجوار كل خيار عدد الصفوف التي يعرضها.

::: django_rtl_admin.hijri_filters
    options:
      heading_level: 4
      members:
        - HijriDateListFilter
        - hijri_date_filter

## تصدير CSV { #csv-export }

`export_as_csv(modeladmin, request, queryset)` هو إجراء إدارة في Django يصدّر
الصفوف المحددة إلى دفق CSV بترميز UTF-8 آمن للجداول الإلكترونية. يعمل مع أي
`ModelAdmin`؛ ولا يتطلب `BidiSafeAdminMixin`. راجع
[دليل مزيج الإدارة](admin-mixin.md#csv-export) لمعرفة كيفية إضافته إلى
`actions` وقائمة السلوك الكاملة.

تعيد `make_csv_export_action(fields=None, *, filename=None, digits="latn",
header="verbose", bom=True, delimiter=",")` الإجراء نفسه بخيارات مخصصة.
وترفع قيم `digits` أو `header` أو `delimiter` غير الصالحة `ValueError`.

```python
from django_rtl_admin import export_as_csv, make_csv_export_action

native_digits = make_csv_export_action(digits="native", delimiter=";")
```

الإجراءان مزخرفان بـ`admin.action(permissions=["view"])` وبتسمية مترجمة،
ويتحققان من صلاحية عرض النموذج (`PermissionDenied` خلاف ذلك)، ويبثّان الصفوف
عبر `StreamingHttpResponse` و`QuerySet.iterator()`، ويزيلان محارف التحكم في
الاتجاهين في Unicode، ويحوّلان الأرقام العربية-الهندية والفارسية باستخدام
`transliterate_digits()` (مع إبقاء خلايا التاريخ/التاريخ مع الوقت/الوقت بصيغة
ISO 8601 بأرقام ASCII)، ويكتبان التواريخ والتواريخ مع الأوقات بصيغة ISO 8601 في
المنطقة الزمنية الحالية، ويحلّان عمليات البحث المرتبطة `field__subfield` في كل
إصدارات Django المدعومة، ويضيفان فاصلة عليا بادئة إلى الخلايا التي تبدأ بـ`=`
أو `+` أو `-` أو `@` أو محرف الجدولة أو إرجاع السطر، ويرسلان اسم ملف
`Content-Disposition` مرمّزًا وفق RFC 6266 مع بادئة UTF-8 BOM افتراضيًا. ويحصل
كل إجراء من المصنع على `__name__` مميز مشتق من خياراته، لذا يمكن لعدة إجراءات
أن تشترك في `ModelAdmin` واحد.

::: django_rtl_admin.actions
    options:
      heading_level: 3
      members:
        - export_as_csv
        - make_csv_export_action


## استيراد CSV { #csv-import }

تعيد `read_arabic_csv(file, *, encoding=None, delimiter=None)` مكرّرًا من نوع
`Iterator[dict[str, str]]`، ومفاتيح كل قاموس هي عناوين الأعمدة في الصف الأول.
مرّر ملفًا ثنائيًا أو ملفًا نصيًا مفتوحًا باستخدام `newline=""` كي تبقى نهايات
الأسطر داخل الحقول المقتبسة على حالها.

- عند قراءة ملف ثنائي مع `encoding=None`، تدلّ علامة ترتيب البايتات (BOM)
  الخاصة بترميز UTF-8 على استخدام ذلك الترميز. من دون هذه العلامة، تُجرَّب
  القراءة بترميز UTF-8 بتحقّق صارم، ثم بترميز Windows-1256. لتحديد ترميز ملف
  ثنائي صراحةً، مرّره عبر `encoding`؛ أما الملف النصي فقد فُكَّ ترميزه بالفعل.
- عند ضبط `delimiter=None`، تبحث الدالة عن الفاصلة الإنجليزية أو الفاصلة
  المنقوطة أو محرف الجدولة أو الفاصلة العربية (`،`). وتستخدم الفاصلة الإنجليزية
  عند قراءة عمود واحد، وترجّح الفاصل الأسبق في هذه القائمة عند التعادل.
  حدّد `delimiter` صراحةً إذا عرفت فاصل الملف.
- تراعي الدالة قواعد الاقتباس في CSV، وتزيل محارف التحكم في اتجاه النص
  والفراغات عند طرفَي العناوين والخلايا. وتبقي الأرقام كما كُتبت، ولا تتحقّق
  من القيم وفق نموذج Django أو تحفظ أيّ سجلات.
- لا ينتج عن الملف الفارغ أي صفوف. وترفع الدالة `csv.Error` عند قراءة عنوان
  عمود فارغ أو مكرّر، أو اقتباس غير صالح، أو صف لا يطابق عدد خلاياه عدد الأعمدة.

```python
from io import BytesIO

from django_rtl_admin.imports import read_arabic_csv

sample = BytesIO('العنوان;الكمية\r\n"مقدمة; الطبعة الثانية";١٢\r\n'.encode("utf-8"))
rows = read_arabic_csv(sample, encoding="utf-8", delimiter=";")
assert next(rows) == {"العنوان": "مقدمة; الطبعة الثانية", "الكمية": "١٢"}
```

يتوفّر أيضًا المزيج `CsvImportAdminMixin` في `django_rtl_admin.imports`، ويضيف
الرفع والمعاينة والتأكيد إلى `ModelAdmin`. وخلافًا لدالة القراءة، يحوّل المزيج
الأرقام العربية الهندية والعربية الهندية الشرقية إلى أرقام ASCII في جميع قيم
الحقول المطابَقة. راجع [دليل استيراد ملفات CSV العربية](imports.md) لمعرفة كيفية
تحديد أسماء الأعمدة، وقواعد التحقّق، والصلاحيات، ومتطلبات النشر.

## أرقام الهاتف { #phone-numbers }

تُطبّع الدالة `normalize_phone(value, *, default_region="SA")` أرقام الهاتف
الإقليمية إلى صيغة E.164 (مثل `"+966501234567"`)، وترفع الدالة
`validate_phone(value, *, regions=None, mobile_only=False)` الاستثناء
`django.core.exceptions.ValidationError` برسالة خطأ مترجمة عندما يكون الرقم
غير صالح، أو من منطقة غير مسموح بها، أو خطًا أرضيًا عند ضبط `mobile_only=True`.

تحوّل الدالتان الأرقام العربية الهندية (`٠١٢٣٤٥٦٧٨٩`) والفارسية (`۰۱۲۳۴۵۶۷۸۹`)
باستخدام `transliterate_digits()`، وتزيلان محارف `Bidi_Control` في Unicode
والمسافات والشرطات والنقاط والأقواس، وتقبلان البادئتين الدوليتين `+` و`00`
والصفر المحلي البادئ `0`، وترفضان الحروف.

ودون أي اعتماد إضافي وقت التشغيل، تغطي القواعد المضمّنة المملكة العربية
السعودية (`SA`، `+966`)، والإمارات العربية المتحدة (`AE`، `+971`)، والكويت
(`KW`، `+965`)، وقطر (`QA`، `+974`)، والبحرين (`BH`، `+973`)، وسلطنة عُمان
(`OM`، `+968`)، ومصر (`EG`، `+20`)، والأردن (`JO`، `+962`). وإذا كانت حزمة
`phonenumbers` الاختيارية مثبّتة (`pip install phonenumbers`)، تفوّض إليها
الدوال `normalize_phone()` و`validate_phone()` و`format_phone_display()`
التحليل والتحقق وتنسيق العرض الدولي بعد تطبيق تحويل الأرقام وإزالة محارف
التحكم في الاتجاه ورفض الحروف بالطريقة نفسها.

```python
from django_rtl_admin import (
    PhoneNumberField,
    format_phone_display,
    normalize_phone,
    validate_phone,
)

assert normalize_phone("٠٥٠ ١٢٣-٤٥٦٧") == "+966501234567"
assert normalize_phone("۰۰۹۷۱ ۵۰ ۱۲۳ ۴۵۶۷") == "+971501234567"
assert normalize_phone("010 1234 5678", default_region="EG") == "+201012345678"
validate_phone("+962 79 123 4567", regions=("JO", "SA"), mobile_only=True)
display = format_phone_display("+966501234567")
```

ولنماذج Django ونماذج التعديل في `ModelAdmin`، يُنظّف الحقل `PhoneNumberField`
(المشتق من `forms.CharField`) الأرقام الصالحة إلى صيغة E.164، ويقبل المعاملات
`default_region` و`regions` و`mobile_only`، ويعرض حقل الإدخال النصي بالسمات
`dir="ltr"` و`inputmode="tel"` و`autocomplete="tel"`:

```python
from django import forms

from django_rtl_admin import PhoneNumberField


class CustomerForm(forms.Form):
    phone = PhoneNumberField(default_region="SA", mobile_only=True)
```

وفي القوالب، استخدم المرشح `phone_display` بعد `{% load rtl_admin %}` لعرض
أرقام E.164 مجمّعةً بحسب الدولة ومحاطةً بعزل من اليسار إلى اليمين (LTR):

```django
{% load rtl_admin %}
{{ customer.phone|phone_display }}
```

::: django_rtl_admin.phones
    options:
      heading_level: 3
      members:
        - normalize_phone
        - validate_phone
        - format_phone_display
        - PhoneNumberField


## أرقام الهوية { #national-ids }

تتحقق هذه الدوال من بنية أرقام الهوية السعودية (`SA`) والمصرية (`EG`)
والإماراتية (`AE`). لا تستعلم من السجل المدني ولا تثبت أن الرقم صَدَر لمن
أدخله. تعامل مع رقم الهوية على أنه نص، لا عدد صحيح.

| الدالة | النتيجة | متى تُستخدم؟ |
| --- | --- | --- |
| `normalize_national_id()` | سلسلة من أرقام ASCII بلا فواصل عرض أو محارف تحكم في الاتجاه. | لتحويل الأرقام العربية الهندية أو الفارسية قبل التخزين أو المقارنة. تفحص المحارف فقط؛ **لا تتحقق** من الطول أو التاريخ المضمّن أو رقم التحقق. |
| `validate_national_id()` | `None` عند النجاح، شأنها شأن دوال التحقق في Django. | لرفض رقم غير صالح دون استخراج بياناته. لا تستبدل دالة التحقق قيمة الحقل بالنص الموحّد. |
| `parse_national_id()` | كائن من فئة البيانات `NationalIDInfo`. | للتحقق من الرقم وقراءة البيانات التي ترمّزها الدولة المصدرة فيه. |

مرّر `country` بالاسم إلى كلٍّ من الدوال الثلاث، ولا فرق بين الحروف الكبيرة
والصغيرة في رمز الدولة. يجب أن يكون المدخل نصًّا. تزيل دالة التطبيع محارف
`Bidi_Control` في Unicode والمسافات البيضاء والشرطات (الفئة `Pd`) وعلامة
الطرح `−` ‏(U+2212). بعد تحويل الأرقام يجب أن تبقى خانة ASCII واحدة على
الأقل؛ وتُرفض الأحرف والنقاط والشرطات المائلة وسائر المحارف. في المثال التالي
يمكن تطبيع المقطع القصير، لكنه لا يصلح رقم هوية سعودية:

```python
from django_rtl_admin import normalize_national_id

assert normalize_national_id("\u2066٠١-۲۳\u2069", country="SA") == "0123"
```

يُعدّ اختيار دولة غير مدعومة خطأً في الإعداد ويرفع `ValueError`. أما عند إدخال
رقم غير صالح فترفع دالة التطبيع `ValueError` إذا تعذّر تحويل محارفه، وترفع
دالتا التحليل والتحقق `django.core.exceptions.ValidationError`. ويرفض الاستدعاء
`validate_national_id(value, country="SA", kinds=("resident",))` هوية المواطن أيضًا.

تعيد `parse_national_id(value, country=...)` كائنًا غير قابل للتعديل من فئة
`NationalIDInfo` بالحقول `country` و`kind` و`birth_date` و`gender` و`governorate`
و`birth_year`. وحده الرقم القومي المصري (`EG`) يوفّر قيمًا للحقول `birth_date`
و`gender` و`governorate`؛ وتكون قيمتها `None` في البلدين الآخرين. أما قيمة
`birth_year` فهي عدد صحيح (`int`) أو `None`:

- `SA`: قيمة `birth_year` هي `None` لأن الرقم لا يتضمّن سنة الميلاد.
- `AE`: قيمة `birth_year` هي السنة المكوّنة من أربع خانات في رقم الهوية. وتبقى
  قيمة `birth_date` هي `None` لأن الرقم لا يتضمّن الشهر أو اليوم.
- `EG`: تساوي قيمة `birth_year` قيمة `birth_date.year`.

| الدولة | بنية الرقم والبيانات المستخرجة |
| --- | --- |
| `SA` | عشر خانات تُفحص بخوارزمية لون (Luhn). يبدأ رقم الهوية الوطنية للمواطن بـ`1` (`kind="citizen"`)، ورقم الإقامة بـ`2` (`kind="resident"`). |
| `EG` | أربع عشرة خانة. تحدّد خانة القرن وخانات التاريخ الست تاريخ الميلاد الميلادي، ويجب أن يكون تاريخًا صحيحًا لا يقع في المستقبل. تعطي الخانتان الثامنة والتاسعة رمز المحافظة **نصًّا من خانتين**، فيبقى الصفر البادئ. إذا كانت الخانة الثالثة عشرة فردية كانت قيمة الجنس `"male"` (ذكر)، وإذا كانت زوجية كانت `"female"` (أنثى). نوع الهوية `"national"`. |
| `AE` | خمس عشرة خانة تبدأ بـ`784`، وتتضمن سنة من أربع خانات ورقم تحقق يُفحص بخوارزمية لون (Luhn). لا تُقبل السنة صفر ولا سنة في المستقبل. النوع `"national"` يصف نظام الهوية ولا يدلّ على جنسية حاملها. |

### رموز تسجيل الميلاد ورقم التحقق في مصر { #egyptian-id-rules }

بحسب [دليل مصلحة الأحوال المدنية المصرية لتعريف الرقم القومي (نسخة مؤرشفة)](https://web.archive.org/web/20060720173826id_/http://www.cso.gov.eg:80/index.aspx?lid=15)،
تدلّ الخانة الأولى `2` على مواليد 1900–1999، و`3` على مواليد 2000–2099.
تحمل الخانات من الثانية إلى السابعة التاريخ بصيغة `YYMMDD`، ومن العاشرة إلى
الثالثة عشرة مسلسل التسجيل. قيمة `birth_date` من نوع `datetime.date`. يحدّد
رمز المحافظة مكان تسجيل الميلاد، لا محلّ الإقامة الحالي.

يسرد [دليل بيانات المحافظات للجهاز المركزي للتعبئة العامة والإحصاء](https://metadata.capmas.gov.eg/en/index.php/catalog/747/variable/F34/V5875?name=Gov)
رموز المحافظات السبع والعشرين. ويوثّق [مرجع VLens للمطورين](https://vlenseg.com/en/egypt-national-id-api/)
أيضًا الرمز `88` للمواليد المسجّلين خارج مصر. لا تُقبل إلا الرموز التالية
بخانتَيها؛ فالأعداد الواقعة في الفجوات بينها ليست رموز محافظات.

| الرمز | مكان التسجيل | الرمز | مكان التسجيل |
| --- | --- | --- | --- |
| `01` | القاهرة | `22` | بني سويف |
| `02` | الإسكندرية | `23` | الفيوم |
| `03` | بورسعيد | `24` | المنيا |
| `04` | السويس | `25` | أسيوط |
| `11` | دمياط | `26` | سوهاج |
| `12` | الدقهلية | `27` | قنا |
| `13` | الشرقية | `28` | أسوان |
| `14` | القليوبية | `29` | الأقصر |
| `15` | كفر الشيخ | `31` | البحر الأحمر |
| `16` | الغربية | `32` | الوادي الجديد |
| `17` | المنوفية | `33` | مطروح |
| `18` | البحيرة | `34` | شمال سيناء |
| `19` | الإسماعيلية | `35` | جنوب سيناء |
| `21` | الجيزة | `88` | مولود مسجّل خارج مصر |

**لا تتحقق الحزمة من صحة الرقم الرقابي المصري.** يصف دليل المصلحة الخانة الرابعة عشرة
بأنها رقم رقابي لكنه لا يذكر طريقة حسابه، وينصّ مرجع VLens على أن الخوارزمية
غير منشورة. لذلك تشترط الحزمة وجود خانة عشرية أخيرة (من `0` إلى `9`، بما في
ذلك الصفر)، ولا تعيد حسابها بخوارزمية لون أو بباقي القسمة على 11 أو بأي قاعدة
تخمينية أخرى. اجتياز فحص البنية لا يؤكد وجود سجلّ مطابق لدى الأحوال المدنية.

### التحقق في نموذج البيانات ونموذج الإدخال { #national-id-fields }

أضف `NationalIDValidator` إلى قائمة `validators` لحقل نموذج البيانات؛ يستطيع
Django حفظ تعريفه في ملفات الترحيل. ولتوحيد صيغة ما يُدخله المستخدم، عرّف
`NationalIDField` في نموذج الإدخال أيضًا، فهو **حقل إدخال** وليس حقل قاعدة
بيانات. في هذا المثال لا يقبل النموذجان إلا أرقام الإقامة السعودية:

```python
from django import forms
from django.db import models

from django_rtl_admin import NationalIDField, NationalIDValidator


class Resident(models.Model):
    iqama = models.CharField(
        max_length=10, validators=[NationalIDValidator(country="SA", kinds=("resident",))]
    )


class ResidentForm(forms.ModelForm):
    iqama = NationalIDField(country="SA", kinds=("resident",))

    class Meta:
        model = Resident
        fields = ("iqama",)
```

اضبط `form = ResidentForm` في فئة `ModelAdmin` لاستخدام النموذج نفسه في لوحة
الإدارة. يحمل حقل الإدخال النصي افتراضيًا `dir="ltr"` و`inputmode="numeric"`،
ولا تحتوي قيمته بعد التنظيف إلا على أرقام ASCII. خارج نموذج الإدخال، تستدعي
`Model.full_clean()` دوال التحقق من نموذج البيانات ولا تستبدل قيمة الحقل بما
تعيده تلك الدوال؛ ولا تستدعي `Model.save()` طريقة `full_clean()` تلقائيًا.
إذا أسندت الرقم مباشرةً إلى حقل نموذج البيانات، فطبّعه **قبل** استدعاء
`full_clean()`، لأن `max_length` يحسب أي مسافات أو شرطات باقية في الحقل.

### عرض الرقم دون تغيير ترتيب خاناته { #national-id-display }

استخدم `national_id_display(value, country="AE")` في Python، أو مرّر رمز الدولة
إلى [مرشّح `national_id_display`](template-tags.md#national_id_display) في القالب:

```django
{% load rtl_admin %}
{{ value|national_id_display:"AE" }}
```

اقتصر على إضافة محرفَي العزل LRI وPDI والفواصل عند العرض. يُظهر المرشّح
الرقم كاملًا، فتجنّب عرضه في الصفحات العامة أو إدراجه في سجلات التطبيق.

::: django_rtl_admin.nationalid
    options:
      heading_level: 3
      members:
        - NationalIDInfo
        - normalize_national_id
        - validate_national_id
        - parse_national_id
        - NationalIDValidator
        - NationalIDField
        - national_id_display

## أرقام الآيبان (IBAN) { #ibans }

تتولى هذه الدوال تطبيع أرقام الحسابات المصرفية الدولية (IBAN) في المنطقة العربية
والتحقق من صحتها وتحليلها وتنسيق عرضها وفق المعيارين ISO 13616 وISO/IEC 7064
‏(MOD 97-10). تقتصر هذه الفحوص على البنية الشكلية محليًا، فلا تتحقق من وجود
الحساب لدى المصرف ولا من ملكية مقدّمه له. جميع الأمثلة الواردة أدناه اصطناعية.

| الدالة | النتيجة | متى تُستخدم؟ |
| --- | --- | --- |
| `normalize_iban()` | حروف لاتينية كبيرة وأرقام ASCII بصيغة متراصّة بعد إزالة الفواصل ومحارف التحكم في الاتجاه. | لتطبيع المدخلات المكتوبة بأرقام محلية أو بفواصل قبل التخزين أو المقارنة. تفحص المحارف فقط، **ولا تتحقق** من الدولة أو الطول أو رقمَي التحقق. |
| `validate_iban()` | `None` عند النجاح، وترفع `ValidationError` عند عدم الصحة. | لرفض أرقام الآيبان غير الصالحة أو الصادرة عن دول غير مسموح بها دون تعديل القيمة المخزّنة. |
| `parse_iban()` | كائن مجمّد من فئة البيانات `IBANInfo` ‏(`country` و`check_digits` و`bban` و`compact` و`display`). | للتحقق من رقم الآيبان وقراءة مكوّناته وصيغته القياسية المقسّمة كل أربع خانات. |
| `format_iban_display()` | مجموعات من أربع خانات تفصل بينها مسافات ومحاطة بعزل Unicode من اليسار إلى اليمين (`U+2066`..`U+2069`). | لعرض رقم الآيبان داخل النصوص العربية أو ثنائية اللغة دون انقلاب ترتيب مقاطعه. |

تحوّل دالة التطبيع الأرقام العربية الهندية (`٠١٢٣٤٥٦٧٨٩`) والفارسية (`۰۱۲۳۴۵۶۷۸۹`)
عبر `transliterate_digits()`، وتزيل محارف `Bidi_Control` في Unicode والمسافات
البيضاء والشرطات (الفئة `Pd` وعلامة الطرح `−` ‏U+2212) والنقاط اللاتينية (`.`)،
وتحوّل الحروف اللاتينية إلى حروف كبيرة، وترفع `ValueError` عند وجود أي محرف آخر
أو خلوّ الناتج.

يتحقق الفحص من بادئة الدولة المكوّنة من حرفين، ومن قيد `countries` الاختياري،
ومن الطول الدقيق المعتمد للدولة في سجل SWIFT الرسمي للمعيار ISO 13616، ومن رقمَي
التحقق العدديين (`02`–`98`)، ومن باقي القسمة وفق خوارزمية MOD 97-10 (بنقل أول
أربع خانات إلى آخر السلسلة وتحويل الحروف `A`..`Z` إلى `10`..`35` واشتراط أن يكون
باقي القسمة على 97 مساويًا لـ`1`). رسائل الخطأ مترجمة، وتسمّي القاعدة التي أخفق
فيها الإدخال، ولا تعيد طباعة رقم الآيبان المُدخَل أبدًا.

تغطي الوحدة 14 دولة عربية موثّقة في سجل SWIFT العام للمعيار ISO 13616:

| الدولة | الرمز | الطول | الدولة | الرمز | الطول |
| --- | --- | --- | --- | --- | --- |
| المملكة العربية السعودية | `SA` | 24 | لبنان | `LB` | 28 |
| الإمارات العربية المتحدة | `AE` | 23 | العراق | `IQ` | 23 |
| مصر | `EG` | 29 | تونس | `TN` | 24 |
| الأردن | `JO` | 30 | ليبيا | `LY` | 25 |
| الكويت | `KW` | 30 | موريتانيا | `MR` | 27 |
| البحرين | `BH` | 22 | السودان | `SD` | 18 |
| قطر | `QA` | 29 | فلسطين | `PS` | 29 |

استُبعِد المغرب (`MA`) والجزائر (`DZ`) عمدًا لعدم تسجيل أيٍّ منهما صيغة IBAN
معتمدة وفق المعيار ISO 13616 في سجل SWIFT العام (إذ تعتمد الحسابات المحلية فيهما
صيغ التعريف المصرفي الوطنية RIB). ويؤدي تمرير رمز دولة غير مدعوم في `countries`
إلى رفع `ValueError`.

```python
from django_rtl_admin import (
    format_iban_display,
    normalize_iban,
    parse_iban,
    validate_iban,
)

assert normalize_iban("sa٦٩ ٠٠٠٠-٠٠٠٠.٠٠٠٠ ٠٠٠٠ ٠١٠٢") == "SA6900000000000000000102"
validate_iban("ae۲۵-۰۰۰۰-۰۰۰۰-۰۰۰۰-۰۰۰۰-۱۰۲", countries=("SA", "AE"))
info = parse_iban("SA69 0000 0000 0000 0000 0102")
assert (info.country, info.check_digits, info.display) == (
    "SA",
    "69",
    "SA69 0000 0000 0000 0000 0102",
)
display = format_iban_display(info.compact)
```

### التحقق في نموذج البيانات ونموذج الإدخال { #iban-fields }

استخدم أداة التحقق القابلة للحفظ في الترحيلات `IBANValidator` في حقل `CharField`
بنموذج البيانات، والحقل `IBANField` في نماذج Django أو نماذج `ModelForm` بلوحة
الإدارة. ينظّف `IBANField` المدخل الصالح إلى الصيغة المتراصّة بالحروف الكبيرة من
ASCII، ويعرض حقل الإدخال النصي بالسمتين `dir="ltr"` و`autocomplete="off"`، ويحذف
سمة HTML ‏`maxlength` ليتمكن المستخدم من لصق رقم الآيبان مع المسافات أو الشرطات
أو محارف العزل دون اقتطاع:

```python
from django import forms
from django.db import models

from django_rtl_admin import IBANField, IBANValidator


class Beneficiary(models.Model):
    iban = models.CharField(max_length=34, validators=[IBANValidator(countries=("SA", "AE"))])


class BeneficiaryForm(forms.ModelForm):
    iban = IBANField(countries=("SA", "AE"))

    class Meta:
        model = Beneficiary
        fields = ("iban",)
```

خارج نموذج الإدخال، تشغّل `Model.full_clean()` أداة التحقق `IBANValidator` دون
إعادة كتابة قيمة الحقل المخزّنة؛ لذا طبّع المدخل الخام بالدالة `normalize_iban()`
قبل استدعاء `full_clean()` إذا كان `max_length` في حقل نموذج البيانات مضبوطًا على
الطول المتراصّ.

### عرض الرقم دون انقلاب ترتيبه { #iban-display }

استدعِ `format_iban_display(value)` في شيفرة Python، أو استخدم
[مرشّح `iban_display`](template-tags.md#iban_display) بعد `{% load rtl_admin %}`
في القالب:

```django
{% load rtl_admin %}
{{ beneficiary.iban|iban_display }}
```

خزّن السلسلة المتراصّة بالحروف الكبيرة (`info.compact`)، وأبقِ المسافات ومحرفَي
العزل `U+2066`..`U+2069` في النص المعروض وحده.

::: django_rtl_admin.ibans
    options:
      heading_level: 3
      members:
        - IBAN_LENGTHS
        - SUPPORTED_COUNTRIES
        - IBANInfo
        - normalize_iban
        - validate_iban
        - parse_iban
        - format_iban_display
        - IBANValidator
        - IBANField

## الأرقام الضريبية { #tax-numbers }

تتيح هذه الأدوات إدخال الأرقام الضريبية بالأرقام المحلية وتخزينها بأرقام
ASCII دون فواصل، مع الإبقاء على الأصفار في بداية الرقم. يقتصر التحقق على
**الصيغة**؛ فلا يثبت صدور الرقم أو سريان تسجيله أو انتسابه إلى مكلّف بعينه.

| الدولة | الصيغة المدعومة | المواصفة المنشورة |
| --- | --- | --- |
| السعودية (`SA`) | رقم التسجيل في ضريبة القيمة المضافة: 15 خانة، يبدأ وينتهي بالرقم `3`. | [معيار الفوترة الإلكترونية بصيغة XML لهيئة الزكاة والضريبة والجمارك، القاعدتان BR-KSA-40 وBR-KSA-44](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf#page=56) |
| الإمارات (`AE`) | رقم التسجيل في ضريبة القيمة المضافة (TRN): 15 خانة، يبدأ بـ`1` وينتهي بـ`03`. لا تنطبق هذه القاعدة على أرقام التسجيل في ضريبة الشركات. | [الأسئلة الشائعة للهيئة الاتحادية للضرائب عن الفوترة الإلكترونية](https://tax.gov.ae/en/taxes/Vat/uae.einvoicing.aspx) و[قاعدة الفوترة IBR-132-AE](https://docs.peppol.eu/poac/ae/v1.0.5/pint-ae/trn-invoice/rule/ibr-132-ae/) |
| البحرين (`BH`) | رقم حساب القيمة المضافة: 15 خانة، دون خانات ثابتة منشورة. | [الأسئلة الشائعة للجهاز الوطني للإيرادات، السؤال 2.12](https://www.nbr.gov.bh/vat_faqs/2) |
| عُمان (`OM`) | الجزء الرقمي من رقم تعريف ضريبة القيمة المضافة (VATIN): 10 خانات، لا توجد فيها خانات ثابتة لجميع الأرقام. في الفاتورة الإلكترونية تسبق هذه الخانات البادئة `OM`. أدخل **الخانات الرقمية فقط** هنا؛ الأرقام التي تحتوي على `X` لا تدعمها هذه الواجهة. | [الأسئلة الشائعة عن «فوترة» لجهاز الضرائب، القسم 3.4](https://tms.taxoman.gov.om/portal/documents/d/taxportal/monthly-faq-s-2-pdf) و[قاعدة الفوترة IBR-003-OM](https://docs.peppol.eu/poac/om/pint-om/trn-invoice/rule/IBR-003-OM/) و[أداة الاستعلام عن موعد تطبيق «فوترة»](https://tms.taxoman.gov.om/portal/potential-rollout-checking) |
| مصر (`EG`) | رقم التسجيل الضريبي: 9 خانات، دون خانات ثابتة منشورة. | [دليل التكامل للفاتورة والإيصال الإلكترونيين لمصلحة الضرائب المصرية، قواعد الحساب الرئيسية 1 و2](https://sdk.invoicing.eta.gov.eg/main-calculations/#validation-rules-and-calculations-for-all-the-elements-are-as-follows) |

لا تحدّد قواعد الصيغة المنشورة خانة للتحقق، ولا طريقةً لحسابها، لأيٍّ من
الأرقام المدعومة. الخانات الثابتة أعلاه ليست خانات تحقق. لذلك تكون قيمة
`TaxIDInfo.has_check_digit` هي `False` لهذه الصيغ؛ وهذا لا ينفي احتمال وجود
آليات تحقق داخلية لدى الجهات المصدرة.

- تحوّل `normalize_tax_id(value)` الأرقام العربية الهندية والفارسية إلى
  ASCII، وتزيل المسافات والشرطات والنقاط والشرطات المائلة ومحارف التحكم في
  الاتجاه. وترفع `ValueError` إذا وُجد محرف آخر أو لم يتبقَّ أي رقم. ولا تتحقق
  من طول الرقم أو خاناته الثابتة.
- تعيد `validate_tax_id(value, country=...)` القيمة `None` عند نجاح التحقق،
  وتعيد `parse_tax_id(value, country=...)` كائنًا غير قابل للتعديل من
  `TaxIDInfo` يحتوي على رمز الدولة `country` بأحرف كبيرة، والأرقام دون فواصل
  `compact`، وصيغة العرض `display` (مجموعات من ثلاث خانات بدءًا من اليسار
  تفصل بينها مسافات)، و`has_check_digit`.
- تقبل الدالتان رمز الدولة بأحرف كبيرة أو صغيرة. يؤدي الرمز غير المدعوم
  إلى `ValueError`، ويؤدي الرقم غير الصالح إلى `ValidationError` من Django،
  برسالة مترجمة توضّح القاعدة المخالفة من دون عرض الرقم المدخل.

```python
from django_rtl_admin import parse_tax_id

# Synthetic number, not a registration lookup.
info = parse_tax_id("٠١٢ ٣٤٥ ٦٧٨", country="EG")
assert info.compact == "012345678"
assert info.display == "012 345 678"
```

استخدم `TaxIDField` في `ModelForm` بلوحة الإدارة لتنظيف البيانات قبل
الحفظ. اتجاه حقل الإدخال من اليسار إلى اليمين، ويطلب لوحة مفاتيح رقمية
ويعطّل الإكمال التلقائي. ولا يضع السمة `maxlength` حتى لا تُحتسب الفواصل
ضمن حدّ الخانات عند الكتابة. يمكن حفظ `TaxIDValidator` في ملفات الترحيل؛
وهو يتحقق من حقل `CharField` في نموذج البيانات عند استدعاء `full_clean()`،
دون تغيير قيمته. لا يستدعي `save()` في Django الدالة `full_clean()` تلقائيًا.

```python
from django import forms
from django.db import models

from django_rtl_admin import TaxIDField, TaxIDValidator


class Taxpayer(models.Model):
    tax_number = models.CharField(max_length=9, validators=[TaxIDValidator(country="EG")])


class TaxpayerForm(forms.ModelForm):
    tax_number = TaxIDField(country="EG")

    class Meta:
        model = Taxpayer
        fields = ("tax_number",)
```

في القوالب، استخدم مرشّح [`tax_id_display`](template-tags.md#tax_id_display)
لتقسيم الرقم وعزله داخل النص المتّجه من اليمين إلى اليسار. يتغيّر العرض
فقط دون المساس بالقيمة المخزّنة، ولا تُحجب أي خانة من الرقم.

```django
{% load rtl_admin %}
{{ taxpayer.tax_number|tax_id_display:"EG" }}
```

::: django_rtl_admin.taxids
    options:
      show_root_heading: false
      members:
        - TaxIDInfo
        - normalize_tax_id
        - validate_tax_id
        - parse_tax_id
        - TaxIDField
        - TaxIDValidator

## حمولات رمز QR لهيئة الزكاة والضريبة والجمارك { #zatca-qr }

يجب أن تحمل الفواتير الضريبية المبسطة في السعودية رمز QR حمولته بنية TLV
للمرحلة الأولى من برنامج فاتورة لدى هيئة الزكاة والضريبة والجمارك، مشفرة
بـBase64. تبني `encode_zatca_qr()` نص الحمولة من الحقول الخمسة الموثقة،
وتقرأه `decode_zatca_qr()` دون أن ترفع استثناءات، بل تسجل المشاكل. لا تُرسم
أي صورة QR ولا تُضاف أي اعتمادية: مرّر نص Base64 إلى مكتبة QR مثل `qrcode`
أو `segno`. انظر الدليل الكامل في [حمولات رمز QR](zatca.md).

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

يتكوّن كل سجل من بايت للوسم وبايت للطول ثم القيمة بترميز UTF-8؛ يعدّ الطول
البايتات، فالحرف العربي يُحسب بايتين ولا يجوز أن تتجاوز أي قيمة 255 بايت.
تقبل المبالغ `Decimal` أو `int` أو `float` أو سلاسل رقمية، وتُقرّب إلى خانتين
عشريتين بأسلوب `ROUND_HALF_UP` وتُكتب بأرقام لاتينية. يقبل الطابع الزمني
`date` أو `datetime` ساذجًا أو واعيًا بالمنطقة الزمنية (تُحفظ إزاحته) أو
سلسلة ISO 8601 (تُبقى كما هي، فيبقى الحرف `Z` في نهايتها).

يتحقق `SaudiVatNumberValidator` من الصيغة السعودية الموثقة للرقم الضريبي —
15 خانة أولاها وأخراها `3` — ويقبل الأرقام العربية الهندية والمسافات.
رسائله مترجمة في الكتالوجات الستة المرفقة.

```python
from django.core.exceptions import ValidationError
from django_rtl_admin import SaudiVatNumberValidator

SaudiVatNumberValidator()("٣١٠ ١٢٢ ٣٩٣ ٥٠٠ ٠٠٣")
try:
    SaudiVatNumberValidator()("12345")
except ValidationError as error:
    assert error.code == "invalid_length"
```

تقارن `check_vat_consistency(total, vat, rate=Decimal("0.15"))` إجمالي
الضريبة بنصيب الضريبة من إجمالي شامل لها، أي `total * rate / (1 + rate)`،
وتقبل فرقًا لا يتجاوز هللة واحدة (`0.01`) لأن التقريب سطرًا سطرًا قد يختلف
عن تقريب الفاتورة مرة واحدة.

```python
from django_rtl_admin import check_vat_consistency

assert check_vat_consistency("1000.00", "130.43")
assert check_vat_consistency("115.00", "15.00")
assert not check_vat_consistency("1000.00", "150.00")
```

في القوالب يرمّز `{{ invoice|zatca_qr }}` قاموسًا أو كائنًا يحمل الحقول
الخمسة؛ والمخرجات Base64 خالص وآمن مع التهريب التلقائي. وفي لوحة الإدارة
تعيد `zatca_payload_display(**field_map)` دالة تصلح لـ`list_display` و
`readonly_fields`:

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

::: django_rtl_admin.zatca
    options:
      show_root_heading: false
      members:
        - encode_zatca_qr
        - decode_zatca_qr
        - ZatcaQR
        - SaudiVatNumberValidator
        - check_vat_consistency
        - zatca_payload_display

## العدد والمعدود في العربية { #arabic-counted-nouns }

تختار `count_phrase(n, noun, *, digits="arabic-indic")` صيغة المعدود التي
تناسب العدد. مرّر إلى `noun` كائن `ArabicNoun` أو مفتاحًا مسجّلًا عبر
`register_noun(key, noun)`، مثل `user` أو `item` أو `record` أو `file` أو
`order`. مرّر `digits="western"` للأرقام الغربية أو `digits="words"` للكتابة
بالكلمات. يعيد `ArabicCountMessagesMixin` صياغة رسالة نجاح الحذف المدمجة في
Django إذا توفّر معدود عربي، ويشمل ذلك الإجراءات المخصّصة التي تستخدم الصيغة
نفسها. ولصياغة رسالة مختلفة، استخدم `message_count(request, n, message=None)`.
راجع [العدد والمعدود](counting.md) للاطّلاع على
قواعد الصياغة ومرشّح القوالب وأمثلة النماذج.

::: django_rtl_admin.counting
    options:
      show_root_heading: false
      members:
        - ArabicNoun
        - count_phrase
        - register_noun
        - ArabicCountMessagesMixin

## الأعداد الترتيبية العربية { #arabic-ordinals }

لا توفّر Python ولا Django ألفاظًا للأعداد الترتيبية العربية، فتظهر أرقام
الفواتير والمراتب والخطوات والطوابق أرقامًا مجرّدة أو بالصيغة الإنجليزية `1st`
في صفحة عربية. تكتب الدالة
`ordinal_words(value, *, gender="masculine", definite=True)` العدد الصحيح الموجب
عددًا ترتيبيًا بالعربية الفصحى يطابق الاسم الذي يصفه: `الطابق الثالث`،
`الفاتورة الثالثة`، `طابق ثالث`. قيمة `gender` هي `"masculine"` للمذكر أو
`"feminine"` للمؤنث (ويُقبل الاختصاران `"m"` و`"f"`)، ويحذف `definite=False`
أداة التعريف.

| القيمة | المذكر | المؤنث | المذكر النكرة | المؤنث النكرة |
| --- | --- | --- | --- | --- |
| 1 | الأول | الأولى | أول | أولى |
| 2 | الثاني | الثانية | ثانٍ | ثانية |
| 3 | الثالث | الثالثة | ثالث | ثالثة |
| 11 | الحادي عشر | الحادية عشرة | حادي عشر | حادية عشرة |
| 12 | الثاني عشر | الثانية عشرة | ثاني عشر | ثانية عشرة |
| 20 | العشرون | العشرون | عشرون | عشرون |
| 21 | الحادي والعشرون | الحادية والعشرون | حادٍ وعشرون | حادية وعشرون |
| 99 | التاسع والتسعون | التاسعة والتسعون | تاسع وتسعون | تاسعة وتسعون |
| 100 | المئة | المئة | مئة | مئة |
| 125 | المئة والخامس والعشرون | المئة والخامسة والعشرون | مئة وخامس وعشرون | مئة وخامسة وعشرون |

من 1 إلى 99 تكون النتيجة العدد الترتيبي نفسه: الصيغتان الخاصتان بالعددين 1 و2،
والأعداد المركبة من 11 إلى 19 التي يطابق جزآها المعدود في التذكير والتأنيث
وتدخل أداة التعريف على جزئها الأول وحده، وألفاظ العقود التي لها صيغة واحدة
للمذكر والمؤنث، ثم الآحاد المعطوفة على العقود بالواو مع دخول أداة التعريف على
الجزأين. ويحتفظ المذكر النكرة من الاسم المنقوص بتنوينه (`ثانٍ`، `حادٍ وعشرون`)،
إلا في الأعداد من 11 إلى 19 لأنها مبنية.

ليس للمئة والألف وما فوقهما صيغة ترتيبية في العربية، فتبقى على لفظها الأصلي
وتدخل عليها أداة التعريف عند التعريف (`المئة`، `المئتان`، `الألف`). لذلك يُكتب
العدد الذي يزيد على 100 بالعدد الأصلي لمئاته وما فوقها، ثم الواو والعدد
الترتيبي لخانتيه الأخيرتين، وهو الجزء الوحيد الذي يتأثر بالتذكير والتأنيث:
`المئة والخامسة والعشرون` للعدد 125، و`الألف والمئتان والرابع والثلاثون` للعدد
1234. وتتبع الآلاف والملايين والمليارات قواعد تمييز العدد (`ثلاثة آلاف`،
`أحد عشر ألفًا`، `مئة ألف`)، وتدخل أداة التعريف في العدد المعرَّف على الموضع
الذي يقتضيه كل تركيب (`ثلاثة الآلاف`، `الأحد عشر ألفًا`). وأكبر قيمة تُكتب
بالألفاظ هي 999,999,999,999.

تُكتب الألفاظ دون تشكيل عدا تنوين `ثانٍ` و`حادٍ` وتنوين التمييز المنصوب مثل
`ألفًا`. وتُكتب بالرسم `مئة` وفي حالة الرفع، وهي الصيغة المستخدمة في العناوين
والتسميات وخلايا الجداول. وتُقبل السلاسل النصية التي تمثل أعدادًا صحيحة بالأرقام
اللاتينية أو العربية الهندية أو الفارسية.

تكتب الدالة `ordinal_short(value, *, language=None)` الصيغة الترتيبية المختصرة
في لغة معيّنة، وهي اللغة النشطة افتراضيًا. تضيف الإنجليزية إحدى اللواحق `st`
أو `nd` أو `rd` أو `th`. أما العربية فلا لاحقة ترتيبية فيها: علامتها أداة
التعريف متبوعةً بتطويل، أي `الـ`، وتُكتب قبل الأرقام (`الذكرى الـ25`)، وتُقرأ
عددًا ترتيبيًا معرّفًا أيًّا كان جنس الاسم. وتحصل اللغات الأخرى على الأرقام
وحدها.

تلتزم الأرقام بإعداد توطين الأرقام الموجود في المكتبة،
[`LOCALIZE_CHANGELIST_DIGITS`](admin-mixin.md#changelist-digit-localization)،
ويُقرأ من `RTL_ADMIN` عند كل استدعاء. هذا الإعداد معطّل افتراضيًا، فتبقى
الأرقام لاتينية (`الـ25`) كما في الخلايا العددية في قائمة السجلات. وعند تفعيله
تُكتب الأرقام بنظام الترقيم الخاص باللغة، ويمكن تجاوزه بالإعداد `NUMERALS`:
تصبح نتيجة `ordinal_short(25, language="ar-eg")` عندئذٍ `الـ٢٥`، بينما تبقى
`الـ25` في `ar` و`ar-ma`. ولا تنطبق هنا الخاصية `bidi_local_digits` الخاصة بكل
صنف إدارة، لأن الدالة غير مرتبطة بصنف `ModelAdmin`.

```python
from django_rtl_admin import ordinal_short, ordinal_words

assert ordinal_words(1) == "الأول"
assert ordinal_words(3, gender="feminine") == "الثالثة"
assert ordinal_words(2, definite=False) == "ثانٍ"
assert ordinal_words(11, gender="f") == "الحادية عشرة"
assert ordinal_words(21) == "الحادي والعشرون"
assert ordinal_words(99, gender="f", definite=False) == "تاسعة وتسعون"
assert ordinal_words(100) == "المئة"
assert ordinal_words(125, gender="f") == "المئة والخامسة والعشرون"
assert ordinal_words(1234) == "الألف والمئتان والرابع والثلاثون"

assert ordinal_short(3, language="en") == "3rd"
assert ordinal_short(22, language="en") == "22nd"
assert ordinal_short(25, language="ar") == "الـ25"
```

ترفع الدالتان `ValueError` برسالة تذكر القيمة عند تمرير الصفر أو عدد سالب أو
قيمة من نوع `bool` أو `float` أو سلسلة نصية لا تمثل عددًا صحيحًا أو أي قيمة
أخرى غير صحيحة. وترفعه `ordinal_words()` أيضًا إذا كانت قيمة `gender` غير
معروفة أو تجاوزت القيمة المدى المدعوم.

تعيد `ordinal_display(field_name, gender="masculine", *, definite=True,
description=None)` دالة تصلح للاستخدام في `ModelAdmin.list_display` وتعرض حقلًا
عدديًا صحيحًا بألفاظ العدد الترتيبي. يمكن أن يمرّ `field_name` عبر العلاقات
باستخدام `__`. تحتفظ الدالة بفرز الحقل عبر `admin_order_field` وبفئتَي CSS
`column-<name>` و`field-<name>` الخاصتين به، ويحدد `description` عنوان العمود.
يُعرض الحقل الفارغ بقيمة الإدارة للحقول الفارغة، وتُعرض القيمة المخزّنة التي
ليست عددًا صحيحًا موجبًا كما هي. الألفاظ عربية في كل لغات الواجهة، ولا يتطلب
ذلك `BidiSafeAdminMixin`.

```python
from django.contrib import admin

from django_rtl_admin import ordinal_display


class FloorAdmin(admin.ModelAdmin):
    list_display = (
        "building",
        ordinal_display("number", gender="masculine", description="الطابق"),
    )
```

وفي القوالب، استخدم المرشحين `ordinal_ar` و`ordinal_short` بعد
`{% load rtl_admin %}`. يحدد وسيط `ordinal_ar` الجنس والتعريف أو التنكير:

```django
{% load rtl_admin %}
{{ floor.number|ordinal_ar }}
{{ invoice.sequence|ordinal_ar:"f" }}
{{ step.position|ordinal_ar:"f,indef" }}
{{ ranking.position|ordinal_short }}
```

::: django_rtl_admin.ordinals
    options:
      heading_level: 3
      members:
        - ordinal_words
        - ordinal_short
        - ordinal_display
## بداية الأسبوع وعطلة نهاية الأسبوع في التقويم { #calendar-week }

تعتمد أداة التاريخ في لوحة إدارة Django (`CalendarNamespace` في الملف
`admin/js/calendar.js`) ترقيم أيام الأسبوع من `0` = الأحد إلى `6` = السبت
(`Date.prototype.getDay()`)، وتغفل تعريف `FIRST_DAY_OF_WEEK` في عدد من وحدات
تنسيق اللغات المكتوبة من اليمين إلى اليسار (ومنها `ar` و`he` و`ur`)، كما لا
تميّز أعمدة عطلة نهاية الأسبوع.

تحسم الوحدة `django_rtl_admin.calendar` هذين الإعدادين للغة النشطة دون تعديل ملف
`calendar.js` في Django:

- تعيد الدالة `get_first_day_of_week(language=None)` قيمة
  `RTL_ADMIN["FIRST_DAY_OF_WEEK"]` عند ضبطها على عدد صحيح بين `0` و`6`. وعندما
  تكون `None`، تفحص أولًا وحدات تنسيق اللغة النشطة في Django (بما يشمل
  `FORMAT_MODULE_PATH` والوحدات القياسية مثل `en` و`en_GB` و`fa`)، وتحترم
  تخصيص `settings.FIRST_DAY_OF_WEEK` الصريح، ثم تكمّل اللغات التي يغفلها Django
  من الجدول المضمّن `LOCALE_WEEK_DEFAULTS`، وترجع أخيرًا إلى `0` (الأحد).
- تعيد الدالة `get_weekend_days(language=None)` قيمة `RTL_ADMIN["WEEKEND_DAYS"]`
  في صورة صف خالٍ من التكرار لأرقام أيام الأسبوع من `0` إلى `6` عند ضبطها
  (مرّر `[]` لإلغاء تظليل العطلة). وعندما تكون `None`، تبحث عن اللغة النشطة في
  `LOCALE_WEEK_DEFAULTS` وترجع عند غيابها إلى `DEFAULT_WEEKEND_DAYS` ‏(`(6, 0)`،
  أي السبت والأحد).
- تطبّع الدالة `locale_week_defaults(language=None)` حالة الأحرف والشرطات
  السفلية، فتطابق أولًا الرمز الإقليمي الدقيق (`ar-sa` و`ar-eg` و`ar-ae`)، ثم
  `<language>-<region>` عند وجود رمز نظام كتابة فرعي (`ar-Arab-EG`)، وأخيرًا رمز
  اللغة الأساسي (`ar` و`fa` و`he` و`ur`).

يستند كل صف في `LOCALE_WEEK_DEFAULTS` إلى بيانات Unicode CLDR (الإصدار 46 فما
فوق) في `common/supplemental/supplementalData.xml` (`<weekData>`، مع حسم رموز
اللغات غير المقترنة بإقليم عبر `likelySubtags.xml`):

| اللغة | `first_day_of_week` | `weekend_days` | بداية الأسبوع وعطلة نهاية الأسبوع | المصدر |
| --- | --- | --- | --- | --- |
| `ar` | `6` | `(5, 6)` | يبدأ بالسبت، والعطلة الجمعة والسبت | بيانات CLDR ‏`likelySubtags` ‏(`ar` ← `ar-Arab-EG`) و`supplementalData` ‏`weekData` للإقليم `EG` ومعظم الأقاليم العربية (`BH` و`DZ` و`IQ` و`JO` و`KW` و`LY` و`OM` و`QA` و`SD` و`SY`: ‏`firstDay="sat"` و`weekendStart="fri"` و`weekendEnd="sat"`) |
| `ar-sa` | `0` | `(5, 6)` | يبدأ بالأحد، والعطلة الجمعة والسبت (السعودية) | بيانات CLDR ‏`supplementalData` ‏`weekData` للإقليم `SA` ‏(`firstDay="sun"` و`weekendStart="fri"` و`weekendEnd="sat"`) |
| `ar-eg` | `6` | `(5, 6)` | يبدأ بالسبت، والعطلة الجمعة والسبت (مصر) | بيانات CLDR ‏`supplementalData` ‏`weekData` للإقليم `EG` ‏(`firstDay="sat"` و`weekendStart="fri"` و`weekendEnd="sat"`) |
| `ar-ae` | `1` | `(6, 0)` | يبدأ بالاثنين، والعطلة السبت والأحد (الإمارات) | بيانات CLDR 46+ ‏`supplementalData` ‏`weekData` للإقليم `AE` ‏(`firstDay="mon"` بعد تحديثها من `sat` في CLDR 46، مع وراثة عطلة الإقليم العالمي `001` ‏`weekendStart="sat"` و`weekendEnd="sun"`) |
| `fa` | `6` | `(5,)` | يبدأ بالسبت، والعطلة يوم الجمعة | بيانات CLDR ‏`likelySubtags` ‏(`fa` ← `fa-Arab-IR`) و`supplementalData` ‏`weekData` للإقليم `IR` ‏(`firstDay="sat"` و`weekendStart="fri"` و`weekendEnd="fri"`) |
| `he` | `0` | `(5, 6)` | يبدأ بالأحد، والعطلة الجمعة والسبت | بيانات CLDR ‏`likelySubtags` ‏(`he` ← `he-Hebr-IL`) و`supplementalData` ‏`weekData` للإقليم `IL` ‏(`firstDay="sun"` و`weekendStart="fri"` و`weekendEnd="sat"`) |
| `ur` | `0` | `(6, 0)` | يبدأ بالأحد، والعطلة السبت والأحد | بيانات CLDR ‏`likelySubtags` ‏(`ur` ← `ur-Arab-PK`) و`supplementalData` ‏`weekData` للإقليم `PK` ‏(`firstDay="sun"` مع وراثة عطلة الإقليم العالمي `001` ‏`weekendStart="sat"` و`weekendEnd="sun"`) |

تحتفظ اللغات غير المدرجة في هذا الجدول (مثل `en` و`fr`) بقيمة
`FIRST_DAY_OF_WEEK` من وحدة التنسيق الخاصة بها في Django، وتستخدم القيمة
الافتراضية `(6, 0)` (السبت والأحد، إقليم CLDR العالمي `001`) لأيام عطلة نهاية
الأسبوع.

```python
from django_rtl_admin.calendar import (
    LOCALE_WEEK_DEFAULTS,
    calendar_week_config,
    get_first_day_of_week,
    get_weekend_days,
)

assert get_first_day_of_week("ar-sa") == 0
assert get_first_day_of_week("ar-eg") == 6
assert get_first_day_of_week("ar-ae") == 1
assert get_weekend_days("ar-sa") == (5, 6)
assert get_weekend_days("fa") == (5,)
assert get_weekend_days("ur") == (6, 0)
assert calendar_week_config("he").weekend_days == (5, 6)
assert LOCALE_WEEK_DEFAULTS["ar"].first_day_of_week == 6
```

ويمكن تجاوز أيٍّ من القيمتين على مستوى المشروع في `settings.py`:

```python
RTL_ADMIN = {
    "FIRST_DAY_OF_WEEK": 6,
    "WEEKEND_DAYS": [5, 6],
}
```

يُدرج القالب `django_rtl_admin/base_site.html` القالب الفرعي
`django_rtl_admin/calendar_week.html`، الذي يُخرج السكربت المؤجَّل
`django_rtl_admin/js/calendar-week.js` مرفقًا بالسمتين `data-first-day-of-week`
و`data-weekend-days`:

```django
{% include "django_rtl_admin/calendar_week.html" %}
```

وفي المتصفح، يضبط الملف `calendar-week.js` الخاصية
`CalendarNamespace.firstDayOfWeek` ويغلّف الدالة `CalendarNamespace.draw` لتأخذ
خلايا أيام عطلة نهاية الأسبوع الفئة `rtl-admin-weekend` (وتوفّر ورقة الأنماط
`rtl-admin.css` تظليلًا متوافقًا مع معيار التباين WCAG AA في الوضعين الفاتح
والداكن).

::: django_rtl_admin.calendar
    options:
      heading_level: 3
      members:
        - LOCALE_WEEK_DEFAULTS
        - LocaleWeekDefaults
        - CalendarWeekConfig
        - locale_week_defaults
        - get_first_day_of_week
        - get_weekend_days
        - calendar_week_config

## أيام العمل { #business-days }

الحسابات العملية لأيام العمل وفق عطلة نهاية الأسبوع في الدول العربية،
ومُصدَّرة من جذر الحزمة مع بقية الرموز. تستعمل أرقام أيام الأسبوع اصطلاح
بايثون (`0` = الاثنين .. `6` = السبت)، وجدول الدول وتعديل `RTL_ADMIN_WEEKEND`
وقواعد العطل مشروحة في دليل [أيام العمل](workweek.md).

- `get_weekend(country)` تعيد أرقام أيام عطلة نهاية الأسبوع لدول `SA` و`EG`
  و`JO` و`KW` و`QA` و`BH` و`OM` و`AE` و`MA` (الجدول في
  [الدليل](workweek.md#weekend-table))، مع تطبيع الحالة والمسافات، والعودة
  إلى `(5, 6)` (السبت والأحد) لبقية الدول.
- `is_business_day(day, *, country, holidays=None)` تكون `True` عندما لا يقع
  `day` داخل تلك العطلة ولا تدّعيه عطل المشروع `holidays`.
- `add_business_days(day, n, *, country, holidays=None)` تنقل `n` يوم عمل
  إلى الأمام (`n > 0`) أو إلى الخلف (`n < 0`)؛ أما `n = 0` فتعيد `day`
  كما هي، بما في ذلك العطلة نهاية أسبوع والعطل.
- `business_days_between(start, end, *, country, holidays=None,
  inclusive=False)` تعدّ النطاق نصف المفتوح `[start, end)` افتراضيًا،
  و`[start, end]` عند `inclusive=True`، وتكون سالبة عندما يسبق `end`.
- `next_business_day(day, *, country, holidays=None)` و
  `previous_business_day(day, *, country, holidays=None)` هو أول يوم عمل
  بصرامة بعد `day` وقبله -- نفس `add_business_days(day, 1)` و
  `add_business_days(day, -1)`.
- `BusinessDayValidator(country, holidays=None)` محقّق صالح للتضمين في
  الهجرات لحقل `DateField` (ولأي حقل يحمل تواريخ)، و
  `BusinessDayFieldMixin` تضيف التحقق نفسه إلى حقل من نموذج Django.

```python
from datetime import date

from django_rtl_admin import (
    add_business_days,
    business_days_between,
    get_weekend,
    is_business_day,
    next_business_day,
)

assert get_weekend("SA") == (4, 5) and get_weekend("AE") == (5, 6)
assert get_weekend("ZZ") == (5, 6)  # the fallback weekend
assert is_business_day(date(2024, 1, 5), country="SA") is False  # a Friday
assert add_business_days(date(2024, 1, 4), 1, country="SA") == date(2024, 1, 7)
assert business_days_between(date(2024, 1, 4), date(2024, 1, 8), country="SA") == 2
assert next_business_day(date(2024, 1, 5), country="SA") == date(2024, 1, 7)
```

أما `holidays` فهي أي قابل تكرار يوفره المشروع من تواريخ أو مجالات
`(start, end)` مغلقة الطرفين أو دالة `day -> bool`. ولا تشحن الحزمة بيانات
عطل: فعيد الفطر وغيرها من العطل القمرية تعلنها لجنة رؤية الهلال في كل دولة
قبل الموعد بقليل ويتراجع تاريخها الميلادي نحو أحد عشر يومًا كل عام، لذا
كان جدول محفور في حزمة عامة خاطئًا للسنوات اللاحقة وكان يفرض سياسة تقويم
ديني نيابةً عنك.

تقبل كل دالة تاريخًا عاديًا أو `datetime` مدرَّة وتحافظ على نوع المُدخل.
التاريخ لا يُزيح أبدًا، أما `datetime` المدرَّة فتُقرأ في المنطقة الزمنية
النشطة (`settings.TIME_ZONE`، أو المنطقة التي يفعّلها
`django.utils.timezone.override`)، وتحتفظ النتيجة بوقت المُدخل وبإزاحته،
فلا ينتقل اليوم التقويمي إلا بعدد أيام العمل المحسوبة فعلًا.

::: django_rtl_admin.workweek
    options:
      heading_level: 3
      show_root_heading: true
      members:
        - WEEKENDS
        - DEFAULT_WEEKEND
        - BUSINESS_DAY_MESSAGE
        - get_weekend
        - is_business_day
        - add_business_days
        - business_days_between
        - next_business_day
        - previous_business_day
        - BusinessDayValidator
        - BusinessDayFieldMixin

## رومنة الأسماء العربية { #arabic-name-romanization }

تنقحر الدالة `romanize_arabic(text, *, scheme="icao")` الأسماء الشخصية
والعبارات العربية إلى الحروف اللاتينية دون أي اعتماديات خارجية. ينفّذ النظام
الافتراضي `"icao"` جدول ICAO Doc 9303 Part 3 لجوازات السفر (أحرف `A`–`Z` كبيرة
مع بادئات `X`، والتاء المربوطة `XAH` في آخر الكلمة و`XTA` في غير ذلك، ومضاعفة
الحرف المشدّد، دون إدغام شمسي)؛ بينما ينتج النظام `"simple"` صيغة ASCII مختلطة
مقروءة مع أداة التعريف `al-` وإدغام الحروف الشمسية. وتمرّ النصوص غير العربية
كما هي بينما تتحول الأرقام العربية الهندية إلى ASCII.

```python
from django_rtl_admin import RomanizedNameMixin, romanize_arabic

assert romanize_arabic("فاطمة الزهراء") == "FAXTTMXAH ALZHRAXE"
assert romanize_arabic("فاطمة الزهراء", scheme="simple") == "Fatma az-Zhra"
assert romanize_arabic("عبد الرحمن", scheme="simple") == "Abd ar-Rhmn"
```

راجع [رومنة الأسماء العربية](romanize.md) للاطّلاع على جداول الحروف الكاملة،
ومرشح القوالب `|romanize`، والمزيج `RomanizedNameMixin`، وفحص النظام
`rtl_admin.E002`.

::: django_rtl_admin.romanize
    options:
      heading_level: 3
      members:
        - ICAO_TABLE
        - SUN_LETTERS
        - romanize_arabic
        - RomanizedNameMixin
        - check_romanized_admin

## Arabic personal names { #arabic-personal-names }

الأدوات خلف [Arabic personal names](names.md) تحلّل الاسم الكامل إلى أجزاءه
وتعيد عرضه بأي أسلوب وتحوّله إلى الحروف اللاتينية:

```python
from django_rtl_admin import format_arabic_name, split_arabic_name, transliterate_name

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert (name.given, name.father, name.grandfather, name.family) == ("محمد", "علي", "أحمد", "الشمري")
assert name.prefix == "ال" and not name.ambiguous
assert format_arabic_name(name, "short") == "محمد الشمري"
assert format_arabic_name(name, "formal-letter") == "محمد علي أحمد الشمري"
assert transliterate_name(name, style="short") == "Mhmd Ash-Shmri"
```

الأسماء المتاحة: `split_arabic_name` و`format_arabic_name`
و`transliterate_name` و`is_laqab` و`is_nisba` و`ArabicName` و`STYLES`
و`NameStyle` و`ArabicNameField` و`ArabicNameWidget`
و`ArabicNameAdminMixin`. يتحقق فحص النظام `rtl_admin.E014` من
`arabic_name_fields`.

## البحث عن السجلات المحتمل تكرارها { #duplicate-finder }

يمكنك استيراد `name_key` و`name_similarity` و`find_duplicates` و`DuplicateFinderAdminMixin`
من `django_rtl_admin` أو `django_rtl_admin.duplicates`.

| الواجهة | النتيجة |
| --- | --- |
| `name_key(value: str \| None) -> str` | مفتاح تقريبي لمقارنة صيغ كتابة الاسم. تعيد الدالة `""` إذا كانت القيمة `None` أو نصًّا فارغًا. |
| `name_similarity(a, b) -> float` | درجة تشابه من `0.0` إلى `1.0` بين مفتاحَي الاسمين، محسوبةً من مسافة ليفنشتاين. إذا كان أيٌّ من المفتاحين فارغًا، فالدرجة `0.0`. لا تشترط هذه الدالة أن يتفق المفتاحان في بدايتهما. |
| `find_duplicates(queryset, fields, *, threshold=0.85, limit=500)` | قائمة من النوع `list[DuplicateGroup]` الناتجة من فحص أول `limit` سجل. مرّر استعلامًا يعيد كائنات النموذج وتسلسلًا من أسماء الحقول النصّية الموجودة فيه مباشرةً. |
| `DuplicateFinderAdminMixin` | يضيف إجراءً للقراءة فقط في لوحة الإدارة. اضبط `duplicate_fields` و`duplicate_threshold` و`duplicate_limit` في فئة `ModelAdmin`. |

```python
from django_rtl_admin import name_key, name_similarity

assert name_key(None) == ""
assert name_key("عبد الرحمن") == name_key("Abdulrahman")
assert name_similarity("مُحَمَّد", "Mohammed") == 1.0
assert name_similarity("مُحَمَّد", None) == 0.0
```

يمكن استيراد نوعَي النتائج `DuplicateGroup` و`DuplicateMatch` من
`django_rtl_admin.duplicates`. تضمّ `DuplicateGroup.matches` عناصر من النوع
`DuplicateMatch` في صفّ (`tuple`). لكل عنصر الخاصيتان `obj` (كائن النموذج)
و`score` (أعلى درجة تشابه بلغت الحدّ المطلوب في مقارنة مباشرة بسجل آخر).
لا توجد درجة للمجموعة كلّها.

يقارن الفحص المفاتيح غير الفارغة عبر الحقول المحدّدة، ولا يجري المقارنة إلا بين
مفتاحين يتفقان في أول حرفين (أو في المفتاح كاملًا إذا كان أقصر من حرفين). تُقبل
الدرجة المساوية للحدّ الأدنى، ويجب أن تتراوح قيمة الحدّ بين `0.0` و`1.0`.
وقد تظهر سجلات في مجموعة واحدة إذا ربطت بينها سلسلة من المقارنات المقبولة، حتى
لو لم يبلغ التشابه بين كل زوج منها الحدّ الأدنى. تتبع النتائج ترتيب الفحص؛ فإذا
لم يكن للاستعلام ترتيب ولم يسبق تحديد شريحة منه، تُرتّب السجلات حسب `pk`.
يجب ألا يكون `limit` سالبًا، ويُطبّق في SQL قبل قراءة السجلات. يعيد الحدّ `0`
قائمة فارغة. اضبط الترتيب قبل اقتطاع أي شريحة إذا أردت التحكّم في السجلات التي
تشملها. لا تُجرى أيّ كتابة في قاعدة البيانات.

راجع [دليل البحث عن التكرارات المحتملة](duplicates.md) لمعرفة طريقة التفعيل
وقواعد المطابقة وحدودها. لا يُستخدم مفتاح المقارنة معرّفًا ولا صيغةً رسميةً لنقل الاسم.

## العناوين البريدية { #postal-addresses }

توفّر `django_rtl_admin.address` دعم تخزين وطباعة العناوين البريدية في تسع دول
عربية: تعيد `format_address(address, *, country, language=None)` أسطر عرض
بالترتيب الوطني الموثّق للدول `SA` و`AE` و`EG` و`JO` و`KW` و`QA` و`BH` و`OM`
و`MA`، مع تراجع عام موثّق لأي رمز آخر. التسميات بالعربية أو الإنجليزية بحسب
اختيار `language` أو اللغة النشطة، ويمرّ كل سطر عبر `isolate_runs` للعزل
ثنائي الاتجاه.

| العملية | النتيجة | متى تستخدمها |
| --- | --- | --- |
| `format_address()` | قائمة أسطر عرض نصية عادية بمحارف عزل Unicode. | طباعة عنوان أو عرضه بالترتيب الوطني لأسطر الدولة. |
| `parse_saudi_short_address()` | صنف البيانات المجمّد `SaudiShortAddress` (`normalized`، `letters`، `digits`). | قبول العنوان المختصر السعودي (`RRRD2929`) بأحرف صغيرة أو مسافات أو أرقام عربية هندية. |
| `SaudiShortAddressValidator` | `None` عند النجاح؛ قابل للتسلسل في الترحيلات. | التحقق من حقل `CharField` في نموذج البيانات دون إعادة كتابته. |
| `SaudiShortAddressFormField` | الصيغة المضغوطة بأحرف كبيرة عند التنظيف. | تطبيع مدخلات النموذج (`"rrrd ٢٩٢٩"` ← `"RRRD2929"`). |
| `PostalCodeValidator(country)` | `None` عند النجاح؛ قابل للتسلسل في الترحيلات. | فحص صيغة الرمز البريدي الموثّقة: خمس خانات لـ`SA` (ويجوز أن تتبعها `-` والرقم الإضافي من أربع خانات، `13337-1234`) و`EG` و`JO` و`KW` و`MA`؛ وثلاث لـ`OM`؛ أما `AE` و`QA` و`BH` فلا رموز بريدية لها وتقبل الفارغ فقط. |

```python
from django_rtl_admin import format_address
from django_rtl_admin.bidi import strip_isolates

lines = format_address(
    {"building": "12", "street": "شارع النيل", "city": "القاهرة", "postal_code": "11511"},
    country="EG",
    language="ar",
)
assert [strip_isolates(line) for line in lines] == ["12 شارع النيل", "القاهرة 11511"]
```

في القوالب استخدم `{{ address|address_lines:"SA" }}` (أو `"SA,en"` للتسميات
الإنجليزية). راجع [العناوين البريدية](address.md) للاطّلاع على ترتيبات الأسطر
والتراجع العام ورموز الأخطاء وتهريب المرشّح.

## عدّ مقاطع الرسائل القصيرة { #sms-segments }

تعدّ الوحدة `django_rtl_admin.sms` مقاطع الرسائل القصيرة: يحمل نص GSM-7
160 وحدة في مقطع واحد (153 في كل مقطع عند التقسيم، وتُحسَب الأحرف الإضافية
وحدتين)، بينما يستخدم النص العربي أو الفارسي أو الرموز التعبيرية أو أي حرف
غير GSM ترميز UCS-2 بسعة 70 وحدة UTF-16 (67 في كل مقطع عند التقسيم، وتُحسَب
الأحرف خارج المستوى الأساسي وحدتين). لا ترفع `sms_info(text)` أي خطأ وتعيد
كائن `SmsInfo` المجمّد (`encoding` و`length` و`segments`
و`per_segment_limit` و`remaining` و`ucs2_characters`). ويفرض
`SmsSegmentsValidator(max_segments)` وحقل النموذج `SmsTextField` وحقل
الاستمارة `SmsTextFormField` حدًّا للمقاطع، ويضيف `SmsAdminMixin` عدّادًا
مباشرًا وإجراء **معاينة عدد مقاطع الرسائل القصيرة** لحقول `sms_fields`؛
ويتحقق فحص النظام `rtl_admin.E012` من ذلك الإعداد. راجع
[عدّ مقاطع الرسائل القصيرة](sms.md).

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

::: django_rtl_admin.sms
    options:
      heading_level: 3
      members:
        - SmsInfo
        - sms_info
        - SmsSegmentsValidator
        - SmsTextField
        - SmsTextFormField
        - SmsTextarea
        - SmsAdminMixin
        - check_sms_admin

## أسماء الملفات العربية { #filenames }

يمكن استيراد الأدوات التالية من `django_rtl_admin.filenames` أو مباشرةً من
`django_rtl_admin`. يصف الفحص الاسم كما ورد، أما اختيار اسم للتخزين وعرضه
للمستخدم فلكلٍّ منهما قواعد مختلفة.

| الأداة | النتيجة |
| --- | --- |
| `inspect_filename(name)` | كائن غير قابل للتعديل من `FileNameInfo(base, ext, has_bidi_override, has_control_chars, reserved_on_windows, byte_length, spoof_risk)` يصف النص الأصلي. يشمل الامتداد النقطة ويُحدَّد بحسب ترتيب المحارف في النص. |
| `safe_filename(name, *, max_length=100, max_bytes=255, replacement="_", keep_arabic=True)` | اسم واحد للتخزين بصيغة NFC. يقيس الحدّ الأول نقاط الترميز، والثاني البايتات بترميز UTF-8، ويشمل كلاهما الامتداد. تُرفع `ValueError` إذا لم يترك الامتداد مساحة للاسم. |
| `display_filename(name)` | اسم الملف بعد حذف المجلدات ومحارف التحكم، مع عزل الجزء السابق للامتداد بين FSI وPDI وإبقاء الامتداد خارجهما. النتيجة نص عادي لا مفتاح تخزين ولا شيفرة HTML. |
| `SafeFileNameValidator()` | يفحص اسمًا أو كائنًا له خاصية `.name`. يرفع `ValidationError` بالرمز `unsafe_filename` إذا كانت `spoof_risk` صحيحة، ولا يعيد تسمية الملف. |
| `SafeFileNameAdminMixin` | يفحص أسماء الملفات المرفوعة إلى الحقول المحدّدة في `safe_filename_fields`، ويعرض أسماءها معزولة ومن دون المجلدات في `list_display`. يكشف `rtl_admin.E017` الأخطاء في تعريف هذه الحقول. |
| `SafeUploadTo(prefix="", date_path=False)` | كائن يُمرَّر إلى `upload_to` في `FileField` أو `ImageField`، ويستطيع Django حفظ تعريفه في الترحيلات. يضيف المجلد النسبي والتاريخ المحلي `YYYY/MM/DD/` عند طلبهما، ثم يقصّر الاسم المنقّى بحسب المساحة المتبقية في الحقل. |

```python
from django_rtl_admin.filenames import inspect_filename, safe_filename

assert inspect_filename("أرشيف.tar.gz").ext == ".gz"
assert safe_filename("receipts/فاتورة?.pdf") == "فاتورة_.pdf"
```

راجع [أسماء الملفات العربية](filenames.md) لقواعد تسمية الملفات وإعداد لوحة الإدارة.

::: django_rtl_admin.filenames
    options:
      heading_level: 3
      members:
        - FileNameInfo
        - inspect_filename
        - safe_filename
        - display_filename
        - SafeUploadTo
        - SafeFileNameValidator
        - SafeFileNameAdminMixin

## مدة القراءة { #reading-time }

استورد الأسماء الآتية من `django_rtl_admin.readtime`:

| الأداة | النتيجة |
| --- | --- |
| `count_words(text, *, strip_html=True)` | عدد كلمات Unicode في نص عادي أو HTML. |
| `reading_time(text, *, wpm=None, strip_html=True)` | كائن غير قابل للتعديل من `ReadingTime(words, minutes, seconds)`. |
| `format_reading_time(minutes, *, language=None)` | عبارة تعرض الدقائق الكاملة، وتستخدم لغة Django النشطة افتراضيًا. |
| `ReadingTimeAdminMixin` | عمود اختياري في قائمة السجلات وصف للقراءة فقط في نموذج التعديل، استنادًا إلى `reading_time_fields`. |

تقرّب `reading_time()` المدة إلى الأسفل لأقرب ثانية كاملة، بحد أدنى ثانية واحدة
إذا وجدت كلمة واحدة على الأقل، ثم تقسّم المجموع إلى دقائق وثوانٍ متبقية. مرّر
عددًا صحيحًا موجبًا إلى `wpm` لتجاوز إعداد `RTL_ADMIN_READING_WPM` في استدعاء
واحد؛ والقيمة الافتراضية هي `DEFAULT_READING_WPM` ‏(200). راجع
[مدة القراءة](reading-time.md) لقواعد العدّ ومكتبة القوالب `rtl_readtime` وإعداد
لوحة الإدارة.

::: django_rtl_admin.readtime
    options:
      heading_level: 3
      members:
        - count_words
        - reading_time
        - ReadingTime
        - format_reading_time
        - ReadingTimeAdminMixin

## لوحات المركبات { #vehicle-plates }

تتولى الوحدة `django_rtl_admin.plates` تطبيع لوحات تسجيل المركبات في المملكة
العربية السعودية (`SA`) ومصر (`EG`) وتخزينها والبحث فيها وعرضها بلغة Python
خالصة دون أي اعتماديات تشغيل جديدة ودون استعلامات SQL خام. راجع
[لوحات المركبات](plates.md) للاطّلاع على جداول الحروف السبعة عشر ومصادرها
والتكامل مع لوحة الإدارة ومرشّح القوالب.

```python
from django_rtl_admin import format_plate, normalize_plate

plate = normalize_plate("1234-abj", country="SA")
assert plate.display == "ا ب ح 1234"
assert format_plate(plate, country="SA", style="latin") == "ABJ 1234"
assert format_plate(plate, country="SA", style="both") == "ا ب ح 1234 / ABJ 1234"
```

::: django_rtl_admin.plates
    options:
      heading_level: 3
      members:
        - Plate
        - SA_ARABIC_TO_LATIN
        - SA_LATIN_TO_ARABIC
        - EG_ARABIC_TO_LATIN
        - EG_LATIN_TO_ARABIC
        - normalize_plate
        - format_plate
        - PlateField
        - PlateFormField

## الحقول ثنائية اللغة { #bilingual-fields }

تجمع الوحدة `django_rtl_admin.bilingual` عمودَين للعربية (`<name>_ar`)
والإنجليزية (`<name>_en`) تحت اسم منطقي واحد مع الإبقاء على عمودَي Django
العاديَّين والمستقرَّين في الترحيلات:

- يضيف `BilingualField` عمودَين عاديَّين من نوع `models.CharField` أو
  `models.TextField` (`<name>_ar` و`<name>_en`) عبر `contribute_to_class()`،
  ويثبّت واصفًا للقراءة فقط من نوع `BilingualDescriptor` يعيد قيمة اللغة النشطة
  ثم اللغة الأخرى ثم `""`.
- تطبّق الدالة `bilingual(value_ar, value_en, *, language=None)` قواعد
  الاختيار والتراجع نفسها خارج النماذج. وفي القوالب استخدم
  `{{ obj.title_ar|bilingual:obj.title_en }}`.
- يجمّع `BilingualAdminMixin` كل زوج في صف نموذج واحد مُسمّى بالسمات
  `dir="rtl" lang="ar"` و`dir="ltr" lang="en"`، ويفرض الجانب المطلوب
  (`required="ar"` أو `required="en"`) برسالة تحقق مترجمة، ويوسّع الأسماء
  المنطقية في `search_fields` و`list_display` و`list_display_links`
  و`sortable_by` و`exclude` و`ordering`.
- يتحقق فحص النظام `rtl_admin.E007` من قيمة `required` ويكتشف تعارض أسماء
  الحقول.

```python
from django.db import models

from django_rtl_admin import BilingualField, bilingual


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")


assert bilingual("كتاب", "Book", language="ar") == "كتاب"
assert bilingual("", "Book", language="ar") == "Book"
```

راجع [الحقول ثنائية اللغة](bilingual.md) لأمثلة النماذج والقوالب ولوحة الإدارة
بالتفصيل.

::: django_rtl_admin.bilingual
    options:
      heading_level: 3
      members:
        - BilingualField
        - BilingualDescriptor
        - bilingual
        - BilingualAdminMixin
        - get_bilingual_fields
        - check_bilingual_model
        - check_bilingual_models

## التفرّد مع مراعاة الإملاء العربي { #arabic-aware-uniqueness }

ترفض الوحدة `django_rtl_admin.uniqueness` القيم التي لا تختلف عن قيمة مخزّنة إلا
بالتشكيل أو التطويل أو صور الألف والهمزة أو التاء المربوطة أو الألف المقصورة أو
الأرقام الهندية أو محارف الاتجاه الخفية:

- تعيد `arabic_unique_key(value)` القيمة `normalize_arabic(strip_isolates(value))`
  بالقواعد الافتراضية، وتتعارض قيمتان عندما يتساوى مفتاحاهما.
- يعمل `ArabicUniqueValidator(field_name=None, *, queryset=None, scope=(),
  condition=None, instance=None, message=None, code=None)` على حقل نموذج بيانات
  (فيقارن عبر `_base_manager` مستبعدًا الصف قيد التعديل) أو على حقل نموذج إدخال
  إذا مُرّر `queryset`.
- `ArabicUniqueConstraint(field_name, *, name, scope=(), condition=None, ...)`
  قيد `UniqueConstraint` على فهرس دالّي للمفتاح. يوحّد PostgreSQL كل القواعد في
  SQL، ويوحّد SQLite المحارف الواردة في `SQL_NORMALIZED_CHARS["sqlite"]`. وتطبّق
  `validate()` المفتاح الكامل في Python دائمًا.
- يحوّل `ArabicUniqueAdminMixin` خطأ `IntegrityError` الصادر عن هذا القيد إلى
  خطأ في النموذج أو رسالة في لوحة الإدارة بدلًا من خطأ في الخادم.
- يبلّغ فحص النظام `rtl_admin.E010` عن أيٍّ منهما على حقل غير نصي.

```python
from django_rtl_admin import arabic_unique_key

assert arabic_unique_key("مُحَمَّد") == "محمد"
assert arabic_unique_key("مدرسة ١٢") == "مدرسه 12"
```

راجع [التفرّد مع مراعاة الإملاء العربي](uniqueness.md) لأمثلة نماذج البيانات
ونماذج الإدخال والترحيلات ولوحة الإدارة وما يحسبه كل خادم قاعدة بيانات في SQL.

::: django_rtl_admin.uniqueness
    options:
      heading_level: 3
      members:
        - arabic_unique_key
        - ArabicUniqueValidator
        - ArabicUniqueConstraint
        - ArabicUniqueAdminMixin
        - SQL_NORMALIZED_CHARS
        - check_arabic_unique_model
        - check_arabic_unique_models

## الترتيب الأبجدي العربي { #arabic-collation }

ترتّب وحدة `django_rtl_admin.collation` الأسماء العربية ترتيبًا معجميًا
وتفهرسها بحسب الحرف. مفتاحها `arabic_sort_key(text)` ثابت وقابل للتجزئة ويصلح
لـ `sorted()`: تُطوى صور الهمزة على الألف عبر الاسم كله (وكسر التعادل الثابت
يفصل فقط بين الأسماء المتساوية في كل الحروف المطوية)، والتاء المربوطة
على الهاء، والألف المقصورة والياء المهموزة على الياء، ويُهمَل التشكيل والتطويل
ومحارف التحكم بالاتجاه، وتأتي الحروف الفارسية والأردية بعد حروفها الأساسية،
وتُفرز اللاتينية بعد الأبجدية العربية كلها. وتعيد `None` و`""` المفتاح `((), ())`
الذي يُفرز أولًا. أما `arabic_sort_key` في جذر الحزمة، القادم من أدوات التنسيق،
فمفتاح مختلف لم يتغيّر.

```python
from django_rtl_admin.collation import arabic_sort_key, first_letter

assert sorted(["آمنة", "أحمد", "اسماء"], key=arabic_sort_key) == ["أحمد", "اسماء", "آمنة"]
assert arabic_sort_key("مُحَمَّد") == arabic_sort_key("محمد")
assert arabic_sort_key("پدر") > arabic_sort_key("بشر")
assert arabic_sort_key("يوسف") < arabic_sort_key("Dune")
assert first_letter("الكتاب") == "ا"
assert first_letter("الكتاب", skip_article=True) == "ك"
```

تعيد `first_letter(text, *, skip_article=False)` حرف الفهرس: حرفًا من
`ARABIC_ALPHABET`، أو حرفًا لاتينيًا كبيرًا، أو `""`. ومع `skip_article=True`
تُتخطّى أداة التعريف `الـ` في البداية. و`ArabicLetterListFilter` شريط جانبي في
قائمة التغيير يسرد الأبجدية كلها مع مجموعتي اللاتينية و«أخرى» وأعدادها؛ اضبط
`field_name` في صنف فرعي (يجوز عبور العلاقات) واختياريًا `skip_article = True`.
يصفّي الاختيار في قاعدة البيانات عبر `istartswith` على الصور المطوية، دون SQL
خام. ويرتّب `ArabicOrderingAdminMixin` قائمة التغيير بحسب المفتاح على
`arabic_ordering_fields` (تسلسل من مسارات حقول نصية، مع بادئة `-` للنزول):
يرتّب PostgreSQL ذو ترتيب ICU ‏`ar-x-icu` المكتشف وقت التشغيل في SQL عبر
`Collate`؛ وتفرز الخوادم الأخرى في Python حتى `ARABIC_ORDERING_ROW_LIMIT`
(2000) صف، ويمكن تجاوزه لكل إدارة عبر `arabic_ordering_row_limit`؛ وفوق الحد
يبقى الترتيب الافتراضي ويظهر تحذير واحد في لوحة الإدارة. ويرفض فحص النظام
`rtl_admin.E013` الحقول المفقودة أو غير النصية في أي من الإعدادين. راجع
[الترتيب الأبجدي العربي والفهرس الهجائي](collation.md) للقواعد والاستراتيجيات
والأمثلة.

::: django_rtl_admin.collation
    options:
      heading_level: 3
      members:
        - arabic_sort_key
        - first_letter
        - ARABIC_ALPHABET
        - ArabicLetterListFilter
        - ArabicOrderingAdminMixin
        - ICU_COLLATION
        - ARABIC_ORDERING_ROW_LIMIT
        - check_arabic_collation_admin
