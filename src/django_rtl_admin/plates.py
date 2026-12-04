"""Saudi and Egyptian vehicle registration plate normalization, storage and display.

Admin users store vehicle plates as free text in many spellings — Arabic or
Latin letters, ASCII, Arabic-Indic (``٠–٩``) or Persian (``۰–۹``) digits,
letters before or after digits, with arbitrary spaces, dashes, tatweel
(``هـ``), or copy-pasted Unicode bidi controls — so plain database lookups
miss matches.

This module normalizes plates for Saudi Arabia (``SA``) and Egypt (``EG``)
into a single canonical representation in pure Python with no new runtime
dependencies and no raw SQL:

* ``SA``: 1 to 4 digits and 1 to 3 letters from the official 17-letter Saudi
  plate set and its fixed Arabic-to-Latin mapping (General Department of
  Traffic, Ministry of Interior; documented in *Vehicle registration plates
  of Saudi Arabia*).
* ``EG``: 1 to 4 digits and 1 to 3 letters from the documented 17-letter
  Egyptian plate set (General Traffic Department, Ministry of Interior, 2008
  plate system; documented in *Vehicle registration plates of Egypt*).
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

from django import forms
from django.apps import apps
from django.core.checks import CheckMessage, Error
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.lookups import Contains, IContains, IExact
from django.utils.html import escape, format_html
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext

from .bidi import strip_isolates
from .formatting import transliterate_digits

if TYPE_CHECKING:
    from django.forms import Field as FormField

    _CharField = models.CharField[str, str]
else:
    _CharField = models.CharField

PlateCountry = Literal["SA", "EG"]
PlateStyle = Literal["arabic", "latin", "both"]

#: Supported vehicle plate country codes.
SUPPORTED_COUNTRIES: tuple[PlateCountry, ...] = ("SA", "EG")

#: Supported output styles for ``format_plate``.
SUPPORTED_STYLES: tuple[PlateStyle, ...] = ("arabic", "latin", "both")

#: Official Saudi Arabia 17-letter Arabic-to-Latin plate mapping.
#: Source: General Department of Traffic (Ministry of Interior, Saudi Arabia),
#: documented in "Vehicle registration plates of Saudi Arabia".
SA_ARABIC_TO_LATIN: Mapping[str, str] = MappingProxyType(
    {
        "ا": "A",
        "ب": "B",
        "ح": "J",
        "د": "D",
        "ر": "R",
        "س": "S",
        "ص": "X",
        "ط": "T",
        "ع": "E",
        "ق": "G",
        "ك": "K",
        "ل": "L",
        "م": "Z",
        "ن": "N",
        "ه": "H",
        "و": "U",
        "ى": "V",
    }
)

#: Official Saudi Arabia 17-letter Latin-to-Arabic plate mapping.
SA_LATIN_TO_ARABIC: Mapping[str, str] = MappingProxyType(
    {latin: arabic for arabic, latin in SA_ARABIC_TO_LATIN.items()}
)

#: Documented Egypt 17-letter Arabic-to-Latin plate mapping (2008 system).
#: Source: General Traffic Department (Ministry of Interior, Egypt),
#: documented in "Vehicle registration plates of Egypt".
EG_ARABIC_TO_LATIN: Mapping[str, str] = MappingProxyType(
    {
        "أ": "A",
        "ب": "B",
        "ج": "G",
        "د": "D",
        "ر": "R",
        "س": "S",
        "ص": "C",
        "ط": "T",
        "ع": "E",
        "ف": "F",
        "ق": "K",
        "ل": "L",
        "م": "M",
        "ن": "N",
        "ه": "H",
        "و": "W",
        "ي": "Y",
    }
)

#: Documented Egypt 17-letter Latin-to-Arabic plate mapping.
EG_LATIN_TO_ARABIC: Mapping[str, str] = MappingProxyType(
    {latin: arabic for arabic, latin in EG_ARABIC_TO_LATIN.items()}
)

_ARABIC_TO_LATIN: dict[str, Mapping[str, str]] = {
    "SA": SA_ARABIC_TO_LATIN,
    "EG": EG_ARABIC_TO_LATIN,
}
_LATIN_TO_ARABIC: dict[str, Mapping[str, str]] = {
    "SA": SA_LATIN_TO_ARABIC,
    "EG": EG_LATIN_TO_ARABIC,
}

# Variant spellings of the same Arabic base letter folded before table lookup.
_ARABIC_VARIANTS: dict[str, Mapping[str, str]] = {
    "SA": MappingProxyType(
        {
            "أ": "ا",
            "إ": "ا",
            "آ": "ا",
            "ٱ": "ا",
            "ي": "ى",
            "ی": "ى",
        }
    ),
    "EG": MappingProxyType(
        {
            "ا": "أ",
            "إ": "أ",
            "آ": "أ",
            "ٱ": "أ",
            "ى": "ي",
            "ی": "ي",
        }
    ),
}

_TATWEEL = "\u0640"
_MINUS_SIGN = "\u2212"
_DEFAULT_MAX_LENGTH = 16


@dataclass(frozen=True)
class Plate:
    """Normalized vehicle registration plate.

    Attributes:
        country: Issuing country code (``"SA"`` or ``"EG"``).
        letters: Canonical Arabic letters without separators (1 to 3 characters).
        latin_letters: Official Latin letters corresponding to ``letters``
            (1 to 3 uppercase ASCII characters).
        digits: Canonical ASCII digits without separators (1 to 4 characters).
        display: Canonical Arabic display text with space-separated isolated
            letters followed by the ASCII digits (for example ``"ا ب ح 1234"``).
    """

    country: str
    letters: str
    latin_letters: str
    digits: str
    display: str


class _PlateParseError(ValueError):
    """Internal ``ValueError`` carrying a Django validation error code and params."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        self.raw_message = message
        self.code = code
        self.params = params
        super().__init__(message % params if params else message)

    def as_validation_error(self) -> ValidationError:
        return ValidationError(self.raw_message, code=self.code, params=self.params)


