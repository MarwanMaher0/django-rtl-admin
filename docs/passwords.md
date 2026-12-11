---
title: Passwords and the Arabic keyboard | django-rtl-admin
description: Password validators that see through the Arabic keyboard layout, Arabic-Indic and Persian digits, tatweel, tashkeel and NFKC forms, with a digit-run validator, Arabic and English help texts and system check rtl_admin.W017.
---

# Passwords and the Arabic keyboard { #passwords }

Django's `CommonPasswordValidator` and `UserAttributeSimilarityValidator`
compare the password exactly as it arrives in the request. An Arabic-speaking
user who types `password123` with the Arabic keyboard layout active submits
`حشسسصخقي123`: the same keystrokes, different characters. It matches nothing in
Django's list of common passwords. Arabic-Indic digits (`١٢٣٤٥٦٧٨`) and Persian
digits (`۱۲۳۴۵۶۷۸`) hide `12345678` the same way, and a tatweel (`ـ`) or a
tashkeel mark (`شَاةُثي`) splits any pattern in two.

`django_rtl_admin.passwords` closes that gap with three validators for
`AUTH_PASSWORD_VALIDATORS`. They use no new dependency and no raw SQL, they
never log or store a password or any of its forms, and their error and help
texts are translated into Arabic.

## What an Arabic keyboard types { #what-an-arabic-keyboard-types }

| Submitted | What the user typed | Read as |
| --- | --- | --- |
| `حشسسصخقي123` | `password123` on the US keys of the Arabic (101) layout | `password123` |
| `حشسسصخقي١٢٣` | the same on macOS Arabic – PC, which writes Arabic-Indic digits | `password123` |
| `؛شسسصخقي١٢٣` | `Password123`, Shift and all | `Password123` |
| `١٢٣٤٥٦٧٨` | `12345678` with Arabic-Indic digits | `12345678` |
| `۱۲۳۴۵۶۷۸` | `12345678` with Persian digits | `12345678` |
| `passـword` | `password` with a tatweel inside it | `password` |
| `شَاةُثي` | `ahmed` with harakat | `ahmed` |
| `ｐａｓｓｗｏｒｄ１２３` | `password123` in fullwidth characters | `password123` |

