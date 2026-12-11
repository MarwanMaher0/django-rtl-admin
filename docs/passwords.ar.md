---
title: كلمات المرور ولوحة المفاتيح العربية | django-rtl-admin
description: مدقّقات لكلمات المرور تتعرّف على ما كتبته لوحة المفاتيح العربية والأرقام الهندية والفارسية والتطويل والتشكيل وصيغ NFKC، مع مدقّق لتتابع الأرقام ونصوص مساعدة بالعربية والإنجليزية وفحص النظام rtl_admin.W017.
---

# كلمات المرور ولوحة المفاتيح العربية { #passwords }

يقارن Django كلمة المرور كما وصلت في الطلب تمامًا، في المدقّقين
`CommonPasswordValidator` و`UserAttributeSimilarityValidator`. فالمستخدم
الناطق بالعربية الذي يكتب `password123` وتخطيط لوحة المفاتيح العربية
مفعّل يرسل `حشسسصخقي123`: نفس الضغطات على المفاتيح لكن بحروف مختلفة، فلا
يطابق شيئًا في قائمة Django لكلمات المرور الشائعة. وبالمثل تخفي الأرقام
الهندية (`١٢٣٤٥٦٧٨`) والأرقام الفارسية (`۱۲۳۴۵۶۷۸`) كلمة `12345678`،
ويقسم التطويل (`ـ`) أو علامة تشكيل (`شَاةُثي`) أي نمط إلى جزأين.

تسدّ الوحدة `django_rtl_admin.passwords` هذه الثغرة بثلاثة مدقّقات لـ
`AUTH_PASSWORD_VALIDATORS`. لا تضيف أي اعتماديات جديدة ولا استعلامات SQL
خام، ولا تسجّل كلمة المرور أو أي صيغة منها في أي سجل ولا تخزّنها، ونصوص
أخطائها ومساعدتها مترجمة إلى العربية.

## ما تكتبه لوحة المفاتيح العربية { #what-an-arabic-keyboard-types }

| ما أُرسل | ما كتبه المستخدم | ما يُقرأ به |
| --- | --- | --- |
| `حشسسصخقي123` | `password123` على المفاتيح نفسها التي تكتبه في تخطيط US | `password123` |
| `حشسسصخقي١٢٣` | الشيء نفسه على macOS بتخطيط Arabic – PC، الذي يكتب الأرقام الهندية | `password123` |
| `؛شسسصخقي١٢٣` | `Password123` مع مفاتيح Shift أيضًا | `Password123` |
| `١٢٣٤٥٦٧٨` | `12345678` بالأرقام الهندية | `12345678` |
| `۱۲۳۴۵۶۷۸` | `12345678` بالأرقام الفارسية | `12345678` |
| `passـword` | `password` وفي وسطه تطويلة | `password` |
| `شَاةُثي` | `ahmed` مع حركات | `ahmed` |
| `ｐａｓｓｗｏｒｄ１２３` | `password123` بحروف كاملة العرض | `password123` |

