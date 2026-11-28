"""Bidi-safe truncation for changelist cells, breadcrumbs and dashboard lists.

Django's ``truncatechars`` and ``truncatewords`` count code points and know
nothing about direction, which is harmless for English and wrong for Arabic,
Persian and Hebrew in four ways:

* a letter can be separated from its harakat or points, and a lam-alef or an
  emoji sequence can be cut in half;
* a closing ``PDI`` or ``PDF`` can be cut off, so an isolate or an embedding
  stays open and leaks into whatever follows;
* in a left-to-right paragraph the ellipsis after Arabic text is drawn on the
  right, at the *start* of the text it is supposed to end;
* in a right-to-left page the ellipsis after a Latin title is drawn on the
  left, again at its start.

:func:`truncate_text` counts *grapheme clusters* (what a reader calls a
character), repairs the bidi controls it keeps, and wraps the shortened text
in ``FSI``...``PDI`` so the ellipsis sits at the end of the text in the text's
own direction.

**Grapheme clusters.**  With the optional ``regex`` package installed
(``pip install django-rtl-admin[graphemes]``) clusters are the extended
grapheme clusters of UAX #29, as matched by ``\\X``.

Without it a built-in fallback is used.  It starts a new cluster at every
code point except that it keeps these attached to what precedes them:

* combining marks (general categories ``Mn``, ``Me`` and ``Mc``), which covers
  Arabic harakat, Hebrew points and cantillation marks, and the variation
  selectors;
* ZWNJ (U+200C) and ZWJ (U+200D), emoji skin-tone modifiers and tag characters;
* the symbol after a ZWJ when the cluster so far is a pictograph, so emoji ZWJ
  sequences such as a family or a profession stay whole;
* the second of two regional indicators, so a flag stays whole;
* the line feed of a ``CR LF`` pair, and conjoining Hangul jamo.

Arabic prefix signs such as U+0600 and U+06DD stay attached to what follows
them.  The fallback does not implement the Indic conjunct rule (GB9c) or the
script-specific exceptions among spacing marks, and it treats every ``So``
symbol as a pictograph; install ``regex`` when that matters.

**Lam-alef.**  UAX #29 treats a lam and the alef after it as two clusters, but
every Arabic font draws them as one mandatory ligature, and cutting between
them leaves a lam in a shape the reader never saw in the full title.  A lam,
with any harakat on it, is therefore counted and kept together with a
following alef (``ا``, ``أ``, ``إ``, ``آ`` or ``ٱ``) as one unit, with or
without ``regex``.  A ZWNJ after the lam prevents the ligature and keeps the
two apart.

In both modes the twelve Unicode ``Bidi_Control`` characters are never part
of a cluster and never count towards the length.
"""

from __future__ import annotations

import importlib
import operator
import re
import unicodedata
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast

from .bidi import (
    BIDI_CONTROL_CHARS,
    FSI,
    LRE,
    LRI,
    LRO,
    PDF,
    PDI,
    RLE,
    RLI,
    RLM,
    RLO,
    _char_class,
)

if TYPE_CHECKING:
    from django.utils.functional import _StrOrPromise

__all__ = ["truncate_text", "truncated_display"]

Unit = Literal["chars", "words"]

_UNITS = ("chars", "words")

# Token kinds.
_TEXT = "text"  # one grapheme cluster; the only kind that is counted
_OPEN = "open"  # LRI, RLI, FSI, LRE, RLE, LRO, RLO
_CLOSE = "close"  # PDI, PDF
_MARK = "mark"  # LRM, RLM, ALM: kept, never counted

_Token = tuple[str, str]

_ISOLATE_OPENERS = frozenset({LRI, RLI, FSI})
_CLOSER_FOR = {LRI: PDI, RLI: PDI, FSI: PDI, LRE: PDF, RLE: PDF, LRO: PDF, RLO: PDF}
_PAIRED_CONTROLS = frozenset(_CLOSER_FOR) | {PDI, PDF}
_KIND_FOR = {
    char: _OPEN if char in _CLOSER_FOR else _CLOSE if char in _PAIRED_CONTROLS else _MARK
    for char in BIDI_CONTROL_CHARS
}
_CONTROL_SPLIT = re.compile("([" + "".join(sorted(BIDI_CONTROL_CHARS)) + "])")
_PAIRED_TABLE = str.maketrans("", "", "".join(_PAIRED_CONTROLS))


