"""Password validators that see through the Arabic keyboard layout."""

import logging
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.auth import password_validation
from django.contrib.auth.password_validation import (
    CommonPasswordValidator,
    UserAttributeSimilarityValidator,
)
from django.core.checks import Warning, run_checks
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import checks
from django_rtl_admin.passwords import (
    DIGIT_RUN_MIN_LENGTH,
    PASSWORD_MAX_VARIANTS,
    PASSWORD_VARIANT_MAX_LENGTH,
    ArabicDigitsSequenceValidator,
    ArabicLayoutCommonPasswordValidator,
    ArabicLayoutSimilarityValidator,
    check_password_validators,
    is_digit_run,
    normalize_password_variants,
)

MODULE = "django_rtl_admin.passwords."
ROOT = Path(__file__).resolve().parents[1]

# ``password123`` typed with the Arabic keyboard layout active: Windows writes
# ASCII digits from the number row, macOS Arabic – PC writes Arabic-Indic ones.
AR_PASSWORD123 = "حشسسصخقي123"
AR_PASSWORD123_MAC = "حشسسصخقي١٢٣"
AR_PASSWORD123_SHIFT = "؛شسسصخقي123"  # Password123
# ``ahmed`` and ``sara123`` on the Arabic layout.
AR_AHMED = "شاةثي"
AR_AHMED123 = "شاةثي١٢٣"
AR_SARA123 = "سشقش١٢٣"
# The US keystrokes of the Arabic names أحمد and محمد.
US_KEYS_AHMED = "Hpl]"
US_KEYS_MOHAMMED = "lpl]"

EN_TOO_COMMON = (
    "This password is too common. It still matches a common password after "
    "changing the keyboard layout, the digits, a tatweel or diacritics."
)
AR_TOO_COMMON = (
    "هذه كلمة المرور شائعة جدًا. فهي ما تزال تطابق كلمة مرور شائعة بعد تغيير "
    "تخطيط لوحة المفاتيح أو الأرقام أو التطويل أو التشكيل."
)
EN_TOO_SIMILAR = (
    "This password is too similar to the %(verbose_name)s, even after changing "
    "the keyboard layout or the digits."
)
AR_TOO_SIMILAR = (
    "كلمة المرور هذه شبيهة جدًا بقيمة الحقل %(verbose_name)s، حتى بعد تغيير تخطيط "
    "لوحة المفاتيح أو الأرقام."
)
EN_DIGIT_RUN = (
    "This password is only a repeated or sequential run of digits, such as "
    "12345678, even after converting Arabic-Indic or Persian digits."
)
AR_DIGIT_RUN = (
    "كلمة المرور هذه مجرد تكرار أو تسلسل من الأرقام، مثل 12345678، حتى بعد "
    "تحويل الأرقام الهندية أو الفارسية."
)
EN_HELP = {
    ArabicLayoutCommonPasswordValidator: (
        "Your password can’t be a commonly used password, even when typed with the "
        "Arabic keyboard layout, with Arabic-Indic digits, a tatweel or diacritics."
    ),
    ArabicLayoutSimilarityValidator: (
        "Your password can’t be too similar to your username or name, in either "
        "keyboard layout or with Arabic-Indic digits."
    ),
    ArabicDigitsSequenceValidator: (
        "Your password can’t be only a repeated or sequential run of digits, such as "
        "12345678, in any digit script."
    ),
}
AR_HELP = {
    ArabicLayoutCommonPasswordValidator: (
        "لا يمكن أن تكون كلمة المرور شائعة الاستخدام، حتى لو كُتبت بتخطيط لوحة "
        "المفاتيح العربية أو بالأرقام الهندية أو بالتطويل أو التشكيل."
    ),
    ArabicLayoutSimilarityValidator: (
        "لا يمكن أن تشبه كلمة المرور اسم المستخدم أو الاسم، في أي من تخطيطي لوحة "
        "المفاتيح أو بالأرقام الهندية."
    ),
    ArabicDigitsSequenceValidator: (
        "لا يمكن أن تكون كلمة المرور مجرد تكرار أو تسلسل من الأرقام، مثل 12345678، "
        "بأي شكل من أشكال الأرقام."
    ),
}


def codes(error):
    return sorted({item.code for item in error.error_list if hasattr(item, "code")})


@pytest.fixture(autouse=True)
def _english_unless_a_test_switches_language():
    """Start every test in English, whatever an earlier request left active."""
    with override("en"):
        yield


# -- normalize_password_variants ------------------------------------------------


