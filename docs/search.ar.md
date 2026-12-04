---
title: البحث العربي بعد التطبيع | django-rtl-admin
description: طابِق جزءًا من النص أو بدايته أو قيمته كاملةً في حقول عربية بعد التطبيع. تعرّف على فهرسة البحث الجزئي في PostgreSQL أو تخزين مفتاح البحث.
---

# البحث العربي بعد التطبيع { #normalized-arabic-search }

إذا بحث القارئ عن `مكتبه 12`، أمكنه العثور على العنوان المخزَّن بالصورة `مَكْتَبَة ١٢`.
يطبّق `ArabicSearchMixin` التطبيع على عبارة البحث والأعمدة المحددة **عند المقارنة فقط**،
فيبقى العنوان معروضًا بكتابته الأصلية. لا يتطلّب تفعيل البحث أي ترحيل لقاعدة البيانات.

## تحديد حقول البحث في لوحة الإدارة { #choose-the-admin-fields }

```python
from django.contrib import admin

from django_rtl_admin import ArabicSearchMixin

from .models import Book


@admin.register(Book)
class BookAdmin(ArabicSearchMixin, admin.ModelAdmin):
    arabic_search_fields = ("title", "^author", "=publisher__name")
    search_fields = ("isbn",)
```

ضع المزيج قبل `admin.ModelAdmin`. يحدّد كل مدخل في `arabic_search_fields` كيفية
مقارنة عبارة البحث بقيمة الحقل بعد تطبيع الطرفين:

| المدخل | نوع المطابقة | مثال |
| --- | --- | --- |
| `title` | `icontains`: في أي موضع من النص | عند البحث عن `مكتبه` يظهر العنوان `دليل مَكْتَبَة المدينة`. |
| `^author` | `istartswith`: في بداية الحقل | يطابق `احمد` اسم `أحمد شوقي`، لا `محمد أحمد`. |
| `=publisher__name` | `iexact`: قيمة الحقل كاملةً | تطابق `النهضه` اسم الناشر `النَّهْضَة`، لا `دار النهضة`. |