يأتي تبديل التخطيط في الاتجاهين من
[`swap_layout()`](api.md#keyboard-layouts)، وهي تمثّل لوحتي المفاتيح US
والعربية (101) من Windows. فهي تقرأ ضغطات المفاتيح لا اللفظ: تصبح `شاةثي`
هي `ahmed` لأن المفتاحين نفسيهما أنتجاها. وهي لا تنقل الحروف صوتيًا، فلا
تُعامَل `أحمد` معاملة `ahmed`، بل تُقرأ `Hpl]`، وهي مفاتيح US التي تكتبها.

## صيغ المقارنة { #comparison-variants }

تعيد `normalize_password_variants(password)` مجموعة `set` تضم كلمة المرور
كما كُتبت وكل صيغة يُوصَل إليها بتطبيق الخطوات الآتية بأي ترتيب وبأي
عدد من المرات:

- ضغطات المفاتيح نفسها على التخطيط الآخر، من US إلى العربية ومن العربية
  إلى US؛
- الأرقام الهندية والفارسية بصورتها من الأرقام ASCII؛
- بعد حذف التطويل والتشكيل: الحركات، وحاملتا المدّة والهمزة، والألف
  الخنجرية وعلامات التنقيح القرآنية؛
- بعد تطبيع Unicode بصيغة NFKC، الذي يفكّ رابطة اللام مع الألف (لا) ويحوّل
  الأرقام كاملة العرض وغيرها من صيغ التوافق إلى ASCII؛
- بحروف صغيرة، لأن كلمات المرور الشائعة تُقارَن دون اعتبار حالة الأحرف.

```python
from django_rtl_admin import normalize_password_variants

assert "password123" in normalize_password_variants("حشسسصخقي123")
assert "password123" in normalize_password_variants("حشسسصخقي١٢٣")
assert "12345678" in normalize_password_variants("١٢٣٤٥٦٧٨")
assert "password" in normalize_password_variants("passـword")
assert "ahmed" in normalize_password_variants("شَاةُثي")
assert normalize_password_variants("") == set()
```

لكلمة المرور الفارغة لا صيغ، ولا تنتج أي كلمة مرور أكثر من
`PASSWORD_MAX_VARIANTS` (64) صيغة.

ويعمل الحدّ على مرحلتين. أولًا تُطوى الأرقام والعلامات على كلمة المرور
كلها بزمن خطي. ثم يُطبَّق الحد `PASSWORD_VARIANT_MAX_LENGTH` (128 حرفًا،
وهو طول عمود كلمة المرور في Django نفسه) على النص المطوي: حتى الحد تُدمَج
كل خطوة أعلاه بحرية؛ وفوقه تُقارَن كلمة المرور كما كُتبت وبالخطوات الخطية
فقط (الأرقام والعلامات وNFKC وحالة الأحرف) دون تبديل تخطيط لوحة المفاتيح.
فكلمة المرور الشائعة المحشوة بـ300 تطويلة تُكتشف أيضًا، لأن النص المطوي
قصير.

## المدقّقات { #validators }

أضف المدقّقات إلى `AUTH_PASSWORD_VALIDATORS`:

```python
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django_rtl_admin.passwords.ArabicLayoutCommonPasswordValidator"},
    {"NAME": "django_rtl_admin.passwords.ArabicLayoutSimilarityValidator"},
    {"NAME": "django_rtl_admin.passwords.ArabicDigitsSequenceValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
]
```

يشغّل `ArabicLayoutCommonPasswordValidator` المدقّق
`CommonPasswordValidator` من Django نفسه، وقائمة كلمات المرور الشائعة التي
يرفقها Django، على كل صيغة. ويحلّ محلّ مدقّق Django بدلًا من العمل بجانبه:
فكلمة المرور كما كُتبت إحدى الصيغ، فيُرفض هنا كل ما يرفضه مدقّق Django.
ويمكن اختياريًا تمرير `password_list_path` لتحديد قائمة كلمات مرور مخصصة
بالصيغة نفسها التي يقرأها مدقّق Django.

يغلّف `ArabicLayoutSimilarityValidator` المدقّق
`UserAttributeSimilarityValidator` من Django على كل صيغة، فتُرفض `شاةثي`
لمستخدم اسمه `ahmed`. ثم يقرأ كلًا من `username` و`first_name` و
`last_name` و`email` للمستخدم بصيغه الأخرى أيضًا، فتُرفض `Hpl]` لمستخدم
خُزّن اسمه `أحمد`. مرّر `user_attributes` لإضافة أعمدة الأسماء العربية في
نموذج المستخدم المخصص، و`max_similarity` لتغيير نسبة Django (0.7 افتراضيًا):

```python
from django_rtl_admin import ArabicLayoutSimilarityValidator

validator = ArabicLayoutSimilarityValidator(
    user_attributes=("username", "first_name_ar", "last_name_ar"),
    max_similarity=0.7,
)
```

يرفض `ArabicDigitsSequenceValidator` كلمة المرور التي تشكّل أرقامها تكرارًا
أو تتابعًا فقط، بعد تحويلها إلى أرقام ASCII: `11111111` أو `12345678` أو
`9876543210`، وتتابع يلتفّ من 9 إلى 0 مثل `1234567890`، مكتوبة
`١١١١١١١١` أو `۱۲۳۴۵۶۷۸` أو `１２３４５６７８`، أو مقسومة بتطويلة، أو أطول
من 128 حرفًا. أما كلمة المرور التي تخلط الأرقام بحروف أخرى (`a12345678`)،
أو التي لا تشكّل أرقامها تتابعًا واحدًا (`27182818` و`13579` و`2468`)،
أو التي أرقامها أقل من `min_length` (`DIGIT_RUN_MIN_LENGTH` افتراضيًا،
أي 4) فلا تُمسّ.

```python
from types import SimpleNamespace

from django.core.exceptions import ValidationError

from django_rtl_admin import (
    ArabicDigitsSequenceValidator,
    ArabicLayoutCommonPasswordValidator,
    ArabicLayoutSimilarityValidator,
)

user = SimpleNamespace(username="ahmed")  # or the request's user
for validator in (
    ArabicLayoutCommonPasswordValidator(),
    ArabicLayoutSimilarityValidator(),
    ArabicDigitsSequenceValidator(),
):
    try:
        validator.validate("حشسسصخقي123", user)
    except ValidationError as error:
        print(error.code)  # password_too_common
```

## الرسائل { #messages }

تتبع نصوص الأخطاء والمساعدة واجهة التحقق من كلمات المرور في Django، فتظهر
في نموذج المستخدم في لوحة الإدارة وفي نموذج تغيير كلمة المرور وفي أي
استمارة تستدعي `django.contrib.auth.password_validation`. ويُنتَج كل نص
باللغة النشطة.

| المدقّق | نص الخطأ بالإنجليزية | نص الخطأ بالعربية |
| --- | --- | --- |
| كلمة المرور الشائعة | This password is too common. It still matches a common password after changing the keyboard layout, the digits, a tatweel or diacritics. | هذه كلمة المرور شائعة جدًا. فهي ما تزال تطابق كلمة مرور شائعة بعد تغيير تخطيط لوحة المفاتيح أو الأرقام أو التطويل أو التشكيل. |
| التشابه | This password is too similar to the %(verbose_name)s, even after changing the keyboard layout or the digits. | كلمة المرور هذه شبيهة جدًا بقيمة الحقل %(verbose_name)s، حتى بعد تغيير تخطيط لوحة المفاتيح أو الأرقام. |
| تتابع الأرقام | This password is only a repeated or sequential run of digits, such as 12345678, even after converting Arabic-Indic or Persian digits. | كلمة المرور هذه مجرد تكرار أو تسلسل من الأرقام، مثل 12345678، حتى بعد تحويل الأرقام الهندية أو الفارسية. |

ونصوص المساعدة هي:

| المدقّق | English | العربية |
| --- | --- | --- |
| كلمة المرور الشائعة | Your password can’t be a commonly used password, even when typed with the Arabic keyboard layout, with Arabic-Indic digits, a tatweel or diacritics. | لا يمكن أن تكون كلمة المرور شائعة الاستخدام، حتى لو كُتبت بتخطيط لوحة المفاتيح العربية أو بالأرقام الهندية أو بالتطويل أو التشكيل. |
| التشابه | Your password can’t be too similar to your username or name, in either keyboard layout or with Arabic-Indic digits. | لا يمكن أن تشبه كلمة المرور اسم المستخدم أو الاسم، في أي من تخطيطي لوحة المفاتيح أو بالأرقام الهندية. |
| تتابع الأرقام | Your password can’t be only a repeated or sequential run of digits, such as 12345678, in any digit script. | لا يمكن أن تكون كلمة المرور مجرد تكرار أو تسلسل من الأرقام، مثل 12345678، بأي شكل من أشكال الأرقام. |

رموز الأخطاء هي `password_too_common` و`password_too_similar` من Django،
و`password_digit_run` لتتابع الأرقام. ولا يحتوي أي نص خطأ أو أي وسائط خطأ
على كلمة المرور أو أي صيغة من صيغها.

## الخصوصية { #privacy }

لا توجد الصيغ إلا داخل استدعاء `validate()` واحد. تُحسَب من جديد لكل كلمة
مرور، ولا تُخزَّن مؤقتًا بين الطلبات، ولا تُكتب في أي سجل، ولا تُوضَع في
`ValidationError`. ولا تحتفظ المدقّقات بأي كلمة مرور بعد عودة `validate()`.

## فحص النظام { #system-check }

يحذّر فحص النظام [`rtl_admin.W017`](system-checks.md) عندما يضمّ
`AUTH_PASSWORD_VALIDATORS` المدقّق `CommonPasswordValidator` من Django، ولم
يُضَف إليه أي من المدقّقات الثلاثة في هذه الصفحة، وكان `LANGUAGE_CODE` أو
`LANGUAGES` يعرض العربية. ويسكت متى وُجد أي من المدقّقات الثلاثة.

::: django_rtl_admin.passwords
    options:
      heading_level: 2
      members:
        - normalize_password_variants
        - PASSWORD_VARIANT_MAX_LENGTH
        - PASSWORD_MAX_VARIANTS
        - ArabicLayoutCommonPasswordValidator
        - ArabicLayoutSimilarityValidator
        - ArabicDigitsSequenceValidator
        - is_digit_run
        - check_password_validators
