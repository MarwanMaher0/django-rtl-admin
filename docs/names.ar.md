---
title: الأسماء الشخصية العربية | django-rtl-admin
description: قسّم اسمًا عربيًا كاملًا إلى الكنية والاسم الأول واسم الأب واسم الجد واسم العائلة دون تخمين، واعرضه بخمسة أنماط من الكامل إلى المختصر، ورومنته إلى اللاتينية، واحفظه بحقل ArabicNameField مع واجهة إدخال تعرض الأجزاء للقراءة فقط، وابحث عنه واعرضه في لوحة الإدارة، وافحص arabic_name_fields بفحص rtl_admin.E014.
---

# الأسماء الشخصية العربية { #names }

استمارة الطلب والرسالة والسجل الحكومي كلها تحفظ اسم الشخص في نص واحد،
بينما الأوراق التي تليها تحتاج إلى الأجزاء: الاسم الأول والاسم الجد
واسم العائلة مع أداته `ال` أو `Al`، والكنية `أبو` / `Umm`، واللقب مثل
`عبد الله` و`صلاح الدين`، والنسب مثل `المصري`. تحلّل الوحدة
`django_rtl_admin.names` النص الواحد إلى هذه الأجزاء بلغة Python خالصة
— دون أي اعتماديات جديدة ودون استعلامات SQL خام — ولا تخمّن أبدًا: كل
جزء لا تستطيع إبقاؤه يبقى في `raw` وتُعلِّم النتيجة عبر `ambiguous`.

## قواعد التحليل { #parsing-rules }

| الجزء | يُؤخذ من | مثال |
| --- | --- | --- |
| `kunya` | الكنية: `أبو` / `ابو` / `أم` / `ام` / `Abu` / `Umm` مع الاسم الذي تقدّمه — بما فيه مركّب اللقب مثل `عبد الله` — بشرط اتّباع عنصرين على الأقل | `أبو بكر` في `أبو بكر محمد بن علي الشمري`، و`أبو عبد الله` في `أبو عبد الله محمد بن علي` |
| `given` | الاسم الأول: العنصر الأول مع بقاء المركّبات كما هي | `محمد`، و`عبد الله` في `عبد الله بن يوسف العمري`، و`Abd Al Rahman` |
| `father` | اسم الأب: أول رابط `بن` / `ابن` / `إبن` / `بنت` / `bin` / `ibn` / `bint`، أو المركز الثاني عند غياب الروابط | `علي` |
| `grandfather` | اسم الجد: العنصر الثالث في الاسم الرباعي، أو العنصر المربوط الثاني في السلسلة | `أحمد` |
| `family` | اسم العائلة: العنصر الأخير، أو أول عنصر غير مربوط في السلسلة، مع بقاء أداته ملتصقة | `الشمري`، `Al-Masri`، `آل فهد` |
| `prefix` | أداة الاسم المكتوبة، وتُبلَّغ منفصلة مع بقائها داخل `family` | `ال`، `Al-`، `آل` |

- تبقى الأسماء المركّبة عنصرًا واحدًا: `أبو بكر` و`أم كلثوم` قبل اسم
  حقيقي — والكنية التي تقدّم لقبًا تحتفظ به، فتبقى `أبو عبد الله` وحدة
  واحدة ولا يكون `Allah` اسم عائلة أبدًا — و`عبد الله` و`عبد الرحمن` في
  موضع البداية، مكتوبًا بمسافات `Abd Al Rahman` كالصيغة الموصولة بشرطة،
  و`نور الدين` و`صلاح الدين` و`زين العابدين` و`… الله` في موضع النهاية.
- الأداة المكتوبة كلمة واحدة أو `أبي` تلتصق بالاسم الذي تقدّمه: ففي
  `أحمد ال سعود` و`علي بن أبي طالب` تبقى `ال سعود` و`أبي طالب` متماسّتين
  بدل قراءة `ال` أو `Abi` كاسم أب.
- تُطابَق الروابط عبر `normalize_arabic`، فتُتعرف كتابات الهمزة والتشكيل
  والتطويل (`ابن`، `إبن`، `ابْن`، `بِنْت`) مع حفظ الأجزاء للكتابة كما
  كُتبت تمامًا.
- الاسم الذي فيه روابط يُقرأ عناصره المربوطة كسلسلة أنساب، وأول عنصر
  غير مربوط بعد الاسم الأول هو اسم العائلة؛ وعند غياب الروابط يكون
  العنصر الأخير هو اسم العائلة وتملأ ما بينه الأسماء: اسم الأب ثم اسم
  الجد. أما السلسلة المكتوبة بترتيب غير ترتيب الأنساب
  (`Shams al-Din Muhammad bin Ahmad`) فتُبقي ترتيب الكتابة في الأجزاء
  وتُعلَّم بدل أن تُعاد كتابتها خلف المستخدم.
