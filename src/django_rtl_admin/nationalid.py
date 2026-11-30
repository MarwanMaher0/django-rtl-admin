"""Local structural checks for Saudi, Egyptian and Emirati national identifiers.

These checks do not establish that a number was issued or belongs to its bearer.
SA and AE use Luhn. Egypt's Civil Status Organization identifies digit 14 as a
check digit but does not publish its calculation: only its presence is checked.
See the cited field guide and governorate table in ``docs/api.md#egyptian-id-rules``.
Error messages deliberately do not include the submitted identifier.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Any

from django import forms
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext, pgettext_lazy

from .bidi import isolate, strip_isolates
from .formatting import transliterate_digits

_LENGTHS = {"SA": 10, "EG": 14, "AE": 15}
_COUNTRY_LABELS = {
    "SA": pgettext_lazy("national ID country", "SA"),
    "EG": pgettext_lazy("national ID country", "EG"),
    "AE": pgettext_lazy("national ID country", "AE"),
}
# Civil registration place of birth, not a postal or telephone area code.
# 88 is reserved for Egyptians born outside Egypt.
_EG_GOVERNORATES = frozenset(
    "01 02 03 04 11 12 13 14 15 16 17 18 19 21 22 23 24 25 26 27 28 29 31 32 33 34 35 88".split()
)


@dataclass(frozen=True)
class NationalIDInfo:
    """Encoded metadata only; governorate is the two-digit Egyptian birth-place code."""

    country: str
    kind: str
    birth_date: date | None = None
    gender: str | None = None
    governorate: str | None = None
    birth_year: int | None = None


def _country_code(country: str) -> str:
    code = country.strip().upper() if isinstance(country, str) else ""
    if code not in _LENGTHS:
        raise ValueError("country must be SA, EG or AE.")
    return code


def _digits(value: str) -> str:
    if isinstance(value, str):
        text = transliterate_digits(strip_isolates(value), "latn")
        digits = "".join(
            c for c in text if not c.isspace() and unicodedata.category(c) != "Pd" and c != "\u2212"
        )
        if digits.isascii() and digits.isdigit():
            return digits
    raise ValueError("Use only digits, spaces or dashes in a national ID.")


def normalize_national_id(value: str, *, country: str) -> str:
    """Return nonempty ASCII digits, or raise ValueError. Does not validate structure."""
    _country_code(country)
    return _digits(value)


def _luhn_valid(digits: str) -> bool:
    """Check the entire number, leaving the rightmost (check) digit undoubled."""
    total = 0
    for index, char in enumerate(reversed(digits)):
        n = int(char)
        if index % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _egyptian_info(digits: str) -> NationalIDInfo:
    if digits[0] not in "23":
        raise ValidationError(
            gettext("An Egyptian ID must start with century digit 2 or 3."), code="invalid_century"
        )
    year = (1900 if digits[0] == "2" else 2000) + int(digits[1:3])
    try:
        birth_date = date(year, int(digits[3:5]), int(digits[5:7]))
    except ValueError:
        raise ValidationError(
            gettext("The birth date in the Egyptian ID is not a valid calendar date."),
            code="invalid_birth_date",
        ) from None
    if birth_date > date.today():
        raise ValidationError(
            gettext("The birth date in the Egyptian ID cannot be in the future."),
            code="invalid_birth_date",
        )
    governorate = digits[7:9]
    if governorate not in _EG_GOVERNORATES:
        raise ValidationError(
            gettext("The Egyptian ID contains an unknown governorate code."),
            code="invalid_governorate",
        )
    gender = "male" if int(digits[12]) % 2 else "female"
    return NationalIDInfo("EG", "national", birth_date, gender, governorate, birth_year=year)


def _resolve(
    value: str, country: str, kinds: Collection[str] | None = None
) -> tuple[str, NationalIDInfo]:
    country = _country_code(country)
    try:
        digits = _digits(value)
    except ValueError:
        raise ValidationError(
            gettext("Use only digits, spaces or dashes in a national ID."),
            code="invalid_characters",
        ) from None
    if len(digits) != _LENGTHS[country]:
        raise ValidationError(
            gettext("A national ID for %(country)s must contain %(length)s digits."),
            code="invalid_length",
            params={"country": str(_COUNTRY_LABELS[country]), "length": _LENGTHS[country]},
        )

    if country == "EG":
        info = _egyptian_info(digits)
    elif country == "SA":
        if digits[0] not in "12":
            raise ValidationError(
                gettext("A Saudi ID must start with 1 (citizen) or 2 (resident)."),
                code="invalid_prefix",
            )
        info = NationalIDInfo(country, "citizen" if digits[0] == "1" else "resident")
    else:
        if not digits.startswith("784"):
            raise ValidationError(
                gettext("An Emirates ID must start with 784."), code="invalid_prefix"
            )
        year = int(digits[3:7])
        if not 1 <= year <= date.today().year:
            raise ValidationError(
                gettext("The Emirates ID contains an invalid birth year."),
                code="invalid_birth_year",
            )
        info = NationalIDInfo(country, "national", birth_year=year)

    if country != "EG" and not _luhn_valid(digits):
        raise ValidationError(
            gettext("The national ID check digit is incorrect."), code="invalid_checksum"
        )
    allowed = (kinds,) if isinstance(kinds, str) else kinds
    if allowed is not None and info.kind not in allowed:
        raise ValidationError(
            gettext("This kind of national ID is not allowed."), code="invalid_kind"
        )
    return digits, info


def validate_national_id(value: str, *, country: str, kinds: Collection[str] | None = None) -> None:
    """Raise ValidationError for invalid input, optionally restricting the accepted kinds."""
    _resolve(value, country, kinds)


def parse_national_id(value: str, *, country: str) -> NationalIDInfo:
    """Validate the number and return its metadata without inventing missing date parts."""
    return _resolve(value, country)[1]


@deconstructible
class NationalIDValidator:
    """Migration-serializable model validator. Validation does not rewrite the field."""

    def __init__(self, country: str, kinds: Collection[str] | None = None) -> None:
        self.country = _country_code(country)
        self.kinds = (
            frozenset((kinds,) if isinstance(kinds, str) else kinds) if kinds is not None else None
        )

    def __call__(self, value: str) -> None:
        validate_national_id(value, country=self.country, kinds=self.kinds)

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, NationalIDValidator)
            and self.country == other.country
            and self.kinds == other.kinds
        )

    def __hash__(self) -> int:
        return hash((self.country, self.kinds))


class NationalIDField(forms.CharField):
    """Form field accepting localized ID input and returning validated ASCII digits."""

    def __init__(
        self, country: str, *, kinds: Collection[str] | None = None, **kwargs: Any
    ) -> None:
        self.country = _country_code(country)
        self.kinds = kinds
        super().__init__(**kwargs)

    def widget_attrs(self, widget: forms.Widget) -> dict[str, Any]:
        attrs = super().widget_attrs(widget)
        # max_length applies to the cleaned digits, not the pasted/dashed form.
        attrs.pop("maxlength", None)
        for key, val in (("dir", "ltr"), ("inputmode", "numeric")):
            if key not in widget.attrs:
                attrs[key] = val
        return attrs

    def to_python(self, value: Any) -> str | None:
        text = super().to_python(value)
        if not isinstance(text, str) or text in self.empty_values:
            return text
        return _resolve(text, self.country, self.kinds)[0]


def national_id_display(value: str | None, country: str) -> str:
    """Group a valid ID for display; isolate but do not regroup unrecognized input."""
    if value is None or not str(value).strip():
        return ""
    try:
        d, info = _resolve(value, country)
    except (ValueError, ValidationError):
        return isolate(str(value), direction="ltr")
    if info.country == "AE":
        text = f"{d[:3]}-{d[3:7]}-{d[7:14]}-{d[14]}"
    elif info.country == "EG":
        text = f"{d[0]} {d[1:7]} {d[7:9]} {d[9:13]} {d[13]}"
    else:
        text = f"{d[0]} {d[1:5]} {d[5:9]} {d[9]}"
    return isolate(text, direction="ltr")