# ---------------------------------------------------------------------------
# Grapheme clusters
# ---------------------------------------------------------------------------


def _load_grapheme_pattern() -> Any | None:
    """``regex.compile(r"\\X")`` when the optional package is importable."""
    try:
        regex = importlib.import_module("regex")
    except ImportError:
        return None
    return regex.compile(r"\X")


_GRAPHEME_PATTERN = _load_grapheme_pattern()

_ZWNJ = 0x200C
# Extend characters that are not combining marks by general category: Thai and
# Lao SARA AM and the halfwidth katakana sound marks.
_EXTRA_EXTEND = frozenset({0x0E33, 0x0EB3, 0xFF9E, 0xFF9F})
# Prepend characters with general category Cf, chiefly the Arabic number signs
# and the end-of-ayah mark.  They join the character that follows them.
_PREPEND = frozenset({*range(0x0600, 0x0606), 0x06DD, 0x070F, 0x0890, 0x0891, 0x08E2})
_PREPEND |= {0x110BD, 0x110CD}
# Pictographs used in emoji ZWJ sequences whose general category is not So.
_EXTRA_PICTOGRAPHS = frozenset({0x203C, 0x2049, 0x2139, 0x2194, 0x2934, 0x2935, 0x3030, 0x303D})
_MARK_CATEGORIES = frozenset({"Mn", "Me", "Mc"})
_CONTROL_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})


def _break_class(char: str) -> str:
    """A coarse ``Grapheme_Cluster_Break`` value for the fallback segmenter."""
    codepoint = ord(char)
    if char == "\r":
        return "CR"
    if char == "\n":
        return "LF"
    if codepoint == 0x200D:
        return "ZWJ"
    if (
        codepoint == _ZWNJ
        or 0x1F3FB <= codepoint <= 0x1F3FF  # emoji skin-tone modifiers
        or 0xE0020 <= codepoint <= 0xE007F  # tag characters (subdivision flags)
        or codepoint in _EXTRA_EXTEND
    ):
        return "Extend"
    if 0x1F1E6 <= codepoint <= 0x1F1FF:
        return "RI"
    if codepoint in _PREPEND:
        return "Prepend"
    category = unicodedata.category(char)
    if category in _MARK_CATEGORIES:
        return "Extend"
    if category in _CONTROL_CATEGORIES:
        return "Control"
    if 0x1100 <= codepoint <= 0x115F or 0xA960 <= codepoint <= 0xA97C:
        return "L"
    if 0x1160 <= codepoint <= 0x11A7 or 0xD7B0 <= codepoint <= 0xD7C6:
        return "V"
    if 0x11A8 <= codepoint <= 0x11FF or 0xD7CB <= codepoint <= 0xD7FB:
        return "T"
    if 0xAC00 <= codepoint <= 0xD7A3:
        return "LV" if (codepoint - 0xAC00) % 28 == 0 else "LVT"
    if category == "So" or 0x1F000 <= codepoint <= 0x1FAFF or codepoint in _EXTRA_PICTOGRAPHS:
        return "Pict"
    return "Other"


_HARD_BREAKS = frozenset({"CR", "LF", "Control"})
_HANGUL_JOINS = {
    "L": frozenset({"L", "V", "LV", "LVT"}),
    "LV": frozenset({"V", "T"}),
    "V": frozenset({"V", "T"}),
    "LVT": frozenset({"T"}),
    "T": frozenset({"T"}),
}


def _fallback_graphemes(text: str) -> list[str]:
    """Split ``text`` into grapheme clusters without the ``regex`` package.

    See the module docstring for what this approximation of UAX #29 keeps
    together and what it leaves out.
    """
    clusters: list[str] = []
    previous = ""
    pictograph = False  # the current cluster is a pictograph plus Extend*
    joiner_after_pictograph = False  # ... followed by exactly one ZWJ
    indicators = 0  # regional indicators in the current cluster
    for char in text:
        current = _break_class(char)
        if previous == "CR" and current == "LF":
            join = True
        elif not previous or previous in _HARD_BREAKS or current in _HARD_BREAKS:
            join = False
        elif current in _HANGUL_JOINS.get(previous, ()):
            join = True
        elif current in ("Extend", "ZWJ") or previous == "Prepend":
            join = True
        elif current == "Pict" and joiner_after_pictograph:
            join = True
        else:
            join = current == "RI" and previous == "RI" and indicators == 1

        joiner_after_pictograph = current == "ZWJ" and pictograph
        if current == "Pict":
            pictograph = True
        elif current != "Extend":
            pictograph = False
        if current == "RI":
            indicators = indicators + 1 if join else 1
        else:
            indicators = 0

        if join:
            clusters[-1] += char
        else:
            clusters.append(char)
        previous = current
    return clusters