@pytest.mark.parametrize(
    ("password", "expected"),
    [
        # Arabic-layout common passwords.
        ("حشسسصخقي123", "password123"),
        ("حشسسصخقي١٢٣", "password123"),
        ("؛شسسصخقي١٢٣", "password123"),
        ("شاةثي", "ahmed"),
        ("شاةثي١٢٣", "ahmed123"),
        ("همخرثغخع", "iloveyou"),
        # English-layout Arabic words: the US keys of أحمد and محمد.
        ("أحمد", US_KEYS_AHMED),
        ("محمد محمد", "lpl] lpl]"),
        (US_KEYS_AHMED, "أحمد"),
        (US_KEYS_MOHAMMED, "محمد"),
        # Mixed digits.
        ("١٢3٤٥6٧٨", "12345678"),
        ("sara١٢٣", "sara123"),
        ("۷أحمد٣", "7أحمد3"),
        ("sara۱۲٣", "sara123"),
        # Tatweel.
        ("passـword", "password"),
        ("حشسـسصخقي١٢٣", "password123"),
        ("١٢ـ٣٤٥٦٧٨", "12345678"),
        # Tashkeel.
        ("شَاةُثي", "ahmed"),
        ("مُحَمَّد", "محمد"),
        ("p@ssـword", "p@ssword"),
        # NFKC forms.
        ("ｐａｓｓｗｏｒｄ１２３", "password123"),
        ("ﻻشسثلاشمم", "baseball"),
        ("١٢٣٤٥６７８", "12345678"),
    ],
)
def test_variants_reach_the_intended_password(password, expected):
    assert expected in normalize_password_variants(password)


def test_the_password_as_typed_is_always_a_variant():
    for password in ("password123", AR_PASSWORD123_MAC, "Vq7#rTm9!xLp2", "١٢٣"):
        assert password in normalize_password_variants(password)


def test_variants_are_a_new_set_on_every_call():
    first = normalize_password_variants(AR_PASSWORD123)
    assert isinstance(first, set)
    assert first == normalize_password_variants(AR_PASSWORD123)
    assert first is not normalize_password_variants(AR_PASSWORD123)


def test_the_layout_is_swapped_in_both_directions():
    variants = normalize_password_variants("password123")
    assert "حشسسصخقي123" in variants
    assert "password123" in normalize_password_variants("حشسسصخقي123")


def test_arabic_indic_and_persian_digits_become_ascii():
    assert "12345678" in normalize_password_variants("١٢٣٤٥٦٧٨")
    assert "12345678" in normalize_password_variants("۱۲۳۴۵۶۷۸")
    assert "11111111" in normalize_password_variants("١١١١١١١١")


def test_tatweel_and_tashkeel_are_removed():
    assert normalize_password_variants("passـword") >= {"password", "passـword"}
    assert "iloveyou" in normalize_password_variants("iـloveـyou")
    assert "hpl]" in normalize_password_variants("أَحْمَد")


def test_nfkc_forms_are_compared():
    assert "password123" in normalize_password_variants("ｐａｓｓｗｏｒｄ１２３")
    assert "baseball" in normalize_password_variants("ﻻشسثلاشمم")


def test_empty_password_has_no_variants():
    assert normalize_password_variants("") == set()


def test_a_password_of_only_marks_stays_as_typed():
    assert "ـــ" in normalize_password_variants("ـــ")
    assert "" not in normalize_password_variants("ـــ")


def test_long_inputs_are_bounded():
    long_password = "x" * (PASSWORD_VARIANT_MAX_LENGTH + 1)
    assert normalize_password_variants(long_password) == {long_password}
    mixed = ("p١" * PASSWORD_VARIANT_MAX_LENGTH)[:PASSWORD_VARIANT_MAX_LENGTH]
    assert len(normalize_password_variants(mixed)) <= PASSWORD_MAX_VARIANTS
    for length in (1, 127, 128, 129, 300, 5000):
        assert len(normalize_password_variants("p١ـ" * length)) <= PASSWORD_MAX_VARIANTS
    assert PASSWORD_VARIANT_MAX_LENGTH == 128
    assert PASSWORD_MAX_VARIANTS == 64


def test_the_length_limit_applies_to_the_folded_text_not_the_raw_text():
    padded = "pass" + "ـ" * 300 + "word"
    assert len(padded) > PASSWORD_VARIANT_MAX_LENGTH
    variants = normalize_password_variants(padded)
    assert "password" in variants
    assert "حشسسصخقي" in variants  # the layout swap runs on the folded text
    assert padded in variants
    digits = "١" * (PASSWORD_VARIANT_MAX_LENGTH + 1)
    assert normalize_password_variants(digits) == {digits, "1" * len(digits)}


def test_long_passwords_keep_the_linear_passes_without_the_layout_swap():
    long_arabic = "ح" * (PASSWORD_VARIANT_MAX_LENGTH + 1)
    # Arabic-only keys would swap to "p": above the limit they are left alone.
    assert normalize_password_variants(long_arabic) == {long_arabic}
    padded = "ح" * 200 + "ـ"
    assert normalize_password_variants(padded) == {padded, "ح" * 200}
    short = "ح" * PASSWORD_VARIANT_MAX_LENGTH + "ـ"
    assert "p" * PASSWORD_VARIANT_MAX_LENGTH in normalize_password_variants(short)


