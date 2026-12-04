---
title: الحقول ثنائية اللغة | django-rtl-admin
description: خزّن عمودي العربية والإنجليزية عبر BilingualField، واعرض اللغة النشطة عبر bilingual() و|bilingual، وحرّر الأزواج وابحث فيها وافرزها في لوحة إدارة Django عبر BilingualAdminMixin.
---

# الحقول ثنائية اللغة { #bilingual-fields }

تخزّن مشاريع Django العربية العناوين والأسماء والأوصاف في عمودين عادةً:
`<name>_ar` و`<name>_en`. تُبقي وحدة `django_rtl_admin.bilingual` هذين العمودين
عمودَين عاديَّين في قاعدة البيانات مع منح نماذج البيانات والقوالب وفئات
`ModelAdmin` اسمًا منطقيًا واحدًا للحقل.

## تعريف زوج ثنائي اللغة في نموذج البيانات { #bilingual-field }

```python
from django.db import models

from django_rtl_admin import BilingualField


class Product(models.Model):
    title = BilingualField("Title", max_length=200, required="ar")
    description = BilingualField(field_class=models.TextField, required=None)
    sku = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return self.title
```

يضيف `BilingualField` عمودَين قياسيين من أعمدة Django إلى النموذج عبر
`contribute_to_class()`: هما `title_ar` و`title_en` (من النوع
`models.CharField` افتراضيًا، أو `models.TextField` عند تمرير
`field_class=models.TextField`). ويرفع تمرير أي فئة أخرى في `field_class`
الاستثناء `TypeError`.

