"""Form input for the Umm al-Qura calendar, the civil calendar of Saudi Arabia.

The embedded table covers 1343–1500 AH (1924-08-01 to 2077-11-16 CE).
Only the form representation is Hijri; the Python and database values are Gregorian.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from django import forms
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from .bidi import isolate, strip_isolates
from .formatting import numbering_system, transliterate_digits
from .hijri import MAX_YEAR, MIN_YEAR, from_hijri, to_hijri

# Match ASCII digits *after* transliteration. Unicode \d would admit other scripts.
_DATE_PATTERN = re.compile(
    r"(?P<year>[0-9]{4})(?:(?P<sep>[/.-])| +)(?P<month>[0-9]{1,2})"
    r"(?(sep)(?P=sep)| +)(?P<day>[0-9]{1,2})"
)
_INVALID_CHARACTER = re.compile(r"[^0-9/ .-]")


class _HijriParseError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def parse_hijri_date(text: str) -> date:
    """Parse Hijri year/month/day into a Gregorian date, independent of locale.

    Use the same separator twice: slash, dash, dot, or runs of spaces.
    On failure, ValueError.code is one of ``invalid_characters``, ``invalid_format``,
    ``year_range``, ``invalid_month`` or ``invalid_day``. Errors omit the submitted text.
    """
    if not isinstance(text, str):
        raise _HijriParseError("invalid_format")
    normalized = transliterate_digits(strip_isolates(text).strip(), "latn")
    match = _DATE_PATTERN.fullmatch(normalized)
    if not match:
        if _INVALID_CHARACTER.search(normalized):
            raise _HijriParseError("invalid_characters")
        raise _HijriParseError("invalid_format")
    year, month, day = map(int, match.group("year", "month", "day"))
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise _HijriParseError("year_range")
    if not 1 <= month <= 12:
        raise _HijriParseError("invalid_month")

    # Use the official month lengths, including the historical 28- and 31-day
    # months. Reject an invalid day even if a converter normalizes it forward.
    try:
        result = from_hijri(year, month, day)
        check = to_hijri(result)
    except ValueError:
        raise _HijriParseError("invalid_day") from None
    if (check.year, check.month, check.day) != (year, month, day):
        raise _HijriParseError("invalid_day")
    return result


class HijriDateWidget(forms.TextInput):
    """Year-first text input (a native HTML date input would be Gregorian)."""

    def __init__(self, attrs: dict[str, Any] | None = None) -> None:
        defaults = {"dir": "ltr", "inputmode": "numeric", "placeholder": "1447/03/15"}
        super().__init__({**defaults, **(attrs or {})})


class HijriDateField(forms.Field):
    """Accept an Umm al-Qura date and return its Gregorian date.

    The table covers 1343-1500 AH (1924-08-01 to 2077-11-16 CE).
    Optional Gregorian ``min_date`` and ``max_date`` bounds are inclusive.
    """

    widget = HijriDateWidget
    default_error_messages = {
        "invalid_characters": _(
            "Use only Latin, Arabic-Indic or Persian digits and date separators."
        ),
        "invalid_format": _(
            "Enter the Hijri year, month and day using the same separator: "
            "slash, dash, dot or space."
        ),
        "year_range": _("The Umm al-Qura year must be between 1343 and 1500 AH."),
        "invalid_month": _("The Hijri month must be between 1 and 12."),
        "invalid_day": _("This day does not exist in the selected Hijri month."),
        "min_date": _("The date must be on or after %(limit)s (Gregorian)."),
        "max_date": _("The date must be on or before %(limit)s (Gregorian)."),
    }

    def __init__(
        self, *, min_date: date | None = None, max_date: date | None = None, **kwargs: Any
    ) -> None:
        super().__init__(**kwargs)
        self.min_date = min_date
        self.max_date = max_date

    def to_python(self, value: Any) -> date | None:
        if value in self.empty_values:
            return None
        if isinstance(value, date):
            # Django supplies the actual initial value when a field is disabled.
            try:
                hijri = to_hijri(value)
            except ValueError:
                raise ValidationError(
                    self.error_messages["year_range"], code="year_range"
                ) from None
            if isinstance(value, datetime):
                # Keep the local calendar day selected by to_hijri() for aware datetimes.
                return from_hijri(hijri.year, hijri.month, hijri.day)
            return value
        try:
            return parse_hijri_date(value)
        except _HijriParseError as exc:
            raise ValidationError(self.error_messages[exc.code], code=exc.code) from None

    def validate(self, value: date | None) -> None:
        super().validate(value)
        if value is None:
            return
        if self.min_date is not None and value < self.min_date:
            raise ValidationError(
                self.error_messages["min_date"],
                code="min_date",
                params={"limit": isolate(self.min_date.isoformat(), direction="ltr")},
            )
        if self.max_date is not None and value > self.max_date:
            raise ValidationError(
                self.error_messages["max_date"],
                code="max_date",
                params={"limit": isolate(self.max_date.isoformat(), direction="ltr")},
            )

    def prepare_value(self, value: Any) -> Any:
        if isinstance(value, str):
            try:
                value = parse_hijri_date(value)
            except _HijriParseError:
                return value  # Keep invalid bound text for the user to correct.
        if isinstance(value, date):
            try:
                hijri = to_hijri(value)
            except ValueError:
                # An existing out-of-table date must not be mistaken for Hijri on POST.
                return f"{value.isoformat()} (CE)"
            text = f"{hijri.year:04d}/{hijri.month:02d}/{hijri.day:02d}"
            return transliterate_digits(text, numbering_system())
        return value

    def has_changed(self, initial: Any, data: Any) -> bool:
        if self.disabled:
            return False
        try:
            return self.to_python(initial) != self.to_python(data)
        except ValidationError:
            return True


def hijri_date_formfield(
    db_field: models.Field[Any, Any] | None = None, **kwargs: Any
) -> forms.Field | None:
    """Opt a model DateField into Hijri entry without changing model storage.

    Use ``{models.DateField: {"form_class": hijri_date_formfield}}`` in
    ``ModelAdmin.formfield_overrides``. Django passes only the form kwargs
    in this case. As a ModelForm callback, we also receive the model field.
    """
    if db_field is not None:
        if not isinstance(db_field, models.DateField) or isinstance(db_field, models.DateTimeField):
            return db_field.formfield(**kwargs)
        kwargs.setdefault("form_class", HijriDateField)

    # ModelAdmin merges overrides with its own Gregorian widget. Replace just
    # that default, never a project's custom widget. Import admin only on use.
    from django.contrib.admin.widgets import AdminDateWidget

    if kwargs.get("widget") is AdminDateWidget:
        kwargs["widget"] = HijriDateWidget
    if db_field is not None:
        return db_field.formfield(**kwargs)
    return HijriDateField(**kwargs)
