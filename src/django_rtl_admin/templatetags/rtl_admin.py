"""Template filters and tags: ``{% load rtl_admin %}``."""

from __future__ import annotations

import datetime
import logging
import unicodedata
from collections.abc import Mapping
from collections.abc import Sequence as SequenceABC
from html import unescape
from typing import TYPE_CHECKING, Any, Literal, TypedDict, cast

import django
from django import template
from django.conf import settings
from django.core.exceptions import ValidationError
from django.templatetags.static import static
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.html import conditional_escape, escape, format_html, format_html_join
from django.utils.safestring import SafeData, mark_safe
from django.utils.translation import get_language, get_language_info
from django.utils.translation import gettext as _

from .. import address, filenames, formatting, ibans, ordinals, phones, plates, taxids, words, zatca
from .. import bidi as bidi_module
from .. import calendar as calendar_module
from .. import romanize as romanize_module
from .. import workweek as workweek_module
from ..bilingual import bilingual as pick_bilingual
from ..conf import rtl_settings
from ..nationalid import national_id_display
from ..truncate import truncate_text

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from django.template.context import Context
    from django.utils.functional import Promise
    from django.utils.safestring import SafeString

    from ..truncate import Unit

register = template.Library()

logger = logging.getLogger("django_rtl_admin")


# ---------------------------------------------------------------------------
# Bidirectional text
# ---------------------------------------------------------------------------


@register.filter(name="bidi_isolate", is_safe=True, needs_autoescape=True)
def bidi_isolate(value: Any, direction: str | None = None, autoescape: bool = True) -> SafeString:
    """Wrap the whole value in a Unicode isolate.

    ``{{ book.isbn|bidi_isolate }}`` renders ``978-0-13-468599-1`` the right
    way round even in the middle of an Arabic sentence.  Pass ``"ltr"`` or
    ``"rtl"`` to force the direction: ``{{ value|bidi_isolate:"ltr" }}``.
    """
    return bidi_module.mark_isolated(value, direction, autoescape=autoescape)


@register.filter(name="bidi_runs", is_safe=True, needs_autoescape=True)
def bidi_runs(value: Any, base: str | None = None, autoescape: bool = True) -> SafeString:
    """Isolate only the embedded opposite-direction runs inside the value.

    Use it on prose that mixes scripts, where wrapping the whole string would
    be too blunt: ``{{ note|bidi_runs }}``.
    """
    return bidi_module.mark_isolated_runs(value, base, autoescape=autoescape)


@register.filter(name="bidi_strip", is_safe=True)
def bidi_strip(value: Any) -> str:
    """Remove every Unicode bidirectional control character from the value."""
    return bidi_module.strip_isolates("" if value is None else str(value))


_DEFAULT_FILENAME_LIMITS = object()


@register.filter(name="safe_filename")
def safe_filename(value: Any, limits: object = _DEFAULT_FILENAME_LIMITS) -> str:
    """Clean a filename, optionally limiting code points or ``"code points,bytes"``."""
    if value is None or value == "":
        return ""
    try:
        if limits is _DEFAULT_FILENAME_LIMITS:
            return filenames.safe_filename(str(value))
        if not isinstance(limits, (int, str)):
            return ""
        parts = [part.strip() for part in str(limits).split(",", 1)]
        if not all(part.isdecimal() for part in parts):
            return ""
        max_length = int(parts[0])
        if len(parts) == 1:
            return filenames.safe_filename(str(value), max_length=max_length)
        return filenames.safe_filename(str(value), max_length=max_length, max_bytes=int(parts[1]))
    except ValueError:
        return ""


@register.filter(name="display_filename")
def display_filename(value: Any) -> str:
    """Show an isolated filename stem and its real suffix as autoescaped text."""
    return "" if value is None else filenames.display_filename(str(value))


@register.filter(name="bidi_dir")
def bidi_dir(value: Any, default: str = "ltr") -> str:
    """First-strong direction of the value: ``"rtl"`` or ``"ltr"``.

    Handy for ``dir`` attributes: ``<td dir="{{ value|bidi_dir }}">``.
    """
    return bidi_module.text_direction("" if value is None else str(value), default)


def _truncate(value: Any, arg: Any, unit: Unit, ellipsis: str, autoescape: bool) -> Any:
    """Shared body of ``bidi_truncatechars`` and ``bidi_truncatewords``.

    The text is cut first and escaped afterwards, so a cut can never land
    inside an HTML entity, and only escaped output is marked safe.
    """
    if value is None:
        return ""
    try:
        length = max(int(arg), 0)
    except (TypeError, ValueError):
        return value  # Fail silently, like Django's own truncation filters.
    if isinstance(value, SafeData) or hasattr(value, "__html__"):
        markup = conditional_escape(value)
        if "<" in markup:
            # Real markup: cutting it by characters could split a tag.
            return markup
        # Already-escaped text, for example the output of ``bidi_runs``.
        text = unescape(markup)
        truncated = truncate_text(text, length, unit=unit, ellipsis=ellipsis)
        return markup if truncated == text else mark_safe(escape(truncated))
    truncated = truncate_text(str(value), length, unit=unit, ellipsis=ellipsis)
    return mark_safe(escape(truncated)) if autoescape else truncated


