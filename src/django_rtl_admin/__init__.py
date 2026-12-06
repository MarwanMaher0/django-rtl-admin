"""django-rtl-admin: a properly bilingual, right-to-left Django admin.

Public API::

    from django_rtl_admin import (
        ArabicInitialListFilter,
        ArabicSearchMixin,
        ArabicSlugField,
        BidiSafeAdminMixin,
        BilingualAdminMixin,
        BilingualField,
        bilingual,
        DuplicateFinderAdminMixin,
        find_duplicates,
        name_key,
        name_similarity,
        RomanizedNameMixin,
        WrongLayoutSearchMixin,
        detect_wrong_layout,
        romanize_arabic,
        swap_layout,
        normalize_arabic,
        arabic_initial_filter,
        arabic_search_expression,
        arabic_search_regex,
        arabic_slugify,
        arabic_sort_expression,
        arabic_sort_key,
        isolate,
        isolate_runs,
        mark_isolated,
        format_number,
        normalize_numeric_input,
        format_currency,
        format_percent,
        format_timedelta,
        format_filesize,
        format_date,
        format_datetime,
        format_hijri_date,
        number_to_arabic_words,
        amount_to_arabic_words,
        from_hijri,
        to_hijri,
        HijriDate,
        HijriDateField,
        HijriDateWidget,
        parse_hijri_date,
        hijri_date_formfield,
        HijriDateListFilter,
        hijri_date_filter,
        normalize_phone,
        validate_phone,
        format_phone_display,
        PhoneNumberField,
        NationalIDField,
        NationalIDInfo,
        NationalIDValidator,
        national_id_display,
        normalize_national_id,
        parse_national_id,
        validate_national_id,
        IBANField,
        IBANInfo,
        IBANValidator,
        format_iban_display,
        normalize_iban,
        parse_iban,
        validate_iban,
        TaxIDField,
        TaxIDInfo,
        TaxIDValidator,
        normalize_tax_id,
        parse_tax_id,
        validate_tax_id,
        format_address,
        parse_saudi_short_address,
        SaudiShortAddress,
        SaudiShortAddressValidator,
        SaudiShortAddressFormField,
        PostalCodeValidator,
        SaudiVatNumberValidator,
        ZatcaQR,
        check_vat_consistency,
        decode_zatca_qr,
        encode_zatca_qr,
        zatca_payload_display,
        ordinal_words,
        ordinal_short,
        ordinal_display,
        export_as_csv,
        make_csv_export_action,
        CsvImportAdminMixin,
        read_arabic_csv,
        truncate_text,
        truncated_display,
        get_weekend,
        is_business_day,
        add_business_days,
        business_days_between,
        next_business_day,
        previous_business_day,
        BusinessDayValidator,
        BusinessDayFieldMixin,
        Plate,
        PlateField,
        PlateFormField,
        normalize_plate,
        format_plate,
        ArabicUniqueAdminMixin,
        ArabicUniqueConstraint,
        ArabicUniqueValidator,
        arabic_unique_key,
    )

The admin mixins, duplicate finder, filters and CSV utilities are imported
lazily: this package is imported while ``INSTALLED_APPS`` is still being
populated, and reaching into ``django.contrib.admin`` that early would trip
``AppRegistryNotReady``.
"""

from typing import TYPE_CHECKING

from .address import (
    PostalCodeValidator,
    SaudiShortAddress,
    SaudiShortAddressFormField,
    SaudiShortAddressValidator,
    format_address,
    parse_saudi_short_address,
)
from .bidi import (
    FSI,
    LRI,
    PDI,
    RLI,
    current_direction,
    has_mixed_direction,
    is_isolated,
    is_rtl_language,
    isolate,
    isolate_runs,
    mark_isolated,
    mark_isolated_runs,
    strip_isolates,
    text_direction,
)
from .bilingual import BilingualField, bilingual
from .conf import DEFAULTS, rtl_settings
from .formatting import (
    arabic_search_regex,
    arabic_slugify,
    arabic_sort_expression,
    arabic_sort_key,
    format_currency,
    format_date,
    format_datetime,
    format_filesize,
    format_hijri_date,
    format_number,
    format_percent,
    format_time,
    format_timedelta,
    normalize_numeric_input,
    numbering_system,
    transliterate_digits,
)
from .hijri import HijriDate, from_hijri, to_hijri
from .hijri_forms import HijriDateField, HijriDateWidget, hijri_date_formfield, parse_hijri_date
from .ibans import (
    IBANField,
    IBANInfo,
    IBANValidator,
    format_iban_display,
    normalize_iban,
    parse_iban,
    validate_iban,
)
from .nationalid import (
    NationalIDField,
    NationalIDInfo,
    NationalIDValidator,
    national_id_display,
    normalize_national_id,
    parse_national_id,
    validate_national_id,
)
from .ordinals import ordinal_display, ordinal_short, ordinal_words
from .phones import (
    PhoneNumberField,
    format_phone_display,
    normalize_phone,
    validate_phone,
)
from .plates import (
    Plate,
    PlateField,
    PlateFormField,
    format_plate,
    normalize_plate,
)
from .romanize import romanize_arabic
from .search import ArabicSearchMixin, arabic_search_expression, normalize_arabic
from .slugs import ArabicSlugField
from .taxids import (
    TaxIDField,
    TaxIDInfo,
    TaxIDValidator,
    normalize_tax_id,
    parse_tax_id,
    validate_tax_id,
)
from .truncate import truncate_text, truncated_display
from .uniqueness import (
    ArabicUniqueAdminMixin,
    ArabicUniqueConstraint,
    ArabicUniqueValidator,
    arabic_unique_key,
)
from .words import amount_to_arabic_words, number_to_arabic_words
from .workweek import (
    BusinessDayFieldMixin,
    BusinessDayValidator,
    add_business_days,
    business_days_between,
    get_weekend,
    is_business_day,
    next_business_day,
    previous_business_day,
)
from .zatca import (
    SaudiVatNumberValidator,
    ZatcaQR,
    check_vat_consistency,
    decode_zatca_qr,
    encode_zatca_qr,
    zatca_payload_display,
)

