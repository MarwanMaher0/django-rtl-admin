"""Locale-aware first-day-of-week and weekend configuration for the admin calendar.

Weekday numbers follow Django's ``FIRST_DAY_OF_WEEK`` setting and JavaScript's
``Date.prototype.getDay()`` / ``CalendarNamespace`` convention::

    0 = Sunday, 1 = Monday, 2 = Tuesday, 3 = Wednesday,
    4 = Thursday, 5 = Friday, 6 = Saturday

When ``RTL_ADMIN["FIRST_DAY_OF_WEEK"]`` is ``None``, :func:`get_first_day_of_week`
consults Django's active locale format modules first (honouring
``FORMAT_MODULE_PATH`` and stock format modules such as ``en``, ``en_GB`` and
``fa``), honours an explicitly overridden ``settings.FIRST_DAY_OF_WEEK``,
supplements locales where Django omits ``FIRST_DAY_OF_WEEK`` (such as ``ar``,
``ar-sa``, ``ar-eg``, ``ar-ae``, ``he`` and ``ur``) from
:data:`LOCALE_WEEK_DEFAULTS`, and falls back to ``settings.FIRST_DAY_OF_WEEK``.

When ``RTL_ADMIN["WEEKEND_DAYS"]`` is ``None``, :func:`get_weekend_days` looks up
the active locale in :data:`LOCALE_WEEK_DEFAULTS` and falls back to
:data:`DEFAULT_WEEKEND_DAYS` (Saturday and Sunday, ``(6, 0)``).

Sources for every row of :data:`LOCALE_WEEK_DEFAULTS` (Unicode CLDR 46+
``common/supplemental/supplementalData.xml`` ``<weekData>``, resolved via
``likelySubtags.xml`` for regionless language tags, together with each country's
official government instrument):

* ``ar`` (``first_day_of_week=6``, ``weekend_days=(5, 6)``): CLDR
  ``likelySubtags.xml`` expands bare ``ar`` to ``ar-Arab-EG`` (territory ``EG``),
  and ``supplementalData.xml`` ``<weekData>`` assigns ``firstDay="sat"``,
  ``weekendStart="fri"``, and ``weekendEnd="sat"`` across ``EG`` and most Arab
  territories (``BH``, ``DZ``, ``EG``, ``IQ``, ``JO``, ``KW``, ``LY``, ``OM``,
  ``QA``, ``SD``, ``SY``); Egyptian Council of Ministers Circular No. 1 of 2006
  unifying the official weekly holiday on Friday and Saturday.
* ``ar-sa`` (``first_day_of_week=0``, ``weekend_days=(5, 6)``): CLDR
  ``supplementalData.xml`` ``<weekData>`` territory ``SA`` (``firstDay="sun"``,
  ``weekendStart="fri"``, ``weekendEnd="sat"``); Saudi Royal Decree No. A/185
  dated 14/8/1434 AH (23 June 2013, effective 29 June 2013), setting the
  official workweek to Sunday--Thursday and the weekend to Friday--Saturday.
* ``ar-eg`` (``first_day_of_week=6``, ``weekend_days=(5, 6)``): CLDR
  ``supplementalData.xml`` ``<weekData>`` territory ``EG`` (``firstDay="sat"``,
  ``weekendStart="fri"``, ``weekendEnd="sat"``); Egyptian Council of Ministers
  Circular No. 1 of 2006 unifying the state weekly holiday on Friday and
  Saturday.
* ``ar-ae`` (``first_day_of_week=1``, ``weekend_days=(6, 0)``): CLDR 46+
  ``supplementalData.xml`` ``<weekData>`` territory ``AE`` (``firstDay="mon"``,
  updated from ``sat`` in CLDR 46, and inheriting territory ``001``
  ``weekendStart="sat"`` / ``weekendEnd="sun"``); UAE Federal Authority for
  Government Human Resources (FAHR) Circular No. 18 of 2021 (effective
  1 January 2022), establishing the Monday--Friday federal workweek and
  Saturday--Sunday official weekend.
* ``fa`` (``first_day_of_week=6``, ``weekend_days=(5,)``): CLDR
  ``likelySubtags.xml`` (``fa`` -> ``fa-Arab-IR``) and ``supplementalData.xml``
  ``<weekData>`` territory ``IR`` (``firstDay="sat"``, ``weekendStart="fri"``,
  ``weekendEnd="fri"``); Constitution of the Islamic Republic of Iran, Article
  17, adopting the Solar Hijri calendar (week starting on Saturday) and naming
  Friday as the official weekly holiday.
* ``he`` (``first_day_of_week=0``, ``weekend_days=(5, 6)``): CLDR
  ``likelySubtags.xml`` (``he`` -> ``he-Hebr-IL``) and ``supplementalData.xml``
  ``<weekData>`` territory ``IL`` (``firstDay="sun"``, ``weekendStart="fri"``,
  ``weekendEnd="sat"``); Israel Hours of Work and Rest Law, 5711-1951 (Section
  7) and the five-day Sunday--Thursday civil-service week.
* ``ur`` (``first_day_of_week=0``, ``weekend_days=(6, 0)``): CLDR
  ``likelySubtags.xml`` (``ur`` -> ``ur-Arab-PK``) and ``supplementalData.xml``
  ``<weekData>`` territory ``PK`` (``firstDay="sun"``, inheriting territory
  ``001`` ``weekendStart="sat"`` / ``weekendEnd="sun"``); Government of Pakistan
  Cabinet Secretariat (Establishment Division) Notification No. 6/1/2007-D-2
  setting the five-day federal workweek with Saturday and Sunday closed.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import TypeGuard

from django.conf import settings
from django.utils import formats
from django.utils.translation import get_language

from .conf import rtl_settings

logger = logging.getLogger("django_rtl_admin")

#: Valid weekday numbers (``0`` = Sunday .. ``6`` = Saturday).
WEEKDAYS: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)

#: Fallback first day of the week (Sunday) when no locale or setting supplies one.
DEFAULT_FIRST_DAY_OF_WEEK: int = 0

#: CLDR territory ``001`` (world) default weekend: Saturday and Sunday.
DEFAULT_WEEKEND_DAYS: tuple[int, ...] = (6, 0)


@dataclass(frozen=True)
class LocaleWeekDefaults:
    """Built-in week start and weekend days for one locale tag."""

    locale: str
    first_day_of_week: int
    weekend_days: tuple[int, ...]


@dataclass(frozen=True)
class CalendarWeekConfig:
    """Resolved first-day-of-week and weekend configuration for the admin calendar."""

    first_day_of_week: int
    weekend_days: tuple[int, ...]


#: Built-in week defaults keyed by lowercase hyphenated locale tag, sourced from
#: Unicode CLDR 46+ ``supplementalData.xml`` (``weekData``, via ``likelySubtags``
#: for regionless language tags) and official government instruments:
#:
#: * ``ar`` -- Saturday start (``6``), Friday--Saturday weekend ``(5, 6)``
#:   (CLDR ``likelySubtags`` ``ar`` -> ``ar-Arab-EG``, ``weekData`` ``EG``;
#:   Egyptian Council of Ministers Circular No. 1 of 2006).
#: * ``ar-sa`` -- Saudi Arabia: Sunday start (``0``), Friday--Saturday weekend
#:   ``(5, 6)`` (CLDR ``weekData`` ``SA``; Saudi Royal Decree No. A/185 of
#:   14/8/1434 AH / 23 June 2013).
#: * ``ar-eg`` -- Egypt: Saturday start (``6``), Friday--Saturday weekend
#:   ``(5, 6)`` (CLDR ``weekData`` ``EG``; Egyptian Council of Ministers
#:   Circular No. 1 of 2006).
#: * ``ar-ae`` -- United Arab Emirates: Monday start (``1``), Saturday--Sunday
#:   weekend ``(6, 0)`` (CLDR 46+ ``weekData`` ``AE`` ``firstDay="mon"`` and
#:   territory ``001`` weekend; UAE FAHR Circular No. 18 of 2021, effective
#:   1 January 2022).
#: * ``fa`` -- Persian (Iran): Saturday start (``6``), Friday weekend ``(5,)``
#:   (CLDR ``likelySubtags`` ``fa`` -> ``fa-Arab-IR``, ``weekData`` ``IR``;
#:   Constitution of the Islamic Republic of Iran, Article 17).
#: * ``he`` -- Hebrew (Israel): Sunday start (``0``), Friday--Saturday weekend
#:   ``(5, 6)`` (CLDR ``likelySubtags`` ``he`` -> ``he-Hebr-IL``, ``weekData``
#:   ``IL``; Israel Hours of Work and Rest Law, 5711-1951, Section 7).
#: * ``ur`` -- Urdu (Pakistan): Sunday start (``0``), Saturday--Sunday weekend
#:   ``(6, 0)`` (CLDR ``likelySubtags`` ``ur`` -> ``ur-Arab-PK``, ``weekData``
#:   ``PK`` and territory ``001`` weekend; Pakistan Cabinet Secretariat,
#:   Establishment Division Notification No. 6/1/2007-D-2).
LOCALE_WEEK_DEFAULTS: dict[str, LocaleWeekDefaults] = {
    "ar": LocaleWeekDefaults("ar", first_day_of_week=6, weekend_days=(5, 6)),
    "ar-sa": LocaleWeekDefaults("ar-sa", first_day_of_week=0, weekend_days=(5, 6)),
    "ar-eg": LocaleWeekDefaults("ar-eg", first_day_of_week=6, weekend_days=(5, 6)),
    "ar-ae": LocaleWeekDefaults("ar-ae", first_day_of_week=1, weekend_days=(6, 0)),
    "fa": LocaleWeekDefaults("fa", first_day_of_week=6, weekend_days=(5,)),
    "he": LocaleWeekDefaults("he", first_day_of_week=0, weekend_days=(5, 6)),
    "ur": LocaleWeekDefaults("ur", first_day_of_week=0, weekend_days=(6, 0)),
}


def is_valid_weekday(value: object) -> TypeGuard[int]:
    """Return ``True`` when ``value`` is an ``int`` (not ``bool``) in ``0..6``."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 6