@register.filter(name="bidi_truncatechars", needs_autoescape=True)
def bidi_truncatechars(value: Any, arg: Any, autoescape: bool = True) -> Any:
    """Bidi-safe ``truncatechars``: ``{{ book.title_ar|bidi_truncatechars:30 }}``.

    Counts grapheme clusters, so harakat, lam-alef and emoji sequences are
    never split; closes any isolate the cut leaves open; and wraps the result
    in ``FSI``...``PDI`` so the ellipsis follows the direction of the text.
    The ellipsis counts towards the length.  Values that already fit are not
    changed.
    """
    return _truncate(value, arg, "chars", "\u2026", autoescape)


@register.filter(name="bidi_truncatewords", needs_autoescape=True)
def bidi_truncatewords(value: Any, arg: Any, autoescape: bool = True) -> Any:
    """Bidi-safe ``truncatewords``: ``{{ book.title_ar|bidi_truncatewords:5 }}``.

    Keeps the first words, split on Unicode whitespace, then adds a space and
    an ellipsis as Django's ``truncatewords`` does.  The result is balanced
    and wrapped in ``FSI``...``PDI`` like ``bidi_truncatechars``.
    """
    return _truncate(value, arg, "words", " \u2026", autoescape)


@register.filter(name="bilingual", needs_autoescape=True)
def bilingual_filter(value: Any, arg: Any = None, autoescape: bool = True) -> str:
    """Pick the Arabic or English value for the active language, with fallback.

    Supports three forms:

    - ``{{ obj.title_ar|bilingual:obj.title_en }}`` — Arabic value piped with
      the English fallback as the filter argument.
    - ``{{ pair|bilingual }}`` — a 2-tuple/list ``(value_ar, value_en)``.
    - ``{{ mapping|bilingual }}`` — a mapping ``{"ar": ..., "en": ...}``.

    When ``autoescape`` is on, the chosen value is escaped with
    ``conditional_escape`` (preserving ``SafeString`` values without marking an
    unsafe fallback safe).  When ``autoescape`` is off, the chosen value is
    returned unescaped.
    """
    if arg is None and isinstance(value, Mapping):
        chosen = pick_bilingual(value.get("ar"), value.get("en"))
    elif (
        arg is None
        and isinstance(value, SequenceABC)
        and not isinstance(value, (str, bytes, bytearray))
        and len(value) == 2
    ):
        chosen = pick_bilingual(value[0], value[1])
    else:
        chosen = pick_bilingual(value, arg)
    if autoescape:
        return conditional_escape(chosen)
    return chosen


# ---------------------------------------------------------------------------
# Locale-aware formatting
# ---------------------------------------------------------------------------


@register.filter(name="l10n_number")
def l10n_number(value: Any, decimal_pos: int | str | None = None) -> str:
    """Locale-aware number, in the locale's own numbering system."""
    if value is None or value == "":
        return ""
    try:
        places = None if decimal_pos is None or decimal_pos == "" else int(decimal_pos)
    except (TypeError, ValueError):
        places = None
    try:
        number = formatting._as_decimal(value)
        return formatting.format_number(number, decimal_pos=places)
    except (ArithmeticError, TypeError, ValueError):
        return str(value)


@register.filter(name="l10n_currency")
def l10n_currency(value: Any, currency: str | None = None) -> str:
    """Locale-aware money: ``{{ book.price|l10n_currency:"EGP" }}``."""
    try:
        return formatting.format_currency(value, currency)
    except (ArithmeticError, TypeError, ValueError):
        return str(value)


@register.filter(name="l10n_percent")
def l10n_percent(value: Any) -> str:
    """Locale-aware percentage from a 0..1 ratio."""
    if value is None or value == "":
        return ""
    try:
        number = formatting._as_decimal(value)
        return formatting.format_percent(number)
    except (ArithmeticError, TypeError, ValueError):
        return str(value)


_BINARY_VALUES = {"1", "true", "yes", "binary"}


def _is_binary(value: Any) -> bool:
    """Treat only ``True`` and the documented strings as binary sizes."""
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().lower() in _BINARY_VALUES
    return False


