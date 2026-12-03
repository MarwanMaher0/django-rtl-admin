"""Arabic personal name romanization.

Two deterministic, pure-Python transliteration schemes are provided with no
external dependencies:

``"icao"`` (default)
    The ICAO Doc 9303 Part 3 (8th Edition, 2021, Appendix B, Section B.5.4)
    Standard Arabic transliteration table used in Machine Readable Travel
    Documents (MRTDs / passports).  Arabic text is mapped strictly to
    uppercase ASCII ``A``–``Z`` with ``X``-prefixed escape sequences, no
    diacritics, no hyphens, and no sun-letter assimilation of the definite
    article ``ال`` (per Doc 9303 § B.5.3).  Teh marbuta (``ة``) maps to
    ``XAH`` at the end of a word or name component and ``XTA`` elsewhere.
    Shadda (``ّ``) doubles the preceding transliterated sequence, except on
    a second consecutive ``ل`` (such as ``اللّه`` → ``ALLH``).

``"simple"``
    A readable mixed-case ASCII form intended for admin columns and UI
    labels.  It uses plain Latin digraphs (``kh``, ``sh``, ``th``, ``dh``,
    ``gh``) without ``X``-escapes or diacritics, inserts ``a``/``u``/``i``
    when fatha/damma/kasra are explicitly written (without guessing unwritten
    vowels), renders hamza as an apostrophe ``'`` only inside a word,
    hyphenates the definite article ``al-`` with assimilation before the 14
    Arabic sun letters (capitalized at the start of a line and lowercase
    mid-line, e.g. ``عبد الرحمن`` → ``Abd ar-Rhmn``), and handles ``الله``
    → ``Allah``.

In both schemes, Arabic presentation forms (``U+FB50``–``U+FDFF`` and
``U+FE70``–``U+FEFC``, including the Allah ligature ``U+FDF2`` and lam-alef
ligatures ``U+FEF5``–``U+FEFC``) are folded to their base Arabic letters
before transliteration; tanween, sukun, superscript alef, and tatweel are
removed; Arabic-Indic (``٠``–``٩``) and Extended Arabic-Indic (``۰``–``۹``)
digits become ASCII ``0``–``9``; and non-Arabic characters, Latin text,
punctuation, and ASCII digits pass through unchanged.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from django.contrib.admin import ModelAdmin
    from django.core.checks import CheckMessage
    from django.http import HttpRequest

    _Display = str | Callable[[Any], str | bool]
    _ListDisplay = list[_Display] | tuple[_Display, ...]
    _Base = ModelAdmin[Any]
else:
    _Base = object

Scheme = Literal["icao", "simple"]
SCHEMES: tuple[Scheme, ...] = ("icao", "simple")

#: Standard Arabic transliteration table from ICAO Doc 9303 Part 3 (8th ed.,
#: Appendix B, Section B.5.4).  Teh marbuta (``ة``) uses ``XAH`` at the end
#: of a word/component and ``XTA`` elsewhere; shadda (``ّ``) doubles the
#: preceding consonant sequence; tatweel and harakat are omitted.
ICAO_TABLE: MappingProxyType[str, str] = MappingProxyType(
    {
        "\u0621": "XE",  # ء hamza
        "\u0622": "XAA",  # آ alef with madda above
        "\u0623": "XAE",  # أ alef with hamza above
        "\u0624": "U",  # ؤ waw with hamza above
        "\u0625": "I",  # إ alef with hamza below
        "\u0626": "XI",  # ئ yeh with hamza above
        "\u0627": "A",  # ا alef
        "\u0628": "B",  # ب beh
        "\u0629": "XAH",  # ة teh marbuta (word-final; non-final uses XTA)
        "\u062a": "T",  # ت teh
        "\u062b": "XTH",  # ث theh
        "\u062c": "J",  # ج jeem
        "\u062d": "XH",  # ح hah
        "\u062e": "XKH",  # خ khah
        "\u062f": "D",  # د dal
        "\u0630": "XDH",  # ذ thal
        "\u0631": "R",  # ر reh
        "\u0632": "Z",  # ز zain
        "\u0633": "S",  # س seen
        "\u0634": "XSH",  # ش sheen
        "\u0635": "XSS",  # ص sad
        "\u0636": "XDZ",  # ض dad
        "\u0637": "XTT",  # ط tah
        "\u0638": "XZZ",  # ظ zah
        "\u0639": "E",  # ع ain
        "\u063a": "G",  # غ ghain
        "\u0641": "F",  # ف feh
        "\u0642": "Q",  # ق qaf
        "\u0643": "K",  # ك kaf
        "\u0644": "L",  # ل lam
        "\u0645": "M",  # م meem
        "\u0646": "N",  # ن noon
        "\u0647": "H",  # ه heh
        "\u0648": "W",  # و waw
        "\u0649": "XAY",  # ى alef maksura
        "\u064a": "Y",  # ي yeh
        "\u0671": "XXA",  # ٱ alef wasla
        "\u06a4": "V",  # ڤ veh (foreign names)
        "\u06a5": "XF",  # ڥ feh with three dots below (foreign names)
    }
)

_ICAO_TEH_MARBUTA_FINAL = "XAH"
_ICAO_TEH_MARBUTA_NON_FINAL = "XTA"

#: Base letter mapping for the ``"simple"`` readable UI scheme.
_SIMPLE_TABLE: MappingProxyType[str, str] = MappingProxyType(
    {
        "\u0621": "",  # ء hamza (apostrophe medially, omitted at boundaries)
        "\u0622": "a",  # آ alef with madda above
        "\u0623": "a",  # أ alef with hamza above
        "\u0624": "u",  # ؤ waw with hamza above
        "\u0625": "i",  # إ alef with hamza below
        "\u0626": "i",  # ئ yeh with hamza above
        "\u0627": "a",  # ا alef
        "\u0628": "b",  # ب beh
        "\u0629": "a",  # ة teh marbuta (word-final; non-final uses "t")
        "\u062a": "t",  # ت teh
        "\u062b": "th",  # ث theh
        "\u062c": "j",  # ج jeem
        "\u062d": "h",  # ح hah
        "\u062e": "kh",  # خ khah
        "\u062f": "d",  # د dal
        "\u0630": "dh",  # ذ thal
        "\u0631": "r",  # ر reh
        "\u0632": "z",  # ز zain
        "\u0633": "s",  # س seen
        "\u0634": "sh",  # ش sheen
        "\u0635": "s",  # ص sad
        "\u0636": "d",  # ض dad
        "\u0637": "t",  # ط tah
        "\u0638": "z",  # ظ zah
        "\u0639": "a",  # ع ain
        "\u063a": "gh",  # غ ghain
        "\u0641": "f",  # ف feh
        "\u0642": "q",  # ق qaf
        "\u0643": "k",  # ك kaf
        "\u0644": "l",  # ل lam
        "\u0645": "m",  # م meem
        "\u0646": "n",  # ن noon
        "\u0647": "h",  # ه heh
        "\u0648": "w",  # و waw (contextual: "w" or "u")
        "\u0649": "a",  # ى alef maksura
        "\u064a": "y",  # ي yeh (contextual: "y" or "i")
        "\u0671": "a",  # ٱ alef wasla
        "\u06a4": "v",  # ڤ veh
        "\u06a5": "f",  # ڥ feh with three dots below
    }
)

#: Short vowel diacritics rendered when written in ``"simple"`` and removed in ``"icao"``.
_SHORT_VOWELS: MappingProxyType[str, str] = MappingProxyType(
    {
        "\u064e": "a",  # َ fatha
        "\u064f": "u",  # ُ damma
        "\u0650": "i",  # ِ kasra
    }
)

#: The 14 Arabic sun letters (الحروف الشمسية) that assimilate the ``ل`` of ``ال``.
SUN_LETTERS: frozenset[str] = frozenset("تثدذرزسشصضطظلن")

_SHADDA = "\u0651"
_TATWEEL = "\u0640"

#: Combining Arabic marks and tatweel removed in both schemes (shadda and short
#: vowels are handled separately so combining order never affects output).
_IGNORED_MARKS: frozenset[str] = frozenset(
    {
        _TATWEEL,
        "\u064b",  # fathatan
        "\u064c",  # dammatan
        "\u064d",  # kasratan
        "\u0652",  # sukun
        "\u0653",  # maddah above (when not composed by NFC)
        "\u0654",  # hamza above (when not composed by NFC)
        "\u0655",  # hamza below (when not composed by NFC)
        "\u0656",  # subscript alef
        "\u0657",  # inverted damma
        "\u0658",  # mark noon ghunna
        "\u0659",  # zwarakay
        "\u065a",  # vowel sign small v above
        "\u065b",  # vowel sign inverted small v above
        "\u065c",  # vowel sign dot below
        "\u065d",  # reversed damma
        "\u065e",  # fatha with two dots
        "\u065f",  # wavy hamza below
        "\u0670",  # superscript alef (dagger alef)
    }
)

#: Arabic-Indic (٠-٩) and Extended Arabic-Indic / Persian (۰-۹) digits → ASCII 0-9.
_DIGIT_TRANSLATION = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789",
)

#: Arabic Presentation Forms-A (U+FB50–U+FDFF) and -B (U+FE70–U+FEFC).
_PRESENTATION_FORMS_RE = re.compile(r"[\ufb50-\ufdff\ufe70-\ufefc]+")

#: Matches one contiguous run of Arabic letters, tatweel, and Arabic diacritics.
_ARABIC_RUN_RE = re.compile(r"[\u0621-\u063a\u0640-\u065f\u0670\u0671\u06a4\u06a5]+")

#: Vowel-like letters after which ``و`` / ``ي`` act as consonants in ``"simple"``.
_WAW_CONSONANT_NEXT = frozenset("اىيوة")
_YEH_CONSONANT_NEXT = frozenset("اىوة")


def _fold_presentation_forms(text: str) -> str:
    """Fold Arabic presentation forms (U+FB50–U+FDFF, U+FE70–U+FEFC) only."""
    if not _PRESENTATION_FORMS_RE.search(text):
        return text
    return _PRESENTATION_FORMS_RE.sub(
        lambda match: unicodedata.normalize("NFKC", match.group(0)),
        text,
    )


def _parse_arabic_word(word: str) -> list[tuple[str, bool, str]]:
    """Parse an Arabic word into ``(letter, has_shadda, short_vowel)`` tuples.

    Because NFC places short vowels (CCC 27–32) before shadda (CCC 33),
    recording both flags on the base letter handles both typing orders
    (``letter + shadda + fatha`` and ``letter + fatha + shadda``) identically.
    """
    letters: list[list[Any]] = []
    for ch in word:
        if ch == _SHADDA:
            if letters:
                letters[-1][1] = True
        elif ch in _SHORT_VOWELS:
            if letters:
                letters[-1][2] = _SHORT_VOWELS[ch]
        elif ch in _IGNORED_MARKS:
            continue
        else:
            letters.append([ch, False, ""])
    return [(item[0], item[1], item[2]) for item in letters]


def _romanize_word_icao(word: str) -> str:
    letters = _parse_arabic_word(word)
    if not letters:
        return ""
    last_index = len(letters) - 1
    out: list[str] = []
    for idx, (ch, has_shadda, _vowel) in enumerate(letters):
        if ch == "\u0629":
            mapped = _ICAO_TEH_MARBUTA_FINAL if idx == last_index else _ICAO_TEH_MARBUTA_NON_FINAL
        else:
            mapped = ICAO_TABLE.get(ch, ch)
        out.append(mapped)
        if has_shadda and mapped:
            # ICAO Doc 9303 § B.5.5.11 notes the special case of اللّه: avoid
            # tripling L when shadda sits on a second consecutive lam.
            if not (ch == "\u0644" and idx > 0 and letters[idx - 1][0] == "\u0644"):
                out.append(mapped)
    return "".join(out)


def _capitalize_first(text: str) -> str:
    if not text:
        return ""
    return text[0].upper() + text[1:]


def _is_redundant_vowel(
    vowel: str,
    letters: list[tuple[str, bool, str]],
    next_idx: int,
) -> bool:
    """Return True when a written short vowel duplicates the next long vowel."""
    if not vowel or next_idx >= len(letters):
        return False
    next_ch, next_shadda, next_vowel = letters[next_idx]
    next_is_last = next_idx == len(letters) - 1
    next_next_ch = letters[next_idx + 1][0] if next_idx + 1 < len(letters) else ""
    if vowel == "a":
        return next_ch in ("\u0627", "\u0622", "\u0649") or (next_ch == "\u0629" and next_is_last)
    if vowel == "u":
        return (next_ch == "\u0624" and next_is_last) or (
            next_ch == "\u0648"
            and not next_shadda
            and not next_vowel
            and next_next_ch not in _WAW_CONSONANT_NEXT
        )
    if vowel == "i":
        return (next_ch == "\u0626" and next_is_last) or (
            next_ch == "\u064a"
            and not next_shadda
            and not next_vowel
            and next_next_ch not in _YEH_CONSONANT_NEXT
        )
    return False  # pragma: no cover


def _simple_stem(letters: list[tuple[str, bool, str]]) -> str:
    last_index = len(letters) - 1
    out: list[str] = []
    for idx, (ch, has_shadda, vowel) in enumerate(letters):
        is_first = idx == 0
        is_last = idx == last_index
        is_medial = not is_first and not is_last
        prev_ch = letters[idx - 1][0] if idx > 0 else ""
        prev_vowel = letters[idx - 1][2] if idx > 0 else ""
        next_ch = letters[idx + 1][0] if idx < last_index else ""
        trailing_vowel = vowel

        if ch == "\u0621":
            mapped = "'" if is_medial else ""
            if not is_medial:
                trailing_vowel = ""
        elif ch == "\u0623":
            if is_medial:
                mapped = "'"
            else:
                mapped = vowel or "a"
                trailing_vowel = ""
        elif ch == "\u0625":
            if is_medial:
                mapped = "'" if (vowel or next_ch == "\u064a") else "'i"
            else:
                mapped = "i"
                trailing_vowel = ""
        elif ch == "\u0624":
            if is_medial:
                if prev_vowel or vowel or prev_ch in ("\u0627", "\u0648", "\u064a"):
                    mapped = "'"
                else:
                    mapped = "u'"
            else:
                mapped = "u"
                trailing_vowel = ""
        elif ch == "\u0626":
            if is_medial:
                if vowel or prev_vowel == "i" or next_ch == "\u064a":
                    mapped = "'"
                else:
                    mapped = "'i"
            else:
                mapped = "i"
                trailing_vowel = ""
        elif ch in ("\u0627", "\u0622", "\u0671", "\u0649"):
            mapped = "a"
            trailing_vowel = ""
        elif ch == "\u0629":
            mapped = "a" if is_last else "t"
            if is_last:
                trailing_vowel = ""
        elif ch == "\u0639":
            if vowel and not has_shadda:
                mapped = "" if _is_redundant_vowel(vowel, letters, idx + 1) else vowel
                trailing_vowel = ""
            else:
                mapped = "a"
                if vowel:
                    trailing_vowel = ""
        elif ch == "\u0648":
            if has_shadda or vowel or is_first or next_ch in _WAW_CONSONANT_NEXT:
                mapped = "w"
            else:
                mapped = "u"
        elif ch == "\u064a":
            if has_shadda or vowel or is_first or next_ch in _YEH_CONSONANT_NEXT:
                mapped = "y"
            else:
                mapped = "i"
        else:
            mapped = _SIMPLE_TABLE.get(ch, ch)

        out.append(mapped)
        if has_shadda and mapped:
            if not (ch == "\u0644" and idx > 0 and prev_ch == "\u0644"):
                out.append(mapped)
        if trailing_vowel and not _is_redundant_vowel(trailing_vowel, letters, idx + 1):
            out.append(trailing_vowel)
    return "".join(out)


def _romanize_word_simple(word: str, *, is_line_start: bool) -> str:
    letters = _parse_arabic_word(word)
    if not letters:
        return ""
    base = "".join(ch for ch, _, _ in letters)
    if base in ("الله", "ٱلله"):
        return "Allah"
    if len(letters) >= 4 and letters[0][0] in ("ا", "ٱ") and letters[1][0] == "ل":
        third_ch, third_shadda, third_vowel = letters[2]
        if third_ch in SUN_LETTERS:
            article = "a" + _SIMPLE_TABLE[third_ch]
            # Shadda on a sun letter immediately after ال marks assimilation;
            # consume it while preserving any written short vowel.
            stem_letters = (
                [(third_ch, False, third_vowel), *letters[3:]] if third_shadda else letters[2:]
            )
        else:
            article = "al"
            stem_letters = letters[2:]
        if is_line_start:
            article = _capitalize_first(article)
        return f"{article}-{_capitalize_first(_simple_stem(stem_letters))}"
    return _capitalize_first(_simple_stem(letters))


def romanize_arabic(text: str | None, *, scheme: Scheme = "icao") -> str:
    """Transliterate Arabic personal names and text to Latin script.

    Parameters
    ----------
    text:
        Input string or ``None``.  ``None`` and ``""`` return ``""``.
    scheme:
        ``"icao"`` (default) for the ICAO Doc 9303 Part 3 MRZ table
        (uppercase ``A``–``Z`` with ``X``-escapes), or ``"simple"`` for a
        readable mixed-case UI representation with written short vowels,
        medial hamza apostrophes, and ``al-`` / sun-letter assimilation.

    Raises
    ------
    ValueError
        If ``scheme`` is not ``"icao"`` or ``"simple"``.
    """
    if scheme not in SCHEMES:
        raise ValueError(f"Unknown romanization scheme {scheme!r}; expected 'icao' or 'simple'.")
    if not text:
        return ""
    folded = _fold_presentation_forms(text)
    normalized = unicodedata.normalize("NFC", folded).translate(_DIGIT_TRANSLATION)
    if scheme == "icao":
        return _ARABIC_RUN_RE.sub(lambda match: _romanize_word_icao(match.group(0)), normalized)

    parts: list[str] = []
    pos = 0
    has_preceding_word = False
    for match in _ARABIC_RUN_RE.finditer(normalized):
        gap = normalized[pos : match.start()]
        if gap:
            parts.append(gap)
            if "\n" in gap or "\r" in gap:
                tail = gap.rsplit("\n", 1)[-1].rsplit("\r", 1)[-1]
                has_preceding_word = any(ch.isalnum() for ch in tail)
            elif any(ch.isalnum() for ch in gap):
                has_preceding_word = True
        rendered = _romanize_word_simple(match.group(0), is_line_start=not has_preceding_word)
        parts.append(rendered)
        if rendered:
            has_preceding_word = True
        pos = match.end()
    if pos < len(normalized):
        parts.append(normalized[pos:])
    return "".join(parts)


def _make_romanized_method(field_name: str) -> Callable[[Any, Any], str]:
    """Build a real ``ModelAdmin`` display method for ``field_name``."""

    def _method(self: Any, obj: Any) -> str:
        value = getattr(obj, field_name, None)
        return romanize_arabic(
            None if value is None else str(value),
            scheme=self.romanize_scheme,
        )

    _method.__name__ = f"{field_name}_romanized"
    _method.short_description = f"{field_name} (Latin)"  # type: ignore[attr-defined]
    _method.admin_order_field = field_name  # type: ignore[attr-defined]
    _method._is_rtl_romanized_column = True  # type: ignore[attr-defined]
    return _method


class RomanizedNameMixin(_Base):
    """``ModelAdmin`` mixin adding read-only ``'<field> (Latin)'`` columns.

    Set ``romanized_fields`` to a sequence of model field names to expose a
    read-only computed column for each listed field in both the changelist
    (``list_display``) and the change form (``readonly_fields``).  Set
    ``romanize_scheme`` to ``"icao"`` (default) or ``"simple"``.
    """

    romanized_fields: Sequence[str] = ()
    romanize_scheme: Scheme = "icao"

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        fields = getattr(cls, "romanized_fields", ())
        if isinstance(fields, (str, bytes, bytearray)) or not isinstance(fields, Sequence):
            return
        for field_name in fields:
            if not isinstance(field_name, str):
                continue
            attr_name = f"{field_name}_romanized"
            # Attach a real method on the subclass so admin.E108 / admin.E035
            # checks and IDE tools see the attribute, without clobbering any
            # method of the same name already defined by the user.
            if not hasattr(cls, attr_name):
                setattr(cls, attr_name, _make_romanized_method(field_name))

    def _romanized_field_names(self) -> tuple[str, ...]:
        fields = self.romanized_fields
        if isinstance(fields, (str, bytes, bytearray)) or not isinstance(fields, Sequence):
            return ()
        return tuple(name for name in fields if isinstance(name, str))

    def _has_custom_column(self, attr_name: str) -> bool:
        existing = getattr(type(self), attr_name, None)
        return existing is not None and not getattr(existing, "_is_rtl_romanized_column", False)

    def _romanized_column(self, field_name: str) -> Callable[[Any], str]:
        cache: dict[str, Callable[[Any], str]] = self.__dict__.setdefault("_romanized_columns", {})
        column = cache.get(field_name)
        if column is None:

            def _display(obj: Any) -> str:
                value = getattr(obj, field_name, None)
                return romanize_arabic(
                    None if value is None else str(value),
                    scheme=self.romanize_scheme,
                )

            _display.__name__ = f"{field_name}_romanized"
            _display.short_description = f"{field_name} (Latin)"  # type: ignore[attr-defined]
            _display.admin_order_field = field_name  # type: ignore[attr-defined]
            cache[field_name] = _display
            column = _display
        return column

    def get_list_display(self, request: HttpRequest) -> _ListDisplay:
        entries: list[_Display] = list(super().get_list_display(request))
        for field_name in self._romanized_field_names():
            attr_name = f"{field_name}_romanized"
            if attr_name in entries:
                continue
            if self._has_custom_column(attr_name):
                entries.append(attr_name)
                continue
            column = self._romanized_column(field_name)
            if column not in entries:
                entries.append(column)
        return entries

    def get_readonly_fields(  # type: ignore[override]
        self, request: HttpRequest, obj: Any = None
    ) -> tuple[str | Callable[[Any], str], ...]:
        entries: list[str | Callable[[Any], str]] = list(super().get_readonly_fields(request, obj))
        for field_name in self._romanized_field_names():
            attr_name = f"{field_name}_romanized"
            if attr_name in entries:
                continue
            if self._has_custom_column(attr_name):
                entries.append(attr_name)
                continue
            column = self._romanized_column(field_name)
            if column not in entries:
                entries.append(column)
        return tuple(entries)


def check_romanized_admin(model_admin: Any) -> list[CheckMessage]:
    """Validate ``romanized_fields`` and ``romanize_scheme`` on a ``ModelAdmin``."""
    from django.core.checks import Error
    from django.core.exceptions import FieldDoesNotExist
    from django.db import models

    if (
        not isinstance(model_admin, RomanizedNameMixin)
        and not hasattr(model_admin, "romanized_fields")
        and not hasattr(model_admin, "romanize_scheme")
    ):
        return []

    admin_cls = model_admin.__class__
    model = model_admin.model
    issues: list[CheckMessage] = []

    scheme = getattr(model_admin, "romanize_scheme", "icao")
    if not isinstance(scheme, str) or scheme not in SCHEMES:
        issues.append(
            Error(
                f"{admin_cls.__name__}.romanize_scheme must be one of "
                f"{', '.join(repr(s) for s in SCHEMES)}, got {scheme!r}.",
                hint="Set romanize_scheme to 'icao' or 'simple'.",
                obj=admin_cls,
                id="rtl_admin.E002",
            )
        )

    fields = getattr(model_admin, "romanized_fields", ())
    if isinstance(fields, (str, bytes, bytearray)) or not isinstance(fields, Sequence):
        issues.append(
            Error(
                f"{admin_cls.__name__}.romanized_fields must be a sequence of field names.",
                hint=(
                    "Set romanized_fields to a tuple or list of model field names, "
                    "e.g. ('name_ar',)."
                ),
                obj=admin_cls,
                id="rtl_admin.E002",
            )
        )
        return issues

    for field_name in fields:
        if not isinstance(field_name, str):
            issues.append(
                Error(
                    f"{admin_cls.__name__}.romanized_fields contains a non-string entry: "
                    f"{field_name!r}.",
                    hint="List model field names as strings in romanized_fields.",
                    obj=admin_cls,
                    id="rtl_admin.E002",
                )
            )
            continue
        try:
            field = model._meta.get_field(field_name)
        except FieldDoesNotExist:
            issues.append(
                Error(
                    f"{admin_cls.__name__}.romanized_fields refers to unknown field "
                    f"{field_name!r} on model {model._meta.label}.",
                    hint=(
                        f"Remove {field_name!r} from romanized_fields or use a valid "
                        f"field name on {model._meta.label}."
                    ),
                    obj=admin_cls,
                    id="rtl_admin.E002",
                )
            )
            continue
        if not isinstance(field, models.Field):
            issues.append(
                Error(
                    f"{admin_cls.__name__}.romanized_fields refers to non-concrete field "
                    f"{field_name!r} on model {model._meta.label}.",
                    hint="List only concrete model fields in romanized_fields.",
                    obj=admin_cls,
                    id="rtl_admin.E002",
                )
            )
    return issues
