"""Word counts and localized reading-time estimates for Arabic and mixed text."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any, TypeGuard

from django.conf import settings
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured
from django.db.models import CharField, TextField
from django.utils.translation import get_language, gettext, gettext_lazy, ngettext, override

from .bidi import BIDI_CONTROL_CHARS
from .counting import ArabicNoun, count_phrase

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.contrib.admin import ModelAdmin
    from django.core.checks import CheckMessage
    from django.db.models import Model
    from django.http import HttpRequest

    _AdminBase = ModelAdmin[Any]
    _ListEntry = str | Callable[[Any], str | bool]
else:
    _AdminBase = object

__all__ = [
    "DEFAULT_READING_WPM",
    "ReadingTime",
    "ReadingTimeAdminMixin",
    "count_words",
    "format_reading_time",
    "reading_time",
]

DEFAULT_READING_WPM = 200
_MINUTE = ArabicNoun("دقيقة", "دقيقتان", "دقائق", "feminine", "دقيقةً")
_WORD = ArabicNoun("كلمة", "كلمتان", "كلمات", "feminine", "كلمةً")
_IGNORED = BIDI_CONTROL_CHARS | frozenset("\u0640\u00ad\u200c\u200d\ufeff")

# Use Unicode alphanumerics, not \w (which also matches underscores).
_ALNUM = r"[^\W_]"
_LABEL = rf"{_ALNUM}(?:{_ALNUM}|-(?={_ALNUM}))*"
_HOST = rf"{_LABEL}(?:\.{_LABEL})*"
_URL_HOST = rf"(?:{_HOST}|\[[0-9a-fA-F:.]+\])"
_PATH_CHAR = r"[^\s<>\"'«»،؛؟۔…(),;!\[\]{}]"
_URL_TAIL = rf"(?:[/?#](?:{_PATH_CHAR}|\({_PATH_CHAR}*\))*)?"
# The left guard for emails also avoids retrying at each dot of a long dotted name.
_EMAIL_PART = r"[\w%+'-]+"
_GROUPED_DIGITS = rf"\d{{1,3}}(?:[,٬]\d{{3}})+(?!{_ALNUM})"
_WORD_PART = rf"(?:{_GROUPED_DIGITS}|{_ALNUM}+)"
_TOKENS = re.compile(
    rf"(?<!\w)(?:(?i:https?|ftp)://{_URL_HOST}|(?i:www)\.{_HOST})(?::\d+)?{_URL_TAIL}"
    rf"|(?<![\w.%+'-]){_EMAIL_PART}(?:\.{_EMAIL_PART})*@{_LABEL}(?:\.{_LABEL})+"
    rf"|(?P<word>{_WORD_PART}(?:(?:[._]|(?<=\d)٫(?=\d)){_WORD_PART})*)"
)

_BLOCK_TAGS = frozenset(
    "address article aside blockquote br caption dd details dialog div dl dt fieldset "
    "figcaption figure footer form h1 h2 h3 h4 h5 h6 header hgroup hr li main menu nav ol p "
    "pre section summary table tbody td th thead tr tfoot ul wbr".split()
)
_HIDDEN_TAGS = frozenset({"script", "style"})


class _VisibleText(HTMLParser):
    """Discard markup without joining paragraphs or splitting inline words."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN_TAGS:
            self.hidden = True
        elif tag in _BLOCK_TAGS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN_TAGS:
            self.hidden = False
        elif tag in _BLOCK_TAGS:
            self.parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def count_words(text: str | None, *, strip_html: bool = True) -> int:
    """Count written words using Unicode letter/number boundaries, not spaces.

    Arabic and Latin text can be mixed: contiguous alphanumerics form one
    word, so prefixes such as ``و`` and ``بال`` stay attached. Tatweel,
    tashkeel and other combining marks, join controls and bidi marks are
    ignored, not treated as boundaries. Punctuation (including ``،`` and
    ``؟``), symbols and whitespace separate words and never count on their
    own. Periods and underscores between alphanumerics keep a run together:
    ``U.S.A.``, ``v2.0``, ``snake_case`` and ``example.com`` each count as
    one word. Internal apostrophes between letters are kept. Decimal numbers
    in any digit set may use ``.`` or ``٫`` and grouping by threes with ``,``
    or ``٬``. An HTTP(S), FTP or ``www.`` URL or a dotted-domain email
    counts as one word. These are counting heuristics, not a dictionary
    segmenter or a URL/email validator.

    By default HTML markup, comments, and script/style contents are ignored;
    character references are resolved as visible text before counting. Block
    tags and line breaks create boundaries; inline markup does not. Pass
    ``strip_html=False`` for literal text. ``None`` counts as zero.
    """
    if not text:
        return 0
    if strip_html and any(char in text for char in "<&"):
        parser = _VisibleText()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    text = "".join(
        char
        for char in text
        if char not in _IGNORED
        and not unicodedata.category(char).startswith("M")
        and not "\ufe70" <= char <= "\ufe7f"  # Arabic presentation forms for vowel marks.
    )
    count = 0
    previous_word_end = -2
    for match in _TOKENS.finditer(text):
        start, end = match.span()
        is_word = match.lastgroup == "word"
        if not (
            is_word
            and start == previous_word_end + 1
            and text[start - 1] in "'’"
            and text[start - 2].isalpha()
            and text[start].isalpha()
        ):
            count += 1
        previous_word_end = end if is_word else -2
    return count


