"""Normalize and check the structure of Gulf and Egyptian tax numbers.

* ``SA``: ZATCA VAT registration number, 15 digits, first and last both ``3``
  (Electronic Invoice XML Implementation Standard, BR-KSA-40 and BR-KSA-44).
* ``AE``: FTA VAT TRN, 15 digits, starts with ``1`` and ends with ``03``
  (UAE Electronic Invoicing Guidelines and PINT AE billing rule IBR-132-AE).
* ``BH``: NBR VAT account number, 15 digits and no documented fixed digits
  (NBR VAT FAQ §2.12).
* ``OM``: numeric body of the Oman VATIN, 10 digits with no universally fixed
  digits. The full PINT OM e-invoice VATIN is ``OM`` plus those digits
  (IBR-003-OM, referenced by the Tax Authority's Fawtara FAQ). Enter only the
  digits here. VATINs containing ``X`` cannot be represented by this API.
* ``EG``: ETA tax registration number, 9 digits and no documented fixed
  digits (Egyptian eInvoicing & eReceipt SDK, Main Calculations, rules 1–2).

None of these public format rules identify a check digit for the supported
number or specify an algorithm. Only length and documented fixed digits are
checked; see the sources in ``docs/api.md#tax-numbers``. These checks are not
proof of registration, ownership or current tax status. Errors name the
failed rule without including the number.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Any

from django import forms
from django.apps import apps
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext

from .bidi import isolate, strip_isolates
from .formatting import transliterate_digits


@dataclass(frozen=True)
class _Format:
    length: int
    prefix: str = ""
    suffix: str = ""
    has_check_digit: bool = False


_FORMATS = {
    "SA": _Format(15, prefix="3", suffix="3"),
    "AE": _Format(15, prefix="1", suffix="03"),
    "BH": _Format(15),
    "OM": _Format(10),
    "EG": _Format(9),
}


@dataclass(frozen=True)
class TaxIDInfo:
    """Validated country code, compact ASCII digits and a grouped plain-text display.

    ``has_check_digit`` records whether the authority's public format identifies
    a check digit; ``False`` does not rule out an unpublished internal check.
    """

    country: str
    compact: str
    display: str
    has_check_digit: bool


def _(message: str) -> str:
    # The standalone helpers also work before Django's app registry is populated.
    return gettext(message) if apps.apps_ready else message


def _is_whitespace(char: str) -> bool:
    # Python's isspace() also includes four C0 information separators.
    return char.isspace() and not "\x1c" <= char <= "\x1f"


def _country_code(country: str) -> str:
    code = country.strip().upper() if isinstance(country, str) else ""
    if code not in _FORMATS:
        raise ValueError(_("The tax number country must be SA, AE, BH, OM or EG."))
    return code


def _invalid_characters() -> str:
    return _("Use only digits, spaces, dashes, dots or slashes in a tax number.")


def normalize_tax_id(value: str) -> str:
    """Map Arabic-Indic and Persian digits to ASCII, without checking country rules.

    Discard whitespace, Unicode dashes (including the minus sign), ASCII dots
    and slashes, and Unicode bidi controls. Raise ``ValueError`` for anything
    else, including non-text input or an input with no digits.
    """
    if isinstance(value, str):
        text = transliterate_digits(strip_isolates(value), "latn")
        digits = "".join(
            ch
            for ch in text
            if not _is_whitespace(ch) and ch not in "./\u2212" and unicodedata.category(ch) != "Pd"
        )
        if digits.isascii() and digits.isdigit():
            return digits
    raise ValueError(_invalid_characters())


def _validate_compact(compact: str, country: str) -> None:
    rule = _FORMATS[country]
    if len(compact) != rule.length:
        raise ValidationError(
            _("A tax number for %(country)s must contain %(length)s digits."),
            code="invalid_length",
            params={"country": country, "length": rule.length},
        )
    if not compact.startswith(rule.prefix):
        raise ValidationError(
            _("A tax number for %(country)s must start with %(prefix)s."),
            code="invalid_prefix",
            params={"country": country, "prefix": rule.prefix},
        )
    if not compact.endswith(rule.suffix):
        raise ValidationError(
            _("A tax number for %(country)s must end with %(suffix)s."),
            code="invalid_suffix",
            params={"country": country, "suffix": rule.suffix},
        )


def _clean(value: str, country: str) -> str:
    try:
        compact = normalize_tax_id(value)
    except ValueError as error:
        raise ValidationError(str(error), code="invalid_characters") from None
    _validate_compact(compact, country)
    return compact


def validate_tax_id(value: str, *, country: str) -> None:
    """Validate a tax number or raise ``ValidationError`` for a failed rule.

    ``country`` is a supported ISO alpha-2 code (case-insensitive). An
    unsupported country is a configuration error and raises ``ValueError``.
    """
    _clean(value, _country_code(country))


def _group(compact: str) -> str:
    return " ".join(compact[i : i + 3] for i in range(0, len(compact), 3))


def parse_tax_id(value: str, *, country: str) -> TaxIDInfo:
    """Validate a tax number and return its compact and grouped representations."""
    country = _country_code(country)
    compact = _clean(value, country)
    return TaxIDInfo(country, compact, _group(compact), _FORMATS[country].has_check_digit)


def _format_display(value: str, country: str | None) -> str | None:
    """Group and isolate a number matching an applicable tax-number format."""
    if country is not None:
        return isolate(parse_tax_id(value, country=country).display, direction="ltr")
    compact = normalize_tax_id(value)
    if not any(
        len(compact) == rule.length
        and compact.startswith(rule.prefix)
        and compact.endswith(rule.suffix)
        for rule in _FORMATS.values()
    ):
        return None
    return isolate(_group(compact), direction="ltr")


@deconstructible
class TaxIDValidator:
    """Migration-serializable validator; it does not rewrite a model field's value."""

    def __init__(self, country: str) -> None:
        self.country = _country_code(country)

    def __call__(self, value: str) -> None:
        validate_tax_id(value, country=self.country)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TaxIDValidator) and self.country == other.country

    def __hash__(self) -> int:
        return hash((TaxIDValidator, self.country))


class TaxIDField(forms.CharField):
    """Accept localized tax numbers and clean them to compact ASCII digits.

    The default text widget is LTR with a numeric keyboard and no autocomplete.
    ``max_length``, if supplied, applies to the cleaned value only.
    """

    def __init__(self, country: str, **kwargs: Any) -> None:
        self.country = _country_code(country)
        super().__init__(**kwargs)
        self.widget.attrs.pop("maxlength", None)

    def widget_attrs(self, widget: forms.Widget) -> dict[str, Any]:
        attrs = super().widget_attrs(widget)
        attrs.pop("maxlength", None)
        attrs.update(dir="ltr", autocomplete="off", inputmode="numeric")
        return attrs

    def to_python(self, value: Any) -> str | None:
        if value in self.empty_values:
            return self.empty_value
        if not isinstance(value, str):
            raise ValidationError(_invalid_characters(), code="invalid_characters")
        if self.strip and all(_is_whitespace(ch) for ch in value):
            return self.empty_value
        return _clean(value, self.country)