if TYPE_CHECKING:
    # Resolved lazily at runtime (see ``__getattr__``); imported here so type
    # checkers see the real objects rather than whatever ``__getattr__`` returns.
    from .actions import export_as_csv, make_csv_export_action
    from .bilingual import BilingualAdminMixin
    from .duplicates import DuplicateFinderAdminMixin, find_duplicates, name_key, name_similarity
    from .filters import ArabicInitialListFilter, arabic_initial_filter
    from .hijri_filters import HijriDateListFilter, hijri_date_filter
    from .imports import CsvImportAdminMixin, read_arabic_csv
    from .keyboard import WrongLayoutSearchMixin, detect_wrong_layout, swap_layout
    from .mixins import BidiSafeAdminMixin
    from .romanize import RomanizedNameMixin

__version__ = "0.2.0"

_LAZY = {
    "ArabicInitialListFilter": ".filters",
    "BidiSafeAdminMixin": ".mixins",
    "BilingualAdminMixin": ".bilingual",
    "CsvImportAdminMixin": ".imports",
    "DuplicateFinderAdminMixin": ".duplicates",
    "HijriDateListFilter": ".hijri_filters",
    "RomanizedNameMixin": ".romanize",
    "WrongLayoutSearchMixin": ".keyboard",
    "detect_wrong_layout": ".keyboard",
    "swap_layout": ".keyboard",
    "arabic_initial_filter": ".filters",
    "export_as_csv": ".actions",
    "find_duplicates": ".duplicates",
    "hijri_date_filter": ".hijri_filters",
    "make_csv_export_action": ".actions",
    "name_key": ".duplicates",
    "name_similarity": ".duplicates",
    "read_arabic_csv": ".imports",
}


def __getattr__(name: str) -> object:
    if name in _LAZY:
        from importlib import import_module

        module = import_module(_LAZY[name], __name__)
        value = getattr(module, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY))


__all__ = [
    "DEFAULTS",
    "FSI",
    "LRI",
    "PDI",
    "RLI",
    "ArabicInitialListFilter",
    "ArabicSearchMixin",
    "ArabicSlugField",
    "ArabicUniqueAdminMixin",
    "ArabicUniqueConstraint",
    "ArabicUniqueValidator",
    "BidiSafeAdminMixin",
    "BilingualAdminMixin",
    "BilingualField",
    "BusinessDayFieldMixin",
    "BusinessDayValidator",
    "CsvImportAdminMixin",
    "DuplicateFinderAdminMixin",
    "HijriDate",
    "HijriDateField",
    "HijriDateListFilter",
    "HijriDateWidget",
    "IBANField",
    "IBANInfo",
    "IBANValidator",
    "NationalIDField",
    "NationalIDInfo",
    "NationalIDValidator",
    "PhoneNumberField",
    "Plate",
    "PlateField",
    "PlateFormField",
    "PostalCodeValidator",
    "RomanizedNameMixin",
    "SaudiShortAddress",
    "SaudiShortAddressFormField",
    "SaudiShortAddressValidator",
    "SaudiVatNumberValidator",
    "TaxIDField",
    "TaxIDInfo",
    "TaxIDValidator",
    "WrongLayoutSearchMixin",
    "ZatcaQR",
    "__version__",
    "add_business_days",
    "amount_to_arabic_words",
    "arabic_initial_filter",
    "arabic_search_expression",
    "arabic_search_regex",
    "arabic_slugify",
    "arabic_sort_expression",
    "arabic_sort_key",
    "arabic_unique_key",
    "bilingual",
    "business_days_between",
    "check_vat_consistency",
    "current_direction",
    "decode_zatca_qr",
    "detect_wrong_layout",
    "encode_zatca_qr",
    "export_as_csv",
    "find_duplicates",
    "format_address",
    "format_currency",
    "format_date",
    "format_datetime",
    "format_filesize",
    "format_hijri_date",
    "format_iban_display",
    "format_number",
    "format_percent",
    "format_phone_display",
    "format_plate",
    "format_time",
    "format_timedelta",
    "from_hijri",
    "get_weekend",
    "has_mixed_direction",
    "hijri_date_filter",
    "hijri_date_formfield",
    "is_business_day",
    "is_isolated",
    "is_rtl_language",
    "isolate",
    "isolate_runs",
    "make_csv_export_action",
    "mark_isolated",
    "mark_isolated_runs",
    "name_key",
    "name_similarity",
    "national_id_display",
    "next_business_day",
    "normalize_arabic",
    "normalize_iban",
    "normalize_national_id",
    "normalize_numeric_input",
    "normalize_phone",
    "normalize_plate",
    "normalize_tax_id",
    "number_to_arabic_words",
    "numbering_system",
    "ordinal_display",
    "ordinal_short",
    "ordinal_words",
    "parse_hijri_date",
    "parse_iban",
    "parse_national_id",
    "parse_saudi_short_address",
    "parse_tax_id",
    "previous_business_day",
    "read_arabic_csv",
    "romanize_arabic",
    "rtl_settings",
    "strip_isolates",
    "swap_layout",
    "text_direction",
    "to_hijri",
    "transliterate_digits",
    "truncate_text",
    "truncated_display",
    "validate_iban",
    "validate_national_id",
    "validate_phone",
    "validate_tax_id",
    "zatca_payload_display",
]