# -- ArabicLayoutCommonPasswordValidator ----------------------------------------


@pytest.mark.parametrize(
    "password",
    [
        "password123",
        AR_PASSWORD123,
        AR_PASSWORD123_MAC,
        AR_PASSWORD123_SHIFT,
        AR_AHMED,
        AR_AHMED123,
        "١٢٣٤٥٦",
        "۱۲۳۴۵۶",
        "١٢3٤٥6",
        "passـword",
        "passـword123",
        "p@ssـword",
        "شَاةُثي",
        "ｐａｓｓｗｏｒｄ１２３",
        "ﻻشسثلاشمم",
        AR_SARA123,
        # Hidden behind more tatweel than the length limit.
        "pass" + "ـ" * 300 + "word",
        "p@ss" + "ـ" * 300 + "word",
        "شاةثي" + "ُ" * 300,
        "password" + "ـ" * 5000,
    ],
)
def test_common_passwords_are_rejected_in_every_variant(password):
    with pytest.raises(ValidationError) as exc:
        ArabicLayoutCommonPasswordValidator().validate(password)
    assert codes(exc.value) == ["password_too_common"]
    assert exc.value.messages == [EN_TOO_COMMON]


@pytest.mark.parametrize(
    "password",
    [
        "Vq7#rTm9!xLp2",
        "حشسسصخقي١٢٤",
        "sara١٢٣٤!",
        "This is a long and unusual passphrase.",
    ],
)
def test_uncommon_passwords_pass(password):
    ArabicLayoutCommonPasswordValidator().validate(password)


def test_django_alone_accepts_what_the_arabic_validator_rejects():
    for password in (AR_PASSWORD123, AR_PASSWORD123_MAC, AR_AHMED, "١٢٣٤٥٦"):
        CommonPasswordValidator().validate(password)
        with pytest.raises(ValidationError):
            ArabicLayoutCommonPasswordValidator().validate(password)


def test_the_common_validator_uses_djangos_list_and_accepts_a_path():
    validator = ArabicLayoutCommonPasswordValidator(
        password_list_path=CommonPasswordValidator.DEFAULT_PASSWORD_LIST_PATH
    )
    assert validator.validator.passwords == CommonPasswordValidator().passwords
    assert len(validator.validator.passwords) > 19000
    with pytest.raises(ValidationError):
        validator.validate(AR_PASSWORD123)


def test_the_common_validator_error_never_carries_the_password():
    with pytest.raises(ValidationError) as exc:
        ArabicLayoutCommonPasswordValidator().validate(AR_PASSWORD123_MAC)
    error = exc.value
    assert AR_PASSWORD123_MAC not in str(error)
    assert error.params is None
    for variant in normalize_password_variants(AR_PASSWORD123_MAC):
        assert variant not in str(error)


# -- ArabicLayoutSimilarityValidator -------------------------------------------


def user(**attributes):
    return SimpleNamespace(
        _meta=SimpleNamespace(get_field=lambda name: SimpleNamespace(verbose_name=name)),
        **attributes,
    )


@pytest.mark.parametrize(
    ("attributes", "password"),
    [
        # Latin username, password typed on the Arabic layout.
        ({"username": "ahmed"}, AR_AHMED),
        ({"username": "ahmed"}, AR_AHMED123),
        ({"username": "ahmed"}, "ahmed١٢٣"),
        # Arabic name stored in Arabic, password typed on the US layout.
        ({"username": "أحمد"}, US_KEYS_AHMED),
        ({"first_name": "محمد"}, US_KEYS_MOHAMMED),
        ({"first_name": "مُحَمَّد"}, US_KEYS_MOHAMMED),
        # Arabic password and Arabic name.
        ({"first_name": "سارة"}, "سارة١٢٣"),
        ({"last_name": "أحمد"}, "أحمد"),
        # Email parts in either layout.
        ({"email": "ahmed@example.com"}, AR_AHMED),
        ({"email": "شاةثي@ثءشةحمثزؤخة"}, "ahmed"),
        # Latin name and a password with Persian digits.
        ({"first_name": "Sara"}, "sara۱۲۳"),
    ],
)
def test_similar_passwords_are_rejected_in_both_layouts(attributes, password):
    with pytest.raises(ValidationError) as exc:
        ArabicLayoutSimilarityValidator().validate(password, user(**attributes))
    assert codes(exc.value) == ["password_too_similar"]
    assert exc.value.messages == [EN_TOO_SIMILAR % {"verbose_name": name(attributes)}]


def name(attributes):
    return next(iter(attributes))