@register.filter(name="l10n_timedelta")
def l10n_timedelta(value: Any, granularity: str = "second") -> str:
    """Locale-aware duration: ``{{ seconds|l10n_timedelta }}``.

    ``value`` is a ``timedelta`` or a number of seconds.  The optional
    argument selects the lowest unit, as in Babel's ``format_timedelta``.
    """
    if value is None or value == "":
        return ""
    if not isinstance(granularity, str) or not granularity:
        granularity = "second"
    try:
        return formatting.format_timedelta(value, granularity=granularity)
    except (ArithmeticError, TypeError, ValueError):
        return str(value)


@register.filter(name="l10n_timesince", expects_localtime=True)
def l10n_timesince(value: datetime.date | datetime.datetime | None) -> str:
    """Locale-aware relative time: ``{{ published_at|l10n_timesince }}``.

    Dates become whole-day differences; datetimes are measured against the
    current time.  Past and future values use the locale's direction wording.
    """
    try:
        if isinstance(value, datetime.datetime):
            now = timezone.now()
            if timezone.is_aware(value):
                if not timezone.is_aware(now):
                    now = timezone.make_aware(now)
            elif timezone.is_aware(now):
                now = timezone.make_naive(now)
            delta = value - now
        elif isinstance(value, datetime.date):
            today = timezone.localdate() if settings.USE_TZ else timezone.now().date()
            delta = value - today
        else:
            return ""
        return formatting.format_timedelta(delta, add_direction=True)
    except (ArithmeticError, TypeError, ValueError):
        return ""


@register.filter(name="l10n_filesize")
def l10n_filesize(value: Any, binary: Any = False) -> str:
    """Locale-aware file size: ``{{ upload.size|l10n_filesize }}``.

    Pass ``"binary"`` for powers of 1024 instead of 1000.
    """
    if value is None or value == "":
        return ""
    try:
        return formatting.format_filesize(value, binary=_is_binary(binary))
    except (ArithmeticError, TypeError, ValueError):
        return str(value)


@register.filter(name="l10n_date")
def l10n_date(value: datetime.date | None, fmt: str = "medium") -> str:
    """Locale-aware date: ``{{ book.published_on|l10n_date:"long" }}``."""
    if not isinstance(value, datetime.date):
        return ""
    try:
        return formatting.format_date(value, fmt)
    except (AttributeError, TypeError, ValueError):
        return ""


_HIJRI_FILTER_FORMATS = {"long", "medium", "short"}


@register.filter(name="hijri_date")
def hijri_date(value: datetime.date | None, fmt: str = "long") -> str:
    """Umm al-Qura Hijri date: ``{{ book.published_on|hijri_date:"medium" }}``.

    The optional argument is ``long``, ``medium`` or ``short``.  Month names
    follow the active language, digits follow the configured numbering system,
    and the Hijri era suffix is included.  Invalid values render as an empty
    string.
    """
    if not isinstance(value, datetime.date):
        return ""
    if fmt not in _HIJRI_FILTER_FORMATS:
        fmt = "long"
    try:
        return formatting.format_hijri_date(
            value, fmt=cast(Literal["long", "medium", "short"], fmt)
        )
    except (AttributeError, TypeError, ValueError):
        return ""


@register.filter(name="l10n_datetime", expects_localtime=True)
def l10n_datetime(value: datetime.datetime | None, fmt: str = "medium") -> str:
    """Locale-aware date and time."""
    if not isinstance(value, datetime.datetime):
        return ""
    try:
        return formatting._format_datetime(value, fmt)
    except (AttributeError, TypeError, ValueError):
        return ""


@register.filter(name="l10n_time", expects_localtime=True)
def l10n_time(value: datetime.time | datetime.datetime | None, fmt: str = "medium") -> str:
    """Locale-aware time of day."""
    if not isinstance(value, (datetime.time, datetime.datetime)):
        return ""
    try:
        return formatting._format_time(value, fmt)
    except (AttributeError, TypeError, ValueError):
        return ""


@register.filter(name="local_digits")
def local_digits(value: Any) -> Any:
    """Rewrite the digits in a ready-made string using the active locale's set."""
    if value is None:
        return ""
    try:
        return formatting.transliterate_digits(str(value), formatting.numbering_system())
    except (TypeError, ValueError):
        return value


# ---------------------------------------------------------------------------
# Business days
# ---------------------------------------------------------------------------


def _language_business_country() -> str:
    """Country for a filter argument that omitted one: the active language's region."""
    language = get_language() or str(getattr(settings, "LANGUAGE_CODE", "") or "")
    parts = [part for part in language.replace("_", "-").split("-") if part]
    if len(parts) >= 2:
        region = parts[-1]
        if len(region) == 2 and region.isalpha():
            return region.upper()
    return workweek_module.FALLBACK_COUNTRY


