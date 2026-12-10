"""Localized reading times: ``{% load rtl_readtime %}``."""

from django import template

from ..readtime import _is_positive_wpm, format_reading_time, reading_time

register = template.Library()


@register.filter(name="reading_time")
def reading_time_filter(value: str | None, wpm: int | str | None = None) -> str:
    """Format the estimate in the active language, ignoring invalid speed arguments."""
    if isinstance(wpm, str):
        try:
            wpm = int(wpm)
        except ValueError:
            wpm = None
    return format_reading_time(
        reading_time(value, wpm=wpm if _is_positive_wpm(wpm) else None).minutes
    )