- أكثر من أربعة أجزاء أساسية، أو رابط معلّق، أو كنية استُعملت داخل الاسم
  (`سعد أبو عبد الله`)، أو كلمة بلا حروف (أرقام، تطويل)، أو `ال` /
  `Al` / `أبي` مفردة لم يبقَ بعد ما تلتصق به، أو أجزاء لم يستخرجها
  النمط المطلوب، تبقى في `raw` وحدها وتضبط `ambiguous`.

```python
from django_rtl_admin import split_arabic_name

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert (name.given, name.father, name.grandfather) == ("محمد", "علي", "أحمد")
assert name.family == "الشمري" and name.prefix == "ال"
assert not name.ambiguous

compound = split_arabic_name("أم هند بنت سعيد الدوسري")
assert compound.given == "أم هند" and compound.father == "سعيد"
assert compound.family == "الدوسري" and not compound.ambiguous

glued = split_arabic_name("أحمد ال سعود")
assert glued.family == "ال سعود" and glued.prefix == "ال"

reordered = split_arabic_name("Shams al-Din Muhammad bin Ahmad")
assert reordered.ambiguous and reordered.raw == "Shams al-Din Muhammad bin Ahmad"

empty = split_arabic_name("   ")
assert empty.raw == "   " and not empty.given and not empty.ambiguous
```

## أنماط العرض { #rendering-styles }

| النمط | الأجزاء | الربط |
| --- | --- | --- |
| `full` | الكنية والاسم الأول واسم الأب واسم الجد واسم العائلة | `بن` بين الأجزاء المربوطة |
| `quad` | الاسم الأول واسم الأب واسم الجد واسم العائلة (الاسم الرباعي) | `بن` بين الأجزاء المربوطة |
| `triple` | الاسم الأول واسم الأب واسم العائلة (الاسم الثلاثي) | `بن` بين الاسم الأول واسم الأب |
| `short` | الاسم الأول واسم العائلة | مسافة |
| `formal-letter` | كل الأجزاء، لاستمارة أو قالب رسالة | مسافة |

الاسم المكتوب بالحروف اللاتينية وحدها يُربط بـ `bin` بدلًا من `بن`. أما
الاسم المُعلَّم مبهمًا فيُعرَض كـ `raw` في كل الأنماط عدا `short`، فلا
يستطيع أي عارض حذف جزء بصمت.

```python
from django_rtl_admin import format_arabic_name, split_arabic_name

name = split_arabic_name("أبو بكر محمد بن علي الشمري")
assert format_arabic_name(name, "full") == "أبو بكر محمد بن علي الشمري"
assert format_arabic_name(name, "quad") == "محمد بن علي الشمري"
assert format_arabic_name(name, "triple") == "محمد بن علي الشمري"
assert format_arabic_name(name, "short") == "محمد الشمري"
assert format_arabic_name(name, "formal-letter") == "أبو بكر محمد علي الشمري"

latin = split_arabic_name("Ahmed ibn Ali Al-Fahad")
assert format_arabic_name(latin, "full") == "Ahmed bin Ali Al-Fahad"
assert format_arabic_name(latin, "short") == "Ahmed Al-Fahad"
```

## دوال Python { #python-helpers }

تعيد `split_arabic_name(text, *, style="quad")` كائن البيانات المجمّد
`ArabicName` (وتتألف من `given` و`father` و`grandfather` و`family`
و`kunya` و`prefix` و`raw` و`ambiguous`). ويحدّد وسيط `style` عدد الأجزاء
الأربعة الأساسية التي يستخرجها التحليل: يأخذ `short` اثنين (الاسم الأول
واسم العائلة)، ويأخذ `triple` ثلاثة، أما `quad` و`full` و`formal-letter`
فتأخذ أربعة. الجزء الذي لا يستخرجه النمط يبقى في `raw` ويُعلِّم النتيجة،
وإعادة تنسيق الاسم بـ `"full"` تُرجع الأجزاء نفسها التي حُلّل منها.
وتسرد `STYLES` الأسمة الخمسة المقبولة، وأي اسم غير معروف يرفع
`ValueError`.

ترند `transliterate_name(name, *, scheme="simple", style="full")` الأجزاء
نفسها إلى اللاتينية عبر `romanize_arabic` مع ربط الأجزاء المربوطة بـ
`bin`، والاسم المبهم يعود إلى نص `raw` مرومنَيًا. وتصنّف
`is_laqab(token)` و`is_nisba(token)` الاسم المركّب أو اسم العائلة،
وتُبلِّغ الخاصيتان `ArabicName.laqab` و`ArabicName.nisba` عنهما لأجزاء
الاسم الواحد.

