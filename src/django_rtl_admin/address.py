"""Postal addresses for Arab countries: display lines, short addresses, postal codes.

Admin sites in the Arab region store and print postal addresses, and every
country orders the lines differently: Saudi Arabia's National Address puts the
district before the city and postal code, Morocco writes the postal code before
the city like the French convention, and the UAE, Qatar and Bahrain have no
postal-code system at all and address mail to a P.O. Box.

:func:`format_address` turns a mapping of address parts into display lines in
the documented national order of ``SA``, ``AE``, ``EG``, ``JO``, ``KW``, ``QA``,
``BH``, ``OM`` and ``MA``, with a documented generic fallback for any other
country.  Labels are Arabic or English, chosen by the ``language`` argument or
the active Django language, and every line is passed through
:func:`~django_rtl_admin.bidi.isolate_runs` so mixed Arabic/Latin street names
and punctuated numbers keep their order on RTL pages.

:func:`parse_saudi_short_address` accepts the Saudi National Address short
address (four Latin letters followed by four digits, such as ``RRRD2929``) in
lower case, with spaces, bidi controls or Arabic-Indic digits.
:class:`PostalCodeValidator` checks the documented postal-code format of each
supported country.  Everything here is pure Python: no new runtime dependency
and no network lookup.  These are format checks, not deliverability checks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from django import forms
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import get_language

from .bidi import isolate_runs, strip_isolates
from .formatting import transliterate_digits

#: The address parts :func:`format_address` reads from the mapping.  Every
#: part is optional; unknown keys are ignored.
ADDRESS_FIELDS = (
    "name",
    "short_address",
    "building",
    "street",
    "district",
    "city",
    "postal_code",
    "po_box",
)

# Bilingual labels, indexed by the Arabic flag.  The module deliberately does
# not use gettext: it offers exactly two label languages, selected by the
# ``language`` argument or the active language, and ships no new catalogs.
_PO_BOX_LABELS = ("P.O. Box", "ص.ب")
_POSTAL_CODE_LABELS = ("Postal code", "الرمز البريدي")

# One tuple per display line; the parts of a line are joined with a space
# (", " between a P.O. Box and a postal code on the same line).  Empty parts
# are skipped, so a line never keeps a stray separator.
_Line = tuple[str, ...]

#: Documented national line orders.  See ``docs/address.md`` for the rationale
#: of each order and the generic fallback.
_COUNTRY_LINES: dict[str, tuple[_Line, ...]] = {
    # SPL National Address: short address, building + street, district,
    # then city followed by the five-digit postal code.
    "SA": (
        ("name",),
        ("short_address",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("city", "postal_code"),
    ),
    # Emirates Post addresses mail to a P.O. Box; there is no postal code.
    "AE": (
        ("name",),
        ("po_box",),
        ("building", "street"),
        ("district",),
        ("city",),
    ),
    # Egypt Post and Jordan Post: building + street, district, city, code.
    "EG": (
        ("name",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("city", "postal_code"),
    ),
    "JO": (
        ("name",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("city", "postal_code"),
    ),
    # Kuwait: "P.O. Box 5454 Safat 13055" -- the code precedes the city.
    "KW": (
        ("name",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("postal_code", "city"),
    ),
    # Qatar Post and Bahrain Post deliver to P.O. Boxes; no postal codes.
    "QA": (
        ("name",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("city",),
    ),
    "BH": (
        ("name",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("city",),
    ),
    # Oman Post: the three-digit code is labelled and written on its own
    # line after the P.O. Box line; the locality follows.  Keeping the two
    # apart avoids a comma glued to the box number, which the bidi algorithm
    # would otherwise pull into an isolate.
    "OM": (
        ("name",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("postal_code",),
        ("city",),
    ),
    # Poste Maroc follows the French convention: code before the city.
    "MA": (
        ("name",),
        ("building", "street"),
        ("district",),
        ("po_box",),
        ("postal_code", "city"),
    ),
}

#: Generic fallback for any country without a documented national order:
#: recipient, building + street, district, P.O. Box, then city + postal code.
_GENERIC_LINES: tuple[_Line, ...] = (
    ("name",),
    ("building", "street"),
    ("district",),
    ("po_box",),
    ("city", "postal_code"),
)

#: Documented postal-code formats: exactly this many ASCII digits after
#: Arabic-Indic digits are transliterated and whitespace is removed.
_POSTAL_CODE_LENGTHS = {"SA": 5, "EG": 5, "JO": 5, "KW": 5, "MA": 5, "OM": 3}

#: Countries with no postal-code system: mail is addressed to a P.O. Box.
#: The validator accepts an empty value and rejects a non-empty one.
_NO_POSTAL_CODE = frozenset({"AE", "QA", "BH"})

_SHORT_ADDRESS = re.compile(r"[A-Z]{4}[0-9]{4}")

#: Saudi National Address postal code: five digits, optionally followed by a
#: hyphen and the four-digit additional number (``13337-1234``).
_SA_POSTAL_CODE = re.compile(r"[0-9]{5}(?:-[0-9]{4})?")


def _is_arabic(language: str | None) -> bool:
    """Arabic labels for ``language`` (default: the active language).

    The base subtag decides, so ``ar``, ``ar-eg`` and ``AR_SA`` all select
    Arabic; any other language -- including other RTL languages such as
    Hebrew -- selects English.
    """
    code = (language or get_language() or "en").replace("_", "-").lower()
    return code.split("-", 1)[0] == "ar"


def _message(en: str, ar: str) -> str:
    """The error message in the active language: Arabic under ``ar``, else English."""
    return ar if _is_arabic(None) else en


def _clean_part(value: Any) -> str:
    """One address part as trimmed text; ``None`` becomes the empty string."""
    return "" if value is None else str(value).strip()


def _assemble_line(parts: _Line, values: Mapping[str, str], arabic: bool) -> str:
    """Join the non-empty parts of one line, adding labels where documented."""
    chunks: list[str] = []
    for field in parts:
        text = values[field]
        if not text:
            continue
        if field == "po_box":
            text = f"{_PO_BOX_LABELS[arabic]} {text}"
        elif field == "postal_code" and ("city" not in parts or not values["city"]):
            # A code next to its city is written bare ("Riyadh 12613");
            # a code on its own line carries a label.
            text = f"{_POSTAL_CODE_LABELS[arabic]} {text}"
        chunks.append(text)
    return " ".join(chunks)


def format_address(
    address: Mapping[str, Any], *, country: str, language: str | None = None
) -> list[str]:
    """Return the display lines of ``address`` in the country's national order.

    ``address`` is a mapping with any of the keys ``name``, ``short_address``
    (Saudi Arabia only), ``building``, ``street``, ``district``, ``city``,
    ``postal_code`` and ``po_box``; every part is optional and unknown keys are
    ignored.  Missing parts never leave an empty line or a stray separator.
    ``po_box`` holds the box number only -- the label is added for you.

    ``country`` is a case-insensitive ISO 3166-1 alpha-2 code.  ``SA``, ``AE``,
    ``EG``, ``JO``, ``KW``, ``QA``, ``BH``, ``OM`` and ``MA`` use the documented
    national line orders (see ``docs/address.md``); any other code uses the
    generic fallback: name, building + street, district, P.O. Box, city +
    postal code.

    Labels are Arabic when ``language`` (default: the active Django language)
    has the base subtag ``ar``, English otherwise.  Digits are displayed exactly
    as entered -- Arabic-Indic digits are not rewritten.  Each line is passed
    through :func:`~django_rtl_admin.bidi.isolate_runs` with the label
    language's direction as the base, so embedded Latin runs in Arabic lines
    (and Arabic runs in English lines) keep their reading order.  The lines
    are plain text with Unicode isolates, not HTML; use the ``address_lines``
    template filter or escape them yourself when producing markup.
    """
    if not isinstance(address, Mapping):
        raise TypeError("address must be a mapping of address parts.")
    if not isinstance(country, str):
        raise TypeError("country must be a string.")
    arabic = _is_arabic(language)
    values = {field: _clean_part(address.get(field)) for field in ADDRESS_FIELDS}
    lines: list[str] = []
    for parts in _COUNTRY_LINES.get(country.strip().upper(), _GENERIC_LINES):
        line = _assemble_line(parts, values, arabic)
        if line:
            lines.append(isolate_runs(line, base="rtl" if arabic else "ltr"))
    return lines


@dataclass(frozen=True)
class SaudiShortAddress:
    """A parsed Saudi National Address short address.

    ``normalized`` is the compact uppercase form (``RRRD2929``), ``letters``
    its four Latin letters and ``digits`` its four ASCII digits.
    """

    normalized: str
    letters: str
    digits: str


def parse_saudi_short_address(value: str) -> SaudiShortAddress:
    """Parse a Saudi short address: four Latin letters then four digits.

    Accepts lower case, whitespace anywhere, Unicode ``Bidi_Control``
    characters and Arabic-Indic (or Persian) digits, and normalizes them:
    ``"rrrd ٢٩٢٩"`` becomes ``SaudiShortAddress("RRRD2929", "RRRD", "2929")``.
    Raises :class:`~django.core.exceptions.ValidationError` for an empty
    value, a wrong length or any other character.
    """
    if not isinstance(value, str):
        raise ValidationError(
            _message(
                "Enter a Saudi short address as text.",
                "أدخل العنوان المختصر السعودي كنص.",
            ),
            code="invalid",
        )
    compact = "".join(transliterate_digits(strip_isolates(value), "latn").split()).upper()
    if not compact:
        raise ValidationError(
            _message("Enter a Saudi short address.", "أدخل العنوان المختصر السعودي."),
            code="empty",
        )
    if len(compact) != 8:
        raise ValidationError(
            _message(
                "A Saudi short address must contain 4 letters followed by 4 digits.",
                "يجب أن يتكون العنوان المختصر السعودي من 4 أحرف لاتينية تتبعها 4 أرقام.",
            ),
            code="invalid_length",
        )
    if not _SHORT_ADDRESS.fullmatch(compact):
        raise ValidationError(
            _message(
                "A Saudi short address starts with 4 Latin letters, then 4 digits.",
                "يبدأ العنوان المختصر السعودي بـ4 أحرف لاتينية ثم 4 أرقام.",
            ),
            code="invalid_characters",
        )
    return SaudiShortAddress(normalized=compact, letters=compact[:4], digits=compact[4:])


@deconstructible
class SaudiShortAddressValidator:
    """Migration-serializable validator for the Saudi short address.

    Validation does not rewrite the stored value; use
    :class:`SaudiShortAddressFormField` to normalize form input.
    """

    def __call__(self, value: str) -> None:
        parse_saudi_short_address(value)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SaudiShortAddressValidator)

    def __hash__(self) -> int:
        return hash(type(self))


class SaudiShortAddressFormField(forms.CharField):
    """Form field cleaning any accepted spelling to the compact uppercase form.

    ``"rrrd ٢٩٢٩"`` cleans to ``"RRRD2929"``.  The widget renders with
    ``dir="ltr"`` and no HTML ``maxlength``, so spaced or bidi-wrapped pastes
    are never truncated.
    """

    def widget_attrs(self, widget: forms.Widget) -> dict[str, Any]:
        attrs = super().widget_attrs(widget)
        # maxlength would count the spaces and bidi controls of a paste.
        attrs.pop("maxlength", None)
        for key, val in (("dir", "ltr"), ("autocapitalize", "characters"), ("autocomplete", "off")):
            if key not in widget.attrs:
                attrs[key] = val
        return attrs

    def to_python(self, value: Any) -> str | None:
        text = super().to_python(value)
        if not isinstance(text, str) or text in self.empty_values:
            return text
        return parse_saudi_short_address(text).normalized


@deconstructible
class PostalCodeValidator:
    """Validate the documented postal-code format of one country.

    Supported countries and formats: ``SA``, ``EG``, ``JO``, ``KW`` and ``MA``
    use five digits; ``OM`` uses three.  ``SA`` additionally accepts the
    National Address 5+4 form: five digits, a hyphen and the four-digit
    additional number (``13337-1234``).  ``AE``, ``QA`` and ``BH`` have no
    postal-code system: an empty value is accepted and a non-empty one is
    rejected with an explanatory message.

    Input may use Arabic-Indic (or Persian) digits, whitespace and Unicode
    ``Bidi_Control`` characters; after transliteration and whitespace removal
    exactly the documented number of ASCII digits must remain.  For the
    five- and three-digit countries an empty value is rejected -- let the form
    field's ``required`` flag decide whether a code must be entered.  An
    unsupported country is a configuration error (:class:`ValueError`).
    """

    def __init__(self, country: str) -> None:
        code = country.strip().upper() if isinstance(country, str) else ""
        if code not in _POSTAL_CODE_LENGTHS and code not in _NO_POSTAL_CODE:
            raise ValueError("country must be one of SA, AE, EG, JO, KW, QA, BH, OM or MA.")
        self.country = code

    def __call__(self, value: str) -> None:
        text = transliterate_digits(strip_isolates(str(value or "")), "latn")
        compact = "".join(text.split())
        if self.country in _NO_POSTAL_CODE:
            if compact:
                raise ValidationError(
                    _message(
                        "This country does not use postal codes; leave the field empty.",
                        "لا يستخدم هذا البلد رموزًا بريدية؛ اترك الحقل فارغًا.",
                    ),
                    code="no_postal_code",
                )
            return
        if not compact:
            raise ValidationError(
                _message("Enter a postal code.", "أدخل الرمز البريدي."),
                code="empty",
            )
        if self.country == "SA" and _SA_POSTAL_CODE.fullmatch(compact):
            return
        if not compact.isascii() or not compact.isdigit():
            raise ValidationError(
                _message(
                    "Use only digits in a postal code.",
                    "استخدم الأرقام فقط في الرمز البريدي.",
                ),
                code="invalid_characters",
            )
        length = _POSTAL_CODE_LENGTHS[self.country]
        if len(compact) != length:
            raise ValidationError(
                _message(
                    "The postal code for %(country)s must contain %(length)s digits.",
                    "يجب أن يتكون الرمز البريدي في %(country)s من %(length)s أرقام.",
                ),
                code="invalid_length",
                params={"country": self.country, "length": length},
            )

    def __eq__(self, other: object) -> bool:
        return isinstance(other, PostalCodeValidator) and self.country == other.country

    def __hash__(self) -> int:
        return hash((type(self), self.country))
