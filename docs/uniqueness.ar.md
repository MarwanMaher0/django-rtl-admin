---
title: التفرّد مع مراعاة الإملاء العربي | django-rtl-admin
description: امنع تكرار الأسماء العربية التي لا تختلف إلا بالتشكيل أو التطويل أو صور الهمزة أو التاء المربوطة أو الألف المقصورة أو الأرقام الهندية أو علامات الاتجاه الخفية، عبر مدقّق وقيد تفرّد ومزيج للوحة الإدارة وفحص النظام rtl_admin.E010.
---

# التفرّد مع مراعاة الإملاء العربي { #arabic-aware-uniqueness }

يقارن الخيار `unique=True` النصوص المخزّنة بايتًا ببايت. فالقيمتان `محمد`
و`مُحَمَّد` مختلفتان في نظر قاعدة البيانات، وكذلك `أحمد` و`احمد`، و`فاطمة`
و`فاطمه`، و`مصطفى` و`مصطفي`، مع أن القارئ يرى الاسم نفسه في كل مرة. أما وحدة
`django_rtl_admin.uniqueness` فتقارن مفتاحًا مُطبَّعًا بدلًا من ذلك:

- تحسب `arabic_unique_key()` المفتاح في Python.
- يرفض `ArabicUniqueValidator` القيمة التي يطابق مفتاحها صفًا آخر، ويعمل على
  حقل نموذج بيانات أو حقل نموذج إدخال.
- يضيف `ArabicUniqueConstraint` فهرس تفرّد دالّيًا على المفتاح، فترفض قاعدة
  البيانات أيضًا التكرارات المكتوبة في الوقت نفسه أو من خارج النماذج.
- يعرض `ArabicUniqueAdminMixin` خطأ قاعدة البيانات في نموذج لوحة الإدارة بدلًا
  من خطأ في الخادم.