```python
from django_rtl_admin import (
    format_arabic_name,
    is_laqab,
    is_nisba,
    split_arabic_name,
    transliterate_name,
)

name = split_arabic_name("محمد بن علي بن أحمد الشمري")
assert transliterate_name(name) == "Mhmd bin Ali bin Ahmd Ash-Shmri"
assert transliterate_name(name, style="short") == "Mhmd Ash-Shmri"
assert transliterate_name(name, scheme="icao") == ("MXHMD bin ELY bin XAEXHMD ALXSHMRY")

assert is_laqab("عبد الرحمن") and is_laqab("صلاح الدين")
assert not is_laqab("محمد")
assert is_nisba("المصري") and is_nisba("Al-Shammari")
assert not is_nisba("الحسن")

short = split_arabic_name("محمد بن علي الشمري", style="short")
assert (short.given, short.family) == ("محمد", "الشمري")
assert short.ambiguous  # the father stayed in raw only

ambiguous = split_arabic_name("محمد بن")
assert ambiguous.ambiguous
assert format_arabic_name(ambiguous, "quad") == "محمد بن"
```

## حقل النموذج وواجهة الإدخال { #model-field-and-widget }

`ArabicNameField` هو `CharField`: العمود والقيمة المخزّنة كما هي بلا أي
تعديل، عمود نصي واحد يحفظ ما أُدخل. وكل نموذج يحصل على سمة
`<field>_parts` للقراءة فقط تعيد `ArabicName` المحلّلة، وواجهة الإدخال
تعرض هذه الأجزاء للقراءة فقط تحت الحقل بمجرد عودة الاستمارة بقيمة. وفي
لوحة الإدارة تستولي الواجهة على حقل الإدخال النصي الخاص بـ Django مع
الحفاظ على تنسيق `vTextField`، فتظهر الأجزاء في كل استمارة إدارية تستخدم
الحقل. وتظهر هذه الأجزاء على الخادم — مقروءة دون JavaScript — وتُترجم كل
تسمية إلى اللغة الفعلية، ويحمل المجلّد `dir="rtl"`، ويصل ورقة الأنماط
`django_rtl_admin/css/name-parts.css` مع `Media` الخاصة بالواجهة.

```python
from django.db import models

from django_rtl_admin import ArabicNameField


class Resident(models.Model):
    full_name = ArabicNameField(max_length=200)


resident = Resident.objects.create(full_name="محمد بن علي بن أحمد الشمري")
assert resident.full_name == "محمد بن علي بن أحمد الشمري"
assert resident.full_name_parts.given == "محمد"
assert resident.full_name_parts.grandfather == "أحمد"
assert resident.full_name_parts.family == "الشمري"
```

## بحث لوحة الإدارة وعمود القائمة { #admin-search-and-list-column }

حدّد `arabic_name_fields` في إدارة تستخدم `ArabicNameAdminMixin` على
حقول نصية تحفظ أسماء شخصية كاملة. ويقوم المزيج بـ:

- دمج كل حقل في البحث المطبَّع لـ [ArabicSearchMixin](search.md)،
  فيُطوى المصطلح عبر `normalize_arabic` قبل مطابقته — فتجد كتابات
  الهمزة والتشكيل والتطويل والأرقام النص المخزَّن.
- إضافة عمود قائمة للقراءة فقط `<field>_short` يعرض النمط `short`،
  وعنوانه `full_name (short)` مترجم مثل بقية عناوين الأعمدة.

```python
from django.contrib import admin

from django_rtl_admin import ArabicNameAdminMixin


class ResidentAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
    list_display = ("full_name", "city")
    search_fields = ("city",)
    arabic_name_fields = ("full_name",)
```

وسيلة `full_name_short` التي تعرّفها بنفسك في الإدارة تُترك كما هي
وتُستبدل بها الوسيلة المولَّدة.

## فحص النظام { #system-check }

يفحص `rtl_admin.E014` حقل `arabic_name_fields` في كل إدارة مسجّلة،
ورسائله مكتوبة بالإنجليزية مثل بقية فحوصات الإدارة:

| الرسالة | المعنى |
| --- | --- |
| `arabic_name_fields must be a sequence of field names.` | القيمة ليست قائمة أو تسلسلًا — مثل نص مفرد. |
| `arabic_name_fields entry {name!r} names a missing field on {label}.` | المدخل ليس نصًا أو يسمّي حقلًا غير موجود في النموذج. |
| `arabic_name_fields entry {name!r} is not a text field on {label}.` | المدخل يسمّي حقلًا ليس `CharField` أو `TextField`. |

راجع [فحوصات النظام](system-checks.md#rtl_admine014-invalid-arabic_name_fields)
لمظهر سطر الأوامر، و[واجهة Python البرمجية](api.md#arabic-personal-names)
للقائمة المرجعية.