def _(message: str) -> str:
    # Standalone helpers also work before Django's app registry is populated.
    return gettext(message) if apps.apps_ready else message


def _is_whitespace(char: str) -> bool:
    # Python's str.isspace() also includes four C0 information separators.
    return char.isspace() and not "\x1c" <= char <= "\x1f"


def _is_separator(char: str) -> bool:
    return (
        _is_whitespace(char)
        or char in (_TATWEEL, _MINUS_SIGN)
        or unicodedata.category(char) == "Pd"
    )


def _is_arabic_letter(char: str) -> bool:
    return "\u0621" <= char <= "\u064a" or char in ("\u0671", "\u06cc")


def _country_code(country: Any) -> PlateCountry:
    if isinstance(country, str):
        code = country.strip().upper()
        if code == "SA":
            return "SA"
        if code == "EG":
            return "EG"
    raise ValueError(_("The plate country must be SA or EG."))


def _parse_plate(value: Any, country: str) -> Plate:
    code = _country_code(country)
    if not isinstance(value, str):
        raise _PlateParseError(_("Enter a valid vehicle plate number."), code="invalid")

    stripped = transliterate_digits(strip_isolates(value), "latn")
    tokens = [ch for ch in stripped if not _is_separator(ch)]
    if not tokens:
        raise _PlateParseError(_("Enter a valid vehicle plate number."), code="invalid")

    letter_chars: list[str] = []
    digit_chars: list[str] = []
    scripts: set[str] = set()
    last_kind: str | None = None
    transitions = 0

    for ch in tokens:
        if ch.isascii() and ch.isdigit():
            kind = "digit"
            digit_chars.append(ch)
        elif _is_arabic_letter(ch):
            kind = "letter"
            scripts.add("arabic")
            letter_chars.append(ch)
        elif ch.isascii() and ch.isalpha():
            kind = "letter"
            scripts.add("latin")
            letter_chars.append(ch.upper())
        else:
            raise _PlateParseError(
                _("Use only plate letters, digits, spaces or dashes."),
                code="invalid_characters",
            )
        if last_kind is not None and kind != last_kind:
            transitions += 1
            if transitions > 1:
                raise _PlateParseError(
                    _("Letters and digits must form two separate groups."),
                    code="invalid_order",
                )
        last_kind = kind

    if not 1 <= len(letter_chars) <= 3:
        raise _PlateParseError(
            _("A vehicle plate must contain 1 to 3 letters."),
            code="invalid_letters_length",
        )
    if not 1 <= len(digit_chars) <= 4:
        raise _PlateParseError(
            _("A vehicle plate must contain 1 to 4 digits."),
            code="invalid_digits_length",
        )
    if len(scripts) > 1:
        raise _PlateParseError(
            _("Do not mix Arabic and Latin letters in one plate."),
            code="mixed_scripts",
        )

    if "arabic" in scripts:
        variants = _ARABIC_VARIANTS[code]
        to_latin = _ARABIC_TO_LATIN[code]
        arabic_list: list[str] = []
        latin_list: list[str] = []
        for ch in letter_chars:
            canonical = variants.get(ch, ch)
            latin = to_latin.get(canonical)
            if latin is None:
                raise _PlateParseError(
                    _("The plate contains a letter not used on %(country)s plates."),
                    code="invalid_letter",
                    params={"country": code},
                )
            arabic_list.append(canonical)
            latin_list.append(latin)
    else:
        to_arabic = _LATIN_TO_ARABIC[code]
        arabic_list = []
        latin_list = []
        for ch in letter_chars:
            arabic = to_arabic.get(ch)
            if arabic is None:
                raise _PlateParseError(
                    _("The plate contains a letter not used on %(country)s plates."),
                    code="invalid_letter",
                    params={"country": code},
                )
            arabic_list.append(arabic)
            latin_list.append(ch)

    letters = "".join(arabic_list)
    latin_letters = "".join(latin_list)
    digits = "".join(digit_chars)
    display = f"{' '.join(arabic_list)} {digits}"
    return Plate(
        country=code,
        letters=letters,
        latin_letters=latin_letters,
        digits=digits,
        display=display,
    )


