---
title: معرّفات الروابط العربية | django-rtl-admin
description: ولّد معرّفات للروابط بحروف عربية أو لاتينية من العناوين العربية، واملأ حقل ArabicSlugField الفارغ دون تغيير الروابط المنشورة، واضبط التفرّد على مستوى النموذج أو الفئة.
---

# معرّفات الروابط العربية { #arabic-slugs }

يمكن كتابة العنوان `مُحَمَّد ١٢` في الرابط بصيغة `محمد-12` أو `muhammad-12`.
لتوليد النص استخدم `django_rtl_admin.slugs.arabic_slugify`، أو عرّف حقلًا من النوع
`ArabicSlugField` في نموذج Django لتوليده عند الحفظ. لا يتطلب أيّ من الطريقتين
تغيير العنوان نفسه.

## اختيار الحروف { #choose-a-script }

تُعيد `arabic_slugify(text, *, mode="unicode", max_length=None)` نصًا عاديًا.
اختر `mode="latin"` لرابط بحروف ASCII؛ وترفع الدالة `ValueError` إذا كان الوضع
غير معروف أو كان حدّ الطول غير صالح.

```python
from django_rtl_admin.slugs import arabic_slugify

assert arabic_slugify("مُحَمَّد ١٢", mode="unicode") == "محمد-12"
assert arabic_slugify("مُحَمَّد ١٢", mode="latin") == "muhammad-12"
assert arabic_slugify("باب البيت", mode="unicode", max_length=5) == "باب"
```

يُبقي وضع **Unicode** الحروف العربية. يطبّق التطبيع التوافقي NFKC (بما في ذلك
أشكال العرض العربية)، ويحذف التشكيل (U+064B–U+065F وU+0670) والتطويل (`ـ`)
ومحارف Unicode ذات الخاصية `Bidi_Control`، ويحوّل الأرقام العربية الهندية
والفارسية إلى أرقام من `0` إلى `9`.

| الحروف في العنوان | الحروف في معرّف Unicode |
| --- | --- |
| `أ`، `إ`، `آ`، `ٱ` | `ا` |
| `ؤ`، `ئ` | `و`، `ي` على الترتيب |
| `ء`، `ة`، `ى` | تبقى كما هي: `ء`، `ة`، `ى` |

تُحوَّل الحروف التي لها صيغة صغيرة إلى تلك الصيغة. يحلّ فاصل `-` واحد محلّ أيّ
سلسلة من المحارف التي ليست حروفًا ولا أرقامًا، بما فيها الفراغات وعلامات الترقيم
والشرطة السفلية `_`، من دون إبقاء فاصل في أول المعرّف أو آخره. مثلًا، يصبح
`أَبْواب__القِراءة ۱۲` معرّفًا بصيغة `ابواب-القراءة-12`.

