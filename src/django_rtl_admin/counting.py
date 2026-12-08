"""Arabic counted-noun phrases and opt-in admin success messages."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from inspect import signature
from typing import TYPE_CHECKING, Any, Literal, cast

from django.contrib import messages
from django.utils.translation import get_language, gettext, override

from .formatting import normalize_numeric_input, transliterate_digits
from .words import Gender, amount_to_arabic_words, number_to_arabic_words

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.contrib.admin import ModelAdmin
    from django.db.models import Model
    from django.db.models.options import Options
    from django.http import HttpRequest
    from django.utils.functional import Promise, _StrPromise

    _AdminBase = ModelAdmin[Any]
else:
    _AdminBase = object

__all__ = ["ArabicCountMessagesMixin", "ArabicNoun", "count_phrase", "register_noun"]

Digits = Literal["arabic-indic", "western", "words"]
Number = int | Decimal | float | str
_WORDS_LIMIT = 10**15  # Public limit of the words API.
_MAX_EXPANDED_PLACES = 10_000
# Owned by Django's admin catalog; this is a lookup, not a new package msgid.
_DJANGO_DELETE_MESSAGE = "Successfully deleted %(count)d %(items)s."
_NUMERIC = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class ArabicNoun:
    """Bare singular, nominative dual, and genitive plural of an Arabic noun.

    Supply ``accusative`` for an irregular form, a multiword label, or to
    choose your own vocalization. The default adds accusative tanwin to a
    regular, unvocalized singular, with a supporting alif where needed.
    """

    singular: str
    dual: str
    plural: str
    gender: Gender = "masculine"
    accusative: str | None = None

    def __post_init__(self) -> None:
        if self.gender not in ("masculine", "feminine"):
            raise ValueError("gender must be 'masculine' or 'feminine'")
        for name in ("singular", "dual", "plural", "accusative"):
            form = getattr(self, name)
            if name == "accusative" and form is None:
                continue
            if not isinstance(form, str) or not form.strip():
                raise ValueError(f"{name} must be a nonempty string")

    def singular_accusative(self) -> str:
        """Return the explicit or regularly derived singular accusative."""
        if self.accusative is not None:
            return self.accusative
        stem = self.singular
        if stem.endswith("ء") and len(stem) > 1 and stem[-2] in "بتثجحخسشصضطظعغفقكلمنهي":
            stem = f"{stem[:-1]}ئ"  # شيء -> شيئًا; non-joining جزء -> جزءًا.
        if len(stem) > 1 and stem.endswith(("ا", "ى")):
            return f"{stem[:-1]}ً{stem[-1]}"
        alif = "" if stem.endswith(("ة", "أ", "اء")) else "ا"
        return f"{stem}ً{alif}"


_BUILTINS = {
    "user": ArabicNoun("مستخدم", "مستخدمان", "مستخدمين"),
    "item": ArabicNoun("عنصر", "عنصران", "عناصر"),
    "record": ArabicNoun("سجل", "سجلان", "سجلات"),
    "file": ArabicNoun("ملف", "ملفان", "ملفات"),
    "order": ArabicNoun("طلب", "طلبان", "طلبات"),
}
_NOUNS = {
    key: noun
    for name, noun in _BUILTINS.items()
    for key in (name, f"{name}s", noun.singular, noun.plural)
}


def register_noun(key: str, noun: ArabicNoun) -> None:
    """Register (or replace) a noun under a case-insensitive key at startup."""
    if not isinstance(key, str) or not key.strip():
        raise ValueError("key must be a nonempty string")
    if not isinstance(noun, ArabicNoun):
        raise TypeError("noun must be an ArabicNoun")
    _NOUNS[key.strip().casefold()] = noun


def _noun(noun: ArabicNoun | str) -> ArabicNoun:
    if isinstance(noun, ArabicNoun):
        return noun
    if isinstance(noun, str) and (entry := _NOUNS.get(noun.strip().casefold())) is not None:
        return entry
    raise ValueError(f"expected an ArabicNoun or a registered noun key, got {noun!r}")


def _decimal(value: Number) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        raise ValueError("count must be a finite number or numeric string")
    if isinstance(value, str):
        text = cast(str, normalize_numeric_input(value))
        if not _NUMERIC.fullmatch(text):
            raise ValueError("invalid count string")
        value = text
    try:
        number = Decimal(str(value) if isinstance(value, float) else value)
    except InvalidOperation as exc:
        raise ValueError("invalid count") from exc
    if not number.is_finite():
        raise ValueError("count must be finite")
    return number


def _integer_words(value: int, noun: ArabicNoun) -> str:
    last = value % 100
    if last in (1, 2):
        tail = noun.singular if last == 1 else noun.dual
        if value == last:
            return tail
        return f"{number_to_arabic_words(value - last, gender=noun.gender)} و{tail}"
    # The public money formatter accepts a custom counted noun. With no
    # fractional units it also handles construct forms before an exact scale
    # (ألفا مستخدم, أحد عشر ألف مستخدم) and before 8 feminine (ثماني صفحات).
    forms = {
        "singular": noun.singular,
        "dual": noun.dual,
        "plural": noun.plural,
        "gender": noun.gender,
        "accusative": noun.singular_accusative(),
    }
    return amount_to_arabic_words(
        value, {"major": forms, "minor": forms, "minor_digits": 0}, only=False
    )


def count_phrase(n: Number, noun: ArabicNoun | str, *, digits: Digits = "arabic-indic") -> str:
    """Return a standalone Arabic count (e.g. «٣ مستخدمين» or «صفحتان»).

    A negative sign applies to the whole phrase, with inflection based on the
    absolute count. Nonintegers use the singular accusative; words mode reads
    fractional digits individually, omitting trailing zeros. Words mode falls
    back to Arabic-Indic digits for magnitudes >= 10**15, the words API's limit.
    Exponents that would require over 10,000 fixed-point places raise ValueError.
    """
    if digits not in ("arabic-indic", "western", "words"):
        raise ValueError("digits must be 'arabic-indic', 'western', or 'words'")
    noun = _noun(noun)
    number = _decimal(n)
    negative = number < 0
    magnitude = number.copy_abs()
    integral = magnitude.to_integral_value()
    integer = magnitude == integral
    if integer and magnitude in (1, 2):
        form = noun.singular if magnitude == 1 else noun.dual
        return f"سالب {form}" if negative else form

    # A short input like 1e999999999 must not allocate gigabytes of zeros.
    if magnitude:
        exponent = magnitude.as_tuple().exponent
        if isinstance(exponent, int) and (
            exponent > _MAX_EXPANDED_PLACES or (not integer and exponent < -_MAX_EXPANDED_PLACES)
        ):
            raise ValueError("count exponent is too large for fixed-point formatting")

    text = format(integral if integer else magnitude, "f") if magnitude else "0"
    if not integer and digits == "words":
        text = text.rstrip("0")
    if digits == "words" and magnitude < _WORDS_LIMIT:
        if integer:
            phrase = _integer_words(int(magnitude), noun)
        else:
            whole, _, fraction = text.partition(".")
            head = number_to_arabic_words(int(whole), gender=noun.gender)
            tail = " ".join(number_to_arabic_words(int(digit)) for digit in fraction)
            phrase = f"{head} فاصلة {tail} {noun.singular_accusative()}"
        return f"سالب {phrase}" if negative else phrase

    if integer:
        last = int(text[-2:])
        if last == 2:
            form = noun.dual
        elif 3 <= last <= 10:
            form = noun.plural
        elif last >= 11:
            form = noun.singular_accusative()
        else:
            form = noun.singular
    else:
        form = noun.singular_accusative()
    if negative:
        text = f"-{text}"
    if digits != "western":
        text = transliterate_digits(text.replace(".", "٫"), "arab")
    return f"{text} {form}"


def _is_arabic() -> bool:
    return (get_language() or "").lower().replace("_", "-").split("-", 1)[0] == "ar"


def _is_arabic_word(label: str) -> bool:
    return bool(label) and all(
        char.isalpha() and unicodedata.name(char, "").startswith("ARABIC LETTER ") for char in label
    )


def _model_noun(model: type[Model]) -> ArabicNoun | None:
    explicit = getattr(model, "arabic_noun", None)
    if isinstance(explicit, ArabicNoun):
        return explicit
    opts = model._meta
    singular = str(opts.verbose_name).strip()
    plural = str(opts.verbose_name_plural).strip()
    with override("en"):
        source = str(opts.verbose_name).strip()
    for key in (singular, source, plural):
        if (entry := _NOUNS.get(key.casefold())) is not None:
            return entry
    # Meta has no gender/dual metadata. Only infer regular one-word Arabic
    # labels; don't attach Arabic endings to an untranslated or compound name.
    if _is_arabic_word(singular) and _is_arabic_word(plural):
        if singular.endswith("ة"):
            return ArabicNoun(singular, f"{singular[:-1]}تان", plural, "feminine")
        if plural == f"{singular}ون":
            plural = f"{singular}ين"  # Regular sound masculine plural, not a broken plural.
        return ArabicNoun(singular, f"{singular}ان", plural)
    return None


def _delete_message_count(text: str, opts: Options[Any]) -> int | None:
    """Recognize only Django's translated delete template and this model's noun."""
    from django.contrib.admin.utils import model_ngettext

    template = gettext(_DJANGO_DELETE_MESSAGE)
    pattern = re.escape(template)
    count_field, items_field = re.escape("%(count)d"), re.escape("%(items)s")
    if count_field not in pattern or items_field not in pattern:
        return None
    pattern = pattern.replace(count_field, r"([0-9]{1,20})", 1).replace(items_field, r".*?", 1)
    match = re.fullmatch(pattern, text, flags=re.DOTALL)
    if match:
        count = int(match[1])
        if text == template % {"count": count, "items": model_ngettext(opts, count)}:
            return count
    return None


class ArabicCountMessagesMixin(_AdminBase):
    """Use counted nouns in Arabic delete and custom bulk action messages."""

    def get_actions(self, request: HttpRequest, action_location: object = None) -> dict[str, Any]:
        # Retain compatibility with Django 6.1 action locations and legacy
        # ModelAdmin overrides that only accept request.
        get_actions = cast("Callable[..., dict[str, Any]]", super().get_actions)
        if action_location is None:
            return get_actions(request)
        if "action_location" in signature(get_actions).parameters:
            return get_actions(request, action_location=action_location)
        if getattr(action_location, "name", None) == "CHANGE_FORM":
            return {}
        return get_actions(request)

    def message_user(
        self,
        request: HttpRequest,
        message: str | _StrPromise,
        level: int | str = messages.INFO,
        extra_tags: str = "",
        fail_silently: bool = False,
    ) -> None:
        """Rewrite the exact Django delete success wording when a noun is available."""
        if _is_arabic() and (
            level == messages.SUCCESS or (isinstance(level, str) and level.upper() == "SUCCESS")
        ):
            count = _delete_message_count(str(message), self.opts)
            if count is not None and (noun := _model_noun(self.model)) is not None:
                message = gettext("%(count)s deleted successfully.") % {
                    "count": count_phrase(count, noun)
                }
        super().message_user(request, message, level, extra_tags, fail_silently)

    def message_count(
        self, request: HttpRequest, n: int, message: str | Promise | None = None
    ) -> None:
        """Send a bulk success message; ``%(count)s`` receives the whole phrase.

        Pass the actual number affected, not the size of the selection. Outside
        Arabic, or with no Arabic noun, use a Western number and Django's noun.
        """
        from django.contrib.admin.utils import model_ngettext

        noun = _model_noun(self.model) if _is_arabic() else None
        phrase = count_phrase(n, noun) if noun else f"{n} {model_ngettext(self.opts, n)}"
        template = gettext("%(count)s updated successfully.") if message is None else str(message)
        self.message_user(request, template % {"count": phrase}, messages.SUCCESS)