def normalize_plate(value: str, *, country: str = "SA") -> Plate:
    """Parse and normalize a Saudi or Egyptian vehicle plate.

    Accepts Arabic or Latin letters from the country's documented 17-letter
    set, ASCII, Arabic-Indic or Persian digits, letters before or after digits,
    and arbitrary whitespace, Unicode dashes, tatweel (``هـ``) or Unicode bidi
    controls. Raises ``ValueError`` with a clear message for invalid
    input or an unsupported country.
    """
    return _parse_plate(value, country)


def format_plate(
    value: str | Plate,
    country: str = "SA",
    style: PlateStyle = "arabic",
) -> str:
    """Format a Saudi or Egyptian vehicle plate as plain text.

    Accepts raw plate text or a ``Plate`` instance, a ``country`` of ``"SA"``
    (default) or ``"EG"``, and a ``style`` of ``"arabic"`` (``"ا ب ح 1234"``),
    ``"latin"`` (``"ABJ 1234"``) or ``"both"`` (``"ا ب ح 1234 / ABJ 1234"``).
    Raises ``ValueError`` if ``value``, ``country`` or ``style`` is invalid.
    """
    code = _country_code(country)
    if style not in SUPPORTED_STYLES:
        raise ValueError(
            f"Unsupported plate style {style!r}; expected 'arabic', 'latin' or 'both'."
        )
    plate = (
        value
        if isinstance(value, Plate) and value.country == code
        else normalize_plate(value.display if isinstance(value, Plate) else value, country=code)
    )
    if style == "arabic":
        return plate.display
    latin = f"{plate.latin_letters} {plate.digits}"
    if style == "latin":
        return latin
    return f"{plate.display} / {latin}"


def _clean_plate(value: str, country: str) -> Plate:
    try:
        return _parse_plate(value, country)
    except _PlateParseError as exc:
        raise exc.as_validation_error() from None