_LAM = "\u0644"
_ALEFS = frozenset("\u0622\u0623\u0625\u0627\u0671")
_ZWNJ_CHAR = chr(_ZWNJ)


def _graphemes(text: str) -> list[str]:
    """The units ``truncate_text`` counts: grapheme clusters, lam-alef joined."""
    clusters: list[str]
    if _GRAPHEME_PATTERN is not None:
        clusters = _GRAPHEME_PATTERN.findall(text)
    else:
        clusters = _fallback_graphemes(text)
    if _LAM not in text:
        return clusters
    units: list[str] = []
    lam_pending = False  # the last unit is a lam that can still take its alef
    for cluster in clusters:
        if lam_pending and cluster[0] in _ALEFS:
            units[-1] += cluster
            lam_pending = False
        else:
            units.append(cluster)
            lam_pending = cluster[0] == _LAM and _ZWNJ_CHAR not in cluster
    return units


# ---------------------------------------------------------------------------
# Bidi controls
# ---------------------------------------------------------------------------


def _tokenize(text: str) -> list[_Token]:
    """Split ``text`` into bidi controls and grapheme clusters."""
    tokens: list[_Token] = []
    for index, part in enumerate(_CONTROL_SPLIT.split(text)):
        if index % 2:
            tokens.append((part, _KIND_FOR[part]))
        elif part:
            tokens.extend((cluster, _TEXT) for cluster in _graphemes(part))
    return tokens


def _balance(tokens: list[_Token]) -> list[_Token]:
    """Make the paired controls nest like brackets.

    A ``PDI`` or ``PDF`` with nothing to close is dropped.  A ``PDI`` closes
    the nearest isolate and, as in UAX #9, any embedding opened inside it; the
    ``PDF`` characters that step implies are written out.  A ``PDF`` cannot
    reach across an isolate.  Whatever is still open at the end is closed.
    """
    balanced: list[_Token] = []
    stack: list[str] = []
    for token in tokens:
        cluster, kind = token
        if kind == _OPEN:
            stack.append(cluster)
        elif kind == _CLOSE:
            if cluster == PDI:
                if not any(opener in _ISOLATE_OPENERS for opener in stack):
                    continue
                while stack.pop() not in _ISOLATE_OPENERS:
                    balanced.append((PDF, _CLOSE))
            elif stack and stack[-1] not in _ISOLATE_OPENERS:
                stack.pop()
            else:
                continue
        balanced.append(token)
    balanced.extend((_CLOSER_FOR[opener], _CLOSE) for opener in reversed(stack))
    return balanced


def _outer_opener(tokens: list[_Token]) -> str | None:
    """The opener that encloses all of ``tokens``, which must be balanced."""
    if not tokens or tokens[0][1] != _OPEN:
        return None
    depth = 0
    for _cluster, kind in tokens[:-1]:
        if kind == _OPEN:
            depth += 1
        elif kind == _CLOSE:
            depth -= 1
            if depth == 0:
                return None
    return tokens[0][0]


def _unit_ends(tokens: list[_Token], unit: str) -> list[int]:
    """For each character or word, the number of tokens up to its end."""
    if unit == "chars":
        return [index + 1 for index, (_cluster, kind) in enumerate(tokens) if kind == _TEXT]
    ends: list[int] = []
    in_word = False
    for index, (cluster, kind) in enumerate(tokens):
        if kind != _TEXT:
            continue
        if cluster.isspace():
            in_word = False
        elif in_word:
            ends[-1] = index + 1
        else:
            in_word = True
            ends.append(index + 1)
    return ends


