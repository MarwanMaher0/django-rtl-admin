"""Arabic personal names: parsing, formatting, a model field and an admin mixin.

Forms, letters and government data keep a person's name in one string, while
the paperwork behind them needs the parts: the given name, the father and the
grandfather (linked by ``bin`` / ``ibn`` / ``bint`` and their Arabic spellings
``بن`` / ``ابن`` / ``بنت``, with or without hamza and with or without
tashkeel), the family name with its ``Al`` / ``Al-`` / ``Aal`` prefix, a kunya
(``Abu`` / ``Umm``), a laqab (``عبد الله``, ``… الدين``, ``… الله``) and a
nisba (an ``al-…i`` adjective used as a family name).

``split_arabic_name(text, style=...)`` returns a frozen :class:`ArabicName`
that keeps compound names together and never guesses: every part it cannot
assign stays in ``raw`` and is flagged through :attr:`ArabicName.ambiguous`.
``format_arabic_name`` renders the parts in five styles, ``transliterate_name``
renders them in Latin through the public ``romanize_arabic`` helper,
:class:`ArabicNameField` stores the original string and exposes
``<field>_parts`` on each model instance, and :class:`ArabicNameAdminMixin`
adds folded admin search plus a short-style list column. System check
``rtl_admin.E014`` validates ``arabic_name_fields``.

Pure Python, no new dependency and no raw SQL.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

from django import forms
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.utils.functional import lazy
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy

from .romanize import Scheme, romanize_arabic
from .search import ArabicSearchMixin, normalize_arabic

if TYPE_CHECKING:
    from django.core.checks import CheckMessage
    from django.http import HttpRequest

    _Display = str | Callable[[Any], str | bool]
    _ListDisplay = list[_Display] | tuple[_Display, ...]

#: The rendering styles shared by :func:`format_arabic_name`,
#: :func:`transliterate_name` and the ``style`` argument of
#: :func:`split_arabic_name`.
NameStyle = Literal["full", "quad", "triple", "short", "formal-letter"]
STYLES: tuple[NameStyle, ...] = ("full", "quad", "triple", "short", "formal-letter")

#: How many of the four core parts each ``split_arabic_name`` style extracts,
#: as indices into ``(given, father, grandfather, family)``. A part the style
#: does not extract stays in ``raw`` and flags the name as ambiguous, so no
#: renderer can silently drop it.
_EXTRACTED_PARTS: dict[NameStyle, tuple[int, ...]] = {
    "short": (0, 3),
    "triple": (0, 1, 3),
    "quad": (0, 1, 2, 3),
    "full": (0, 1, 2, 3),
    "formal-letter": (0, 1, 2, 3),
}

#: Kunya markers after :func:`normalize_arabic` folding: أبو, ابو and آبو fold
#: onto ``ابو``; أم and ام fold onto ``ام``; tashkeel is stripped either way.
KUNYA_MARKERS = frozenset({"ابو", "ام"})
#: The Latin spellings accepted for the same markers (case-insensitively).
LATIN_KUNYA_MARKERS = frozenset({"abu", "umm"})

#: Patronymic connectors after folding: بن, ابن, إبن, ابْن, بنت and بِنْت.
CONNECTORS = frozenset({"بن", "ابن", "بنت"})
#: The Latin spellings accepted for the same connectors (case-insensitively).
LATIN_CONNECTORS = frozenset({"bin", "ibn", "bint"})

#: A laqab written as a leading word, glued to the token after it so
#: ``عبد الرحمن`` stays one name element.
LAQAB_PREFIXES = frozenset({"عبد"})
#: The Latin spelling of the same prefix (case-insensitively).
LATIN_LAQAB_PREFIXES = frozenset({"abd"})

#: A laqab written as a trailing word, glued to the token before it so
#: ``نور الدين`` and ``جلال الله`` stay one name element.
LAQAB_SUFFIXES = frozenset({"الدين", "الله", "الرحمن", "الرحيم", "العابدين"})
#: The Latin spellings of the same suffixes (case-insensitively).
LATIN_LAQAB_SUFFIXES = frozenset({"al-din", "allah", "al-rahman", "al-rahim"})

#: The family-name prefixes written with a hyphen or directly attached.
_HYPHENATED_FAMILY_PREFIXES = ("aal-", "al-")
#: The bare Latin family prefixes, only when they stand on their own.
_BARE_FAMILY_PREFIXES = ("aal", "al")

#: Any Arabic-script character: decides whether a name uses the ``بن`` or the
#: ``bin`` joiner when it is rendered.
#: The bare Latin family prefixes (``Al``, ``al``, ``Aal``, ``aal``) used as
#: standalone tokens; they glue to the token that follows them.
_BARE_PREFIX_TOKENS = frozenset({"al", "aal"})

_ARABIC_RE = re.compile("[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufefc]")

#: Translated labels of the parts the form widget lists under the input.
_WIDGET_LABELS = (
    (gettext_lazy("Kunya"), "kunya"),
    (gettext_lazy("Given name"), "given"),
    (gettext_lazy("Father"), "father"),
    (gettext_lazy("Grandfather"), "grandfather"),
    (gettext_lazy("Family name"), "family"),
)


# ``gettext_lazy(...) % {...}`` collapses to a plain string on the spot, so
# the translated column header is built lazily instead: the active language
# decides when the changelist header is rendered, not when the admin class
# or its column callable is created.
_short_header: Callable[[str], str] = lazy(
    lambda field_name: gettext_lazy("%(field)s (short)") % {"field": field_name},
    str,
)


@dataclass(frozen=True)
class ArabicName:
    """The parts of one Arabic personal name, as parsed from a single string.

    Every attribute keeps the text exactly as it was written: the parse
    never retypes, unfolds or guesses.

    Attributes:
        given: The given name (first element), including a glued laqab such
            as ``عبد الله`` or ``نور الدين``, and including the kunya words
            when no kunya can be confirmed.
        father: The father's name, taken from a ``بن`` / ``ابن`` / ``bint``
            link or, without connectors, from the second position.
        grandfather: The grandfather's name: the third element of a
            four-part name, or the second linked element of a chain.
        family: The family name with its prefix left attached
            (``الشمري``, ``Al-Masri``, ``آل فهد``).
        kunya: The ``Abu`` / ``Umm`` kunya, confirmed only when a real name
            follows it; otherwise the kunya words stay in :attr:`given`.
        prefix: The written family prefix (``ال``, ``آل``, ``Al``, ``Al-``,
            ``al``, ``Aal`` …), reported separately for code that wants the
            family name without it. :attr:`family` keeps it attached.
        raw: The original string, untouched. Every style except ``"short"``
            returns it unchanged when :attr:`ambiguous` is set.
        ambiguous: ``True`` when the input does not map onto this object as
            written: more elements than the four core parts can hold, a
            broken connector, an ancestry chain written out of order, a
            kunya marker inside the name, a token without letters, or
            parts the requested ``style`` chose not to extract. Everything
            the parse refused to place stays only in :attr:`raw`.

    ``laqab`` and ``nisba`` classify the parsed parts for callers that need
    the distinction.
    """

    given: str = ""
    father: str = ""
    grandfather: str = ""
    family: str = ""
    kunya: str = ""
    prefix: str = ""
    raw: str = ""
    ambiguous: bool = False

    @property
    def laqab(self) -> str:
        """The laqab when the given name is a laqab compound, else ``""``."""
        return self.given if is_laqab(self.given) else ""

    @property
    def nisba(self) -> bool:
        """Whether the family name is a nisba (an ``al-…i`` adjective)."""
        return is_nisba(self.family)


def _key(token: str) -> str:
    """Fold one token to its comparison key, leaving the original untouched."""
    return normalize_arabic(unicodedata.normalize("NFKC", token))


def _is_connector(token: str) -> bool:
    key = _key(token)
    return key in CONNECTORS or key.casefold() in LATIN_CONNECTORS


def _is_kunya_marker(token: str) -> bool:
    key = _key(token)
    return key in KUNYA_MARKERS or key.casefold() in LATIN_KUNYA_MARKERS


def _is_laqab_prefix(token: str) -> bool:
    key = _key(token)
    return key in LAQAB_PREFIXES or key.casefold() in LATIN_LAQAB_PREFIXES


def _is_laqab_suffix(token: str) -> bool:
    key = _key(token)
    return key in LAQAB_SUFFIXES or key.casefold() in LATIN_LAQAB_SUFFIXES


def _is_placeable(token: str) -> bool:
    """Whether a token holds at least one letter after normalization.

    Digits, tatweel-only and tashkeel-only tokens have no letter left once
    :func:`normalize_arabic` strips them: they are not name parts, so they
    stay in ``raw`` with ``ambiguous`` set.
    """
    return any(character.isalpha() for character in _key(token))


def _is_article(token: str) -> bool:
    """A definite article written as its own token: ``ال``, ``آل``, ``Al`` …"""
    key = _key(token).rstrip("-")
    return key in {"ال", "آل"} or key.casefold() in _BARE_PREFIX_TOKENS


def _is_abi(token: str) -> bool:
    """A bare ``أبي`` / ``Abi`` ("father of …") written as its own token."""
    key = _key(token)
    return key in {"ابي"} or key.casefold() == "abi"


def _is_glue_head(token: str) -> bool:
    """A head that always takes the word written after it.

    Kunya markers, ``عبد`` / ``Abd``, a detached article and ``أبي`` / ``Abi``
    are prefixes: the word they introduce belongs to the same element.
    """
    return (
        _is_kunya_marker(token) or _is_laqab_prefix(token) or _is_article(token) or _is_abi(token)
    )


def _compound_end(tokens: Sequence[str], index: int) -> tuple[str, int]:
    """Build the compound name that begins at ``index``.

    Returns the compound text and the index of the first token it did not
    absorb. A prefix-style head takes the word after it and keeps taking
    words while it is still a prefix (``Abd`` + ``Al`` + ``Rahman``,
    ``أبو`` + ``عبد`` + ``الله``); a plain head takes a trailing laqab
    (``صلاح`` + ``الدين``). Connectors and tokens without letters stop the
    compound either way.
    """
    unit = [tokens[index]]
    index += 1
    while index < len(tokens):
        token = tokens[index]
        if _is_connector(token) or not _is_placeable(token):
            break
        last = unit[-1]
        if _is_glue_head(last):
            unit.append(token)
        elif _is_laqab_suffix(token) and not _is_laqab_suffix(last):
            unit.append(token)
        else:
            break
        index += 1
    return " ".join(unit), index


def is_laqab(token: str) -> bool:
    """Return ``True`` when ``token`` is a recognized laqab compound.

    A laqab is a byname: either a leading theophoric word (``عبد`` plus the
    divine name, as in ``عبد الرحمن``) or a trailing one (``الدين``,
    ``الله``, ``الرحمن``, ``الرحيم``, ``العابدين``, as in ``صلاح الدين``).
    Hamza and tashkeel variants are recognized, as are the Latin spellings
    ``Abd …`` and ``… al-Din``.

    ```python
    assert is_laqab("عبد الرحمن")
    assert is_laqab("صلاح الدين")
    assert not is_laqab("محمد")
    ```
    """
    words = token.split()
    if len(words) < 2:
        return False
    return _is_laqab_prefix(words[0]) or _is_laqab_suffix(words[-1])


def is_nisba(token: str) -> bool:
    """Return ``True`` when ``token`` is a family nisba: an ``al-…i`` name.

    A nisba is an adjective used as a surname (``المصري``, ``القحطاني``,
    ``Al-Shammari``): it carries the definite-article prefix and ends in
    ``ي``, ``ى`` or ``ة`` (or a Latin ``i``). Laqabs such as ``الدين`` are
    rejected, and so is a name without the article.

    ```python
    assert is_nisba("المصري")
    assert is_nisba("Al-Shammari")
    assert not is_nisba("الحسن")
    assert not is_nisba("شمري")
    ```
    """
    word = token.strip()
    if not word or is_laqab(word) or _is_laqab_suffix(word):
        return False
    lowered = word.casefold()
    body = ""
    for prefix in (*_HYPHENATED_FAMILY_PREFIXES, *_BARE_FAMILY_PREFIXES, "ال-", "ال"):
        if lowered.startswith(prefix):
            body = word[len(prefix) :].strip()
            break
    if not body:
        return False
    last = body[-1]
    return last in "يةى" or last.casefold() == "i"


def _family_prefix(family: str) -> str:
    """The written prefix of ``family`` (``ال``, ``آل``, ``Al-``, …) or ``""``."""
    if not family:
        return ""
    if family.startswith("ال"):
        return "ال-" if family.startswith("ال-") else "ال"
    if family.startswith("آل"):
        return "آل"
    lowered = family.casefold()
    for prefix in _HYPHENATED_FAMILY_PREFIXES:
        if lowered.startswith(prefix):
            return family[: len(prefix)]
    for prefix in _BARE_FAMILY_PREFIXES:
        if lowered.startswith(prefix) and (
            len(family) == len(prefix) or not family[len(prefix)].isalpha()
        ):
            return family[: len(prefix)]
    return ""


class _Element(NamedTuple):
    """One name element and whether a ``بن``-style connector precedes it."""

    text: str
    connected: bool


def _build_elements(tokens: Sequence[str], *, head: bool = False) -> tuple[list[_Element], bool]:
    """Split tokens into name elements, gluing compound names together.

    ``head`` says a kunya unit already precedes the tokens, so a leading
    connector links to it instead of dangling. Returns the elements and
    whether the token stream is ambiguous: a connector with nothing before
    or after it, two connectors in a row, a kunya marker used inside the
    name, or a token without letters (digits, tatweel) that has nowhere to
    go and is dropped from the parts, staying in ``raw`` only.
    """
    elements: list[_Element] = []
    connected = False
    ambiguous = False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if not _is_placeable(token):
            # Digits, tatweel-only and similar tokens are not name parts.
            ambiguous = True
            index += 1
            continue
        if _is_connector(token):
            if connected or (not elements and not head):
                ambiguous = True
            connected = True
            index += 1
            continue
        if _is_kunya_marker(token):
            # A kunya marker inside the name is not a confirmed kunya: it is
            # glued to the word it introduces and the name stays flagged, so
            # no renderer can read it as an ordinary middle part.
            ambiguous = True
        text, index = _compound_end(tokens, index)
        if text == token and (_is_article(token) or _is_abi(token)):
            # A bare article or ``أبي`` with no word left to glue to cannot be
            # placed: it stays in raw only and the name is flagged.
            ambiguous = True
            connected = False
            continue
        elements.append(_Element(text, connected))
        connected = False
    if connected:
        # The name ends on a connector: the linked part was never written.
        ambiguous = True
    return elements, ambiguous


def _check_style(style: str) -> None:
    if style not in STYLES:
        raise ValueError(
            f"Unknown name style {style!r}; expected one of "
            f"{', '.join(repr(candidate) for candidate in STYLES)}."
        )


def split_arabic_name(text: str, *, style: NameStyle = "quad") -> ArabicName:
    """Split one personal-name string into its parts.

    Parameters
    ----------
    text:
        The name as written. ``None`` and whitespace-only input return an
        empty :class:`ArabicName` whose ``raw`` holds the input.
    style:
        Which core parts to extract: ``"quad"`` (the default) takes all four
        (given, father, grandfather, family), ``"triple"`` stops before the
        grandfather, and ``"short"`` keeps only the given name and the family
        name. ``"full"`` and ``"formal-letter"`` extract all four as well.
        A part the style does not extract stays in ``raw`` and flags the
        result as ambiguous, so no renderer can drop it silently.

    The parse never guesses:

    * Compound names stay together: ``عبد الله``, ``عبد الرحمن``,
      ``Abd Al Rahman``, ``… الدين``, ``… الله``, ``أبو بكر`` /
      ``أم كلثوم`` and ``أبو عبد الله`` are one element each, and a kunya
      is confirmed only when a real name follows it. A definite article or
      ``أبي`` written as its own word is glued to the name it introduces
      (``ال سعود``, ``أبي طالب``).
    * Connectors (``بن``, ``ابن``, ``إبن``, ``ابْن``, ``بنت``, ``بِنْت``,
      ``bin``, ``ibn``, ``bint``) are recognized whatever their spelling:
      hamza, tashkeel and tatweel are folded away through
      :func:`normalize_arabic` for matching, while the parts keep the
      original spelling.
    * The family prefix (``ال``, ``آل``, ``Al``, ``Al-``, ``Aal`` …) stays
      attached to the family name and is also reported in ``prefix``.
    * A name with connectors reads its linked elements as the ancestry
      chain, and the first unlinked element after it is the family name;
      without connectors, the last element is the family name and the ones
      in between fill father, then grandfather.
    * Anything else — more elements than four, a dangling connector, an
      ancestry chain written out of order, a kunya marker inside the name,
      a token without letters (digits, tatweel), or parts the ``style`` did
      not extract — stays only in ``raw`` and sets ``ambiguous``.

    ```python
    name = split_arabic_name("محمد بن علي بن أحمد الشمري")
    assert (name.given, name.father, name.grandfather) == ("محمد", "علي", "أحمد")
    assert name.family == "الشمري" and name.prefix == "ال"
    assert not name.ambiguous
    ```
    """
    _check_style(style)
    raw = text if text else ""
    if not raw.strip():
        return ArabicName(raw=raw)

    tokens = raw.split()
    candidate = ""
    rest = tokens
    # A kunya marker plus the name it introduces forms one unit, laqab and
    # all ("أبو عبد الله"). It is only confirmed as a kunya when at least
    # two further elements follow ("أبو بكر محمد الشمري"); otherwise the
    # unit is the given name itself ("أبو بكر", "أم كلثوم الزهراني").
    if tokens and _is_kunya_marker(tokens[0]):
        unit, unit_end = _compound_end(tokens, 0)
        if unit_end >= 2:
            candidate = unit
            rest = tokens[unit_end:]

    elements, ambiguous = _build_elements(rest, head=bool(candidate))
    kunya = ""
    if candidate:
        if len(elements) >= 2:
            kunya = candidate
        else:
            elements.insert(0, _Element(candidate, False))

    given = father = grandfather = family = ""
    extras = 0
    if elements:
        # A leading element that carries a connector belongs to the chain
        # (a kunya head links to it), so it is not the given name.
        start = 1 if not elements[0].connected else 0
        if start:
            given = elements[0].text
        if not any(element.connected for element in elements[start:]):
            # No connectors: the last element is the family name and the ones
            # in between fill father, then grandfather.
            remaining = elements[start:]
            family = remaining[-1].text if remaining else ""
            middle = remaining[:-1]
            if len(middle) >= 1:
                father = middle[0].text
            if len(middle) >= 2:
                grandfather = middle[1].text
            extras = max(0, len(middle) - 2)
        else:
            # Connectors: the linked elements are the ancestry chain and the
            # first unlinked element after the given name is the family.
            # Written order must hold too: an unlinked element before a
            # linked one cannot be reconstructed as given/father/family, so
            # the name is flagged instead of reordered silently.
            unlinked_seen = False
            for element in elements[start:]:
                if element.connected:
                    if unlinked_seen:
                        ambiguous = True
                    if not father:
                        father = element.text
                    elif not grandfather:
                        grandfather = element.text
                    else:
                        extras += 1
                else:
                    unlinked_seen = True
                    if not family:
                        family = element.text
                    else:
                        extras += 1
        if extras > 0:
            ambiguous = True

    if kunya and not given:
        # The kunya is all the given name there is ("أم هند بنت سعيد").
        given, kunya = kunya, ""

    parts = [given, father, grandfather, family]
    for index, value in enumerate(parts):
        if value and index not in _EXTRACTED_PARTS[style]:
            parts[index] = ""
            ambiguous = True
    given, father, grandfather, family = parts

    return ArabicName(
        given=given,
        father=father,
        grandfather=grandfather,
        family=family,
        kunya=kunya,
        prefix=_family_prefix(family),
        raw=raw,
        ambiguous=ambiguous,
    )


def _segments(name: ArabicName, style: NameStyle) -> list[tuple[str, bool]]:
    """The parts to render for ``style``, as ``(text, chained_before)`` pairs."""
    if style == "short":
        return [(text, False) for text in (name.given, name.family) if text]
    segments: list[tuple[str, bool]] = []
    if style in ("full", "formal-letter") and name.kunya:
        segments.append((name.kunya, False))
    if name.given:
        segments.append((name.given, False))
    chained = style in ("quad", "full", "triple")
    if name.father:
        segments.append((name.father, chained))
    if name.grandfather and style != "triple":
        segments.append((name.grandfather, chained))
    if name.family:
        segments.append((name.family, False))
    return segments


def format_arabic_name(name: ArabicName, style: NameStyle) -> str:
    """Render the parts of ``name`` in one of the five styles.

    | Style | Parts | Joining |
    | --- | --- | --- |
    | ``"full"`` | kunya, given, father, grandfather, family | ``بن`` between linked parts |
    | ``"formal-letter"`` | every part, for a form or letter template | a space |
    | ``"quad"`` | given, father, grandfather, family | ``بن`` between linked parts |
    | ``"triple"`` | given, father, family | ``بن`` between given and father |
    | ``"short"`` | given, family | a space |

    A name parsed from Latin-only text is joined with ``bin`` instead of
    ``بن``. When the name is flagged ambiguous, every style except
    ``"short"`` returns :attr:`ArabicName.raw` unchanged: the missing parts
    are not guessed. An empty name renders as ``raw`` (usually ``""``).

    ```python
    name = split_arabic_name("أبو بكر محمد بن علي الشمري")
    assert format_arabic_name(name, "quad") == "محمد بن علي الشمري"
    assert format_arabic_name(name, "short") == "محمد الشمري"
    ```
    """
    _check_style(style)
    segments = _segments(name, style)
    if not segments or (name.ambiguous and style != "short"):
        return name.raw
    joiner = " بن " if any(_ARABIC_RE.search(text) for text, _ in segments) else " bin "
    rendered = [segments[0][0]]
    for text, chained in segments[1:]:
        rendered.append((joiner if chained else " ") + text)
    return "".join(rendered)


def transliterate_name(
    name: ArabicName, *, scheme: Scheme = "simple", style: NameStyle = "full"
) -> str:
    """Latin transliteration of the same parts, through ``romanize_arabic``.

    Every stored part is romanized with the package's existing
    :func:`django_rtl_admin.romanize_arabic` (``"simple"`` by default, or
    ``"icao"`` for the passport-style table) and the linked parts are joined
    with ``bin``, the Latin spelling of ``بن``. The ``style`` argument picks
    the same parts as :func:`format_arabic_name`; an ambiguous name falls
    back to its romanized ``raw`` text.

    ```python
    name = split_arabic_name("محمد بن علي الشمري")
    assert transliterate_name(name, style="short") == "Mhmd Ash-Shmri"
    ```
    """
    _check_style(style)
    segments = _segments(name, style)
    if not segments or (name.ambiguous and style != "short"):
        return romanize_arabic(name.raw, scheme=scheme)
    romanized = [romanize_arabic(text, scheme=scheme) for text, _ in segments]
    output = [romanized[0]]
    for index in range(1, len(segments)):
        chained = segments[index][1]
        output.append((" bin " if chained else " ") + romanized[index])
    return "".join(output)


class ArabicNameWidget(forms.TextInput):
    """Text input that shows the parsed parts read-only underneath, in RTL.

    The parts are rendered on the server from the value, so they are readable
    without JavaScript and appear as soon as the form comes back with a
    value. Only the parts the parser is sure about are listed, each label
    translated into the active language, and the wrapper carries ``dir="rtl"``.
    """

    class Media:
        css = {"all": ("django_rtl_admin/css/name-parts.css",)}

    def render(
        self, name: str, value: Any, attrs: dict[str, Any] | None = None, renderer: Any = None
    ) -> SafeString:
        html = super().render(name, value, attrs, renderer)
        text = "" if value is None else value if isinstance(value, str) else str(value)
        parsed = split_arabic_name(text)
        rows: list[tuple[Any, str]] = []
        for label, attribute in _WIDGET_LABELS:
            part = getattr(parsed, attribute)
            if part:
                rows.append((label, part))
        if not rows:
            return SafeString(str(html))
        widget_id = (attrs or {}).get("id", "")
        id_html = format_html(' id="{}"', f"{widget_id}_parts") if widget_id else SafeString("")
        block = format_html(
            '<div class="rtl-admin-name-parts"{} dir="rtl"><dl>{}</dl></div>',
            id_html,
            format_html_join("", "<dt>{}</dt><dd>{}</dd>", rows),
        )
        return SafeString(f"{html}{block}")


class _PartsDescriptor:
    """Read-only ``<field>_parts`` attribute returning an :class:`ArabicName`."""

    def __init__(self, field_name: str) -> None:
        self.field_name = field_name

    def __get__(self, instance: Any, owner: type | None = None) -> Any:
        if instance is None:
            return self
        value = getattr(instance, self.field_name, None)
        return split_arabic_name("" if value is None else str(value))


class ArabicNameField(models.CharField):
    """Model field storing the original name string and exposing its parts.

    The column and the stored value are untouched: one text column holding
    whatever was entered. The form widget is :class:`ArabicNameWidget`, and
    each model instance gains a read-only ``<name>_parts`` attribute holding
    the parsed :class:`ArabicName`:

    ```python
    class Resident(models.Model):
        full_name = ArabicNameField(max_length=200)

    resident = Resident.objects.create(full_name="محمد بن علي الشمري")
    assert resident.full_name == "محمد بن علي الشمري"
    assert resident.full_name_parts.given == "محمد"
    assert resident.full_name_parts.family == "الشمري"
    ```
    """

    def contribute_to_class(self, cls: type, name: str, private_only: bool = False) -> None:
        super().contribute_to_class(cls, name, private_only=private_only)
        parts_name = f"{name}_parts"
        if not hasattr(cls, parts_name):
            setattr(cls, parts_name, _PartsDescriptor(name))

    def formfield(self, **kwargs: Any) -> Any:
        # Django's admin hands every text field its own input widget (the
        # ``vTextField`` styling). The parts block below the input is the
        # point of this field, so this widget takes over and carries the
        # attributes the caller supplied over to its own markup.
        widget = kwargs.get("widget")
        if widget is not None:
            instance = widget() if isinstance(widget, type) else widget
            if isinstance(instance, forms.TextInput) and not isinstance(instance, ArabicNameWidget):
                kwargs["widget"] = ArabicNameWidget(attrs=dict(instance.attrs or {}))
        kwargs.setdefault("widget", ArabicNameWidget)
        return super().formfield(**kwargs)


class ArabicNameAdminMixin(ArabicSearchMixin):
    """Search name fields with Arabic folding and list them in short style.

    Set ``arabic_name_fields`` to text field names holding whole personal
    names (typically :class:`ArabicNameField` columns). The mixin:

    * adds each field to the normalized search, reusing
      :class:`django_rtl_admin.ArabicSearchMixin` and therefore
      ``normalize_arabic`` folding, so a term matches the given name or the
      family name as written in the stored string under any hamza, tashkeel
      or digit spelling;
    * appends a read-only ``<field>_short`` column rendering
      :func:`format_arabic_name(name, "short")`.

    Invalid configuration is reported by system check ``rtl_admin.E014``.
    """

    arabic_name_fields: Sequence[str] = ()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        fields = getattr(cls, "arabic_name_fields", ())
        if isinstance(fields, (str, bytes, bytearray)) or not isinstance(fields, Sequence):
            return
        for field_name in fields:
            if not isinstance(field_name, str):
                continue
            attr_name = f"{field_name}_short"
            # Attach a real method on the subclass so admin.E108 / admin.E035
            # checks and IDE tools see the attribute, without clobbering any
            # method of the same name already defined by the user.
            if not hasattr(cls, attr_name):
                setattr(cls, attr_name, _make_short_column_method(field_name))

    def _arabic_name_field_names(self) -> tuple[str, ...]:
        fields = self.arabic_name_fields
        if isinstance(fields, (str, bytes, bytearray)) or not isinstance(fields, Sequence):
            return ()
        return tuple(name for name in fields if isinstance(name, str))

    def _has_custom_column(self, attr_name: str) -> bool:
        existing = getattr(type(self), attr_name, None)
        return existing is not None and not getattr(existing, "_is_rtl_name_column", False)

    def _short_column(self, field_name: str) -> Callable[..., str]:
        # A plain one-argument display callable, for when the class attribute
        # is missing (arabic_name_fields set after class creation).
        cache: dict[str, Callable[..., str]] = self.__dict__.setdefault("_name_columns", {})
        column = cache.get(field_name)
        if column is None:

            def _display(obj: Any) -> str:
                value = getattr(obj, field_name, None)
                parsed = split_arabic_name("" if value is None else str(value))
                return format_arabic_name(parsed, "short")

            _display.__name__ = f"{field_name}_short"
            _display.short_description = _short_header(field_name)  # type: ignore[attr-defined]
            _display.admin_order_field = field_name  # type: ignore[attr-defined]
            cache[field_name] = _display
            column = _display
        return column

    def get_search_fields(self, request: HttpRequest) -> tuple[str, ...]:
        # The stored column holds the whole name, so the normalized substring
        # lookup finds both the given name and the family name. ArabicSearchMixin
        # reads arabic_search_fields from its own instance, so the merged tuple
        # is handed to a shallow copy: this admin's attribute is never changed
        # by serving a request.
        names = self._arabic_name_field_names()
        current = self.arabic_search_fields
        if (
            not names
            or isinstance(current, (str, bytes, bytearray))
            or not isinstance(current, Sequence)
        ):
            return super().get_search_fields(request)
        missing = tuple(name for name in names if name not in current)
        if not missing:
            return super().get_search_fields(request)
        proxy = copy.copy(self)
        proxy.arabic_search_fields = (*current, *missing)
        return ArabicSearchMixin.get_search_fields(proxy, request)

    def get_list_display(self, request: HttpRequest) -> _ListDisplay:
        entries: list[_Display] = list(super().get_list_display(request))
        for field_name in self._arabic_name_field_names():
            attr_name = f"{field_name}_short"
            if attr_name in entries:
                continue
            if self._has_custom_column(attr_name):
                # The subclass defined its own method with that name.
                entries.append(attr_name)
                continue
            column = self._short_column(field_name)
            if column not in entries:
                entries.append(column)
        return entries


def _make_short_column_method(field_name: str) -> Callable[..., str]:
    """Build a real ``ModelAdmin`` display method for ``field_name``."""

    def _method(self: Any, obj: Any) -> str:
        value = getattr(obj, field_name, None)
        parsed = split_arabic_name("" if value is None else str(value))
        return format_arabic_name(parsed, "short")

    _method.__name__ = f"{field_name}_short"
    _method.short_description = _short_header(field_name)  # type: ignore[attr-defined]
    _method.admin_order_field = field_name  # type: ignore[attr-defined]
    _method._is_rtl_name_column = True  # type: ignore[attr-defined]
    return _method


def check_arabic_name_admin(model_admin: Any) -> list[CheckMessage]:
    """Validate ``arabic_name_fields`` on a registered ``ModelAdmin`` (E014)."""
    fields = getattr(model_admin, "arabic_name_fields", ())
    hint = "Set arabic_name_fields to a list or tuple of CharField or TextField names."
    if not isinstance(fields, Sequence) or isinstance(fields, (str, bytes, bytearray)):
        return [
            Error(
                "arabic_name_fields must be a sequence of field names.",
                hint=hint,
                obj=type(model_admin),
                id="rtl_admin.E014",
            )
        ]
    issues: list[CheckMessage] = []
    for name in fields:
        field: Any = None
        if isinstance(name, str):
            try:
                field = model_admin.opts.get_field(name)
            except FieldDoesNotExist:
                field = None
        if not isinstance(name, str) or field is None:
            issues.append(
                Error(
                    f"arabic_name_fields entry {name!r} names a missing field "
                    f"on {model_admin.opts.label}.",
                    hint="Use the name of a text field that exists on this model.",
                    obj=type(model_admin),
                    id="rtl_admin.E014",
                )
            )
            continue
        if not isinstance(field, (models.CharField, models.TextField)):
            issues.append(
                Error(
                    f"arabic_name_fields entry {name!r} is not a text field "
                    f"on {model_admin.opts.label}.",
                    hint=hint,
                    obj=type(model_admin),
                    id="rtl_admin.E014",
                )
            )
    return issues


__all__ = [
    "STYLES",
    "ArabicName",
    "ArabicNameAdminMixin",
    "ArabicNameField",
    "ArabicNameWidget",
    "NameStyle",
    "check_arabic_name_admin",
    "format_arabic_name",
    "is_laqab",
    "is_nisba",
    "split_arabic_name",
    "transliterate_name",
]