def _business_day_argument(argument: Any) -> tuple[int, str] | None:
    """Normalize ``"3"``, ``"3,SA"`` or an int to ``(count, country)``; ``None`` if unusable."""
    if isinstance(argument, bool):
        return None
    if isinstance(argument, int):
        return argument, _language_business_country()
    if not isinstance(argument, str):
        return None
    parts = [part.strip() for part in argument.split(",")]
    if not parts or not parts[0] or len(parts) > 2 or (len(parts) == 2 and not parts[1]):
        return None
    try:
        count = int(parts[0])
    except ValueError:
        return None
    country = parts[1] if len(parts) == 2 else _language_business_country()
    return count, country


@register.filter(name="add_business_days")
def add_business_days(value: Any, argument: Any) -> Any:
    """Move a date forward (or backward) by whole business days.

    ``{{ due_on|add_business_days:"3" }}`` adds three business days, skipping
    the country's weekend and the project's holidays; a negative count walks
    backwards.  Pass the country as a second, comma-separated part --
    ``{{ due_on|add_business_days:"3,SA" }}`` -- or leave it out to use the
    region of the active language (``ar-eg`` -> ``EG``), falling back to the
    shared weekend when the language carries no region.  Aware datetimes are
    read in the active time zone and keep their time and offset, so the
    result chains onto the date filters: ``{{ due_on|add_business_days:3|l10n_date }}``.

    Dates and datetimes pass through as dates and datetimes, so the value
    renders with Django's own formatting.  ``None`` and the empty string
    render empty, and any other value -- or an unusable argument -- is
    returned unchanged, like Django's own argument-taking filters.
    """
    if value is None or value == "":
        return ""
    if not isinstance(value, (datetime.date, datetime.datetime)):
        return value
    parsed = _business_day_argument(argument)
    if parsed is None:
        return value
    count, country = parsed
    try:
        return workweek_module.add_business_days(value, count, country=country)
    except (TypeError, ValueError):
        logger.warning("add_business_days(%r, %r, country=%r) failed", value, count, country)
        return value


register.filter("national_id_display", national_id_display)


@register.filter(name="iban_display", is_safe=True, needs_autoescape=True)
def iban_display(value: Any, autoescape: bool = True) -> SafeString:
    """Format an IBAN in 4-character blocks wrapped in LTR isolation.

    ``{{ account.iban|iban_display }}`` formats a valid IBAN as four-character
    space-separated blocks wrapped in ``\\u2066`` (LRI) ... ``\\u2069`` (PDI) so
    the country prefix and blocks stay in left-to-right order inside Arabic text.
    """
    if value is None or value == "":
        return mark_safe("")
    formatted = ibans._format_iban_text(value)
    if not formatted:
        return mark_safe("")
    return bidi_module.mark_isolated(formatted, direction="ltr", autoescape=autoescape)


@register.filter(name="tax_id_display")
def tax_id_display(value: Any, country: str | None = None) -> str:
    """Group a valid tax number in an LTR isolate; escape any unrecognized input."""
    if value is None:
        return ""
    try:
        grouped = taxids._format_display(value, country)
    except (ValueError, ValidationError):
        grouped = None
    # Tax numbers are plain text, even if the caller marked a value as HTML-safe.
    return grouped if grouped is not None else escape(value)


@register.filter(name="zatca_qr", is_safe=True)
def zatca_qr(value: Any) -> SafeString:
    """Base64 ZATCA phase 1 QR payload: ``{{ invoice|zatca_qr }}``.

    Takes a dict or an object with ``seller_name``, ``vat_number``,
    ``timestamp``, ``total`` and ``vat`` fields and returns the payload text
    to feed to a QR library; no image is rendered. The output is pure Base64
    (ASCII, no HTML-special characters), so it is marked safe and needs no
    escaping; the seller name goes into the payload as written. Missing
    fields or invalid values render as an empty string.
    """
    try:
        return mark_safe(zatca.encode_zatca_qr(**zatca._payload_fields(value)))
    except (AttributeError, TypeError, ValueError, ValidationError):
        return mark_safe("")


@register.filter(name="phone_display", is_safe=True, needs_autoescape=True)
def phone_display(
    value: Any, default_region: str | None = None, autoescape: bool = True
) -> SafeString:
    """Format an E.164 phone number grouped by country and wrapped in LTR isolation.

    ``{{ contact.phone|phone_display }}`` formats ``"+966501234567"`` as
    ``"\\u2066+966 50 123 4567\\u2069"`` so the leading ``+`` and digit groups
    read left-to-right inside Arabic text.  An optional region code lets the
    filter normalize local numbers before grouping.
    """
    if value is None or value == "":
        return mark_safe("")
    region = default_region if isinstance(default_region, str) and default_region.strip() else None
    formatted = phones._format_phone_text(value, default_region=region)
    if not formatted:
        return mark_safe("")
    return bidi_module.mark_isolated(formatted, direction="ltr", autoescape=autoescape)