اكتب المسارات في قائمة أو صفّ، حتى للحقل الواحد: `("^author",)` لا `"^author"`.
استخدم `__` لعبور علاقة، كما في `publisher__name`. يجب أن ينتهي المسار بحقل نصّي؛
ولا تُقبل لواحق الاستعلام مثل `__icontains` أو بادئة البحث النصّي الكامل `@`.
يُبلّغ [فحص النظام `rtl_admin.E005`](system-checks.md#arabic-search-field-check) عن المداخل غير الصالحة.

يكفي تحديد الحقول العربية لإظهار مربع البحث. أضف `search_fields` للبحث في حقول
أخرى مثل `isbn`. إذا كرّرت `publisher__name` فيها، ببادئة بحث أو دونها، تظلّ
مطابقة اسم الناشر كاملةً بعد التطبيع. أما المدخل الذي له لاحقة استعلام صريحة
في `search_fields`، مثل `publisher__name__icontains`، فيعالجه Django كالمعتاد
وقد يطابق النص بصورة مستقلة.

وكما في بحث Django، يجب أن تطابق كل كلمة حقلًا واحدًا على الأقل. ضع العبارة
بين علامتي اقتباس للبحث عنها كاملةً. ترك مربع البحث فارغًا لا يصفّي قائمة السجلات.
أما عبارة غير فارغة لا تحوي إلا علامات يحذفها التطبيع (كالفتحة `َ`) فلا تطابق
أي حقل مطبّع. وتظل العبارة الأصلية قابلة للمطابقة في الحقول العادية.

تختلف هذه الطريقة عن [البحث بالتعابير النمطية في `BidiSafeAdminMixin`](admin-mixin.md#arabic-search-folding).
اختر البحث بعد التطبيع لتحديد الحقول التي تسري عليها قواعد المطابقة أو لإنشاء فهرس على
التعبير المستخدم. لا تحتاج إلى `BidiSafeAdminMixin`. وقد يُضيف الجمع بين مزائج البحث
نتائج أخرى؛ فإذا استخدمت `BidiSafeAdminMixin` للعرض فقط ولم ترد نتائج البحث
بالتعابير النمطية، فاضبط `bidi_fold_search = False` في فئة الإدارة تلك.

## ما الذي يعدّه البحث مطابقًا؟ { #what-counts-as-a-match }

تُنشئ `normalize_arabic()` مفتاح بحث نصّيًا في Python. إذا كُتبت المدّة أو الهمزة
فوق الحرف أو تحته بعلامة منفصلة (U+0653–U+0655)، تُحذف هذه العلامة متى كان
`fold_hamza` **أو** `strip_tashkeel` مفعّلًا. للإبقاء عليها اضبط الخيارين معًا
على `False`. أما الحركات الأخرى فتبقى كما هي عند ضبط `strip_tashkeel=False`.

| الخيار وقيمته الافتراضية | الأثر |
| --- | --- |
| `fold_hamza=True` | تتحوّل `آ` و`أ` و`إ` و`ٱ` إلى `ا`، و`ؤ` إلى `و`، و`ئ` إلى `ي`. وتبقى الهمزة المفردة `ء` كما هي. |
| `fold_ta_marbuta=True` | تتحوّل `ة` إلى `ه`. |
| `fold_alef_maqsura=True` | تتحوّل `ى` إلى `ي`. |
| `strip_tashkeel=True` | يُحذف التشكيل من U+064B إلى U+065F والألف الخنجرية U+0670. |
| `strip_tatweel=True` | يُحذف التطويل `ـ` (U+0640). |
| `digits="ascii"` | تتحوّل الأرقام العربية الهندية `٠١٢٣٤٥٦٧٨٩` والفارسية `۰۱۲۳۴۵۶۷۸۹` إلى أرقام ASCII `0123456789`. ويُبقي `digits="keep"` الأرقام على حالها، وترفع أي قيمة أخرى `ValueError`. |

تعيد الدالة `""` عند تمرير `None`. وتبقى المحارف الأخرى كما هي، بما فيها حالة الأحرف
اللاتينية وعلامات الترقيم والمسافات. ولا يتغيّر المفتاح عند تطبيعه مرة أخرى.

```python
from django_rtl_admin import normalize_arabic

assert normalize_arabic("قِـرَاءَة ١۲") == "قراءه 12"
assert normalize_arabic("قِـرَاءَة ١۲", digits="keep") == "قراءه ١۲"
assert normalize_arabic("مُدَرِّس", strip_tashkeel=False) == "مُدَرِّس"
assert normalize_arabic("مُو\u0654من", strip_tashkeel=False) == "مُومن"
assert normalize_arabic("مُو\u0654من", strip_tashkeel=False, fold_hamza=False) == "مُو\u0654من"
```

تساعد هذه الاستبدالات في العثور على السجلات، لكن تطابق اسمين أو معرّفين بعد التطبيع
لا يعني أنهما يعودان إلى الشخص نفسه. احتفظ دائمًا بالكتابة الأصلية.
يستخدم المزيج و`arabic_search_expression()` القواعد الافتراضية. إذا أردت مثلًا التمييز
بين `ة` و`ه`، فخزّن [المفتاح في عمود مستقل](#store-a-normalized-shadow-column-instead)
ومرّر `fold_ta_marbuta=False` عند تطبيع العنوان وعبارة البحث معًا.

## كيف تحسب قاعدة البيانات المفتاح؟ { #database-expression }

في PostgreSQL وفي SQLite بدءًا من الإصدار 3.46، يطبّق `arabic_search_expression()`
القواعد باستخدام استدعاءات SQL متداخلة للدالة `REPLACE`. أما في إصدارات SQLite
الأقدم من 3.46 فقد يتجاوز عمق التداخل سعة مكدّس المحلّل. لذلك تُعالَج الأرقام والعلامات
بدالة Python حتمية تُسجّل على اتصال Django بقاعدة البيانات، وتُطبّق القواعد المتبقية
باستدعاءات `REPLACE` متداخلة. على هذه الإصدارات، شغّل الاستعلامات التي تستخدم هذا
التعبير عبر Django؛ فاتصال `sqlite3` المستقل لا يرث الدالة المسجّلة. في كلتا القاعدتين،
إذا كانت قيمة العمود `NULL` بقيت نتيجة التعبير `NULL`، بخلاف `normalize_arabic(None)`
التي تعيد سلسلة فارغة في Python.

## فهرسة التعبير في PostgreSQL { #index-the-expression-on-postgresql }

قد يكفي حساب المفتاح أثناء الاستعلام إذا كانت عمليات البحث متباعدة. إذا غاب الفهرس
المناسب، فعلى قاعدة البيانات تنفيذ الاستبدالات على الصفوف المرشّحة قبل اختبار وجود
النص الجزئي. أما فهرس B-tree العادي على `title` فلا يفهرس التعبير المطبّع، ولا يصلح
عمومًا لنمط يبدأ بمحرف بدل
(`%term%`). للبحث المتكرر عن نص جزئي، جرّب فهرس GIN على تعبير باستخدام امتداد
`pg_trgm` في PostgreSQL. يطبّق Django الدالة `UPPER` على الطرف الأيسر من `icontains`
في PostgreSQL، لذا ضمّن `Upper` في الفهرس ولا تكتفِ بـ`arabic_search_expression("title")`.

أضف `"django.contrib.postgres"` إلى `INSTALLED_APPS` قبل إنشاء هذا الفهرس.
تُسجّل `PostgresConfig.ready()` الفئة `OpClass` بوصفها غلافًا لتعبير الفهرس؛ فلا يكفي
استيراد `OpClass` وحدها. وتحتاج قاعدة البيانات أيضًا إلى امتداد `pg_trgm` الذي يفعّله
الترحيل المبيّن أدناه.

```python
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models.functions import Upper

from django_rtl_admin import arabic_search_expression


class Book(models.Model):
    title = models.CharField(max_length=250)

    class Meta:
        indexes = [
            GinIndex(
                OpClass(Upper(arabic_search_expression("title")), name="gin_trgm_ops"),
                name="book_title_ar_trgm",
            ),
        ]
```

ولّد ترحيل الفهرس انطلاقًا من `Meta.indexes`. فعّل `pg_trgm` **قبل إنشاء الفهرس**؛
مثلًا، اجعل ترحيل إنشاء الفهرس يعتمد على ترحيل الامتداد الآتي (استبدل `library` واسم
الترحيل السابق بما يناسب مشروعك). يجب أن تكون لحساب قاعدة البيانات صلاحية تثبيت
الامتداد، أو أن يثبّته مسؤول القاعدة مسبقًا.

```python
from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("library", "0001_initial")]
    operations = [TrigramExtension()]
```

أنشئ الفهرس على حقل **من الجدول نفسه**. للمسار `publisher__name`، مكان الفهرس هو
`Publisher.name`، لا تعبير يربط الجدولين في `Book.Meta.indexes`. افحص خطة الاستعلام
باستخدام بيانات تمثّل بياناتك الفعلية:

```python
from django_rtl_admin import arabic_search_expression, normalize_arabic

books = Book.objects.alias(title_key=arabic_search_expression("title"))
matches = books.filter(title_key__icontains=normalize_arabic("مَكْتَبَة"))
print(matches.explain())
```

تنفّذ `QuerySet.explain()` أمر `EXPLAIN`؛ ابحث عن اسم الفهرس في الخطة. قد يفضّل
المخطّط مسح الجدول بالتتابع إذا كان صغيرًا، أو كانت العبارة شائعة، أو كانت قصيرة بحيث
لا تنتج ما يكفي من ثلاثيات المحارف. وجود فهرس مطابق لا يضمن استخدامه. قارن ما توفّره
عند القراءة بكلفة بناء الفهرس ومساحته وكلفة تحديثه عند إضافة السجلات أو تعديل
العناوين. مثال الفهرس هذا خاص بـPostgreSQL.

## تخزين المفتاح المطبّع في عمود مستقل { #store-a-normalized-shadow-column-instead }

إذا غلبت القراءة على الكتابة، يمكنك حساب المفتاح **عند الحفظ**. أضف حقلًا للبحث
واحتفظ بـ`title` للعرض. تُحدّث الطريقة التالية العمودين عند حفظ السجل كاملًا أو
استدعاء `save(update_fields=["title"])`. وعند حفظ حقول أخرى فقط، يبقى المفتاح
المخزّن كما هو حتى لو تغيّر العنوان في الذاكرة.

```python
from django.db import models

from django_rtl_admin import normalize_arabic


class Book(models.Model):
    title = models.CharField(max_length=250)
    title_search = models.CharField(max_length=250, editable=False)

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None):
        if update_fields is not None:
            update_fields = set(update_fields)
            if "title" in update_fields:
                update_fields.add("title_search")
            else:
                update_fields.discard("title_search")
        if update_fields is None or "title" in update_fields:
            self.title_search = normalize_arabic(self.title)
        return super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )
```

املأ العمود للسجلات الموجودة بترحيل بيانات قبل استخدامه في البحث. لا تستدعي
`QuerySet.update()` ولا `bulk_update()` ولا `bulk_create()` ولا كتابة SQL مباشرةً
طريقة `save()`. عند استخدام `update()`، اكتب العنوان الجديد وقيمته المطبّعة في
**عملية التحديث نفسها**. وقبل الكتابة على دفعات، عيّن مفتاح كل كائن وأدرج العمودين
ضمن حقول `bulk_update()`:

```python
for book in changed_books:
    book.title_search = normalize_arabic(book.title)
Book.objects.bulk_update(changed_books, ["title", "title_search"])
```

استخدم قواعد التطبيع نفسها عند ترحيل السجلات وعند **كل كتابة** وعند معالجة عبارة
البحث، وأعد حساب المفاتيح المخزّنة إذا تغيّرت القواعد. ابحث في المفتاح المخزّن
مباشرةً دون `arabic_search_expression()` أو استدعاءات `Replace` متداخلة:

```python
term = normalize_arabic("مَكْتَبَة ۱۲")
matches = Book.objects.filter(title_search__icontains=term) if term else Book.objects.none()
```

إذا كانت لوحة الإدارة تبحث في العنوان وحده، فاستخدم `search_fields = ("title_search",)`
المعتادة ومرّر العبارة المطبّعة إلى Django. **لا** تضع المفتاح المخزّن في
`arabic_search_fields`، لأن المزيج سيعيد تطبيع العمود عند البحث.

```python
class BookAdmin(admin.ModelAdmin):
    search_fields = ("title_search",)

    def get_search_results(self, request, queryset, search_term):
        term = normalize_arabic(search_term)
        if search_term and not term:
            return queryset.none(), False
        return super().get_search_results(request, queryset, term)
```

يلغي تخزين المفتاح كلفة الاستبدالات في كل صف أثناء القراءة، لكنه لا ينشئ فهرسًا
للبحث عن نص جزئي. عند الحاجة في PostgreSQL، استخدم مثال فهرس ثلاثيات المحارف
السابق مع `Upper("title_search")` تعبيرًا للفهرس.
