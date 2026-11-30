"""Arab-region IBAN normalization, validation, parsing and display formatting.

Admin users across Arab-region banking systems paste or type IBANs with
Arabic-Indic (``٠١٢٣٤٥٦٧٨٩``) or Persian (``۰۱۲۳۴۵۶۷۸۹``) digits, lowercase
Latin letters, spaces, dashes, dots and copy-pasted Unicode bidi controls.

Country coverage follows the public SWIFT ISO 13616 IBAN Registry only:

* ``SA`` -- Saudi Arabia (24 characters)
* ``AE`` -- United Arab Emirates (23 characters)
* ``EG`` -- Egypt (29 characters)
* ``JO`` -- Jordan (30 characters)
* ``KW`` -- Kuwait (30 characters)
* ``BH`` -- Bahrain (22 characters)
* ``QA`` -- Qatar (29 characters)
* ``LB`` -- Lebanon (28 characters)
* ``IQ`` -- Iraq (23 characters)
* ``TN`` -- Tunisia (24 characters)
* ``LY`` -- Libya (25 characters)
* ``MR`` -- Mauritania (27 characters)
* ``SD`` -- Sudan (18 characters)
* ``PS`` -- Palestine (29 characters)

Morocco (``MA``) and Algeria (``DZ``) are intentionally excluded because
neither country has registered an ISO 13616 IBAN format in the public SWIFT
IBAN Registry (domestic accounts use national RIB formats instead).

Structural checks verify the two-letter country prefix, exact country length,
two numeric check digits and the ISO 13616 / ISO 7064 MOD 97-10 remainder; they
do not verify that an account exists at a bank or belongs to its presenter.
Validation error messages name the failed rule and never echo the submitted
IBAN.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from django import forms
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext

from .bidi import isolate, strip_isolates
from .formatting import transliterate_digits

#: Exact IBAN lengths from the public SWIFT ISO 13616 IBAN Registry.
#: ``MA`` (Morocco) and ``DZ`` (Algeria) are omitted because neither is
#: registered in the SWIFT ISO 13616 IBAN Registry.
IBAN_LENGTHS: Mapping[str, int] = MappingProxyType(
    {
        "SA": 24,
        "AE": 23,
        "EG": 29,
        "JO": 30,
        "KW": 30,
        "BH": 22,
        "QA": 29,
        "LB": 28,
        "IQ": 23,
        "TN": 24,
        "LY": 25,
        "MR": 27,
        "SD": 18,
        "PS": 29,
    }
)

#: ISO 3166-1 alpha-2 country codes supported by this module.
SUPPORTED_COUNTRIES: tuple[str, ...] = tuple(IBAN_LENGTHS)

# ISO 13616-1 check digits are computed as 98 - (N mod 97), so valid check
# digits always fall in 02..98; 00, 01 and 99 are never valid even when the
# rearranged integer happens to leave remainder 1 modulo 97.
_INVALID_CHECK_DIGITS = frozenset({"00", "01", "99"})


@dataclass(frozen=True)
class IBANInfo:
    """Parsed components and canonical representations of a validated IBAN."""

    country: str
    check_digits: str
    bban: str
    compact: str
    display: str


def _country_code(country: Any) -> str:
    code = country.strip().upper() if isinstance(country, str) else ""
    if code not in IBAN_LENGTHS:
        raise ValueError(
            f"Unsupported IBAN country {country!r}; expected one of {', '.join(IBAN_LENGTHS)}."
        )
    return code


def _normalize_countries(countries: Collection[str] | str | None) -> frozenset[str] | None:
    if countries is None:
        return None
    raw: Any = (countries,) if isinstance(countries, str) else countries
    if not isinstance(raw, Collection):
        raise ValueError("countries must be a collection of two-letter country codes.")
    normalized = frozenset(_country_code(code) for code in raw)
    if not normalized:
        raise ValueError("countries must not be empty.")
    return normalized


def _group_iban(compact: str) -> str:
    return " ".join(compact[index : index + 4] for index in range(0, len(compact), 4))


def _mod97(compact: str) -> int:
    """Compute the ISO 13616 / ISO 7064 MOD 97-10 remainder for ``compact``."""
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(str(ord(ch) - 55) if "A" <= ch <= "Z" else ch for ch in rearranged)
    return int(numeric) % 97


def normalize_iban(value: str) -> str:
    """Normalize localized or punctuated IBAN text to compact uppercase ASCII.

    Maps Arabic-Indic (``٠١٢٣٤٥٦٧٨٩``) and Persian (``۰۱۲۳۴۵۶۷۸۹``) digits via
    :func:`~django_rtl_admin.formatting.transliterate_digits`, strips Unicode
    ``Bidi_Control`` characters, whitespace, dashes and ASCII dots, uppercases
    ASCII Latin letters, and raises :class:`ValueError` when any other
    character is present or nothing remains. Does not validate country, length
    or check digits.
    """
    if not isinstance(value, str):
        raise ValueError("Use only Latin letters, digits, spaces, dashes or dots in an IBAN.")
    text = transliterate_digits(strip_isolates(value), "latn")
    cleaned = "".join(
        ch
        for ch in text
        if not ch.isspace() and ch != "." and unicodedata.category(ch) != "Pd" and ch != "\u2212"
    )
    if not cleaned or not (cleaned.isascii() and cleaned.isalnum()):
        raise ValueError("Use only Latin letters, digits, spaces, dashes or dots in an IBAN.")
    return cleaned.upper()


def _resolve_iban(
    value: str,
    *,
    countries: Collection[str] | str | None = None,
) -> IBANInfo:
    allowed = _normalize_countries(countries)
    try:
        compact = normalize_iban(value)
    except ValueError:
        raise ValidationError(
            gettext("Use only Latin letters, digits, spaces, dashes or dots in an IBAN."),
            code="invalid_characters",
        ) from None

    country = compact[:2]
    if len(country) < 2 or not country.isalpha() or country not in IBAN_LENGTHS:
        raise ValidationError(
            gettext("The IBAN does not start with a supported two-letter country code."),
            code="invalid_country",
        )

    if allowed is not None and country not in allowed:
        raise ValidationError(
            gettext("IBANs from this country are not allowed."),
            code="disallowed_country",
        )

    expected_length = IBAN_LENGTHS[country]
    if len(compact) != expected_length:
        raise ValidationError(
            gettext("The IBAN length is incorrect; expected %(length)s characters."),
            code="invalid_length",
            params={"length": expected_length},
        )

    check_digits = compact[2:4]
    if not check_digits.isdigit() or check_digits in _INVALID_CHECK_DIGITS or _mod97(compact) != 1:
        raise ValidationError(
            gettext("The IBAN check digits are incorrect."),
            code="invalid_checksum",
        )

    bban = compact[4:]
    return IBANInfo(
        country=country,
        check_digits=check_digits,
        bban=bban,
        compact=compact,
        display=_group_iban(compact),
    )


def validate_iban(
    value: str,
    *,
    countries: Collection[str] | str | None = None,
) -> None:
    """Validate an IBAN, raising :class:`ValidationError` when invalid.

    Pass ``countries`` (for example ``("SA", "AE")``) to restrict accepted
    countries to a subset of the supported SWIFT ISO 13616 registry entries.
    """
    _resolve_iban(value, countries=countries)


def parse_iban(value: str) -> IBANInfo:
    """Validate ``value`` and return its parsed :class:`IBANInfo` components."""
    return _resolve_iban(value)


def _format_iban_text(value: Any) -> Any:
    """Return a 4-character grouped IBAN string, or the original value on failure."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    if not text.strip():
        return ""
    try:
        return parse_iban(text).display
    except ValidationError:
        return value if isinstance(value, str) else text