@pytest.mark.parametrize(
    ("attributes", "password"),
    [
        ({"username": "ahmed"}, "Vq7#rTm9!xLp2"),
        ({"first_name": "أحمد"}, "Vq7#rTm9!xLp2"),
        ({"first_name": "سارة"}, "سارة١٢٣٤!"),
        ({"username": "ahmed"}, "shams"),
        ({"first_name": "محمد"}, "Vq7#rTm9!xLp2"),
    ],
)
def test_different_passwords_pass_the_similarity_check(attributes, password):
    ArabicLayoutSimilarityValidator().validate(password, user(**attributes))


class PlainUser:
    """A user-like object with no ``_meta``, as a custom or wrapped user may be."""

    def __init__(self, **attributes):
        self.__dict__.update(attributes)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: PlainUser(username="ahmed"),
        lambda: SimpleNamespace(username="ahmed", first_name="أحمد"),
        lambda: SimpleNamespace(username="أحمد"),
    ],
)
def test_a_user_object_without_meta_is_compared_by_attribute_name(factory):
    account = factory()
    password = US_KEYS_AHMED if account.username == "أحمد" else AR_AHMED
    with pytest.raises(ValidationError) as exc:
        ArabicLayoutSimilarityValidator().validate(password, account)
    assert exc.value.code == "password_too_similar"
    assert exc.value.params == {"verbose_name": "username"}
    assert exc.value.messages == [EN_TOO_SIMILAR % {"verbose_name": "username"}]
    # A plain object that is not similar passes without touching ``_meta``.
    ArabicLayoutSimilarityValidator().validate("Vq7#rTm9!xLp2", account)


def test_django_alone_raises_for_a_user_object_without_meta():
    with pytest.raises(AttributeError):
        UserAttributeSimilarityValidator().validate("ahmed", PlainUser(username="ahmed"))


def test_similarity_check_needs_a_user():
    ArabicLayoutSimilarityValidator().validate(AR_AHMED)
    ArabicLayoutSimilarityValidator().validate("", user(username="ahmed"))


def test_django_alone_accepts_arabic_layout_similarity():
    account = PlainUser(username="ahmed", first_name="محمد")
    UserAttributeSimilarityValidator().validate(AR_AHMED, account)
    with pytest.raises(ValidationError):
        ArabicLayoutSimilarityValidator().validate(AR_AHMED, account)


def test_similarity_wraps_django_with_the_same_options():
    inner = UserAttributeSimilarityValidator(("username", "first_name_ar"), 0.9)
    validator = ArabicLayoutSimilarityValidator(("username", "first_name_ar"), 0.9)
    assert validator.validator.user_attributes == inner.user_attributes
    assert validator.validator.max_similarity == inner.max_similarity
    account = user(first_name_ar="أحمد")
    with pytest.raises(ValidationError):
        validator.validate(US_KEYS_AHMED, account)
    with pytest.raises(ValueError):
        ArabicLayoutSimilarityValidator(max_similarity=0.01)


def test_similarity_error_names_the_field_not_the_password():
    with pytest.raises(ValidationError) as exc:
        ArabicLayoutSimilarityValidator().validate(AR_AHMED123, user(username="ahmed"))
    error = exc.value
    assert error.params == {"verbose_name": "username"}
    assert AR_AHMED123 not in str(error)
    assert "ahmed" not in str(error)


# -- ArabicDigitsSequenceValidator ---------------------------------------------


@pytest.mark.parametrize(
    "password",
    [
        "12345678",
        "11111111",
        "000000",
        "١٢٣٤٥٦٧٨",
        "۱۲۳۴۵۶۷۸",
        "١١١١١١١١",
        "۸۷۶۵۴۳۲۱۰",
        "١٢3٤٥6٧٨",
        "١٢ـ٣٤٥٦٧٨",
        "987654321",
        "１２３４５",
        "0123456789",
        # A run that wraps from 9 to 0, in both directions.
        "1234567890",
        "0987654321",
        "١٢٣٤٥٦٧٨٩٠",
        "1234567890" * 20,
        # Longer than the variant length limit, in every digit script.
        "1" * 300,
        "١" * 129,
        "۱" * 129,
        "１" * 129,
        "١٢٣٤٥٦٧٨٩٠" * 20,
        ("١" * 5 + "ـ") * 30,
    ],
)
def test_digit_runs_are_rejected_in_every_script(password):
    with pytest.raises(ValidationError) as exc:
        ArabicDigitsSequenceValidator().validate(password)
    assert codes(exc.value) == ["password_digit_run"]
    assert exc.value.messages == [EN_DIGIT_RUN]


