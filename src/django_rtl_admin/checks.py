"""System checks for installation and configuration mistakes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from django.apps import apps
from django.conf import settings
from django.core.checks import Error, Warning, register
from django.utils.functional import Promise

from ._filename_admin import check_safe_filename_admin
from .bilingual import check_bilingual_models
from .calendar import is_valid_first_day_of_week, is_valid_weekend_days
from .collation import check_arabic_collation_admin
from .conf import CHOICES, SETTINGS_KEY, rtl_settings
from .counting import ArabicNoun
from .duplicates import check_duplicate_admin
from .imports import _check_csv_import_admin
from .names import check_arabic_name_admin
from .readtime import check_reading_time_admin
from .romanize import check_romanized_admin
from .search import check_arabic_search_admin
from .sms import check_sms_admin
from .uniqueness import check_arabic_unique_models
from .workweek import WEEKEND_SETTINGS_KEY, WEEKENDS, parse_weekend

if TYPE_CHECKING:
    from django.apps import AppConfig
    from django.core.checks import CheckMessage

APP_NAME = "django_rtl_admin"
ADMIN_APP = "django.contrib.admin"


def _configured_settings() -> Mapping[str, Any] | None:
    configured = getattr(settings, SETTINGS_KEY, None)
    if configured is None:
        return {}
    if isinstance(configured, Mapping):
        return configured
    return None


def _switcher_codes(value: Any) -> list[str] | None:
    """Return override codes, or None if the override is malformed."""
    if value is None:
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return None
    codes: list[str] = []
    for entry in value:
        if isinstance(entry, str):
            codes.append(entry)
        elif (
            isinstance(entry, Sequence)
            and not isinstance(entry, (bytes, bytearray))
            and len(entry) == 2
            and isinstance(entry[0], str)
            and isinstance(entry[1], (str, Promise))
        ):
            codes.append(entry[0])
        else:
            return None
    return codes


@register()
def check_app_order(app_configs: Sequence[AppConfig] | None, **kwargs: Any) -> list[CheckMessage]:
    """``django_rtl_admin`` must shadow the contrib admin templates."""
    names = [config.name for config in apps.get_app_configs()]
    if APP_NAME not in names or ADMIN_APP not in names:
        return []
    if names.index(APP_NAME) < names.index(ADMIN_APP):
        return []
    return [
        Warning(
            f"{APP_NAME!r} is listed after {ADMIN_APP!r} in INSTALLED_APPS.",
            hint=(
                f"Template overrides are resolved in INSTALLED_APPS order, so "
                f"{APP_NAME!r} must come before {ADMIN_APP!r} for the "
                f"direction-aware admin templates to take effect."
            ),
            id="rtl_admin.W001",
        )
    ]


@register()
def check_settings_keys(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Typos in ``RTL_ADMIN`` fail silently otherwise."""
    configured = _configured_settings()
    if configured is None:
        return []
    unknown = sorted(set(configured) - set(rtl_settings.defaults))
    if not unknown:
        return []
    return [
        Warning(
            f"Unknown {SETTINGS_KEY} keys: {', '.join(unknown)}.",
            hint=(
                "These keys are ignored. Supported keys are: "
                + ", ".join(sorted(rtl_settings.defaults))
                + "."
            ),
            id="rtl_admin.W002",
        )
    ]