أما **الوضع اللاتيني** فيبدأ بالعنوان الأصلي لا بمعرّف Unicode. يستدعي
`romanize_arabic(text, scheme="simple")` ثم دالة `slugify()` من Django في وضع
ASCII. لذلك تؤثر الحركات القصيرة المكتوبة والشدّة في الناتج: يعطي `مُحَمَّد`
المعرّف `muhammad`، في حين يعطي `محمد` دون تشكيل المعرّف `mhmd`. تجد أمثلة أخرى
في [قواعد الرومنة المبسّطة](romanize.md#simple-scheme).

في كلا الوضعين يكون الناتج `""` عند تمرير `None` أو نص فارغ أو فراغات فقط. وإن
كان النص عربيًا ولم يبقَ منه ما يصلح للمعرّف، يكون الناتج البديل `arabic`؛ ومن
أمثلة ذلك نصّ لا يحوي سوى التطويل، أو حرف `ء` بمفرده في الوضع اللاتيني. تعني
`max_length=None` عدم فرض حد للطول؛ وفي غير ذلك مرّر عددًا صحيحًا موجبًا. عند
الاختصار تبقى المقاطع المفصولة بشرطة كاملةً ما أمكن (فيصبح `باب-البيت` عند الحدّ
5 معرّفًا بصيغة `باب`). وإذا كان المقطع الأول أطول من الحدّ، يُقتطَع منه ما يتّسع له الحقل.

الدالة المتاحة باسم `django_rtl_admin.arabic_slugify` (وكذلك في
`django_rtl_admin.formatting`) **مختلفة ولم تتغيّر**. تقبل الوسيط `allow_unicode`
وتستخدم افتراضيًا جدولًا ثابتًا للنقحرة. استمر في استخدامها للروابط القائمة؛ راجع
[مرجع الدالة](api.md#arabic-slugify).

## ملء حقل فارغ في نموذج البيانات { #arabic-slug-field }

```python
from django.db import models

from django_rtl_admin import ArabicSlugField


class Book(models.Model):
    title = models.CharField(max_length=200)
    slug = ArabicSlugField(populate_from="title", unique=True, blank=True)
```

يرث `ArabicSlugField` الحقل `models.SlugField`. اختر الحروف باستخدام `mode`
(القيمة الافتراضية `"unicode"` والبديل `"latin"`) بدلًا من `allow_unicode`.
تظل خيارات الحقل المعتادة مثل `max_length` و`blank` سارية. يتيح `blank=True`
في هذا المثال للمحرّر ترك الحقل فارغًا في نموذج الإدخال.

يحدّد `populate_from` اسم الحقل الذي يُؤخذ منه العنوان. يُولَّد المعرّف إذا كان
فارغًا، لا عند كل تغيير للعنوان. وإذا كان المعرّف غير فارغ، فلا يُستبدل، سواء
كُتب يدويًا أو وُلّد عند حفظ سابق. وإذا لم تضبط `populate_from`، فأدخل المعرّف
بنفسك. تحتفظ ترحيلات Django بخيارات الحقل؛ وكما تفعل عند إضافة أيّ حقل إلى
نموذج البيانات، أنشئ ترحيلًا وطبّقه.
شغّل `python manage.py check` للتأكّد من اسم حقل المصدر: يعني الخطأ
`rtl_admin.E004` أن `populate_from` يشير إلى حقل غير موجود في النموذج.

لروابط Unicode استخدم مسارًا يقبل حروف Unicode مثل
`path("books/<str:slug>/", book_detail)`. لا يطابق محوّل المسار `<slug:slug>`
المدمج في Django إلا محارف ASCII، حتى لو كان حقل النموذج يقبل Unicode.

## التفرّد على مستوى النموذج أو ضمن نطاق { #slug-uniqueness }

يجعل `unique=True` المعرّف فريدًا على مستوى النموذج كله. يأخذ أول كتاب بعنوان
`طبعة` المعرّف `طبعة`، ثم تأخذ الكتب التالية بالعنوان نفسه `طبعة-2` و`طبعة-3`
وهكذا، مع تخطّي القيم المشغولة. يُختصَر الجزء المشتقّ من العنوان ليبقى متّسع
للاحقة كاملةً ضمن `max_length`. إذا تعذّر إدراج حرف واحد مع اللاحقة، تفشل عملية
الحفظ بخطأ `ValueError`. وعند إعادة توليد المعرّف لسجل قائم لا يُحتسب
السجل نفسه ضمن التكرارات. وإذا لم تضبط `unique=True` ولا `unique_with`، فقد
تكون للكتب ذات العنوان نفسه معرّفات متطابقة.

للسماح باستخدام المعرّف
نفسه في فئتين مختلفتين، **لا تضبط `unique=True`**، واستخدم `unique_with=("category",)`.
عندئذ يبحث الحقل عن معرّف مطابق بين سجلات الفئة نفسها فقط. اضمن التفرّد في
قاعدة البيانات بتعريف `UniqueConstraint` على الأعمدة نفسها:

```python
class Article(models.Model):
    category = models.CharField(max_length=40)
    title = models.CharField(max_length=200)
    slug = ArabicSlugField(populate_from="title", unique_with=("category",), blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("category", "slug"), name="article_category_slug_uniq"),
        ]
```

لا ينشئ `unique_with` قيدًا في قاعدة البيانات، وإضافته إلى حقل ضُبط فيه
`unique=True` لا تلغي التفرّد على مستوى النموذج. ولا يحجز الاستعلام المعرّف:
قد تختار عمليتا حفظ متزامنتان القيمة نفسها. لذا أبقِ القيد وعالج `IntegrityError`
خارج المعاملة إذا احتمل تزامن الكتابة. لا يتغيّر المعرّف المُدخل يدويًا حتى لو
كان مكرّرًا وخالف القيد.

## المعاينة في لوحة الإدارة { #admin-preview }

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin

from .models import Book


@admin.register(Book)
class BookAdmin(BidiSafeAdminMixin, admin.ModelAdmin):
    prepopulated_fields = {"slug": ("title",)}
```

استخدم `prepopulated_fields` لمعاينة المعرّف أثناء الكتابة؛ أما `populate_from`
فهو إعداد لنموذج البيانات لا يتطلب نموذج إدخال في لوحة الإدارة ولا JavaScript.
لا تتحقق المعاينة من التفرّد. عند إرسال القيمة المعروضة تُعامَل كمعرّف غير فارغ:
إذا تكرّر المعرّف فعدّله، أو امسحه قبل الحفظ ليُولِّد `populate_from` معرّفًا متاحًا.
وتبقى لحقول `models.SlugField` العادية
[طريقتها الحالية في لوحة الإدارة](admin-mixin.md#arabic-slug-prepopulation).
