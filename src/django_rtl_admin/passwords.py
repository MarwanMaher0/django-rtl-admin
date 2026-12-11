"""Password validators that see what an Arabic keyboard actually typed.

Django's ``CommonPasswordValidator`` and ``UserAttributeSimilarityValidator``
compare the password exactly as it arrives in the request. A user who types
``password123`` with the Arabic keyboard layout active submits ``حشسسصخقي123``
instead, which matches nothing in Django's common password list and looks
nothing like ``ahmed``. Arabic-Indic and Persian digits hide ``12345678`` as
``١٢٣٤٥٦٧٨``, and a tatweel or a tashkeel mark splits any pattern in two:
``passـword`` and ``مَحمد`` are the same strings to a person and different
strings to ``in``.

This module closes that gap with no new dependency:

* :func:`normalize_password_variants` returns every form a password can be
  compared in: as typed, swapped between the US and Arabic keyboard layouts
  through :func:`django_rtl_admin.swap_layout`, with Arabic-Indic and
  Persian digits as ASCII digits, without tatweel and tashkeel, under NFKC,
  and lowercased.
* :class:`ArabicLayoutCommonPasswordValidator` runs Django's common password
  list against every variant.
* :class:`ArabicLayoutSimilarityValidator` wraps
  :class:`~django.contrib.auth.password_validation.UserAttributeSimilarityValidator`
  on every variant and also reads Arabic names and usernames in both layouts.
* :class:`ArabicDigitsSequenceValidator` rejects a password that is only a
  repeated or sequential run of digits, whichever script they were typed in.
* :func:`check_password_validators` backs system check ``rtl_admin.W017``.

Nothing here writes a password anywhere. The variants live in a local set for
the duration of one ``validate()`` call: they are not cached between requests,
not placed in a ``ValidationError`` or its ``params``, and never logged.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unicodedata import normalize

from django.conf import settings
from django.contrib.auth.password_validation import (
    CommonPasswordValidator,
    UserAttributeSimilarityValidator,
)
from django.core.checks import Warning
from django.core.exceptions import FieldDoesNotExist, ValidationError
from django.utils.module_loading import import_string
from django.utils.translation import gettext

from .keyboard import swap_layout

if TYPE_CHECKING:
    from django.core.checks import CheckMessage

#: Arabic-Indic digits (``U+0660`` to ``U+0669``), in digit order.
ARABIC_INDIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
#: Persian digits (``U+06F0`` to ``U+06F9``), in digit order.
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
#: The tatweel (kashida, ``U+0640``), which stretches a joined word.
TATWEEL = "\u0640"
#: Tashkeel and other Arabic combining marks that carry no letters: the harakat
#: ``U+064B`` to ``U+0652``, the maddah and hamza carriers ``U+0653`` to
#: ``U+0655``, the superscript alef ``U+0670`` and the Quranic annotation signs
#: ``U+06D6`` to ``U+06ED``.
TASHKEEL = frozenset(
    chr(code)
    for start, end in ((0x064B, 0x0652), (0x0653, 0x0655), (0x0670, 0x0670), (0x06D6, 0x06ED))
    for code in range(start, end + 1)
)

#: Longest input that is expanded into variants. Longer passwords are compared
#: as typed only. This is the length of Django's own ``password`` column.
PASSWORD_VARIANT_MAX_LENGTH = 128
#: Most variants kept for one password, whatever the input.
PASSWORD_MAX_VARIANTS = 64

_DIGIT_TRANSLATION = str.maketrans(ARABIC_INDIC_DIGITS + PERSIAN_DIGITS, "0123456789" * 2)


def _to_ascii_digits(text: str) -> str:
    """Rewrite Arabic-Indic and Persian digits as ASCII digits."""
    return text.translate(_DIGIT_TRANSLATION)


def _without_marks(text: str) -> str:
    """Drop the tatweel and every Arabic combining mark."""
    return "".join(char for char in text if char != TATWEEL and char not in TASHKEEL)


def _to_arabic(text: str) -> str:
    return swap_layout(text, source="en", target="ar")


def _to_english(text: str) -> str:
    return swap_layout(text, source="ar", target="en")


def _nfkc(text: str) -> str:
    return normalize("NFKC", text)


#: Linear passes that run over a password of any length.
_CHEAP_TRANSFORMS = (
    _to_ascii_digits,
    _without_marks,
    _nfkc,
    str.lower,
)
_TRANSFORMS = (*_CHEAP_TRANSFORMS, _to_arabic, _to_english)


def normalize_password_variants(password: str) -> set[str]:
    """Return every form of ``password`` that should be compared.

    The set always holds the password as typed, plus each form reached by
    applying any number of these steps in any order:

    * the same keystrokes on the other keyboard layout, US QWERTY to Arabic
      and Arabic to US QWERTY, through :func:`django_rtl_admin.swap_layout`;
    * Arabic-Indic (``٠١٢٣``) and Persian (``۰۱۲۳``) digits as ASCII digits;
    * without the tatweel ``ـ`` and without tashkeel and the other marks in
      :data:`TASHKEEL`;
    * Unicode NFKC, which joins lam-alef ligatures and turns fullwidth and
      other compatibility digits into ASCII;
    * lowercased, because Django compares common passwords case-insensitively.

    For example ``normalize_password_variants("حشسسصخقي١٢٣")`` contains
    ``"password123"``.

    An empty password returns an empty set. No password produces more than
    :data:`PASSWORD_MAX_VARIANTS` variants.

    Size limit: digits and marks are folded over the whole password first, in
    linear time, and the 128-character limit of
    :data:`PASSWORD_VARIANT_MAX_LENGTH` applies to that folded text. Up to the
    limit every step above is combined freely. Above it, a password is
    compared as typed and with the linear passes only (digits, marks, NFKC
    and case): no keyboard layout swap. A common password hidden behind 300
    tatweel is therefore still found, while ``"x" * 300`` stays one variant.

    The result is calculated for each call and must not be stored or logged.
    """
    if not password:
        return set()
    folded = _without_marks(_to_ascii_digits(password))
    variants = {password, folded} - {""}
    pending = list(variants)
    transforms = _TRANSFORMS if len(folded) <= PASSWORD_VARIANT_MAX_LENGTH else _CHEAP_TRANSFORMS
    while pending and len(variants) < PASSWORD_MAX_VARIANTS:
        current = pending.pop()
        for transform in transforms:
            candidate = transform(current)
            if candidate and candidate not in variants:
                variants.add(candidate)
                pending.append(candidate)
    return variants


class ArabicLayoutCommonPasswordValidator:
    """Reject passwords that are common in any keyboard layout or digit script.

    It runs Django's own :class:`CommonPasswordValidator` and its common
    password list against every variant from
    :func:`normalize_password_variants`, so ``password123`` typed with the
    Arabic layout active (``حشسسصخقي123``), ``123456`` typed as ``١٢٣٤٥٦``
    and ``iloveyou`` stretched with a tatweel are all rejected.

    ``password_list_path`` optionally names a custom password list, in the
    format Django's validator reads.
    """

    code = "password_too_common"

    def __init__(self, password_list_path: str | Path | None = None) -> None:
        self.password_list_path = password_list_path
        self.validator = (
            CommonPasswordValidator(password_list_path)
            if password_list_path is not None
            else CommonPasswordValidator()
        )

    def validate(self, password: str, user: Any = None) -> None:
        try:
            for variant in normalize_password_variants(password):
                self.validator.validate(variant, user)
        except ValidationError:
            # Replace Django's error: the message is this validator's, and it
            # must not carry the password or the variant that matched.
            raise ValidationError(self.get_error_message(), code=self.code) from None

    def get_error_message(self) -> str:
        return gettext(
            "This password is too common. It still matches a common password "
            "after changing the keyboard layout, the digits, a tatweel or diacritics."
        )

    def get_help_text(self) -> str:
        return gettext(
            "Your password can’t be a commonly used password, even when typed with "
            "the Arabic keyboard layout, with Arabic-Indic digits, a tatweel or diacritics."
        )


class _StubMeta:
    """Stand-in for ``_meta`` on a user object that is not a model."""

    __slots__ = ()

    def get_field(self, name: str) -> Any:
        # Django's validator then names the attribute instead of a field.
        raise FieldDoesNotExist(name)


class _UserProxy:
    """Read the user's attributes, with one of them replaced by another spelling.

    Django's validator reads ``user.<attribute>`` and ``user._meta``. With a
    ``name`` only that attribute is visible, so only it is compared. Without
    one every attribute is read from the user itself, and a user object
    without ``_meta`` gets :class:`_StubMeta` so the error names the
    attribute rather than raising ``AttributeError``.
    """

    __slots__ = ("_name", "_user", "_value")

    def __init__(self, user: Any, name: str | None = None, value: str | None = None) -> None:
        self._name = name
        self._user = user
        self._value = value

    def __getattr__(self, attribute: str) -> Any:
        if attribute == self._name:
            return self._value
        if self._name is None:
            return getattr(self._user, attribute)
        raise AttributeError(attribute)

    @property
    def _meta(self) -> Any:
        meta = getattr(self._user, "_meta", None)
        if meta is not None and hasattr(meta, "get_field"):
            return meta
        return _StubMeta()


class ArabicLayoutSimilarityValidator:
    """Reject passwords that resemble the user's names in either layout.

    :class:`~django.contrib.auth.password_validation.UserAttributeSimilarityValidator`
    runs on every password variant from :func:`normalize_password_variants`
    against the raw attribute values, which rejects ``شاةثي`` for a user
    called ``ahmed``. It also runs against each attribute value in its other
    spellings, which rejects ``Hpl]`` (the US keystrokes of ``أحمد``) for a
    user whose name is stored in Arabic and ``lpl]`` for ``محمد``.

    ``user_attributes`` defaults to Django's ``username``, ``first_name``,
    ``last_name`` and ``email``. Add the Arabic name fields your user model
    keeps in separate columns, such as ``("first_name_ar", "last_name_ar")``.
    ``max_similarity`` is Django's ratio, 0.7 by default.
    """

    code = "password_too_similar"

    def __init__(
        self,
        user_attributes: Sequence[str] = UserAttributeSimilarityValidator.DEFAULT_USER_ATTRIBUTES,
        max_similarity: float = 0.7,
    ) -> None:
        self.user_attributes = tuple(user_attributes)
        self.max_similarity = max_similarity
        self.validator = UserAttributeSimilarityValidator(self.user_attributes, max_similarity)

    def validate(self, password: str, user: Any = None) -> None:
        if not password or user is None:
            return
        spellings: list[tuple[str, list[str]]] = []
        for name in self.user_attributes:
            value = getattr(user, name, None)
            if not isinstance(value, str) or not value:
                continue
            others = sorted(normalize_password_variants(value) - {value})
            if others:
                spellings.append((name, others))
        plain = _UserProxy(user)
        for variant in normalize_password_variants(password):
            self._check(variant, plain)
            for name, others in spellings:
                for other in others:
                    self._check(variant, _UserProxy(user, name, other))

    def _check(self, variant: str, user: Any) -> None:
        try:
            self.validator.validate(variant, user)
        except ValidationError as error:
            params = error.params if isinstance(error.params, dict) else None
            raise ValidationError(self.get_error_message(), code=self.code, params=params) from None

    def get_error_message(self) -> str:
        return gettext(
            "This password is too similar to the %(verbose_name)s, even after "
            "changing the keyboard layout or the digits."
        )

    def get_help_text(self) -> str:
        return gettext(
            "Your password can’t be too similar to your username or name, in either "
            "keyboard layout or with Arabic-Indic digits."
        )


#: Shortest run of digits that :class:`ArabicDigitsSequenceValidator` rejects.
DIGIT_RUN_MIN_LENGTH = 4


def is_digit_run(text: str, min_length: int = DIGIT_RUN_MIN_LENGTH) -> bool:
    """Return whether ``text`` is only a repeated or sequential run of ASCII digits.

    True when every character is an ASCII digit, there are at least
    ``min_length`` of them, and every step from one digit to the next is the
    same: ``11111111`` (repeated), ``12345678`` (ascending), ``9876543210``
    (descending). The sequence wraps from 9 to 0, so ``1234567890`` and
    ``0987654321`` are runs too. A constant step other than 0, +1 or -1 is
    not a sequence: ``13579``, ``2468`` and ``97531`` are not runs, and
    neither is anything shorter than ``min_length``.
    """
    if len(text) < min_length or not text.isascii() or not text.isdigit():
        return False
    steps = {(ord(b) - ord(a)) % 10 for a, b in pairwise(text)}
    # No neighbours (one digit) is a run of whatever min_length allows.
    return steps in (set(), {0}, {1}, {9})


class ArabicDigitsSequenceValidator:
    """Reject passwords that are only a repeated or sequential run of digits.

    The password is checked through :func:`normalize_password_variants`, so
    ``12345678`` is rejected when it is typed as ``١٢٣٤٥٦٧٨`` (Arabic-Indic),
    ``۱۲۳۴۵۶۷۸`` (Persian), ``１２３４５６７８`` (fullwidth), as ``11111111`` in
    any of those scripts, with a tatweel between the digits, at any length,
    or as a run that wraps from 9 to 0 (``1234567890``).

    ``min_length`` (default :data:`DIGIT_RUN_MIN_LENGTH`, 4) is the shortest
    run rejected. A password that mixes digits with other characters, such as
    ``a12345678``, or whose digits do not form one repeated, ascending or
    descending run, such as ``27182818``, ``13579`` or ``2468``, is left
    alone.
    """

    code = "password_digit_run"

    def __init__(self, min_length: int = DIGIT_RUN_MIN_LENGTH) -> None:
        if min_length < 1:
            raise ValueError("min_length must be at least 1")
        self.min_length = min_length

    def validate(self, password: str, user: Any = None) -> None:
        if not password:
            return
        for variant in normalize_password_variants(password):
            if is_digit_run(variant, self.min_length):
                raise ValidationError(self.get_error_message(), code=self.code)

    def get_error_message(self) -> str:
        return gettext(
            "This password is only a repeated or sequential run of digits, such as "
            "12345678, even after converting Arabic-Indic or Persian digits."
        )

    def get_help_text(self) -> str:
        return gettext(
            "Your password can’t be only a repeated or sequential run of digits, such "
            "as 12345678, in any digit script."
        )


_ARABIC_LAYOUT_VALIDATORS = (
    ArabicLayoutCommonPasswordValidator,
    ArabicLayoutSimilarityValidator,
    ArabicDigitsSequenceValidator,
)


def _language_code(entry: Any) -> str:
    if isinstance(entry, Sequence) and not isinstance(entry, (str, bytes, bytearray)):
        return str(entry[0]) if entry else ""
    return str(entry)


def _is_arabic(code: Any) -> bool:
    return str(code).lower().replace("_", "-").split("-", 1)[0] == "ar"


def _arabic_is_offered() -> bool:
    if _is_arabic(getattr(settings, "LANGUAGE_CODE", None)):
        return True
    for entry in getattr(settings, "LANGUAGES", ()) or ():
        if _is_arabic(_language_code(entry)):
            return True
    return False


def _configured_classes() -> list[type]:
    configured = getattr(settings, "AUTH_PASSWORD_VALIDATORS", None)
    if isinstance(configured, (str, bytes, bytearray)) or not isinstance(configured, Sequence):
        return []
    classes = []
    for entry in configured:
        if not isinstance(entry, dict):
            continue
        name = entry.get("NAME")
        if not isinstance(name, str):
            continue
        try:
            klass = import_string(name)
        except Exception:
            # Django reports the broken path itself; skip it here.
            continue
        if isinstance(klass, type):
            classes.append(klass)
    return classes


def check_password_validators(
    app_configs: Sequence[Any] | None = None, **kwargs: Any
) -> list[CheckMessage]:
    """Report a common password check that misses Arabic keyboards (``rtl_admin.W017``).

    ``rtl_admin.W017`` is a `Warning` emitted when
    ``AUTH_PASSWORD_VALIDATORS`` includes Django's ``CommonPasswordValidator``,
    none of the three validators in this module is configured, and Arabic is
    offered by ``LANGUAGE_CODE`` or ``LANGUAGES``. It is silent once any of
    :class:`ArabicLayoutCommonPasswordValidator`,
    :class:`ArabicLayoutSimilarityValidator` or
    :class:`ArabicDigitsSequenceValidator` is present, or when no common
    password validator is configured at all.
    """
    classes = _configured_classes()
    if not any(issubclass(klass, CommonPasswordValidator) for klass in classes):
        return []
    if any(issubclass(klass, _ARABIC_LAYOUT_VALIDATORS) for klass in classes):
        return []
    if not _arabic_is_offered():
        return []
    return [
        Warning(
            "AUTH_PASSWORD_VALIDATORS includes CommonPasswordValidator but none of the "
            "Arabic keyboard layout password validators.",
            hint=(
                "Arabic-speaking users can type a common password with the Arabic "
                "keyboard layout active, or hide its digits as Arabic-Indic or Persian "
                "digits, behind a tatweel or under diacritics. Add "
                "django_rtl_admin.passwords.ArabicLayoutCommonPasswordValidator to "
                "AUTH_PASSWORD_VALIDATORS, with ArabicLayoutSimilarityValidator and "
                "ArabicDigitsSequenceValidator as needed. See "
                "https://marwanmaher0.github.io/django-rtl-admin/passwords/ ."
            ),
            id="rtl_admin.W017",
        )
    ]


__all__ = [
    "ARABIC_INDIC_DIGITS",
    "DIGIT_RUN_MIN_LENGTH",
    "PASSWORD_MAX_VARIANTS",
    "PASSWORD_VARIANT_MAX_LENGTH",
    "PERSIAN_DIGITS",
    "TASHKEEL",
    "TATWEEL",
    "ArabicDigitsSequenceValidator",
    "ArabicLayoutCommonPasswordValidator",
    "ArabicLayoutSimilarityValidator",
    "check_password_validators",
    "is_digit_run",
    "normalize_password_variants",
]