@pytest.mark.parametrize(
    "password",
    [
        "a12345678",
        "١٢٣٤٥٦٧٨a",
        "12345a678",
        "27182818",
        "١١٢٢٣٣٤٤",
        "31313131",
        "pass1234",
        "Vq7#rTm9!xLp2",
        # A constant step other than 0, +1 or -1 is not a sequence.
        "13579",
        "97531",
        "2468",
        "135",
        "١٣٥٧٩",
        # Too short for the default minimum length.
        "123",
        "١٢٣",
        "12",
        "1",
        "5",
    ],
)
def test_other_digit_passwords_are_not_digit_runs(password):
    ArabicDigitsSequenceValidator().validate(password)


def test_the_digit_run_minimum_length_is_an_option():
    assert DIGIT_RUN_MIN_LENGTH == 4
    ArabicDigitsSequenceValidator().validate("123")
    with pytest.raises(ValidationError):
        ArabicDigitsSequenceValidator(min_length=3).validate("123")
    with pytest.raises(ValidationError):
        ArabicDigitsSequenceValidator(min_length=1).validate("١٢")
    ArabicDigitsSequenceValidator(min_length=10).validate("1234567890"[:9])
    with pytest.raises(ValidationError):
        ArabicDigitsSequenceValidator(min_length=10).validate("1234567890")
    for bad in (0, -1):
        with pytest.raises(ValueError):
            ArabicDigitsSequenceValidator(min_length=bad)


def test_is_digit_run():
    for text in (
        "0000",
        "11111111",
        "1234",
        "12345678",
        "1234567890",
        "2345678901",
        "4321",
        "9876543210",
        "0987654321",
        "1098765432",
    ):
        assert is_digit_run(text), text
    for text in (
        "",
        "0",
        "111",
        "123",
        "12a",
        "12345 678",
        "١٢٣٤",
        "11223344",
        "191919",
        "1.2.3",
        "1234-5678",
        # Constant steps other than 0, +1 and -1 are not sequences.
        "13579",
        "97531",
        "2468",
        "159",
    ):
        assert not is_digit_run(text), text
    assert is_digit_run("123", min_length=3)
    assert is_digit_run("5", min_length=1)
    assert not is_digit_run("12345", min_length=6)


# -- messages and help texts ----------------------------------------------------


@pytest.mark.parametrize(
    "validator",
    [
        ArabicLayoutCommonPasswordValidator,
        ArabicLayoutSimilarityValidator,
        ArabicDigitsSequenceValidator,
    ],
)
@pytest.mark.parametrize(
    ("language", "expected"),
    [("en", EN_HELP), ("ar", AR_HELP)],
)
def test_help_texts_are_translated(validator, language, expected):
    with override(language):
        assert validator().get_help_text() == expected[validator]


@pytest.mark.parametrize(
    ("validator", "password", "english", "arabic"),
    [
        (ArabicLayoutCommonPasswordValidator, AR_PASSWORD123, EN_TOO_COMMON, AR_TOO_COMMON),
        (ArabicDigitsSequenceValidator, "١٢٣٤٥٦٧٨", EN_DIGIT_RUN, AR_DIGIT_RUN),
    ],
)
def test_error_messages_are_translated(validator, password, english, arabic):
    with override("en"):
        with pytest.raises(ValidationError) as exc:
            validator().validate(password)
        assert exc.value.messages == [english]
    with override("ar"):
        with pytest.raises(ValidationError) as exc:
            validator().validate(password)
        assert exc.value.messages == [arabic]
        assert exc.value.message == arabic


def test_the_similarity_error_is_translated_with_the_arabic_field_name():
    from django.contrib.auth import get_user_model

    account = get_user_model()(username="ahmed")
    with override("ar"), pytest.raises(ValidationError) as exc:
        ArabicLayoutSimilarityValidator().validate(AR_AHMED, account)
    assert exc.value.messages == [AR_TOO_SIMILAR % {"verbose_name": "اسم المستخدم"}]


@pytest.mark.parametrize("language", ["en", "ar"])
def test_help_texts_read_through_django(language):
    validators = [validator() for validator in EN_HELP]
    expected = EN_HELP if language == "en" else AR_HELP
    with override(language):
        texts = password_validation.password_validators_help_texts(validators)
        # Every message is lazy: it must resolve in the active language.
        assert [str(text) for text in texts] == list(expected.values())
        html = str(password_validation.password_validators_help_text_html(validators))
    for text in expected.values():
        assert str(text) in html