- يبلّغ فحص النظام [`rtl_admin.E010`](system-checks.md#rtl_admine010-arabic-uniqueness-on-a-non-text-field)
  عن مدقّق أو قيد مرتبط بحقل غير نصي.

لا SQL خامًا ولا اعتمادية جديدة: يُبنى الفهرس من تعبيرات Django.

## المفتاح المُطبَّع { #normalized-key }

المفتاح هو `normalize_arabic(strip_isolates(value))` بالخيارات الافتراضية للدالة
[`normalize_arabic()`](search.md#what-counts-as-a-match). وتتعارض قيمتان عندما
يتساوى مفتاحاهما.

| القاعدة | مثال | المفتاح |
| --- | --- | --- |
| حذف التشكيل U+064B–U+065F، بما فيه المدّة والهمزة المركّبتان U+0653–U+0655، والألف الخنجرية U+0670 | `مُحَمَّد` | `محمد` |
| حذف التطويل `ـ` (U+0640) | `محـــمد` | `محمد` |
| تصير `آ` و`أ` و`إ` و`ٱ` ألفًا `ا`، و`ؤ` واوًا `و`، و`ئ` ياءً `ي` | `إبراهيم`، `آمنة` | `ابراهيم`، `امنه` |
| تصير التاء المربوطة `ة` هاءً `ه` | `فاطمة` | `فاطمه` |
| تصير الألف المقصورة `ى` ياءً `ي` | `مصطفى` | `مصطفي` |
| تصير الأرقام الهندية `٠–٩` والفارسية `۰–۹` أرقامًا لاتينية `0–9` | `مدرسة ١٢` | `مدرسه 12` |
| حذف كل محارف `Bidi_Control` في Unicode: ALM (U+061C) وLRM وRLM ومحارف التضمين والتجاوز U+202A–U+202E ومحارف العزل U+2066–U+2069 | `\u200fسارة` | `ساره` |

```python
from django_rtl_admin import arabic_unique_key

assert arabic_unique_key("مُحَمَّد") == "محمد"
assert arabic_unique_key("محـــمد") == "محمد"
assert arabic_unique_key("إبراهيم") == arabic_unique_key("ابراهيم") == "ابراهيم"
assert arabic_unique_key("آمنة") == "امنه"
assert arabic_unique_key("مصطفى") == "مصطفي"
assert arabic_unique_key("مدرسة ١٢") == "مدرسه 12"
assert arabic_unique_key("\u200fسارة") == "ساره"
assert arabic_unique_key(None) == ""
```

لا شيء غير ذلك يتغيّر: لا توحيد لحالة الأحرف اللاتينية ولا للمسافات ولا تطبيع
NFC/NFKC خارج القواعد السابقة. لذا يختلف مفتاحا `Ali` و`ali`، وكذلك `عبد الله`
و`عبدالله`. وتبقى `ی` و`ک` الفارسيتان مختلفتين عن `ي` و`ك` العربيتين. اقصص هذه
الفروق ووحّدها في `clean()` الخاصة بك إن احتاجتها بياناتك. يحسم المفتاح التفرّد
فقط، وتحتفظ القيمة المخزّنة بالإملاء الذي كُتبت به.

## التحقق في حقل نموذج البيانات { #model-validator }

أضف المدقّق إلى الحقل. يعمل داخل `Model.full_clean()` التي يستدعيها `ModelForm`
ولوحة الإدارة:

```python
from django.db import models
from django.utils.translation import gettext_lazy as _

from django_rtl_admin import ArabicUniqueConstraint, ArabicUniqueValidator


class Author(models.Model):
    name = models.CharField(_("name"), max_length=100, validators=[ArabicUniqueValidator()])

    class Meta:
        verbose_name = _("author")
        constraints = [
            ArabicUniqueConstraint("name", name="author_name_arabic_unique"),
        ]

    def __str__(self):
        return self.name
```

إذا كان `محمد` محفوظًا، فإن `Author(name="مُحَمَّد").full_clean()` تثير
`ValidationError` على الحقل `name` يذكر الإملاء المخزّن:

```text
Author with this name already exists: “محمد”.
```

القالب العربي للرسالة هو `%(model_name)s بهذا %(field_label)s موجود مسبقًا: «%(conflict)s».`؛
فإذا ترجم كتالوجك الاسمين الوصفيين إلى `مؤلف` و`الاسم` صارت الرسالة
`مؤلف بهذا الاسم موجود مسبقًا: «محمد».` وتُحاط القيمة المتعارضة بمحرفَي العزل
FSI/PDI كي لا تعيد ترتيب الجملة من حولها. معاملات الرسالة هي `model_name`
و`field_label` و`conflict` و`value`؛ ومرّر `message=` و`code=` لاستبدال الرسالة
أو الرمز (الافتراضي `"arabic_unique"`).

يقارن المدقّق بكل صفوف النموذج عبر `_base_manager`، فتُحتسب حتى الصفوف التي
يخفيها مدير افتراضي مخصّص. وعند حفظ صف موجود لا يقارن إلا بالصفوف الأخرى: تعديل
`محمد` إلى `مُحَمَّد` في الصف نفسه مسموح.

يعرف المدقّق النموذج والصف اللذين يفحصهما من حقل النموذج المرتبط به. فإذا
استُدعي وحده، خارج `full_clean()` ودون `queryset`، لم يجد ما يقارن به وقبِل كل
قيمة.

### التفرّد ضمن نطاق والشروط { #scope-and-condition }

يسمّي `scope` حقولًا يجب أن تتطابق قيمها أيضًا، كاسم واحد لكل مستأجر مثلًا.
وتتخطّى قيمة `None` في النطاق الفحص، كما تفعل `NULL` في فهرس التفرّد. أما
`condition` فيرشّح الصفوف التي تُقارن بها، كائن `Q` أو قاموسًا من الاستعلامات:

```python
class Member(models.Model):
    tenant = models.ForeignKey("Tenant", on_delete=models.CASCADE)
    name = models.CharField(max_length=100, validators=[ArabicUniqueValidator(scope=("tenant",))])
    is_archived = models.BooleanField(default=False)

    class Meta:
        constraints = [
            ArabicUniqueConstraint(
                "name",
                scope=("tenant",),
                condition=models.Q(is_archived=False),
                name="member_tenant_name_arabic_unique",
            ),
        ]
```

لا يمنع `فاطمة الزهراء` لدى مستأجر الاسمَ `فاطِمه الزَّهراء` لدى مستأجر آخر.
ويجب أن يكون حقل النطاق الغائب عن النموذج (كمستأجر يُضبط في `save_model()`)
مضبوطًا على الكائن قبل تنظيف النموذج، وإلا كانت قيمته `None` وتُخطّي الفحص.

## التحقق في حقل نموذج إدخال { #form-validator }

لا يملك نموذج الإدخال العادي كائن نموذج بيانات. مرّر الصفوف التي تُقارن بها في
`queryset` بعد ترشيحها إلى النطاق الذي تحتاجه، واسم حقل نموذج البيانات في
`field_name`. ومرّر `instance=` حين يحرّر النموذج صفًا موجودًا كي يُستبعد:

```python
from django import forms

from django_rtl_admin import ArabicUniqueValidator


class SignupForm(forms.Form):
    name = forms.CharField(max_length=100)

    def __init__(self, *args, tenant, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].validators.append(
            ArabicUniqueValidator("name", queryset=Member.objects.filter(tenant=tenant))
        )
```

يذكر خطأ النموذج اسمَي النموذج والحقل المأخوذين من `queryset`:
`Member with this name already exists: “فاطمة الزهراء”.`

## الإلزام في قاعدة البيانات { #constraint }

يعمل المدقّق قبل الحفظ، فلا يرى حفظًا متزامنًا لقيمة مكافئة، ولا عمليات الكتابة
التي تتخطّى `full_clean()` مثل `save()` و`bulk_create()` و`update()`. لذلك يضيف
`ArabicUniqueConstraint` فهرس تفرّد دالّيًا على المفتاح:

```python
ArabicUniqueConstraint(
    "name",
    name="member_tenant_name_arabic_unique",
    scope=("tenant",),
    condition=models.Q(is_archived=False),
)
```

| الوسيط | الأثر |
| --- | --- |
| `field_name` | الحقل `CharField` أو `TextField` (أو صنف فرعي منهما) الذي يجب أن يكون مفتاحه فريدًا. |
| `name` | إلزامي، كما في كل قيود Django. |
| `scope` | أسماء حقول تُضاف إلى الفهرس، فيصير المفتاح فريدًا لكل تركيبة منها. |
| `condition` | كائن `Q`؛ يصير الفهرس جزئيًا ولا تُحتسب إلا الصفوف المطابقة له. |
| `violation_error_message` و`violation_error_code` | كما في `UniqueConstraint` في Django. ويتطلّب `violation_error_code` الإصدار Django 5.0 أو أحدث. |

تطبّق `ArabicUniqueConstraint.validate()`، التي تستدعيها `full_clean()`، المفتاحَ
الكامل في Python، فيحصل النموذج الذي يملك القيد وحده دون مدقّق على خطأ الحقل نفسه
المذكور أعلاه. ومع `condition` لا يُفحص الصف غير المطابق له أصلًا، ولا يُقارن إلا
بالصفوف المطابقة. أما `condition` في المدقّق فيرشّح الصفوف التي يُقارن بها لكنه
يفحص كل قيمة. استخدم الشرط نفسه في الاثنين حين تعرّفهما معًا.

تعيد `conflicting_value(model, instance, using="default")` القيمة المخزّنة التي
سيتعارض معها `instance`، أو `None`.

## ما يعمل في SQL وما يعمل في Python { #sql-and-python }

تسرد `django_rtl_admin.uniqueness.SQL_NORMALIZED_CHARS` المحارف التي يوحّدها
كل خادم قاعدة بيانات داخل الفهرس. أما المدقّق و`validate()` فيطبّقان كل القواعد
دائمًا في Python، فتتطابق النتيجة في كل مكان عبر النماذج ولوحة الإدارة
و`full_clean()`. ولا يظهر الفرق إلا في عمليات الكتابة التي تتخطّى التحقق.

| القاعدة | فهرس PostgreSQL | فهرس SQLite | المدقّق |
| --- | --- | --- | --- |
| `آ أ إ ٱ ؤ ئ ة ى` | SQL | SQL | Python |
| التطويل | SQL | SQL | Python |
| الحركات الثماني الشائعة U+064B–U+0652 | SQL | SQL | Python |
| المدّة والهمزة المركّبتان U+0653–U+0655، والألف الخنجرية U+0670 | SQL | SQL | Python |
| العلامات الأندر U+0656–U+065F | SQL | Python فقط | Python |
| الأرقام الهندية والفارسية | SQL | Python فقط | Python |
| ALM وLRM وRLM | SQL | SQL | Python |
| محارف التضمين والتجاوز والعزل U+202A–U+202E وU+2066–U+2069 | SQL | Python فقط | Python |

في PostgreSQL يحسب استدعاء واحد لـ`TRANSLATE()` المفتاحَ كاملًا، وهو مشتق من
`arabic_unique_key()` نفسها فلا يوحّد SQL أبدًا محرفًا تُبقيه Python. أما SQLite
وخوادم قواعد البيانات الأخرى فتستخدم استدعاءات `REPLACE()` متداخلة. ولإصدارات
SQLite الأقدم من 3.46 مكدّس محلّل ثابت لا يسمح إلا بنحو 29 استدعاءً متداخلًا،
ويجب أن يُحلَّل الفهرس في كل إصدار SQLite يفتح ملف قاعدة البيانات لاحقًا، لذا لا
يوحّد فهرس SQLite إلا المحارف الأربعة والعشرين الأكثر شيوعًا.

```python
from django_rtl_admin.uniqueness import SQL_NORMALIZED_CHARS

assert "\u064e" in SQL_NORMALIZED_CHARS["sqlite"]  # fatha
assert "\u0661" not in SQL_NORMALIZED_CHARS["sqlite"]  # Arabic-Indic one
assert "\u0661" in SQL_NORMALIZED_CHARS["postgresql"]
```

اختُبر PostgreSQL وSQLite. وتتلقّى خوادم قواعد البيانات الأخرى سلسلة `REPLACE()`
وتحتاج إلى فهارس تفرّد دالّية (MySQL 8.0.13 أو أحدث). ولا فهارس جزئية في MySQL،
فيتخطّى Django هناك القيد ذا `condition` ويبلّغ `models.W036`.

## الترحيلات { #migrations }

يكتب `makemigrations` القيد باسم الحقل لا بالتعبير، فلا يجد تشغيل ثانٍ للأمر
`makemigrations` أي تغيير:

```python
migrations.AddConstraint(
    model_name="member",
    constraint=django_rtl_admin.uniqueness.ArabicUniqueConstraint(
        "name", name="member_tenant_name_arabic_unique", scope=("tenant",)
    ),
)
```

ويُسلسَل المدقّق بالصورة `django_rtl_admin.uniqueness.ArabicUniqueValidator()`.
تولّد الحزمة المثبّتة تعبير SQL ولا يُخزَّن في الترحيل. ويحتفظ الفهرس المُنشأ
بالتعبير الذي بُني به إلى أن يُحذف القيد ثم يُضاف من جديد.

## ابحث عن التكرارات الموجودة أولًا { #existing-duplicates }

تفشل إضافة القيد إلى جدول يحتوي أصلًا على قيم متكافئة بخطأ `IntegrityError` أثناء
`migrate`. اسردها أولًا ثم ادمجها أو أعِد تسميتها:

```python
from collections import defaultdict

from django_rtl_admin import arabic_unique_key

groups = defaultdict(list)
for pk, tenant_id, name in Member.objects.values_list("pk", "tenant_id", "name"):
    groups[(tenant_id, arabic_unique_key(name))].append(pk)
duplicates = {key: pks for key, pks in groups.items() if len(pks) > 1}
```

## التكامل مع لوحة الإدارة { #admin }

تظهر أخطاء التحقق أصلًا على الحقل في لوحة الإدارة. أضف `ArabicUniqueAdminMixin`
للحالة التي لا يراها المدقّق: موظفان يحفظان اسمين متكافئين في اللحظة نفسها.
ترفض قاعدة البيانات الحفظ الثاني، ومن دون المزيج يصير ذلك خطأً في الخادم.

```python
from django.contrib import admin

from django_rtl_admin import ArabicUniqueAdminMixin


@admin.register(Author)
class AuthorAdmin(ArabicUniqueAdminMixin, admin.ModelAdmin):
    list_display = ("name",)
```

يشغّل المزيج `save_model()` و`save_formset()` داخل نقطة حفظ. فإذا رفض أحد قيود
`ArabicUniqueConstraint` في النموذج الحفظَ، عُرض نموذج التعديل من جديد بالبيانات
المرسلة والخطأ على الحقل، ذاكرًا القيمة التي حُفظت أولًا. ويُعرض خطأ صف النموذج
المضمّن أعلى النموذج لأن الصف المتسبّب غير معروف. وفي قائمة التغيير ذات
`list_editable` يُعرض الخطأ رسالةً. أما أخطاء `IntegrityError` الأخرى فتُثار كما
كانت. ضع المزيج قبل `admin.ModelAdmin`.

## فحص النظام { #system-check }

يبلّغ [`rtl_admin.E010`](system-checks.md#rtl_admine010-arabic-uniqueness-on-a-non-text-field)
عن `ArabicUniqueConstraint` ليس `field_name` فيه حقلًا من نوع `CharField` أو
`TextField`، وعن `ArabicUniqueValidator` مرتبط بحقل كهذا. أما `field_name` غير
الموجود فيُترك لفحص Django نفسه `models.E012`.

## الحدود { #limits }

- يحسم المفتاح أن قيمتين لا يجوز أن تجتمعا، ولا يحسم أن شخصين أو مؤسستين هما
  الشيء نفسه؛ احتفظ بالإملاء الأصلي.
- تعرض رسالة الخطأ الإملاء المخزّن للصف المتعارض. فإن كانت القيم خاصة، كما في
  نموذج تسجيل مفتوح للعموم، فمرّر `message=` دون `%(conflict)s`.
- في إصدارات SQLite الأقدم من 3.46 يستخدم استعلام المدقّق دالة Python التي
  تسجّلها `arabic_search_expression()` على اتصال Django، بينما لا يستخدم الفهرس
  إلا `REPLACE()`. نفّذ عمليات الكتابة هناك عبر Django.
- لا تُعدّ القيمة `NULL` تكرارًا أبدًا، لا في الفهرس ولا في المدقّق.
- مفتاح النص الفارغ هو `""`. ويتخطّى `ArabicUniqueValidator` القيم الفارغة كما
  يفعل كل مدقّق في Django، أما القيد فلا: تتعارض قيمتان فارغتان. استخدم
  `null=True` أو `condition` للسماح بأكثر من قيمة فارغة.
