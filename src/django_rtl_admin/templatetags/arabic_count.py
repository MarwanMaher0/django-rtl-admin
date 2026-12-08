"""The ``arabic_count`` template filter (``{% load arabic_count %}``)."""

from django import template

from ..counting import ArabicNoun, Number, count_phrase

register = template.Library()


@register.filter
def arabic_count(value: Number, noun: ArabicNoun | str) -> str:
    """Format a count, or render nothing for an invalid value or noun key."""
    try:
        return count_phrase(value, noun)
    except ValueError:
        return ""