def test_the_similarity_message_keeps_a_space_before_the_field_name():
    locale = Path(django_rtl_admin.__file__).parent / "locale"
    for code in ("ar", "ckb", "fa", "he", "ug", "ur"):
        catalog = (locale / code / "LC_MESSAGES" / "django.po").read_text(encoding="utf-8")
        translation = re.search(r'msgstr "([^"]*%\(verbose_name\)s[^"]*)"', catalog)[1]
        before = translation[translation.index("%(verbose_name)s") - 1]
        assert before == " ", (code, translation)
        assert not re.match(r"[\u0600-\u06FF]%(verbose_name)s", translation), code
    with override("ar"):
        account = user(username="ahmed")
        with pytest.raises(ValidationError) as exc:
            ArabicLayoutSimilarityValidator().validate(AR_AHMED, account)
        assert exc.value.messages == [AR_TOO_SIMILAR % {"verbose_name": "username"}]
    assert "بقيمة الحقل username،" in AR_TOO_SIMILAR % {"verbose_name": "username"}


def test_the_arabic_strings_are_real_arabic():
    for text in (*AR_HELP.values(), AR_TOO_COMMON, AR_TOO_SIMILAR, AR_DIGIT_RUN):
        assert re.search(r"[\u0600-\u06FF]", text)


# -- logging --------------------------------------------------------------------


def test_no_password_text_appears_in_logs(caplog):
    caplog.set_level(logging.DEBUG)
    password = "Vq7#rTm9!xLp2" + AR_PASSWORD123_MAC + "ـ١"
    variants = normalize_password_variants(password)
    assert len(variants) > 1
    account = user(username="Vq7", first_name="أحمد")
    validators = [
        ArabicLayoutCommonPasswordValidator(),
        ArabicLayoutSimilarityValidator(),
        ArabicDigitsSequenceValidator(),
    ]
    for candidate in (*sorted(variants), AR_PASSWORD123_MAC, AR_AHMED123, "١٢٣٤٥٦٧٨", password):
        for validator in validators:
            try:
                validator.validate(candidate, account)
            except ValidationError:
                pass
    for record in caplog.records:
        text = record.getMessage()
        for candidate in (password, *variants):
            assert candidate not in text
    assert caplog.text == "" or password not in caplog.text


# -- AUTH_PASSWORD_VALIDATORS and the admin -------------------------------------


def change_password_data(password):
    """The admin password change form fields on Django 4.2 through 6.1."""
    return {
        "old_password": "password",
        "new_password1": password,
        "new_password2": password,
        "password1": password,
        "password2": password,
        "usable_password": "on",
    }


def form_error_messages(response):
    form = response.context["form"]
    return [
        message
        for messages in (*form.errors.values(), form.non_field_errors())
        for message in messages
    ]


def configured(*names, **extra):
    return (
        [{"NAME": MODULE + name} for name in names]
        + [{"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"}]
        + [{"NAME": name} for name in extra.get("extra", ())]
    )


@pytest.mark.django_db
def test_the_arabic_admin_password_change_form_rejects_an_arabic_layout_common_password(
    admin_client, django_user_model
):
    validators = configured("ArabicLayoutCommonPasswordValidator")
    password_validation.get_default_password_validators.cache_clear()
    try:
        with override_settings(AUTH_PASSWORD_VALIDATORS=validators, LANGUAGE_CODE="ar"):
            page = admin_client.get("/admin/password_change/", HTTP_ACCEPT_LANGUAGE="ar")
            assert page.status_code == 200
            html = page.content.decode()
            assert 'dir="rtl"' in html
            assert "غيّر كلمة مرورك" in html
            assert AR_HELP[ArabicLayoutCommonPasswordValidator] in html
            response = admin_client.post(
                "/admin/password_change/",
                change_password_data(AR_PASSWORD123),
                HTTP_ACCEPT_LANGUAGE="ar",
            )
            assert response.status_code == 200
            assert form_error_messages(response) == [AR_TOO_COMMON]
            account = django_user_model.objects.get(username="admin")
            assert not account.check_password("password123")
            assert not account.check_password(AR_PASSWORD123)
    finally:
        password_validation.get_default_password_validators.cache_clear()


@pytest.mark.django_db
def test_the_admin_password_change_form_rejects_arabic_indic_digit_runs(admin_client):
    validators = configured("ArabicDigitsSequenceValidator")
    password_validation.get_default_password_validators.cache_clear()
    try:
        with override_settings(AUTH_PASSWORD_VALIDATORS=validators):
            response = admin_client.post(
                "/admin/password_change/",
                change_password_data("١٢٣٤٥٦٧٨"),
                HTTP_ACCEPT_LANGUAGE="ar",
            )
            assert response.status_code == 200
            assert form_error_messages(response) == [AR_DIGIT_RUN]
    finally:
        password_validation.get_default_password_validators.cache_clear()


def test_the_validators_plug_into_auth_password_validators(settings):
    settings.AUTH_PASSWORD_VALIDATORS = [
        {"NAME": MODULE + "ArabicLayoutCommonPasswordValidator"},
        {"NAME": MODULE + "ArabicDigitsSequenceValidator"},
    ]
    password_validation.get_default_password_validators.cache_clear()
    try:
        with pytest.raises(ValidationError) as exc:
            password_validation.validate_password(AR_PASSWORD123_MAC)
        assert codes(exc.value) == ["password_too_common"]
        password_validation.validate_password("Vq7#rTm9!xLp2")
    finally:
        password_validation.get_default_password_validators.cache_clear()