@register()
def check_settings_values(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Report invalid choices before settings are accessed while rendering."""
    configured = _configured_settings()
    if configured is None:
        return []
    issues: list[CheckMessage] = []
    for name, choices in CHOICES.items():
        if name in configured and configured[name] not in choices:
            issues.append(
                Error(
                    f"{SETTINGS_KEY}[{name!r}] must be one of "
                    f"{', '.join(repr(choice) for choice in choices)}, got {configured[name]!r}.",
                    id="rtl_admin.E001",
                )
            )
    return issues


@register()
def check_settings_types(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Warn about values that would otherwise be coerced or misinterpreted."""
    configured = _configured_settings()
    if configured is None:
        return [
            Warning(
                f"{SETTINGS_KEY} must be a mapping or None.",
                hint=(
                    f"Set {SETTINGS_KEY} to a mapping of supported setting names and values, "
                    "or None to use the defaults."
                ),
                id="rtl_admin.W005",
            )
        ]
    issues: list[CheckMessage] = []
    for name, value in configured.items():
        expected = None
        if name == "EXTRA_RTL_LANGUAGES" and isinstance(value, str):
            expected = "a sequence of language codes, not a bare string"
        elif name == "FONT_STACK" and not (
            value is None
            or isinstance(value, str)
            or (
                isinstance(value, Sequence)
                and not isinstance(value, (bytes, bytearray))
                and all(isinstance(font, str) for font in value)
            )
        ):
            expected = "None, a string, or a sequence of strings"
        elif name == "LANGUAGE_SWITCHER_LANGUAGES" and _switcher_codes(value) is None:
            expected = "None or a sequence of language codes or (code, label) pairs"
        elif name == "CURRENCY" and not (
            isinstance(value, str) and len(value) == 3 and value.isascii() and value.isalpha()
        ):
            expected = "a three-letter ASCII string"
        elif name == "FIRST_DAY_OF_WEEK" and not is_valid_first_day_of_week(value):
            expected = "None or an integer from 0 (Sunday) to 6 (Saturday)"
        elif name == "WEEKEND_DAYS" and not is_valid_weekend_days(value):
            expected = "None or a collection of integers from 0 (Sunday) to 6 (Saturday)"
        elif isinstance(rtl_settings.defaults.get(name), bool) and not isinstance(value, bool):
            expected = "a bool"
        if expected is not None:
            issues.append(
                Warning(
                    f"{SETTINGS_KEY}[{name!r}] must be {expected}.",
                    id="rtl_admin.W005",
                )
            )
    return issues


@register()
def check_weekend_settings(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """``RTL_ADMIN_WEEKEND`` must map known country codes to valid weekend days."""
    configured: Any = getattr(settings, WEEKEND_SETTINGS_KEY, None)
    if configured is None:
        return []
    if not isinstance(configured, Mapping):
        return [
            Error(
                f"{WEEKEND_SETTINGS_KEY} must be a mapping of country code to weekend "
                f"days, got {configured!r}.",
                hint=(
                    "Map ISO 3166-1 alpha-2 codes to weekday numbers (0 = Monday .. "
                    "6 = Sunday), for example "
                    f'{WEEKEND_SETTINGS_KEY} = {{"EG": (5, 6)}}.'
                ),
                id="rtl_admin.E003",
            )
        ]
    issues: list[CheckMessage] = []
    for key, value in configured.items():
        if not isinstance(key, str) or key.strip().upper() not in WEEKENDS:
            issues.append(
                Error(
                    f"{WEEKEND_SETTINGS_KEY} contains an unknown country code {key!r}.",
                    hint=(
                        "Overrides are keyed by the built-in countries: "
                        f"{', '.join(sorted(WEEKENDS))}. Every other country uses the "
                        "fallback weekend (Saturday, Sunday)."
                    ),
                    id="rtl_admin.E003",
                )
            )
        if parse_weekend(value) is None:
            issues.append(
                Error(
                    f"{WEEKEND_SETTINGS_KEY}[{key!r}] must be a non-empty collection of "
                    "weekday numbers 0 (Monday) to 6 (Sunday) that leaves at least one "
                    f"working day, got {value!r}.",
                    id="rtl_admin.E003",
                )
            )
    return issues


@register()
def check_extra_rtl_languages_bidi(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """``EXTRA_RTL_LANGUAGES`` must agree with Django's ``LANGUAGES_BIDI``."""
    configured = _configured_settings()
    if configured is None:
        return []
    extras = configured.get("EXTRA_RTL_LANGUAGES", rtl_settings.defaults["EXTRA_RTL_LANGUAGES"])
    if isinstance(extras, (str, bytes, bytearray)) or not isinstance(extras, Sequence):
        return []
    bidi = getattr(settings, "LANGUAGES_BIDI", ())
    missing = sorted(
        {
            code
            for code in extras
            if isinstance(code, str) and code.replace("_", "-").lower().split("-", 1)[0] not in bidi
        }
    )
    if not missing:
        return []
    return [
        Warning(
            "RTL_ADMIN['EXTRA_RTL_LANGUAGES'] contains language codes missing "
            f"from settings.LANGUAGES_BIDI: {', '.join(missing)}.",
            hint=(
                "Django sets the <html dir> attribute from LANGUAGES_BIDI. Add "
                "the same codes there so the document and rtl-admin's body "
                "classes agree, or remove them from EXTRA_RTL_LANGUAGES."
            ),
            id="rtl_admin.W006",
        )
    ]


@register()
def check_language_switcher(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """The switcher needs ``set_language`` routed and ``LocaleMiddleware`` on."""
    configured = _configured_settings()
    if configured is None:
        return []
    if not configured.get("LANGUAGE_SWITCHER", rtl_settings.defaults["LANGUAGE_SWITCHER"]):
        return []
    issues: list[CheckMessage] = []

    from django.urls import NoReverseMatch, reverse

    try:
        reverse("set_language")
    except (NoReverseMatch, Exception):
        issues.append(
            Warning(
                "The admin language switcher is enabled but 'set_language' cannot be reversed.",
                hint=(
                    "Add `path('i18n/', include('django.conf.urls.i18n'))` to "
                    "your root URLconf, or set "
                    f'{SETTINGS_KEY}["LANGUAGE_SWITCHER"] = False.'
                ),
                id="rtl_admin.W003",
            )
        )

    middleware = list(getattr(settings, "MIDDLEWARE", []))
    locale = "django.middleware.locale.LocaleMiddleware"
    session = "django.contrib.sessions.middleware.SessionMiddleware"
    common = "django.middleware.common.CommonMiddleware"
    if locale not in middleware:
        issues.append(
            Warning(
                "django.middleware.locale.LocaleMiddleware is not installed, so "
                "a language chosen in the admin will not stick.",
                hint=(
                    "Add 'django.middleware.locale.LocaleMiddleware' to "
                    "MIDDLEWARE, after SessionMiddleware and before "
                    "CommonMiddleware."
                ),
                id="rtl_admin.W004",
            )
        )
    else:
        position = middleware.index(locale)
        if session in middleware[position + 1 :] or common in middleware[:position]:
            issues.append(
                Warning(
                    "LocaleMiddleware is in the wrong position in MIDDLEWARE.",
                    hint=(
                        "Place LocaleMiddleware after SessionMiddleware "
                        "and before CommonMiddleware."
                    ),
                    id="rtl_admin.W007",
                )
            )

    codes = _switcher_codes(configured.get("LANGUAGE_SWITCHER_LANGUAGES"))
    if codes:
        supported = {code.lower() for code, _ in settings.LANGUAGES}
        missing_by_key: dict[str, str] = {}
        for code in codes:
            key = code.lower()
            if key not in supported and key.split("-", 1)[0] not in supported:
                missing_by_key.setdefault(key, code)
        missing = sorted(missing_by_key.values(), key=str.lower)
        if missing:
            issues.append(
                Warning(
                    "RTL_ADMIN['LANGUAGE_SWITCHER_LANGUAGES'] contains codes missing "
                    f"from settings.LANGUAGES: {', '.join(missing)}.",
                    hint="Add the codes to settings.LANGUAGES or remove them from the switcher.",
                    id="rtl_admin.W008",
                )
            )
    return issues


@register()
def check_romanized_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Reject unknown or invalid field names in ``ModelAdmin.romanized_fields``."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    issues: list[CheckMessage] = []
    for site in list(all_sites):
        for model, model_admin in site._registry.items():
            if app_configs is not None and model._meta.app_config not in app_configs:
                continue
            issues.extend(check_romanized_admin(model_admin))
    return issues


@register()
def check_arabic_search_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Check local and related text fields configured for normalized search."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in check_arabic_search_admin(model_admin)
    ]


@register()
def check_bilingual_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Validate ``BilingualField`` declarations on installed models (``rtl_admin.E007``)."""
    return check_bilingual_models(app_configs)


@register()
def check_duplicate_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Check the text fields configured for duplicate reports (``rtl_admin.E009``)."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in check_duplicate_admin(model_admin)
    ]


@register()
def check_csv_import_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Check model fields allowlisted for CSV import (``rtl_admin.E008``)."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in _check_csv_import_admin(model_admin)
    ]


@register()
def check_arabic_unique(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Arabic uniqueness must target a text field (``rtl_admin.E010``)."""
    return check_arabic_unique_models(app_configs)


@register()
def check_sms_fields(app_configs: Sequence[AppConfig] | None, **kwargs: Any) -> list[CheckMessage]:
    """SMS counters must target text fields with valid limits (``rtl_admin.E012``)."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in check_sms_admin(model_admin)
    ]


@register()
def check_arabic_collation_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Check ordering and letter-filter field paths (``rtl_admin.E013``)."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in check_arabic_collation_admin(model_admin)
    ]


@register()
def check_arabic_name_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Check ``arabic_name_fields`` entries on registered admins (``rtl_admin.E014``)."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in check_arabic_name_admin(model_admin)
    ]


@register()
def check_arabic_nouns(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Validate model ``arabic_noun`` declarations (``rtl_admin.E015``)."""
    unset = object()
    models = (
        apps.get_models()
        if app_configs is None
        else [model for config in app_configs for model in config.get_models()]
    )
    issues: list[CheckMessage] = []
    for model in models:
        noun = getattr(model, "arabic_noun", unset)
        if noun is not unset and not isinstance(noun, ArabicNoun):
            issues.append(
                Error(
                    "arabic_noun must be an ArabicNoun instance.",
                    hint="Set it on the model class, or remove it to use its verbose names.",
                    obj=model,
                    id="rtl_admin.E015",
                )
            )
    return issues


@register()
def check_reading_time_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Check the text fields configured for reading time (``rtl_admin.E016``)."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in check_reading_time_admin(model_admin)
    ]


@register()
def check_safe_filename_fields(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[CheckMessage]:
    """Check the fields configured for filename validation (``rtl_admin.E017``)."""
    if not apps.is_installed(ADMIN_APP):
        return []

    from django.contrib.admin.sites import all_sites

    return [
        issue
        for site in list(all_sites)
        for model, model_admin in site._registry.items()
        if app_configs is None or model._meta.app_config in app_configs
        for issue in check_safe_filename_admin(model_admin)
    ]
