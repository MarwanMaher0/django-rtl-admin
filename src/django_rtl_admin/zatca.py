"""ZATCA (Fatoora) phase 1 QR payloads for simplified tax invoices.

Saudi shops must print a QR code on simplified tax invoices. In the first
(generation) phase of ZATCA's e-invoicing programme the QR code holds a
Base64 string built from five tag-length-value (TLV) records, as documented
in ZATCA's "E-Invoicing Detailed Guidelines" and its QR-code guide:

* tag 1: seller name, as registered with ZATCA (Arabic is fine);
* tag 2: the seller's VAT registration number, 15 digits starting and
  ending with ``3`` (XML implementation standard, BR-KSA-40 / BR-KSA-44);
* tag 3: the invoice timestamp in ISO 8601;
* tag 4: the invoice total including VAT;
* tag 5: the VAT total.

Each record is one tag byte, one length byte and the value in UTF-8. The
length counts *bytes*, not characters, so an Arabic letter counts as two.
A single length byte means no value may exceed 255 UTF-8 bytes.

This module only builds and reads the payload text. It does not render QR
images and adds no dependency: pass the Base64 string returned by
:func:`encode_zatca_qr` to any QR library, for example ``qrcode``
(``qrcode.make(payload)``) or ``segno`` (``segno.make(payload).save(...)``),
or to a JavaScript QR renderer in the print template. Phase 2 (integration)
adds cryptographic tags 6-9 and reporting to ZATCA; neither is implemented
here, and a phase 1 QR alone does not make an invoice compliant.

Amounts are handled with :class:`~decimal.Decimal`, quantized to two
decimals with ``ROUND_HALF_UP`` and written with ASCII digits.
:func:`check_vat_consistency` compares the VAT total with the VAT share of
a VAT-inclusive total, ``total * rate / (1 + rate)``, and accepts a
difference of up to one halala (``0.01``): both amounts are rounded to whole
halalas, and rounding VAT line by line can differ from rounding the invoice
total once by that much.
"""

from __future__ import annotations

import base64
import binascii
import datetime
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Protocol, cast

from django.apps import apps
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext

from .bidi import strip_isolates
from .formatting import transliterate_digits
from .truncate import _lookup

if TYPE_CHECKING:
    from django.utils.functional import _StrOrPromise

__all__ = [
    "SaudiVatNumberValidator",
    "ZatcaQR",
    "check_vat_consistency",
    "decode_zatca_qr",
    "encode_zatca_qr",
    "zatca_payload_display",
]

#: An amount accepted by the encoder and the consistency check.
Amount = Decimal | str | int | float

_CENT = Decimal("0.01")
_MAX_VALUE_BYTES = 255

_FIELD_NAMES = ("seller_name", "vat_number", "timestamp", "total", "vat")
_TAG_FOR_FIELD = {name: tag for tag, name in enumerate(_FIELD_NAMES, start=1)}
_FIELD_FOR_TAG = {tag: name for name, tag in _TAG_FOR_FIELD.items()}


def _(message: str) -> str:
    # The standalone helpers also work before Django's app registry is populated.
    return gettext(message) if apps.apps_ready else message


def _invalid_characters() -> str:
    return _("Use only digits and spaces in a Saudi VAT number.")


def _is_whitespace(char: str) -> bool:
    # Python's isspace() also includes four C0 information separators.
    return char.isspace() and not "\x1c" <= char <= "\x1f"


def _clean_vat_number(value: str) -> str:
    """Compact ASCII digits of a Saudi VAT number, or ``ValidationError``.

    Arabic-Indic (and Persian) digits, whitespace and bidi controls are
    accepted; the documented format is 15 digits, first and last both ``3``.
    """
    compact = ""
    if isinstance(value, str):
        text = transliterate_digits(strip_isolates(value), "latn")
        compact = "".join(ch for ch in text if not _is_whitespace(ch))
    if not (compact.isascii() and compact.isdigit()):
        raise ValidationError(_invalid_characters(), code="invalid_characters")
    if len(compact) != 15:
        raise ValidationError(
            _("A Saudi VAT number must contain %(length)s digits."),
            code="invalid_length",
            params={"length": 15},
        )
    if not compact.startswith("3"):
        raise ValidationError(_("A Saudi VAT number must start with 3."), code="invalid_prefix")
    if not compact.endswith("3"):
        raise ValidationError(_("A Saudi VAT number must end with 3."), code="invalid_suffix")
    return compact


@deconstructible
class SaudiVatNumberValidator:
    """Validate the documented Saudi VAT registration number format.

    15 digits whose first and last digit are both ``3`` (ZATCA Electronic
    Invoice XML Implementation Standard, BR-KSA-40 and BR-KSA-44). Input may
    use Arabic-Indic digits, spaces and bidi controls; they are normalized
    before the check. This is a format check, not proof of registration.
    Migration-serializable; it does not rewrite a model field's value.
    """

    def __call__(self, value: str) -> None:
        _clean_vat_number(value)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SaudiVatNumberValidator)

    def __hash__(self) -> int:
        return hash(SaudiVatNumberValidator)