def _direction_hint(tokens: list[_Token]) -> str:
    """``RLM`` when an ``FSI`` around ``tokens`` would wrongly resolve to LTR.

    ``FSI`` takes its direction from the first strong character and skips the
    contents of nested isolates.  Text that is right-to-left only *inside*
    isolates would therefore be laid out left-to-right, with the ellipsis on
    the right.  A leading right-to-left mark gives ``FSI`` the answer.
    """
    depth = 0
    nested = ""
    for cluster, kind in tokens:
        if kind == _OPEN:
            depth += cluster in _ISOLATE_OPENERS
        elif kind == _CLOSE:
            depth -= cluster == PDI
        else:
            strong = next((cls for cls in map(_char_class, cluster) if cls in "LR"), "")
            if strong and depth == 0:
                return ""
            nested = nested or strong
    return RLM if nested == "R" else ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def truncate_text(
    value: Any,
    length: int,
    *,
    unit: Unit = "chars",
    ellipsis: str = "\u2026",
    isolate: bool = True,
) -> str:
    """Shorten ``value`` to ``length`` characters or words without breaking it.

    ``unit="chars"`` counts grapheme clusters, with a lam-alef ligature as
    one, so a letter keeps its harakat and a lam-alef, an emoji ZWJ sequence
    or a flag is never cut in half.  The ellipsis counts towards ``length``,
    exactly as in Django's ``truncatechars``.

    ``unit="words"`` keeps the first ``length`` words and then appends the
    ellipsis, which is not counted.  A word is a run of clusters with no
    Unicode whitespace in it, so a Persian word containing a ZWNJ is one
    word.  The spacing between the words that are kept is not changed.

    Text that already fits is returned unchanged: no ellipsis and no isolate
    are added.  The one exception is text whose bidi controls are unbalanced,
    which is repaired as described below.

    Bidi controls never count towards ``length`` and the result is always
    balanced.  The paired controls (``LRI``, ``RLI``, ``FSI``, ``PDI``,
    ``LRE``, ``RLE``, ``PDF``, ``LRO``, ``RLO``) that are well formed are
    kept, a ``PDI`` or ``PDF`` with nothing to close is stripped, and
    everything the cut leaves open is closed before the ellipsis.  The marks
    ``LRM``, ``RLM`` and ``ALM`` are kept.

    With ``isolate=True`` (the default) the shortened text is wrapped in
    ``FSI``...``PDI``.  The ellipsis is then laid out in the direction of the
    text itself: on the left of Arabic text and on the right of English text,
    whatever the direction of the page and even when the cut lands in a Latin
    run inside Arabic.  Input that is already wrapped in one isolate keeps
    that isolate, with the ellipsis inside it, and is not wrapped again.
    ``FSI`` skips nested isolates when it looks for the first strong
    character, so text that is right-to-left only inside nested isolates gets
    an ``RLM`` right after the ``FSI``.

    ``length`` must be a non-negative integer.  A ``length`` of ``0`` gives
    ``""`` for text that does not fit, and ``1`` leaves room for the ellipsis
    alone.  ``None`` becomes ``""``; other non-string values are converted
    with ``str()``.  Plain text in, plain text out: escape the result before
    marking it safe, or use the ``bidi_truncatechars`` and
    ``bidi_truncatewords`` template filters.
    """
    if unit not in _UNITS:
        raise ValueError(f"unit must be 'chars' or 'words'; got {unit!r}")
    limit = operator.index(length)
    if limit < 0:
        raise ValueError(f"length must not be negative; got {length!r}")
    if value is None:
        return ""
    text: str = value if isinstance(value, str) else str(value)

    # Controls are not counted and a cluster or a word is at least one code
    # point, so this covers most cells without segmenting anything.
    if len(text) <= limit and not _CONTROL_SPLIT.search(text):
        return text

    tokens = _balance(_tokenize(text))
    ends = _unit_ends(tokens, unit)
    if len(ends) <= limit:
        repaired = "".join(cluster for cluster, _kind in tokens)
        return text if repaired == text else repaired
    if limit == 0:
        return ""

    ellipsis = ellipsis.translate(_PAIRED_TABLE)
    keep = limit
    if unit == "chars":
        # The ellipsis takes its share of the length, and all of it at most.
        marks = _tokenize(ellipsis)
        mark_ends = _unit_ends(marks, "chars")
        if len(mark_ends) > limit:
            ellipsis = "".join(cluster for cluster, _kind in marks[: mark_ends[limit - 1]])
        keep = max(limit - len(mark_ends), 0)

    # The cut falls right after a counted unit, so no opener is kept without
    # text after it -- except the one that encloses the whole value, which
    # stays even when only the ellipsis is left inside it.
    outer = _outer_opener(tokens)
    floor = 1 if outer else 0
    kept = tokens[: max(ends[keep - 1] if keep else 0, floor)]
    stack: list[str] = []
    for cluster, kind in kept:
        if kind == _OPEN:
            stack.append(cluster)
        elif kind == _CLOSE:
            stack.pop()

    closers = "".join(_CLOSER_FOR[opener] for opener in reversed(stack[floor:]))
    body = "".join(cluster for cluster, _kind in kept[floor:]) + closers + ellipsis
    if outer:
        hint = _direction_hint(kept[1:]) if outer == FSI else ""
        body = outer + hint + body + _CLOSER_FOR[outer]
        if outer in _ISOLATE_OPENERS:
            return body
    if not isolate:
        return body
    return FSI + _direction_hint(kept) + body + PDI