def format_iban_display(value: Any) -> str:
    """Format a valid IBAN in four-character blocks inside Unicode LTR isolation.

    Wrapping the grouped IBAN in U+2066 (LRI) ... U+2069 (PDI) keeps the country
    prefix and character blocks in left-to-right order inside Arabic prose.
    Unrecognized or invalid inputs are returned as LTR-isolated text without
    regrouping; ``None`` and blank strings return ``""``.
    """
    formatted = _format_iban_text(value)
    if not formatted:
        return ""
    return isolate(str(formatted), direction="ltr")


@deconstructible
class IBANValidator:
    """Migration-serializable model validator. Validation does not rewrite the field."""

    def __init__(self, countries: Collection[str] | str | None = None) -> None:
        self.countries: frozenset[str] | None = _normalize_countries(countries)

    def __call__(self, value: str) -> None:
        validate_iban(value, countries=self.countries)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, IBANValidator) and self.countries == other.countries

    def __hash__(self) -> int:
        return hash((IBANValidator, self.countries))


class IBANField(forms.CharField):
    """Form field accepting localized IBAN input and cleaning to compact uppercase ASCII.

    Renders a text input with ``dir="ltr"`` and ``autocomplete="off"`` and omits
    ``maxlength`` so spaced, dashed or bidi-wrapped IBANs can be pasted freely.
    """

    def __init__(
        self,
        countries: Collection[str] | str | None = None,
        **kwargs: Any,
    ) -> None:
        self.countries: frozenset[str] | None = _normalize_countries(countries)
        super().__init__(**kwargs)

    def widget_attrs(self, widget: forms.Widget) -> dict[str, Any]:
        attrs = super().widget_attrs(widget)
        # max_length applies to the cleaned compact IBAN, not the spaced/dashed input.
        attrs.pop("maxlength", None)
        for key, val in (("dir", "ltr"), ("autocomplete", "off")):
            if key not in widget.attrs:
                attrs[key] = val
        return attrs

    def to_python(self, value: Any) -> str | None:
        text = super().to_python(value)
        if not isinstance(text, str) or text in self.empty_values:
            return text
        return _resolve_iban(text, countries=self.countries).compact
