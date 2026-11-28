"""Recover the text of a search from the *keys*, not from its pronunciation.

The paired rows below are the US and Windows Arabic (101) printable main
keyboard, base then Shift (Microsoft KLID 00000401, KBDA1.DLL):
https://kbdlayout.info/kbda1/shiftstates . Each space-separated Arabic entry
is the output of one key, not necessarily one code point. In particular B on
the keycap types lam + alef; Shift+B types lam + alef with madda.

macOS's corresponding input source is Arabic – PC, not Arabic or Arabic –
QWERTY. Its number-row differences are from the Unicode CLDR keyboard chart
(ar-t-k0-osx-qwerty-var): https://www.unicode.org/cldr/charts/43/keyboards/layouts/ar.html .
Neither table models Option/AltGr, shortcuts, or a numeric keypad.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from unicodedata import normalize

from django.db.models import Q
from django.template.response import TemplateResponse
from django.utils.translation import gettext

from .bidi import isolate

if TYPE_CHECKING:
    from django.contrib.admin import ModelAdmin
    from django.db.models import QuerySet
    from django.http import HttpRequest, HttpResponse

    _Base = ModelAdmin[Any]
else:
    _Base = object


# --8<-- [start:key-table]
_ROWS = (
    ("`1234567890-=", "ذ 1 2 3 4 5 6 7 8 9 0 - ="),
    ("qwertyuiop[]\\", "ض ص ث ق ف غ ع ه خ ح ج د \\"),
    ("asdfghjkl;'", "ش س ي ب ل ا ت ن م ك ط"),
    ("zxcvbnm,./", "ئ ء ؤ ر لا ى ة و ز ظ"),
    ("~!@#$%^&*()_+", "ّ ! @ # $ % ^ & * ) ( _ +"),
    ("QWERTYUIOP{}|", "َ ً ُ ٌ لإ إ ‘ ÷ × ؛ < > |"),
    ('ASDFGHJKL:"', 'ِ ٍ ] [ لأ أ ـ ، / : "'),
    ("ZXCVBNM<>?", "~ ْ } { لآ آ ’ , . ؟"),
)
# --8<-- [end:key-table]
_EN_TO_AR = {k: v for keys, row in _ROWS for k, v in zip(keys, row.split(), strict=True)}
_AR_TO_EN = {v: k for k, v in _EN_TO_AR.items()}
_MAC_KEYS = dict(zip("0123456789%", "٠١٢٣٤٥٦٧٨٩٪", strict=True))
_AR_TO_EN.update({v: k for k, v in _MAC_KEYS.items()})
# Accept the eight legacy isolated/final lam-alef glyphs too. Don't apply
# compatibility normalization to unrelated characters in the user's search.
for _glyph in map(chr, range(0xFEF5, 0xFEFD)):
    _AR_TO_EN[_glyph] = _AR_TO_EN[normalize("NFKC", _glyph)]

_FORWARD = str.maketrans(_EN_TO_AR)
_FORWARD_MAC = str.maketrans(_EN_TO_AR | _MAC_KEYS | {"_": "ـ"})
# Matching the longest key first makes e.g. لا a single b, never g then h.
_AR_KEYS = re.compile("|".join(map(re.escape, sorted(_AR_TO_EN, key=len, reverse=True))))
_AR_ONLY = _AR_TO_EN.keys() - _EN_TO_AR.keys()
_EN_ONLY = _EN_TO_AR.keys() - _AR_TO_EN.keys()
_LAYOUTS = {"en", "ar", "ar-mac", "auto"}


def _to_english(text: str) -> str:
    return _AR_KEYS.sub(lambda match: _AR_TO_EN[match[0]], text)


def swap_layout(text: str, *, source: str = "auto", target: str = "auto") -> str:
    """Read the same keystrokes on the other layout, leaving unknown text alone.

    Use ``en`` for US QWERTY, ``ar`` for Arabic (101), or ``ar-mac`` for
    Arabic – PC output (Arabic-Indic digits, Arabic percent, Shift+- tatweel).
    Either Arabic source accepts both digit sets; tatweel reverses to Shift+J.
    Between layouts of the same script the text is unchanged.

    If one side is explicit, ``auto`` means the opposite script. If both are
    automatic, count characters unique to each layout across the whole input;
    the majority determines the source, defaulting to US on ties. ``ar`` is the
    default Arabic output. Set a direction for ambiguous ASCII punctuation.
    Reverse conversion prefers one lam-alef key over two separate keystrokes.
    """
    if source not in _LAYOUTS or target not in _LAYOUTS:
        raise ValueError("source and target must be 'auto', 'en', 'ar' or 'ar-mac'")
    if source == target == "auto":
        ar = sum(c in _AR_ONLY for c in text)
        en = sum(c in _EN_ONLY for c in text)
        source = "ar" if ar > en else "en"
    elif source == "auto":
        source = "ar" if target == "en" else "en"
    if target == "auto":
        target = "ar" if source == "en" else "en"
    if (source == "en") == (target == "en"):
        return text
    if target == "en":
        return _to_english(text)
    return text.translate(_FORWARD_MAC if target == "ar-mac" else _FORWARD)


_CONSONANTS = frozenset("bcdfghjklmnpqrstvwxz")
# Unshifted US punctuation on keys that type Arabic letters.
_CONSONANT_KEYS = _CONSONANTS.union("`[];',./")
_SKU = re.compile(r"[a-zA-Z]{2,}-[0-9]+")


def detect_wrong_layout(text: str) -> bool:
    """Flag likely layout slips, not all misspellings or all Arabic/Latin text.

    Look for a whitespace-delimited token made of five or more lowercase US
    consonants (not y), or at least three with internal letter-key punctuation
    (e.g. ``ghb,kd``). Also flag Arabic input beginning on an Arabic-only key
    that becomes a SKU of the form letters (at least two), hyphen, digits.
    These are hints, not language identification: never discard original hits.
    """
    for token in text.split():
        if (
            token[0] in _CONSONANTS
            and token[-1] in _CONSONANTS
            and _CONSONANT_KEYS.issuperset(token)
        ):
            count = sum(c in _CONSONANTS for c in token)
            if count >= 5 or 3 <= count < len(token):
                return True
        if token[0] in _AR_ONLY and "-" in token and _SKU.fullmatch(_to_english(token)):
            return True
    return False


class WrongLayoutSearchMixin(_Base):
    """Add a second layout to admin search. Put before BidiSafeAdminMixin, if used."""

    def get_search_results(
        self, request: HttpRequest, queryset: QuerySet[Any], search_term: str
    ) -> tuple[QuerySet[Any], bool]:
        original, duplicates = super().get_search_results(request, queryset, search_term)
        swapped = swap_layout(search_term)
        if swapped == search_term or (not detect_wrong_layout(search_term) and original.exists()):
            return original, duplicates

        alternate, _ = super().get_search_results(request, queryset, swapped)
        # OR membership in the two result sets, not the joined rows. Even a
        # match on several related records contributes no new outer joins.
        matches = Q(pk__in=original.values("pk")) | Q(pk__in=alternate.values("pk"))
        request._rtl_admin_swapped_term = swapped  # type: ignore[attr-defined]
        return queryset.filter(matches), False

    def changelist_view(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        response = super().changelist_view(request, extra_context)
        # Emit once on the page that displays these results, not on an AJAX
        # autocomplete, a facet count, or a redirect after a bulk action.
        swapped = getattr(request, "_rtl_admin_swapped_term", None)
        if (
            swapped
            and isinstance(response, TemplateResponse)
            and "cl" in (response.context_data or {})
        ):
            self.message_user(
                request,
                gettext("Also searched for “%(term)s” using the other keyboard layout.")
                % {"term": isolate(swapped, "auto")},
            )
        return response