@register.filter(name="plate", is_safe=True, needs_autoescape=True)
def plate(value: Any, options: Any = None, autoescape: bool = True) -> SafeString:
    """Format a Saudi or Egyptian vehicle plate inside a bidi-safe ``<span>``.

    ``{{ vehicle.plate|plate }}`` formats a Saudi plate in Arabic script inside
    a ``<span dir="rtl" lang="ar">`` so letters and digits do not reorder in
    RTL pages. Pass a country (``"SA"`` or ``"EG"``), a style (``"arabic"``,
    ``"latin"`` or ``"both"``), or both separated by a comma — for example
    ``{{ vehicle.plate|plate:"EG" }}``, ``{{ vehicle.plate|plate:"latin" }}``
    or ``{{ vehicle.plate|plate:"SA,both" }}``.

    ``None`` and blank strings render empty. Values that cannot be parsed as a
    valid plate are still wrapped in a bidi-safe ``<span>``, escaped when
    autoescaping is on.
    """
    return plates._render_plate(value, options, autoescape=autoescape)


@register.filter(name="address_lines", is_safe=True, needs_autoescape=True)
def address_lines(value: Any, options: Any, autoescape: bool = True) -> SafeString:
    """Postal address lines joined with ``<br>``, in the country's national order.

    ``{{ customer.address|address_lines:"SA" }}`` formats a mapping of address
    parts with :func:`~django_rtl_admin.address.format_address`.  The argument
    is the country code, optionally followed by a comma and a label language:
    ``{{ customer.address|address_lines:"SA,en" }}``.  Without a language the
    active one decides.  Each line is escaped before the join, so HTML in the
    input stays inert; ``{% autoescape off %}`` disables escaping.  Values that
    are not mappings render empty.
    """
    if not isinstance(value, Mapping):
        return mark_safe("")
    country, _sep, language = str(options or "").partition(",")
    lines = address.format_address(
        value, country=country.strip(), language=language.strip() or None
    )
    return mark_safe("<br>".join(escape(line) if autoescape else line for line in lines))


_ORDINAL_DEFINITENESS = {"def": True, "definite": True, "indef": False, "indefinite": False}


def _ordinal_options(options: Any) -> tuple[Any, bool]:
    """Split an ``ordinal_ar`` argument such as ``"f,indef"`` into its two choices.

    A token that is not a definiteness keyword is taken as the gender and
    left for ``ordinal_words`` to validate.
    """
    gender: Any = "masculine"
    definite = True
    if options is None:
        return gender, definite
    for token in str(options).split(","):
        token = token.strip().lower()
        if token in _ORDINAL_DEFINITENESS:
            definite = _ORDINAL_DEFINITENESS[token]
        elif token:
            gender = token
    return gender, definite


@register.filter(name="ordinal_ar", is_safe=True)
def ordinal_ar(value: Any, options: Any = None) -> Any:
    """Arabic ordinal words: ``{{ floor.number|ordinal_ar }}`` is ``الثالث``.

    The optional argument picks the gender and definiteness, separated by a
    comma and in either order: ``"m"`` or ``"f"`` (also ``"masculine"`` and
    ``"feminine"``) and ``"def"`` or ``"indef"`` (also ``"definite"`` and
    ``"indefinite"``).  ``{{ invoice.number|ordinal_ar:"f" }}`` is ``الثالثة``
    and ``{{ step|ordinal_ar:"f,indef" }}`` is ``ثالثة``.  The default is the
    definite masculine.

    ``None`` and the empty string render empty.  Anything that is not a
    positive integer, and any value given an unknown argument, is returned
    unchanged.
    """
    if value is None or value == "":
        return ""
    gender, definite = _ordinal_options(options)
    try:
        return ordinals.ordinal_words(value, gender=gender, definite=definite)
    except ValueError:
        return value


@register.filter(name="ordinal_short", is_safe=True)
def ordinal_short(value: Any) -> Any:
    """Short ordinal in the active language: ``1st`` in English, ``الـ1`` in Arabic.

    The digits are Latin unless ``LOCALIZE_CHANGELIST_DIGITS`` is on, in which
    case they follow the active locale's numbering system and ``NUMERALS``.
    ``None`` and the empty string render empty; anything that is not a
    positive integer is returned unchanged.
    """
    if value is None or value == "":
        return ""
    try:
        return ordinals.ordinal_short(value)
    except ValueError:
        return value


# ---------------------------------------------------------------------------
# Arabic number and amount wording
# ---------------------------------------------------------------------------


@register.filter(name="arabic_words")
def arabic_words(value: Any, gender: words.Gender = "masculine") -> str:
    """Spell an integer; optionally pass the gender of the counted noun."""
    try:
        if isinstance(value, str):
            parsed = words._decimal(value)
            if not parsed.is_finite() or parsed.copy_abs() >= words._LIMIT:
                return ""
            if parsed != parsed.to_integral_value():
                return ""
            value = int(parsed)
        return words.number_to_arabic_words(value, gender=gender)
    except ValueError:
        return ""