# -- system check rtl_admin.W017 ------------------------------------------------


COMMON = "django.contrib.auth.password_validation.CommonPasswordValidator"


def test_w017_is_registered():
    with override_settings(AUTH_PASSWORD_VALIDATORS=[{"NAME": COMMON}], LANGUAGE_CODE="ar"):
        ids = sorted(message.id for message in run_checks())
    assert "rtl_admin.W017" in ids


@pytest.mark.parametrize(
    "overrides",
    [
        {"LANGUAGE_CODE": "ar"},
        {"LANGUAGE_CODE": "ar-eg"},
        {"LANGUAGE_CODE": "ar_MA"},
        {"LANGUAGE_CODE": "en", "LANGUAGES": [("en", "English"), ("ar", "Arabic")]},
        {"LANGUAGE_CODE": "en", "LANGUAGES": [("ar-dz", "Arabic (Algeria)")]},
        {"LANGUAGE_CODE": "en", "LANGUAGES": ["en", "ar"]},
        {"LANGUAGE_CODE": "en", "LANGUAGES": [("ar", "العربية")]},
    ],
)
def test_w017_warns_when_arabic_is_offered(overrides):
    with override_settings(AUTH_PASSWORD_VALIDATORS=[{"NAME": COMMON}], **overrides):
        issues = checks.check_arabic_password_validators(None)
    assert [issue.id for issue in issues] == ["rtl_admin.W017"]
    assert isinstance(issues[0], Warning)
    assert "AUTH_PASSWORD_VALIDATORS" in issues[0].msg
    assert "CommonPasswordValidator" in issues[0].msg
    assert MODULE + "ArabicLayoutCommonPasswordValidator" in issues[0].hint


@pytest.mark.parametrize(
    "validators",
    [
        [],
        [{"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"}],
        [
            {"NAME": COMMON},
            {"NAME": MODULE + "ArabicLayoutCommonPasswordValidator"},
        ],
        [
            {"NAME": COMMON},
            {
                "NAME": MODULE + "ArabicLayoutSimilarityValidator",
                "OPTIONS": {"max_similarity": 0.8},
            },
        ],
        [{"NAME": COMMON}, {"NAME": MODULE + "ArabicDigitsSequenceValidator"}],
        [{"NAME": MODULE + "ArabicLayoutCommonPasswordValidator"}],
    ],
)
def test_w017_is_silent_when_a_layout_validator_is_configured_or_no_common_check(validators):
    with override_settings(AUTH_PASSWORD_VALIDATORS=validators, LANGUAGE_CODE="ar"):
        assert checks.check_arabic_password_validators(None) == []
        assert check_password_validators() == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"LANGUAGE_CODE": "en", "LANGUAGES": [("en", "English")]},
        {"LANGUAGE_CODE": "he", "LANGUAGES": [("he", "Hebrew"), ("fa", "Persian")]},
        {"LANGUAGE_CODE": "en", "LANGUAGES": []},
        {"LANGUAGE_CODE": "en", "LANGUAGES": None},
        {"LANGUAGE_CODE": None, "LANGUAGES": [("en", "English")]},
    ],
)
def test_w017_is_silent_without_arabic(overrides):
    with override_settings(AUTH_PASSWORD_VALIDATORS=[{"NAME": COMMON}], **overrides):
        assert checks.check_arabic_password_validators(None) == []


@pytest.mark.parametrize(
    "configured_validators",
    [
        [{"NAME": "not.an.importable.Validator"}, {"NAME": COMMON}],
        [{"NAME": COMMON}, {"NAME": ""}, {"NAME": None}, "not-a-mapping"],
        [{"NAME": COMMON}, {"OPTIONS": {}}],
        [{"NAME": COMMON}, (COMMON,)],
    ],
)
def test_w017_ignores_malformed_entries(configured_validators):
    with override_settings(AUTH_PASSWORD_VALIDATORS=configured_validators, LANGUAGE_CODE="ar"):
        assert [issue.id for issue in check_password_validators()] == ["rtl_admin.W017"]


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        "django.contrib.auth.password_validation.CommonPasswordValidator",
        {"NAME": COMMON},
    ],
)
def test_w017_tolerates_a_malformed_setting(value):
    with override_settings(AUTH_PASSWORD_VALIDATORS=value, LANGUAGE_CODE="ar"):
        assert check_password_validators() == []