def is_valid_first_day_of_week(value: object) -> bool:
    """Return ``True`` when ``value`` is ``None`` or a valid weekday integer ``0..6``."""
    return value is None or is_valid_weekday(value)


def _parse_weekend_days(value: object) -> tuple[int, ...] | None:
    """Normalize a configured ``WEEKEND_DAYS`` collection, or ``None`` if invalid."""
    if isinstance(value, (str, bytes, bytearray)):
        return None
    if isinstance(value, AbstractSet):
        days: list[int] = []
        for day in value:
            if not is_valid_weekday(day):
                return None
            days.append(day)
        return tuple(sorted(days))
    if isinstance(value, Sequence):
        seen: dict[int, None] = {}
        for day in value:
            if not is_valid_weekday(day):
                return None
            seen.setdefault(day, None)
        return tuple(seen)
    return None


def is_valid_weekend_days(value: object) -> bool:
    """Return ``True`` when ``value`` is ``None`` or a valid weekday collection."""
    return value is None or _parse_weekend_days(value) is not None


def _active_language(language: str | None) -> str:
    if language:
        return language
    active = get_language()
    if active:
        return active
    configured: object = getattr(settings, "LANGUAGE_CODE", None)
    return configured if isinstance(configured, str) and configured else "en"


def locale_week_defaults(language: str | None = None) -> LocaleWeekDefaults | None:
    """Look up built-in week defaults for ``language`` (or the active language).

    Normalizes underscores and case, matching an exact tag first (such as
    ``ar-sa`` or ``ar-ae``), then ``<language>-<region>`` when a script subtag is
    present (such as ``ar-Arab-EG``), and finally the base language subtag (such
    as ``ar`` or ``fa``).  Returns ``None`` for locales outside
    :data:`LOCALE_WEEK_DEFAULTS`.
    """
    raw = _active_language(language).strip().replace("_", "-").lower()
    direct = LOCALE_WEEK_DEFAULTS.get(raw)
    if direct is not None:
        return direct
    parts = [part for part in raw.split("-") if part]
    if len(parts) >= 3:
        regional = LOCALE_WEEK_DEFAULTS.get(f"{parts[0]}-{parts[-1]}")
        if regional is not None:
            return regional
    if len(parts) >= 2:
        return LOCALE_WEEK_DEFAULTS.get(parts[0])
    return None