@register.filter(name="amount_in_words")
def amount_in_words(value: Any, currency: str = "SAR") -> str:
    """Spell a monetary amount in Arabic, defaulting to Saudi riyals."""
    try:
        return words.amount_to_arabic_words(value, currency)
    except ValueError:
        return ""


# ---------------------------------------------------------------------------
# Arabic romanization
# ---------------------------------------------------------------------------


@register.filter(name="romanize")
def romanize(value: Any, scheme: str = "icao") -> str:
    """Transliterate Arabic text to Latin: ``{{ person.name_ar|romanize }}``.

    Pass ``"icao"`` (default, ICAO Doc 9303 MRZ table) or ``"simple"``
    (readable mixed-case UI form).  Unknown schemes return the original
    string unchanged.
    """
    if value is None or value == "":
        return ""
    selected = scheme if isinstance(scheme, str) and scheme else "icao"
    text = str(value)
    try:
        return romanize_module.romanize_arabic(text, scheme=cast(romanize_module.Scheme, selected))
    except ValueError:
        return text


# ---------------------------------------------------------------------------
# Direction helpers
# ---------------------------------------------------------------------------


@register.simple_tag(name="rtl_admin_direction")
def rtl_admin_direction() -> str:
    """``"rtl"`` or ``"ltr"`` for the active language."""
    return bidi_module.current_direction()


@register.simple_tag(name="rtl_admin_body_class")
def rtl_admin_body_class() -> str:
    """Body classes that switch the stylesheet's behaviour on and off."""
    classes = ["rtl-admin", f"rtl-admin--{bidi_module.current_direction()}"]
    # Django < 6.0 uses the old floating object-tools layout.
    if django.VERSION < (6, 0):
        classes.append("rtl-admin--pre-6-0")
    # Django < 6.1 uses the old form spacing.
    if django.VERSION < (6, 1):
        classes.append("rtl-admin--pre-6-1")
    if rtl_settings.ISOLATE_TABLE_CELLS:
        classes.append("rtl-admin--isolate-cells")
    if rtl_settings.PLAINTEXT_FORM_FIELDS:
        classes.append("rtl-admin--plaintext-fields")
    return " ".join(classes)


@register.simple_tag(name="rtl_admin_site_name_tag")
def rtl_admin_site_name_tag() -> str:
    """``h1`` or ``div`` -- whichever the running Django's admin CSS expects."""
    return "h1" if django.VERSION < (5, 0) else "div"


def _nonce_attr(context: Context | None) -> str:
    """``nonce="..."`` when the project is using Django's CSP support.

    Django 6.0 puts a ``csp_nonce`` in the template context when the CSP
    context processor is enabled.  Reading the key rather than checking a
    version keeps this a no-op on every other Django.
    """
    nonce = context.get("csp_nonce") if context else None
    if nonce is None:
        return ""
    return format_html(' nonce="{}"', nonce)


@register.filter(name="rtl_admin_accessible_viewport", is_safe=True)
def rtl_admin_accessible_viewport(value: Any) -> str:
    return str(value).replace(
        'content="user-scalable=no, width=device-width, initial-scale=1.0, maximum-scale=1.0"',
        'content="width=device-width, initial-scale=1.0"',
    )


@register.filter(name="rtl_admin_result_object")
def rtl_admin_result_object(results: Sequence[Any], index: int) -> Any:
    return results[index]


@register.filter(name="rtl_admin_action_label")
def rtl_admin_action_label(value: str, obj: Any) -> str:
    html = str(conditional_escape(value))
    if 'class="action-select"' not in html or "aria-label=" in html:
        return value
    label = format_html(_("Select this object for an action - {}"), obj)
    attributes = format_html('class="action-select" aria-label="{}"', label)
    return mark_safe(html.replace('class="action-select"', str(attributes), 1))


#: Keywords that must stay unquoted in ``font-family``: the CSS generic
#: families, plus the two vendor system-font keywords that only work bare.
GENERIC_FONT_FAMILIES = frozenset(
    {
        "serif",
        "sans-serif",
        "monospace",
        "cursive",
        "fantasy",
        "system-ui",
        "ui-serif",
        "ui-sans-serif",
        "ui-monospace",
        "ui-rounded",
        "math",
        "emoji",
        "fangsong",
        "-apple-system",
        "blinkmacsystemfont",
    }
)

# A family name containing any of these could end the <style> element or the
# CSS rule it sits in, so the whole override is skipped.
_UNSAFE_FONT_CHARS = frozenset("<>{};")
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