def test_a_custom_subclass_of_a_layout_validator_silences_w017():
    class MyCommon(ArabicLayoutCommonPasswordValidator):
        pass

    with override_settings(
        AUTH_PASSWORD_VALIDATORS=[
            {"NAME": COMMON},
            {"NAME": MODULE + "ArabicLayoutCommonPasswordValidator"},
        ],
        LANGUAGE_CODE="ar",
    ):
        assert check_password_validators() == []
    assert issubclass(MyCommon, ArabicLayoutCommonPasswordValidator)


# -- packaging and documentation -----------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "normalize_password_variants",
        "ArabicLayoutCommonPasswordValidator",
        "ArabicLayoutSimilarityValidator",
        "ArabicDigitsSequenceValidator",
        "check_password_validators",
    ],
)
def test_the_public_api_is_exported(name):
    assert name in django_rtl_admin.__all__
    assert getattr(django_rtl_admin, name) is getattr(
        __import__("django_rtl_admin.passwords", fromlist=["x"]), name
    )


def test_the_module_adds_no_dependency():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'dependencies = ["Django>=4.2"]' in pyproject
    source = Path(django_rtl_admin.__file__).with_name("passwords.py").read_text(encoding="utf-8")
    imported = set(re.findall(r"^\s*(?:from|import) ([a-zA-Z_][\w.]*)", source, re.MULTILINE))
    stdlib = {"__future__", "collections", "itertools", "pathlib", "typing", "unicodedata"}
    assert {name.split(".")[0] for name in imported} <= stdlib | {"django"}


def test_nothing_in_the_module_caches_logs_or_stores_passwords():
    source = Path(django_rtl_admin.__file__).with_name("passwords.py").read_text(encoding="utf-8")
    for forbidden in ("lru_cache", "cache(", "logging", "logger", "print(", "self.password ="):
        assert forbidden not in source, forbidden
    validator = ArabicLayoutCommonPasswordValidator()
    similarity = ArabicLayoutSimilarityValidator()
    try:
        similarity.validate(AR_AHMED123, user(username="ahmed123"))
    except ValidationError:
        pass
    try:
        validator.validate("Vq7#rTm9!xLp2" + AR_PASSWORD123_MAC)
    except ValidationError:
        pass
    # The validators keep their options only, never what they checked.
    assert set(vars(validator)) == {"password_list_path", "validator"}
    assert set(vars(similarity)) == {"user_attributes", "max_similarity", "validator"}


def test_an_empty_password_is_not_a_digit_run():
    ArabicDigitsSequenceValidator().validate("")


def test_passwords_are_documented():
    docs = ROOT / "docs"
    assert (docs / "passwords.md").is_file()
    assert (docs / "passwords.ar.md").is_file()
    english = (docs / "passwords.md").read_text(encoding="utf-8")
    arabic = (docs / "passwords.ar.md").read_text(encoding="utf-8")
    for name in (
        "normalize_password_variants",
        "ArabicLayoutCommonPasswordValidator",
        "ArabicLayoutSimilarityValidator",
        "ArabicDigitsSequenceValidator",
    ):
        assert name in english
        assert name in arabic
    assert "W017" in english and "W017" in arabic
    assert re.search(r"[\u0600-\u06FF]{3,}", arabic)


@pytest.mark.parametrize(
    "name", ["api.md", "api.ar.md", "system-checks.md", "system-checks.ar.md", "llms.txt"]
)
def test_the_reference_pages_mention_passwords(name):
    text = (ROOT / "docs" / name).read_text(encoding="utf-8")
    assert "passwords" in text
    assert "W017" in text or name == "llms.txt"


@pytest.mark.parametrize("name", ["README.md", "README.ar.md", "CHANGELOG.md", "docs/llms.txt"])
def test_the_readme_changelog_and_llms_index_list_passwords(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert "ArabicLayoutCommonPasswordValidator" in text or "passwords/" in text
    assert "rtl_admin.W017" in text


def test_the_docs_are_in_the_mkdocs_navigation():
    config = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert "      - Passwords and the Arabic keyboard: passwords.md\n" in config
    nav = config[config.index("nav_translations:") :]
    assert "Passwords and the Arabic keyboard: " in nav
    assert re.search(r"Passwords and the Arabic keyboard: [\u0600-\u06FF]", nav)
    reference = config[config.index("  - Reference:") : config.index("  - Stock admin RTL defects")]
    assert reference.index("passwords.md") > reference.index("sms.md")


def test_the_arabic_password_guide_mirrors_the_english_one():
    import runpy

    root = ROOT / "docs"
    seo = runpy.run_path(str(root / "hooks" / "seo.py"))
    english = seo["_translation_structure"]((root / "passwords.md").read_text(encoding="utf-8"))
    arabic = seo["_translation_structure"]((root / "passwords.ar.md").read_text(encoding="utf-8"))
    assert arabic[0] == english[0]
    assert arabic[1] == english[1]
    assert arabic[2] == english[2]