def get_first_day_of_week(language: str | None = None) -> int:
    """Resolve the effective first day of the week (``0`` = Sunday .. ``6`` = Saturday).

    Uses ``RTL_ADMIN["FIRST_DAY_OF_WEEK"]`` when set to a valid integer ``0..6``.
    When ``None`` (or invalid, after logging a warning), reads active Django
    locale format modules first, supplements missing Django locale data from
    :data:`LOCALE_WEEK_DEFAULTS`, and falls back to ``settings.FIRST_DAY_OF_WEEK``.
    """
    configured: object = rtl_settings.FIRST_DAY_OF_WEEK
    if configured is not None:
        if is_valid_weekday(configured):
            return configured
        logger.warning(
            "Ignoring RTL_ADMIN['FIRST_DAY_OF_WEEK'] = %r: expected None or an integer 0..6.",
            configured,
        )

    lang = _active_language(language)
    use_i18n = bool(getattr(settings, "USE_I18N", True))
    if use_i18n:
        for module in formats.get_format_modules(lang):
            module_value: object = getattr(module, "FIRST_DAY_OF_WEEK", None)
            if is_valid_weekday(module_value):
                return module_value
        is_overridden = getattr(settings, "is_overridden", None)
        if callable(is_overridden) and is_overridden("FIRST_DAY_OF_WEEK"):
            setting_value: object = getattr(settings, "FIRST_DAY_OF_WEEK", None)
            if is_valid_weekday(setting_value):
                return setting_value
        defaults = locale_week_defaults(lang)
        if defaults is not None:
            return defaults.first_day_of_week

    fallback: object = formats.get_format("FIRST_DAY_OF_WEEK", lang=lang, use_l10n=use_i18n)
    return fallback if is_valid_weekday(fallback) else DEFAULT_FIRST_DAY_OF_WEEK