@dataclass(frozen=True)
class ReadingTime:
    """Estimated ``words``, whole ``minutes``, and remaining ``seconds`` (0–59)."""

    words: int
    minutes: int
    seconds: int


def _is_positive_wpm(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _time_for_words(words: int, wpm: int | None = None) -> ReadingTime:
    if wpm is None:
        configured = getattr(settings, "RTL_ADMIN_READING_WPM", DEFAULT_READING_WPM)
        if not _is_positive_wpm(configured):
            raise ImproperlyConfigured(
                "RTL_ADMIN_READING_WPM must be a positive integer (words per minute)."
            )
        wpm = configured
    elif not _is_positive_wpm(wpm):
        raise ValueError("Reading speed must be a positive integer (words per minute).")
    minutes, seconds = divmod(max(1, words * 60 // wpm) if words else 0, 60)
    return ReadingTime(words, minutes, seconds)


def reading_time(
    text: str | None, *, wpm: int | None = None, strip_html: bool = True
) -> ReadingTime:
    """Estimate reading time at 200 Arabic words per minute by default.

    Set ``RTL_ADMIN_READING_WPM`` or pass ``wpm`` (which takes precedence)
    to use a different positive integer speed. An invalid setting raises
    ``ImproperlyConfigured``; an invalid explicit ``wpm`` raises ``ValueError``.
    Fractional seconds are rounded down, with a minimum of one second for
    nonempty counts. Empty counts take zero seconds. See :func:`count_words`
    for the counting rules.
    """
    return _time_for_words(count_words(text, strip_html=strip_html), wpm)


def _is_arabic(language: str | None = None) -> bool:
    code = language if language is not None else get_language()
    return (code or "").lower().replace("_", "-").split("-", 1)[0] == "ar"


def format_reading_time(minutes: int, *, language: str | None = None) -> str:
    """Format whole minutes in the active Django language or an explicit one.

    Zero minutes gives a short-text label. Arabic uses ``count_phrase`` for
    the counted noun; other languages use Django's duration translations.
    """
    if minutes > 0 and _is_arabic(language):
        return count_phrase(minutes, _MINUTE)
    with override(language.replace("_", "-")) if language is not None else nullcontext():
        if minutes <= 0:
            return gettext("less than a minute")
        # Use the same message as Django's timesince filter so its catalogs can translate it.
        return ngettext("%(num)d minute", "%(num)d minutes", minutes) % {"num": minutes}


class ReadingTimeAdminMixin(_AdminBase):
    """Append a reading-time column and readonly field for saved text.

    Set ``reading_time_fields`` to the model's ``CharField``/``TextField``
    names. The fields' counts are added and displayed as one estimate. If
    you define explicit ``fields`` or ``fieldsets``, place
    ``reading_time_display`` where you want the line to appear.
    """

    reading_time_fields: Sequence[str] = ()

    def get_list_display(self, request: HttpRequest) -> list[_ListEntry] | tuple[_ListEntry, ...]:
        fields = super().get_list_display(request)
        if self.reading_time_fields and "reading_time_display" not in fields:
            return (*fields, "reading_time_display")
        return fields

    def get_readonly_fields(
        self, request: HttpRequest, obj: Model | None = None
    ) -> list[str] | tuple[str, ...]:
        fields = super().get_readonly_fields(request, obj)
        if self.reading_time_fields and "reading_time_display" not in fields:
            return (*fields, "reading_time_display")
        return fields

    def reading_time_display(self, obj: Model | None) -> str:
        # Django's add form passes an unsaved instance to readonly callables.
        if obj is None or obj._state.adding:
            return ""
        words = 0
        for name in dict.fromkeys(self.reading_time_fields):
            value = getattr(obj, name, None)
            if isinstance(value, str):
                words += count_words(value)
        if not words:
            return ""
        estimate = _time_for_words(words)
        if _is_arabic():
            label = count_phrase(words, _WORD)
        else:
            label = ngettext("%(words)s word", "%(words)s words", words) % {"words": words}
        duration = format_reading_time(estimate.minutes)
        return f"{duration} ({label})"

    reading_time_display.short_description = gettext_lazy("Reading time")  # type: ignore[attr-defined]


def check_reading_time_admin(model_admin: ModelAdmin[Any]) -> list[CheckMessage]:
    """Check the reading-time field names for one registered admin."""
    names = getattr(model_admin, "reading_time_fields", ())
    admin_cls = type(model_admin)
    hint = "List concrete CharField or TextField names on this model in reading_time_fields."
    if isinstance(names, (str, bytes, bytearray)) or not isinstance(names, Sequence):
        return [
            Error(
                "reading_time_fields must be a sequence of text field names.",
                hint=hint,
                obj=admin_cls,
                id="rtl_admin.E016",
            )
        ]

    issues: list[CheckMessage] = []
    for name in names:
        field = None
        if isinstance(name, str):
            try:
                field = model_admin.model._meta.get_field(name)
            except FieldDoesNotExist:
                pass
        if not isinstance(field, (CharField, TextField)) or not field.concrete:
            issues.append(
                Error(
                    f"reading_time_fields entry {name!r} is not a text field on "
                    f"{model_admin.model._meta.label}.",
                    hint=hint,
                    obj=admin_cls,
                    id="rtl_admin.E016",
                )
            )
    return issues