def _amount(value: Amount) -> Decimal:
    """A finite amount quantized to two decimals, ``ROUND_HALF_UP``."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float, str)):
        raise ValueError("amounts must be Decimal, int, float or numeric strings")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError(f"invalid amount: {value!r}") from None
    if not number.is_finite():
        raise ValueError("amounts must be finite")
    try:
        rounded = number.quantize(_CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ValueError(f"amount does not fit two decimals: {value!r}") from None
    # Never write "-0.00" for a negative amount that rounds to zero.
    return abs(rounded) if rounded == 0 else rounded


def _timestamp_text(value: datetime.date | str) -> str:
    """ISO 8601 text for a date, a datetime or an already-ISO string.

    Datetimes keep their own offset: an aware datetime is written with its
    UTC offset, a naive one without any. An ISO string is validated and kept
    verbatim, so a trailing ``Z`` survives the round trip.
    """
    if isinstance(value, datetime.datetime):
        return value.isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, str):
        text = value.strip()
        candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        try:
            # fromisoformat() also accepts date-only strings.
            datetime.datetime.fromisoformat(candidate)
        except ValueError:
            raise ValueError(f"timestamp is not ISO 8601: {value!r}") from None
        return text
    raise ValueError("timestamp must be a date, a datetime or an ISO 8601 string")


def encode_zatca_qr(
    *,
    seller_name: str,
    vat_number: str,
    timestamp: datetime.date | str,
    total: Amount,
    vat: Amount,
) -> str:
    """Return the Base64 ZATCA phase 1 TLV payload for a simplified invoice.

    ``seller_name`` is written as given (UTF-8). ``vat_number`` is checked
    against the Saudi format and written as compact ASCII digits; Arabic-Indic
    digits and spaces are accepted. ``timestamp`` accepts a ``date``, a naive
    or aware ``datetime`` (written with ``isoformat()``, keeping its offset)
    or an ISO 8601 string (kept verbatim after validation). ``total`` (with
    VAT) and ``vat`` accept ``Decimal``, ``int``, ``float`` or numeric
    strings and are quantized to two decimals with ``ROUND_HALF_UP``, written
    with ASCII digits. Negative amounts (credit notes) are allowed; the two
    amounts are *not* cross-checked, use :func:`check_vat_consistency` for
    that.

    Raises ``ValueError`` for any invalid input, including a value longer
    than 255 UTF-8 bytes. The result is plain Base64 text: pass it to a QR
    library to render the image; this package renders nothing.
    """
    if not isinstance(seller_name, str) or not seller_name.strip():
        raise ValueError("seller_name must be a non-empty string")
    try:
        vat_text = _clean_vat_number(vat_number)
    except ValidationError as error:
        raise ValueError("; ".join(error.messages)) from None
    values = {
        1: seller_name,
        2: vat_text,
        3: _timestamp_text(timestamp),
        4: format(_amount(total), "f"),
        5: format(_amount(vat), "f"),
    }
    payload = bytearray()
    for tag, text in values.items():
        raw = text.encode("utf-8")
        if len(raw) > _MAX_VALUE_BYTES:
            raise ValueError(f"tag {tag} value exceeds {_MAX_VALUE_BYTES} UTF-8 bytes")
        payload += bytes((tag, len(raw)))
        payload += raw
    return base64.b64encode(bytes(payload)).decode("ascii")


@dataclass(frozen=True)
class ZatcaQR:
    """The five phase 1 fields decoded from a payload, plus any problems.

    Fields are the raw decoded strings, or ``None`` when the tag was absent
    or unreadable. ``total`` and ``vat`` are plain strings exactly as
    encoded (two-decimal text), not ``Decimal`` values; parse them with
    ``Decimal(decoded.total)`` when arithmetic is needed. ``problems`` lists
    English diagnostics: invalid Base64, truncated records, invalid UTF-8,
    unknown tags (phase 2 tags 6-9 among them), duplicate tags and missing
    required tags (``missing tag 3`` and so on). It is empty for a
    well-formed payload carrying all five tags.
    """

    seller_name: str | None = None
    vat_number: str | None = None
    timestamp: str | None = None
    total: str | None = None
    vat: str | None = None
    problems: list[str] = field(default_factory=list)


def decode_zatca_qr(value: str | bytes) -> ZatcaQR:
    """Decode a Base64 TLV payload without raising.

    Accepts the Base64 text, or the same text as bytes. Surrounding
    whitespace is ignored; the Base64 itself must be strict. Malformed input
    is reported in ``ZatcaQR.problems`` and whatever could be read is still
    returned: parsing stops at the first truncated record, and a value that
    is not valid UTF-8 leaves its field ``None``. The first occurrence of a
    duplicate tag wins. Each of the five required tags that is absent is
    left as ``None`` and reported as ``missing tag N``; invalid Base64 is
    reported on its own, since nothing can be read from it.
    """
    problems: list[str] = []
    try:
        raw = value.strip() if isinstance(value, (str, bytes)) else value
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, TypeError, ValueError):
        return ZatcaQR(problems=["invalid base64"])
    values: dict[str, str] = {}
    position = 0
    while position < len(data):
        if len(data) - position < 2:
            problems.append(f"truncated record at byte {position}: missing tag or length")
            break
        tag, length = data[position], data[position + 1]
        position += 2
        chunk = data[position : position + length]
        if len(chunk) < length:
            problems.append(
                f"truncated record for tag {tag}: declared {length} bytes, found {len(chunk)}"
            )
            break
        position += length
        try:
            text = chunk.decode("utf-8")
        except UnicodeDecodeError:
            problems.append(f"invalid UTF-8 in tag {tag}")
            continue
        name = _FIELD_FOR_TAG.get(tag)
        if name is None:
            problems.append(f"unknown tag {tag}")
        elif name in values:
            problems.append(f"duplicate tag {tag}")
        else:
            values[name] = text
    problems.extend(
        f"missing tag {tag}" for name, tag in _TAG_FOR_FIELD.items() if name not in values
    )
    return ZatcaQR(**values, problems=problems)


def check_vat_consistency(
    total: Amount, vat: Amount, rate: Decimal | str | int | float = Decimal("0.15")
) -> bool:
    """True when ``vat`` matches the VAT share of a VAT-inclusive ``total``.

    The expected VAT is ``total * rate / (1 + rate)``, with both amounts
    quantized to two decimals (``ROUND_HALF_UP``) first and the expectation
    rounded the same way. Because line-by-line VAT rounding can differ from
    rounding the invoice once, a difference of up to one halala (``0.01``)
    is accepted. ``rate`` defaults to the Saudi standard rate of 15% and
    must be a finite, non-negative number. Invalid amounts or rates raise
    ``ValueError``. This is an arithmetic sanity check, not a tax ruling.
    """
    total_amount = _amount(total)
    vat_amount = _amount(vat)
    try:
        rate_value = rate if isinstance(rate, Decimal) else Decimal(str(rate).strip())
    except InvalidOperation:
        raise ValueError(f"invalid rate: {rate!r}") from None
    if not rate_value.is_finite() or rate_value < 0:
        raise ValueError("rate must be finite and non-negative")
    expected = (total_amount * rate_value / (1 + rate_value)).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    return abs(vat_amount - expected) <= _CENT


def _payload_fields(source: Any) -> dict[str, Any]:
    """Read the five payload fields from a mapping or an object."""
    if isinstance(source, Mapping):
        return {name: source.get(name) for name in _FIELD_NAMES}
    return {name: _lookup(source, name) for name in _FIELD_NAMES}


class _ZatcaPayloadDisplay(Protocol):
    """A ``list_display`` callable, with the attributes the admin reads."""

    __name__: str
    short_description: _StrOrPromise
    admin_order_field: str | None

    def __call__(self, obj: Any) -> str | None: ...


def zatca_payload_display(**field_map: str) -> _ZatcaPayloadDisplay:
    """Return a ``ModelAdmin`` display callable for the ZATCA QR payload.

    ::

        class InvoiceAdmin(admin.ModelAdmin):
            list_display = (
                zatca_payload_display(
                    seller_name="seller",
                    vat_number="vat_id",
                    timestamp="issued_at",
                    total="total",
                    vat="vat_amount",
                ),
            )

    Each keyword names one of the five payload fields (``seller_name``,
    ``vat_number``, ``timestamp``, ``total``, ``vat``) and maps it to a model
    field, property or no-argument method; ``__`` relation paths and
    ``choices`` labels work as in ``truncated_display``. Omitted keywords
    default to a field of the same name. The callable works in both
    ``list_display`` and ``readonly_fields``. It returns ``None`` when a
    value is missing or the payload cannot be encoded, so the admin shows
    its ``empty_value_display``. The column is not sortable. Unknown
    keywords raise ``TypeError`` when the admin class is defined.
    """
    unknown = set(field_map) - set(_FIELD_NAMES)
    if unknown:
        raise TypeError(f"unknown ZATCA payload fields: {', '.join(sorted(unknown))}")
    for path in field_map.values():
        if not isinstance(path, str) or not path:
            raise ValueError("field paths must be non-empty strings")
    mapping = {name: field_map.get(name, name) for name in _FIELD_NAMES}

    def display(obj: Any) -> str | None:
        try:
            return encode_zatca_qr(**{name: _lookup(obj, path) for name, path in mapping.items()})
        except (AttributeError, TypeError, ValueError, ValidationError):
            return None

    display.__name__ = "zatca_payload"
    column = cast("_ZatcaPayloadDisplay", display)
    column.short_description = "ZATCA QR payload"
    column.admin_order_field = None
    return column