class _FontStackError(ValueError):
    pass


def _read_css_string(value: str, index: int) -> tuple[str, int]:
    """Decode the CSS string starting at ``value[index]`` (a quote)."""
    quote = value[index]
    index += 1
    chars: list[str] = []
    while index < len(value):
        char = value[index]
        if char == quote:
            return "".join(chars), index + 1
        if char == "\\":
            index += 1
            if index >= len(value):
                break
            end = index
            while end < len(value) and end - index < 6 and value[end] in _HEX_DIGITS:
                end += 1
            if end > index:
                codepoint = int(value[index:end], 16)
                if codepoint == 0 or 0xD800 <= codepoint <= 0xDFFF or codepoint > 0x10FFFF:
                    codepoint = 0xFFFD
                chars.append(chr(codepoint))
                if end < len(value) and value[end] in " \t\n":
                    end += 1
                index = end
                continue
        chars.append(value[index])
        index += 1
    raise _FontStackError("unterminated quoted family name")


def _parse_font_families(value: str) -> list[tuple[str, bool]]:
    """Split a CSS ``font-family`` list into ``(name, was_quoted)`` pairs."""
    families: list[tuple[str, bool]] = []
    index = 0
    while index < len(value):
        if value[index].isspace() or value[index] == ",":
            index += 1
            continue
        if value[index] in "\"'":
            name, index = _read_css_string(value, index)
            while index < len(value) and value[index].isspace():
                index += 1
            if index < len(value) and value[index] != ",":
                raise _FontStackError("unexpected text after a quoted family name")
            families.append((name, True))
            continue
        end = value.find(",", index)
        if end == -1:
            end = len(value)
        raw = value[index:end]
        if any(char in raw for char in "\"'\\"):
            raise _FontStackError("stray quote or backslash in an unquoted family name")
        families.append((" ".join(raw.split()), False))
        index = end
    return families


def _sequence_font_family(item: str) -> tuple[str, bool]:
    """One sequence entry: a pre-quoted CSS string, a keyword, or a raw name."""
    item = item.strip()
    if item[:1] in ('"', "'"):
        try:
            name, end = _read_css_string(item, 0)
        except _FontStackError:
            pass
        else:
            if end == len(item):
                return name, True
    return " ".join(item.split()), False


def _css_font_family(name: str, quoted: bool) -> str:
    if any(char in _UNSAFE_FONT_CHARS or unicodedata.category(char) == "Cc" for char in name):
        raise _FontStackError(f"unsafe character in family name {name!r}")
    if not quoted and name.lower() in GENERIC_FONT_FAMILIES:
        return name
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def css_font_stack(value: Any) -> str:
    """Serialize ``FONT_STACK`` as a CSS ``font-family`` list.

    A string is read as a CSS family list (``'"Noto Naskh Arabic", serif'``);
    each entry of a sequence is one family name, raw or already quoted.
    Family names come out as CSS strings with ``\\`` and ``"`` escaped,
    generic keywords (``serif``, ``system-ui``...) stay bare, and pre-quoted
    names are decoded and re-quoted.  Returns ``""`` -- and logs a warning --
    when the value is malformed or contains a character that could close the
    ``<style>`` element or the CSS rule.
    """
    if not value:
        return ""
    try:
        if isinstance(value, str):
            names = _parse_font_families(value)
        elif isinstance(value, SequenceABC) and all(isinstance(item, str) for item in value):
            names = [_sequence_font_family(item) for item in value]
        else:
            raise _FontStackError("expected a string or a sequence of strings")
        families = [_css_font_family(name, quoted) for name, quoted in names if name]
    except _FontStackError as exc:
        logger.warning(
            "Ignoring RTL_ADMIN['FONT_STACK'] = %r: %s. The shipped font stack is used instead.",
            value,
            exc,
        )
        return ""
    return ", ".join(families)


@register.simple_tag(takes_context=True, name="rtl_admin_styles")
def rtl_admin_styles(context: Context | None = None) -> str:
    """The ``<link>`` (and optional font override) for the admin stylesheet."""
    if not rtl_settings.ENABLE_CSS:
        return ""
    nonce = _nonce_attr(context)
    html = format_html(
        '<link rel="stylesheet" href="{}"{}>',
        static("django_rtl_admin/css/rtl-admin.css"),
        nonce,
    )
    font_stack = css_font_stack(rtl_settings.FONT_STACK)
    if font_stack:
        # <style> is raw text: entities are not decoded there, so the stack is
        # inserted verbatim.  css_font_stack() has rejected "<", ">", "{", "}"
        # and ";", and every family name is a quoted CSS string or a keyword.
        html += format_html(
            "<style{}>:root {{ --rtl-admin-font-stack: {}; }}</style>",
            nonce,
            mark_safe(font_stack),
        )
    return html