class _TruncatedDisplay(Protocol):
    """A ``list_display`` callable, with the attributes the admin reads."""

    __name__: str
    short_description: _StrOrPromise
    admin_order_field: str | None

    def __call__(self, obj: Any) -> str | None: ...


def _path(field_name: str) -> list[str]:
    """The parts of a ``__`` relation path; ``"__str__"`` is a single name."""
    parts = field_name.split("__")
    return parts if all(parts) else [field_name]


def _lookup(obj: Any, field_name: str) -> Any:
    """Follow ``field_name`` from ``obj``, across ``__`` relations."""
    value = obj
    for part in _path(field_name):
        display = getattr(value, f"get_{part}_display", None)
        value = display if display is not None else getattr(value, part)
        if callable(value):
            value = value()
        if value is None:
            return None
    return value


def truncated_display(
    field_name: str,
    length: int,
    *,
    unit: Unit = "chars",
    ellipsis: str = "\u2026",
    isolate: bool = True,
    description: _StrOrPromise | None = None,
    ordering: str | Literal[False] | None = None,
) -> _TruncatedDisplay:
    """Return a ``ModelAdmin.list_display`` callable that truncates a field.

    ::

        class BookAdmin(admin.ModelAdmin):
            list_display = (truncated_display("title_ar", 40), "isbn")

    ``field_name`` is a model field, property or method without arguments,
    and may follow relations (``"publisher__name_ar"``); a field with
    ``choices`` shows its label.  ``length``, ``unit``, ``ellipsis`` and
    ``isolate`` are passed to :func:`truncate_text`.  ``None`` is returned as
    is, so the admin shows its ``empty_value_display``.

    The column stays an ordinary one:

    * ``admin_order_field`` is ``field_name``, so the header still sorts.
      Pass ``ordering="other_field"`` to sort by something else, or
      ``ordering=False`` for a property or method that the database cannot
      sort by; ``"__str__"`` is never sortable.
    * ``short_description`` is ``description`` or, when that is omitted, the
      last part of ``field_name`` with underscores replaced by spaces, which
      is what Django derives for a field without a ``verbose_name``.  The
      model is not known here, so pass ``description`` to reuse a translated
      ``verbose_name``.
    * ``__name__`` is ``field_name``, which keeps the ``column-<name>`` and
      ``field-<name>`` CSS classes and lets ``export_as_csv`` export the full
      value instead of the truncated one.
    """
    if not isinstance(field_name, str) or not field_name:
        raise ValueError("truncated_display() requires a field name")
    # Fail when the admin class is defined, not when a row is first rendered.
    truncate_text("", length, unit=unit)

    def display(obj: Any) -> str | None:
        value = _lookup(obj, field_name)
        if value is None:
            return None
        return truncate_text(value, length, unit=unit, ellipsis=ellipsis, isolate=isolate)

    display.__name__ = field_name
    column = cast("_TruncatedDisplay", display)
    if description is None:
        description = _path(field_name)[-1].replace("_", " ").strip()
    column.short_description = description
    if ordering is None:
        # A dunder name such as "__str__" is not something a query can sort by.
        ordering = not field_name.startswith("__") and field_name
    column.admin_order_field = ordering or None
    return column