def get_weekend_days(language: str | None = None) -> tuple[int, ...]:
    """Resolve the effective weekend weekday numbers (``0`` = Sunday .. ``6`` = Saturday).

    Uses ``RTL_ADMIN["WEEKEND_DAYS"]`` when set to a valid collection of weekday
    integers ``0..6`` (preserving sequence order and deduplicating).  When
    ``None`` (or invalid, after logging a warning), looks up the active locale
    in :data:`LOCALE_WEEK_DEFAULTS` and falls back to
    :data:`DEFAULT_WEEKEND_DAYS` ``(6, 0)``.
    """
    configured: object = rtl_settings.WEEKEND_DAYS
    if configured is not None:
        parsed = _parse_weekend_days(configured)
        if parsed is not None:
            return parsed
        logger.warning(
            "Ignoring RTL_ADMIN['WEEKEND_DAYS'] = %r: expected None or a "
            "collection of integers 0..6.",
            configured,
        )

    defaults = locale_week_defaults(language)
    if defaults is not None:
        return defaults.weekend_days
    return DEFAULT_WEEKEND_DAYS


def calendar_week_config(language: str | None = None) -> CalendarWeekConfig:
    """Return both :func:`get_first_day_of_week` and :func:`get_weekend_days`."""
    return CalendarWeekConfig(
        first_day_of_week=get_first_day_of_week(language),
        weekend_days=get_weekend_days(language),
    )