def _normalize_search_fragment(text: str, country: str) -> str:
    """Normalize a full plate or a pure-letter / pure-digit search fragment."""
    try:
        return _parse_plate(text, country).display
    except ValueError:
        pass
    stripped = transliterate_digits(strip_isolates(text), "latn")
    tokens = [ch for ch in stripped if not _is_separator(ch)]
    if not tokens:
        return text
    if all(ch.isascii() and ch.isdigit() for ch in tokens):
        return "".join(tokens)
    if 1 <= len(tokens) <= 3:
        if all(_is_arabic_letter(ch) for ch in tokens):
            variants = _ARABIC_VARIANTS[country]
            to_latin = _ARABIC_TO_LATIN[country]
            folded = [variants.get(ch, ch) for ch in tokens]
            if all(ch in to_latin for ch in folded):
                return " ".join(folded)
        elif all(ch.isascii() and ch.isalpha() for ch in tokens):
            to_arabic = _LATIN_TO_ARABIC[country]
            upper = [ch.upper() for ch in tokens]
            if all(ch in to_arabic for ch in upper):
                return " ".join(to_arabic[ch] for ch in upper)
    return text


class PlateFormField(forms.CharField):
    """Form field that validates and normalizes Saudi or Egyptian plates.

    Cleans any accepted Arabic or Latin spelling into the canonical Arabic
    form (for example ``"ا ب ح 1234"`` for ``SA`` or ``"أ ب ج 123"`` for
    ``EG``). Validation messages are translated through Django's active
    language catalog. HTML ``maxlength`` is omitted so spaced or bidi-wrapped
    pastes are never truncated.
    """

    def __init__(self, *, country: str = "SA", **kwargs: Any) -> None:
        self.country: PlateCountry = _country_code(country)
        super().__init__(**kwargs)
        self.widget.attrs.pop("maxlength", None)

    def widget_attrs(self, widget: forms.Widget) -> dict[str, Any]:
        attrs = super().widget_attrs(widget)
        # maxlength would cut pastes containing spaces, dashes or bidi marks.
        attrs.pop("maxlength", None)
        if "dir" not in widget.attrs:
            attrs["dir"] = "auto"
        if "autocomplete" not in widget.attrs:
            attrs["autocomplete"] = "off"
        return attrs

    def to_python(self, value: Any) -> str | None:
        if value in self.empty_values:
            return self.empty_value
        if not isinstance(value, str):
            raise ValidationError(_("Enter a valid vehicle plate number."), code="invalid")
        if self.strip and all(_is_whitespace(ch) for ch in value):
            return self.empty_value
        return _clean_plate(value, self.country).display


class PlateField(_CharField):
    """``CharField`` subclass storing one canonical vehicle plate form.

    Normalizes Arabic and Latin input, Arabic-Indic and Persian digits,
    group order and separators on save and on lookups so queries in any
    accepted spelling find the same row. System check ``rtl_admin.E006``
    reports any ``country`` other than ``"SA"`` or ``"EG"``.
    """

    def __init__(self, *args: Any, country: str = "SA", **kwargs: Any) -> None:
        kwargs.setdefault("max_length", _DEFAULT_MAX_LENGTH)
        if isinstance(country, str) and country.strip().upper() in SUPPORTED_COUNTRIES:
            self.country: Any = country.strip().upper()
        else:
            self.country = country
        super().__init__(*args, **kwargs)

    def deconstruct(self) -> tuple[str, str, Sequence[Any], dict[str, Any]]:
        name, path, args, kwargs = super().deconstruct()
        if self.country != "SA":
            kwargs["country"] = self.country
        if self.max_length == _DEFAULT_MAX_LENGTH:
            kwargs.pop("max_length", None)
        return name, path, args, kwargs

    def check(self, **kwargs: Any) -> list[CheckMessage]:
        issues = super().check(**kwargs)
        if not isinstance(self.country, str) or self.country not in SUPPORTED_COUNTRIES:
            issues.append(
                Error(
                    f"PlateField country must be 'SA' or 'EG', got {self.country!r}.",
                    hint="Set country='SA' (Saudi Arabia) or country='EG' (Egypt).",
                    obj=self,
                    id="rtl_admin.E006",
                )
            )
        return issues

    def to_python(self, value: Any) -> Any:
        if isinstance(value, Plate):
            return _clean_plate(value.display, self.country).display
        text = super().to_python(value)
        if text is None or text == "":
            return text
        return _clean_plate(text, self.country).display

    def pre_save(self, model_instance: models.Model, add: bool) -> Any:
        value = super().pre_save(model_instance, add)
        if value is None or value == "":
            return value
        raw = value.display if isinstance(value, Plate) else value
        canonical = normalize_plate(raw, country=self.country).display
        setattr(model_instance, self.attname, canonical)
        return canonical

    def get_prep_value(self, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, Plate):
            value = value.display
        text = str(value)
        if not text:
            return ""
        try:
            return normalize_plate(text, country=self.country).display
        except ValueError:
            return text

    def formfield(self, **kwargs: Any) -> FormField | None:
        if self.choices is not None:
            return super().formfield(**kwargs)
        defaults: dict[str, Any] = {
            "form_class": PlateFormField,
            "country": self.country,
        }
        defaults.update(kwargs)
        return super().formfield(**defaults)