The layout swap in both directions comes from
[`swap_layout()`](api.md#keyboard-layouts),
which models the US and Windows Arabic (101) keyboards. It reads keystrokes,
not pronunciation: `شاةثي` becomes `ahmed` because both are produced by the
same keys. It does not transliterate, so `أحمد` is not treated as `ahmed`; it
is read as `Hpl]`, the US keys that type it.

## Comparison variants { #comparison-variants }

`normalize_password_variants(password)` returns a `set` with the password as
typed and every form reached by applying these steps in any order:

- the same keystrokes on the other keyboard layout, US to Arabic and Arabic to
  US;
- Arabic-Indic and Persian digits as ASCII digits;
- without the tatweel and without tashkeel: the harakat, the maddah and hamza
  carriers, the superscript alef and the Quranic annotation signs;
- Unicode NFKC, which joins lam-alef ligatures and turns fullwidth and other
  compatibility digits into ASCII;
- lowercased, because common passwords are compared without case.

```python
from django_rtl_admin import normalize_password_variants

assert "password123" in normalize_password_variants("حشسسصخقي123")
assert "password123" in normalize_password_variants("حشسسصخقي١٢٣")
assert "12345678" in normalize_password_variants("١٢٣٤٥٦٧٨")
assert "password" in normalize_password_variants("passـword")
assert "ahmed" in normalize_password_variants("شَاةُثي")
assert normalize_password_variants("") == set()
```

An empty password has no variants, and no password produces more than
`PASSWORD_MAX_VARIANTS` (64) variants.

The size limit works in two stages. Digits and marks are folded over the whole
password first, in linear time. The limit of `PASSWORD_VARIANT_MAX_LENGTH`
(128 characters, the length of Django's own password column) then applies to
that folded text: up to it, every step above is combined freely; above it, the
password is compared as typed and with the linear passes only (digits, marks,
NFKC and case), without a keyboard layout swap. A common password padded with
300 tatweel is still found, because the folded text is short.

## Validators { #validators }

Add the validators to `AUTH_PASSWORD_VALIDATORS`:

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

`ArabicLayoutCommonPasswordValidator` runs Django's own
`CommonPasswordValidator`, and the list of common passwords Django ships, on
every variant. It replaces Django's validator rather than sitting beside it:
the password as typed is one of the variants, so everything Django's validator
rejects is rejected here too. `password_list_path` optionally names a custom
password list in the format Django's validator reads.

`ArabicLayoutSimilarityValidator` wraps Django's
`UserAttributeSimilarityValidator` on every variant, so `شاةثي` is rejected for
a user called `ahmed`. It then reads each of the user's `username`,
`first_name`, `last_name` and `email` in its other spellings as well, so `Hpl]`
is rejected for a user stored as `أحمد`. Pass `user_attributes` to add the
Arabic name columns of a custom user model, and `max_similarity` to change
Django's ratio (0.7 by default):

```python
from django_rtl_admin import ArabicLayoutSimilarityValidator

validator = ArabicLayoutSimilarityValidator(
    user_attributes=("username", "first_name_ar", "last_name_ar"),
    max_similarity=0.7,
)
```

`ArabicDigitsSequenceValidator` rejects a password whose digits form only a
repeated or sequential run, once they are ASCII digits: `11111111`,
`12345678`, `9876543210`, and a run that wraps from 9 to 0 such as
`1234567890`, typed as `١١١١١١١١`, `۱۲۳۴۵۶۷۸` or `１２３４５６７٨`, split by a
tatweel, or longer than 128 characters. A password that mixes digits with
other characters (`a12345678`), whose digits do not form one run
(`27182818`, `13579`, `2468`), or that has fewer digits than `min_length`
(default `DIGIT_RUN_MIN_LENGTH`, 4) is not touched.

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

## Messages { #messages }

Errors and help texts follow Django's password validation interface, so they
appear in the admin's user form, its password change form and any form that
calls `django.contrib.auth.password_validation`. Each message is produced in
the active language.

| Validator | English error | Arabic error |
| --- | --- | --- |
| Common password | This password is too common. It still matches a common password after changing the keyboard layout, the digits, a tatweel or diacritics. | هذه كلمة المرور شائعة جدًا. فهي ما تزال تطابق كلمة مرور شائعة بعد تغيير تخطيط لوحة المفاتيح أو الأرقام أو التطويل أو التشكيل. |
| Similarity | This password is too similar to the %(verbose_name)s, even after changing the keyboard layout or the digits. | كلمة المرور هذه شبيهة جدًا بقيمة الحقل %(verbose_name)s، حتى بعد تغيير تخطيط لوحة المفاتيح أو الأرقام. |
| Digit run | This password is only a repeated or sequential run of digits, such as 12345678, even after converting Arabic-Indic or Persian digits. | كلمة المرور هذه مجرد تكرار أو تسلسل من الأرقام، مثل 12345678، حتى بعد تحويل الأرقام الهندية أو الفارسية. |

The help texts are:

| Validator | English | العربية |
| --- | --- | --- |
| Common password | Your password can’t be a commonly used password, even when typed with the Arabic keyboard layout, with Arabic-Indic digits, a tatweel or diacritics. | لا يمكن أن تكون كلمة المرور شائعة الاستخدام، حتى لو كُتبت بتخطيط لوحة المفاتيح العربية أو بالأرقام الهندية أو بالتطويل أو التشكيل. |
| Similarity | Your password can’t be too similar to your username or name, in either keyboard layout or with Arabic-Indic digits. | لا يمكن أن تشبه كلمة المرور اسم المستخدم أو الاسم، في أي من تخطيطي لوحة المفاتيح أو بالأرقام الهندية. |
| Digit run | Your password can’t be only a repeated or sequential run of digits, such as 12345678, in any digit script. | لا يمكن أن تكون كلمة المرور مجرد تكرار أو تسلسل من الأرقام، مثل 12345678، بأي شكل من أشكال الأرقام. |

The error codes are Django's `password_too_common` and
`password_too_similar`, and `password_digit_run` for a digit run. No error
message or error parameter contains the password or any of its forms.

## Privacy { #privacy }

The variants exist only inside one `validate()` call. They are computed again
for each password, never cached between requests, never written to a log, and
never placed in a `ValidationError`. The validators hold no password after
`validate()` returns.

## System check { #system-check }

System check [`rtl_admin.W017`](system-checks.md) warns when
`AUTH_PASSWORD_VALIDATORS` includes Django's `CommonPasswordValidator`, none of
the three validators on this page is configured, and `LANGUAGE_CODE` or
`LANGUAGES` offers Arabic. It is silent once any of the three is present.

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