@register.simple_tag(takes_context=True, name="rtl_admin_print_styles")
def rtl_admin_print_styles(context: Context | None = None) -> str:
    """The ``<link media="print">`` for the direction-aware print stylesheet."""
    if not rtl_settings.PRINT_STYLES:
        return ""
    return format_html(
        '<link rel="stylesheet" media="print" href="{}"{}>',
        static("django_rtl_admin/css/print.css"),
        _nonce_attr(context),
    )


@register.simple_tag(takes_context=True, name="rtl_admin_scripts")
def rtl_admin_scripts(context: Context | None = None) -> str:
    """Progressive-enhancement script for the language switcher."""
    if not rtl_settings.LANGUAGE_SWITCHER:
        return ""
    return format_html(
        '<script src="{}" defer{}></script>',
        static("django_rtl_admin/js/language_switcher.js"),
        _nonce_attr(context),
    )


@register.simple_tag(takes_context=True, name="rtl_admin_calendar_week")
def rtl_admin_calendar_week(context: Context | None = None) -> str:
    """Deferred script configuring the admin calendar's week start and weekends."""
    config = calendar_module.calendar_week_config()
    weekend_csv = ",".join(str(day) for day in config.weekend_days)
    return format_html(
        '<script id="rtl-admin-calendar-week" src="{}"'
        ' data-first-day-of-week="{}" data-weekend-days="{}" defer{}></script>',
        static("django_rtl_admin/js/calendar-week.js"),
        config.first_day_of_week,
        weekend_csv,
        _nonce_attr(context),
    )


# ---------------------------------------------------------------------------
# Language switcher
# ---------------------------------------------------------------------------


class SwitcherLanguage(TypedDict):
    """One language offered by the switcher."""

    code: str
    label: str | Promise
    bidi: bool
    is_active: bool


def _label_for(code: str, configured_label: str | Promise | None) -> str | Promise:
    try:
        info = get_language_info(code)
    except KeyError:
        return configured_label or code
    style = rtl_settings.LANGUAGE_SWITCHER_LABELS
    native = info.get("name_local") or info.get("name") or code
    translated = configured_label or info.get("name") or code
    if style == "native":
        return native
    if style == "translated":
        return translated
    if str(native) == str(translated):
        return native
    # Isolate the parenthesised half: without it the brackets around a Latin
    # name break out of an Arabic option label and end up on the wrong side.
    return f"{native} {bidi_module.isolate(f'({translated})')}"


def switcher_languages() -> list[SwitcherLanguage]:
    """The ``(code, label, bidi, is_active)`` rows shown by the switcher."""
    configured = rtl_settings.LANGUAGE_SWITCHER_LANGUAGES
    if configured is None:
        configured = getattr(settings, "LANGUAGES", ())
    rows: list[SwitcherLanguage] = []
    active = (get_language() or "").lower()
    label: str | Promise | None
    for entry in configured:
        if isinstance(entry, str):
            code, label = entry, None
        else:
            code, label = entry[0], entry[1]
        rows.append(
            {
                "code": code,
                "label": _label_for(code, label),
                "bidi": bidi_module.is_rtl_language(code),
                "is_active": code.lower() == active,
            }
        )
    return rows


@register.inclusion_tag(
    "django_rtl_admin/language_switcher.html",
    takes_context=True,
    name="rtl_admin_language_switcher",
)
def rtl_admin_language_switcher(context: Context) -> dict[str, Any]:
    """Render the admin language switcher.

    Silently renders nothing when the switcher is turned off, when fewer than
    two languages are configured, or when ``django.conf.urls.i18n`` is not
    routed (there is nowhere to POST to).
    """
    if not rtl_settings.LANGUAGE_SWITCHER:
        return {"enabled": False}
    languages = switcher_languages()
    if len(languages) < 2:
        return {"enabled": False}
    try:
        set_language_url = reverse("set_language")
    except NoReverseMatch:
        return {"enabled": False}
    request = context.get("request")
    return {
        "enabled": True,
        "languages": languages,
        "set_language_url": set_language_url,
        "redirect_to": request.get_full_path() if request is not None else "",
        "csrf_token": context.get("csrf_token", ""),
    }


@register.simple_tag(name="rtl_admin_language_links")
def rtl_admin_language_links() -> list[SwitcherLanguage]:
    """The switcher's languages as plain data, for custom templates."""
    return switcher_languages()


@register.simple_tag(name="rtl_admin_isolated_join")
def rtl_admin_isolated_join(values: Iterable[Any] | None, separator: str = ", ") -> str:
    """Join values, isolating each one -- for list columns in a mixed admin."""
    values = list(values or [])
    if not values:
        return ""
    return mark_safe(
        format_html_join(separator, "{}", ((bidi_module.mark_isolated(v),) for v in values))
    )