| الخيار | القيمة الافتراضية | الأثر |
| --- | --- | --- |
| `verbose_name` | `None` | التسمية المنطقية التي يستخدمها `BilingualAdminMixin` لبناء تسميتي `<Field> (العربية)` و`<Field> (الإنجليزية)` في نموذج الإدخال. وتُشتق افتراضيًا من اسم الخاصية بعد استبدال المسافات بالشرطات السفلية. |
| `max_length` | `None` | يُمرَّر إلى العمودَين المُنشأَين عند تحديده. |
| `required` | `None` | `"ar"` أو `"en"` أو `None`. يضبط `blank=False` على العمود المطلوب و`blank=True` على العمود أو العمودَين الاختياريَّين. وأي قيمة أخرى يُبلِّغ عنها الفحص [`rtl_admin.E007`](system-checks.md#rtl_admine007-invalid-bilingual-field). |
| `field_class` | `models.CharField` | فئة العمود المُضافة لكلتا اللغتين (`models.CharField` أو `models.TextField`). |
| `help_text` | `""` | يُعرض مرة واحدة للزوج في `BilingualAdminMixin`. |
| `db_index` | `False` | يُمرَّر إلى العمودَين المُنشأَين. |
| `default` | `""` | القيمة النصية الافتراضية للعمودَين المُنشأَين. |
| `editable` | `True` | يُمرَّر إلى العمودَين المُنشأَين. |

ولأن العمودَين العاديَّين فقط يُضافان إلى `_meta.local_fields` — دون تسلسل نصوص
كسولة تعتمد على اللغة النشطة عليهما — يسجّل الأمر `python manage.py
makemigrations` عمليات `CharField`/`TextField` اعتيادية ولا يُنتج أي تغييرات
عند إعادة تشغيله بأي لغة نشطة. وتحفظ الوراثة من النماذج المجردة العمودَين
والبيانات الوصفية ثنائية اللغة معًا.

## جلب قيمة اللغة النشطة والبديل { #descriptor-fallback }

يثبّت تعريف `title = BilingualField(...)` واصفًا للقراءة فقط من النوع
`BilingualDescriptor` في `Product.title`. وعند قراءة `product.title` تُحسَم
القيمة بترتيب ثابت:

1. العمود الموافق للغة النشطة في Django (تختار `ar*` العمود `<name>_ar`، وتختار
   `en*` العمود `<name>_en`). وإذا كانت اللغة النشطة غير العربية والإنجليزية — أو
   كانت الترجمة معطّلة — يحسم `settings.LANGUAGE_CODE` الاختيار إذا كان عربيًا أو
   إنجليزيًا، ويُقدَّم الإنجليزي افتراضيًا في ما عدا ذلك.
2. العمود الآخر إذا كانت القيمة المفضّلة `None` أو فارغة أو تحتوي على مسافات فقط.
3. السلسلة الفارغة `""` عندما يكون كلا العمودين فارغًا أو مسافات فقط.

يرفع الإسناد إلى `product.title` أو حذفه الاستثناء `AttributeError`؛ أسند القيم
مباشرةً إلى `product.title_ar` أو `product.title_en`.

خارج نماذج البيانات، استدعِ `bilingual(value_ar, value_en, *, language=None)`
لتطبيق قواعد الاختيار والتراجع نفسها:

```python
from django.utils.translation import override

from django_rtl_admin import bilingual

with override("ar-eg"):
    assert bilingual("قهوة عربية", "Arabic Coffee") == "قهوة عربية"
    assert bilingual("", "Arabic Coffee") == "Arabic Coffee"

with override("en"):
    assert bilingual("قهوة عربية", "Arabic Coffee") == "Arabic Coffee"
    assert bilingual("قهوة عربية", "   ") == "قهوة عربية"

assert bilingual("قهوة عربية", "Arabic Coffee", language="ar") == "قهوة عربية"
```

تحتفظ قيم `SafeString` غير الفارغة بصفتها الآمنة؛ وتُعاد القيم العادية بصيغة
`str`.

## مرشّح القالب { #bilingual-filter }

حمّل `{% load rtl_admin %}` واستخدم المرشّح `|bilingual` في القوالب. يقبل
المرشّح قيمتين ممرّرتين معًا، أو صفًا/قائمة ثنائية `(value_ar, value_en)`، أو
قاموسًا `{"ar": ..., "en": ...}`:

```django
{% load rtl_admin %}

<h1>{{ product.title_ar|bilingual:product.title_en }}</h1>
<p>{{ title_pair|bilingual }}</p>
<p>{{ title_dict|bilingual }}</p>
```

عند تفعيل التهريب التلقائي في Django (الوضع الافتراضي)، تُمرَّر القيمة المختارة
عبر `conditional_escape()`: فتبقى السلاسل الآمنة كما هي، بينما تُهرَّب السلاسل
غير الآمنة حتى لو كان الوسيط الآخر معلَّمًا بأنه آمن. وداخل
`{% autoescape off %}` تُعاد القيمة المختارة دون تهريب.

## التكامل مع لوحة الإدارة { #bilingual-admin-mixin }

أضف `BilingualAdminMixin` إلى فئة `ModelAdmin` لتحرير الأزواج ثنائية اللغة
والتحقق منها والبحث فيها وعرضها وفرزها بالاسم المنطقي:

```python
from django.contrib import admin

from django_rtl_admin import BidiSafeAdminMixin, BilingualAdminMixin

from .models import Product


@admin.register(Product)
class ProductAdmin(BilingualAdminMixin, BidiSafeAdminMixin, admin.ModelAdmin):
    list_display = ("title", "sku")
    search_fields = ("title", "sku")
    ordering = ("title",)
```

يعمل `BilingualAdminMixin` مع `BidiSafeAdminMixin` أو بدونه (بأي ترتيب في سلسلة
الوراثة MRO) ويضيف السلوك التالي:

- **تجميع صفوف النموذج.** يوضع كل زوج `(<name>_ar, <name>_en)` في صف
  `.form-row` واحد مُسمّى في نموذج لوحة الإدارة، سواء وُلّدت `fields`/`fieldsets`
  تلقائيًا أو ذكرت الاسم المنطقي (`"title"`) أو اسمَي العمودين معًا. ويستبعد
  إدراج الاسم المنطقي في `exclude` كلا العمودين، بينما يُبقيه إدراجه في
  `readonly_fields` جعل العمودَين للقراءة فقط فلا يغيّرهما طلب POST.
- **تحديد الاتجاه واللغة والتسميات صراحةً.** يحصل حقل العربية على
  `dir="rtl" lang="ar"` مع التسمية المترجمة `"%(field)s (Arabic)"`، ويحصل حقل
  الإنجليزية على `dir="ltr" lang="en"` مع `"%(field)s (English)"`.
- **التحقق من الجانب المطلوب.** عند ضبط `required="ar"` أو `required="en"` يفرض
  حقل الجانب المطلوب قيمة غير فارغة برسالة تحقق مترجمة
  (`"The Arabic value is required."` / `"The English value is required."`) في
  جميع اللغات الست المضمّنة، مع بقاء الجانب الاختياري قابلًا للترك فارغًا.
- **توسيع البحث.** تتوسّع الأسماء المنطقية في `search_fields` — بما في ذلك
  بادئات البحث (`^` و`=` و`@`) ومسارات العلاقات مثل `category__name` — لتشمل
  العمودَين `<name>_ar` و`<name>_en`.
- **العرض والفرز بالاسم المنطقي.** تتوسّع الأسماء المنطقية في `list_display`
  و`list_display_links` و`sortable_by` إلى العمودَين معًا ليبقى كلاهما ظاهرًا
  وقابلًا للفرز على حدة. وتجتاز الأسماء المنطقية في `ordering` (تصاعديًا
  `"title"` أو تنازليًا `"-title"`) فحوصات لوحة إدارة Django، وتفرز بحسب
  `<name>_ar` أولًا في العربية وبحسب `<name>_en` أولًا في الإنجليزية.
- **الدوال المعاد تعريفها وترتيب التصريح.** تتوسّع كذلك الأسماء المنطقية
  التي تعيدها دوالك `get_ordering` و`get_exclude` و`get_readonly_fields`
  و`get_fields` و`get_fieldsets` و`get_search_fields` و`get_list_display`
  و`get_list_display_links` و`get_sortable_by`، سواء استدعت `super()` أو لم
  تستدعه، وتبقى هذه الدوال طرائق مرتبطة عادية. ويقع عمودا `BilingualField`
  في موضع تصريح الحقل داخل `_meta.fields` والترحيلات ونموذج لوحة الإدارة
  الافتراضي، بما في ذلك النماذج الأساسية المجرّدة.

## فحص النظام { #system-check }

يفحص الأمر `python manage.py check` كل نموذج مثبّت يعرّف `BilingualField`
ويصدر الخطأ `rtl_admin.E007` في الحالتين الآتيتين:

- عدم كون `required` إحدى القيم `"ar"` أو `"en"` أو `None` (بما في ذلك القيم
  المنطقية أو أي سلاسل نصية أخرى).
- تعارض الاسم المنطقي أو أحد العمودين المُنشأين (`<name>_ar` و`<name>_en`) مع
  حقل موجود في النموذج أو في نموذج أب، سواء عُرّف قبل `BilingualField` أو بعده.

راجع [فحوصات النظام](system-checks.md#rtl_admine007-invalid-bilingual-field)
للاطّلاع على الأمثلة.