class _PlatePatternLookupMixin:
    lhs: Any
    rhs: Any

    def get_prep_lookup(self) -> Any:
        rhs = super().get_prep_lookup()  # type: ignore[misc]
        if isinstance(rhs, str):
            country = getattr(self.lhs.output_field, "country", None)
            if isinstance(country, str) and country in SUPPORTED_COUNTRIES:
                return _normalize_search_fragment(rhs, country)
        return rhs


@PlateField.register_lookup
class _PlateIExact(IExact):
    def get_prep_lookup(self) -> Any:
        rhs = super().get_prep_lookup()
        if isinstance(rhs, Plate):
            rhs = rhs.display
        if isinstance(rhs, str):
            country = getattr(self.lhs.output_field, "country", None)
            if isinstance(country, str) and country in SUPPORTED_COUNTRIES:
                try:
                    return normalize_plate(rhs, country=country).display
                except ValueError:
                    return rhs
        return rhs


@PlateField.register_lookup
class _PlateIContains(_PlatePatternLookupMixin, IContains):
    pass


@PlateField.register_lookup
class _PlateContains(_PlatePatternLookupMixin, Contains):
    pass


def _parse_plate_options(
    options: Any, default_country: PlateCountry
) -> tuple[PlateCountry, PlateStyle] | None:
    country: PlateCountry = default_country
    style: PlateStyle = "arabic"
    if options is None or options == "":
        return country, style
    for raw_token in str(options).split(","):
        token = raw_token.strip()
        if not token:
            continue
        upper = token.upper()
        lower = token.lower()
        if upper == "SA":
            country = "SA"
        elif upper == "EG":
            country = "EG"
        elif lower == "arabic":
            style = "arabic"
        elif lower == "latin":
            style = "latin"
        elif lower == "both":
            style = "both"
        else:
            return None
    return country, style


def _render_plate(value: Any, options: Any = None, *, autoescape: bool = True) -> SafeString:
    """Render a vehicle plate inside a bidi-safe ``<span>`` with ``dir`` and ``lang``."""
    if value is None:
        return mark_safe("")
    if isinstance(value, str) and not value.strip():
        return mark_safe("")

    default_country: PlateCountry = (
        "EG" if isinstance(value, Plate) and value.country == "EG" else "SA"
    )
    parsed_options = _parse_plate_options(options, default_country)
    if parsed_options is not None:
        country, style = parsed_options
        try:
            plate = (
                value
                if isinstance(value, Plate) and value.country == country
                else normalize_plate(
                    value.display if isinstance(value, Plate) else value,
                    country=country,
                )
            )
        except ValueError:
            plate = None
        if plate is not None:
            if style == "arabic":
                return format_html(
                    '<span class="rtl-admin-plate" dir="rtl" lang="ar">{}</span>',
                    plate.display,
                )
            latin = f"{plate.latin_letters} {plate.digits}"
            if style == "latin":
                return format_html(
                    '<span class="rtl-admin-plate" dir="ltr" lang="en">{}</span>',
                    latin,
                )
            return format_html(
                '<span class="rtl-admin-plate" dir="rtl" lang="ar">'
                '<span dir="rtl" lang="ar">{}</span> / <span dir="ltr" lang="en">{}</span>'
                "</span>",
                plate.display,
                latin,
            )

    raw = strip_isolates(str(value))
    body = escape(raw) if autoescape else raw
    return mark_safe(f'<span class="rtl-admin-plate" dir="auto">{body}</span>')
