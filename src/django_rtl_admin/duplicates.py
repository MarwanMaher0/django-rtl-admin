"""Phonetic suggestions for reviewing duplicate Arabic names, not identity checks."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from django.contrib.admin import action
from django.contrib.admin.utils import label_for_field, quote
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, PermissionDenied
from django.db import models
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext_lazy

from .romanize import romanize_arabic

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from django.contrib.admin import ModelAdmin
    from django.core.checks import CheckMessage
    from django.db.models import QuerySet
    from django.http import HttpRequest

    _Base = ModelAdmin[Any]
else:
    _Base = object

_Model = TypeVar("_Model", bound=models.Model)
_DEFAULT_LIMIT = 500
_DEFAULT_THRESHOLD = 0.85
_PREFIX_LENGTH = 2
_ARABIC_FORMS = str.maketrans("أإآٱؤئىیكة", "ااااويييكه")
_LATIN_DIGRAPHS = str.maketrans({"ḫ": "kh", "ḵ": "kh", "š": "sh", "ġ": "gh", "ṯ": "th", "ḏ": "dh"})
_IGNORABLE = frozenset("ـ'’‘ʼʾʿ")
_WORD = re.compile(r"[^\W_]+")
_ARABIC = re.compile(r"[\u0621-\u064a]")
_PARTICLES = frozenset(
    {
        "ال",
        "ابن",
        "بن",
        "بنت",
        "ابو",
        "ام",
        "al",
        "el",
        "ul",
        "ibn",
        "abn",
        "bn",
        "bin",
        "ben",
        "bint",
        "bnt",
        "abu",
        "abo",
        "abou",
        "umm",
    }
)
# The Latin spellings that the simple scheme uses for Arabic sun letters.
_SUN_SOUND = r"(?:th|dh|sh|[tdrzsln])"
_ASSIMILATED_ARTICLE = re.compile(rf"a({_SUN_SOUND})$")
_JOINED_ABD = re.compile(rf"^abd(?:[aeu]l|[aeu]({_SUN_SOUND})(?=\1))")
_JOINED_ARTICLE = re.compile(r"^[ae]l(?!y+$)(?=[bcdfghjklmnpqrstvwxyz])")  # Aly is not al-Y.
_DOUBLES = re.compile(r"(kh|sh|th|dh|gh|.)\1+")
_FINAL_H = re.compile(r"(?<![kstdg])h+$")
_VOWELS = re.compile(r"([aeiouyw]+)")
_FRONT_VOWEL = re.compile(r"[ae][iy]|ee|ii")
_ROUND_VOWEL = re.compile(r"[ouw]")
_DIGRAPHS = ("kh", "sh", "th", "dh", "gh")
_COLLAPSE_DIGRAPH = re.compile(r"([kstdg])h")
_AMR = re.compile(r"[ao]mr(?:o|u|ou|w)")
# Marker vowels are a weak cue: Latin spellings often omit the medial "i" that
# Arabic ya writes (Karim/كريم), so dropping one costs half an edit.
_SOFT_COST = {"i": 0.5}
# A digraph that matches only after folding (Khaled/Kaled) scores a little lower.
_DIGRAPH_FACTOR = 0.95


def _phonetic_word(word: str) -> str:
    word = _FINAL_H.sub("", word)
    onset = word[:1] if word.startswith(("y", "w")) else ""
    parts = _VOWELS.split(word[len(onset) :])
    if not any(parts[::2]):
        return onset

    # Parts alternate consonant clusters and vowel runs. Ignore the final
    # vowel run (including -iy/-ay), and mark a vowel onset without guessing
    # how it is pronounced.
    key = [onset or ("a" if not parts[0] else "")]
    last = len(parts) - (1 if parts[-1] else 3)
    first_medial = 1 if onset or parts[0] else 3
    count = len(onset)
    for i in range(0, last + 1, 2):
        cluster = parts[i]
        key.append(cluster)
        count += len(cluster)
        if first_medial <= i + 1 < last:
            vowels = parts[i + 1]
            if _FRONT_VOWEL.search(vowels) or (vowels == "i" and first_medial == last - 1):
                key.append("i")
            elif i + 1 == last - 1 and count >= 3 and _ROUND_VOWEL.search(vowels):
                key.append("u")
    return "".join(key)


def _block_prefix(key: str) -> str:
    if key.startswith(_DIGRAPHS):
        return key[0] + key[2:3]
    return key[:_PREFIX_LENGTH]


def name_key(value: str | None) -> str:
    """Return a phonetic key shared by Arabic and common Latin spellings.

    Fold Unicode presentation forms, alefs and hamza seats, yeh/alef maqsura,
    and ta marbuta/ha; discard marks, tatweel and apostrophes. Remove the
    definite article and common standalone particles, and split joined Abd
    compounds. Arabic tokens use ``romanize_arabic``'s ``simple`` scheme.
    Keep initial y/w and mark a vowel onset with ``a``. Within a word, keep
    common front-vowel spellings (such as ``ai``, ``ei``, and ``ee``) as ``i``,
    as well as a lone medial ``i``. Keep a rounded vowel (o/u/w) in the final
    syllable after at least three consonant letters. Drop other vowel runs,
    including word-final ``i``/``y``, and fold weak final h and doubled sounds.
    For example, ``علي``, ``Ali``, and ``Aly`` share ``al``; ``محمد`` and
    ``Mohamed`` share ``mhmd``, but ``محمود`` and ``Mahmoud`` give ``mhmud``.
    Word keys are joined without separators.

    Empty or fully folded-away input returns ``""``. Keys can collide and
    are not a canonical transliteration, a unique identifier, or evidence
    that two people or companies are the same.
    """
    if not value:
        return ""
    folded = unicodedata.normalize("NFKC", value).casefold().translate(_ARABIC_FORMS)
    folded = unicodedata.normalize("NFKD", folded.translate(_LATIN_DIGRAPHS))
    text = "".join(
        ch
        for ch in folded
        if ch not in _IGNORABLE
        and ch != "ء"
        and unicodedata.category(ch)[0] != "M"
        and unicodedata.category(ch) != "Cf"
    )
    words = _WORD.findall(text)
    parts: list[str] = []
    for index, word in enumerate(words):
        if word in _PARTICLES:
            continue
        if _ARABIC.search(word):
            if word == "عمرو":  # The silent waw keeps Amr apart from Omar (عمر).
                parts.append("amrw")
                continue
            if word.startswith("عبدال"):
                parts.append("abd")
                word = word[3:]
            if word != "الله":
                word = word.removeprefix("ال").removesuffix("ه")
            word = romanize_arabic(word, scheme="simple").lower().replace("-", "")
        else:
            if _AMR.fullmatch(word):
                parts.append("amrw")
                continue
            article = _ASSIMILATED_ARTICLE.fullmatch(word)
            if article and index + 1 < len(words) and words[index + 1].startswith(article[1]):
                continue
            abd = _JOINED_ABD.match(word)
            if abd:
                parts.append("abd")
                word = word[abd.end() :]
                if word in {"lah", "lh"}:
                    word = "allah"
            elif word != "allah":
                word = _JOINED_ARTICLE.sub("", word)
        parts.append(_phonetic_word(word))
    return _DOUBLES.sub(r"\1", "".join(parts))


def _edit_score(a: str, b: str) -> float:
    if len(a) < len(b):
        a, b = b, a
    previous = [0.0]
    for right in b:
        previous.append(previous[-1] + _SOFT_COST.get(right, 1.0))
    for left in a:
        skip = _SOFT_COST.get(left, 1.0)
        current = [previous[0] + skip]
        for j, right in enumerate(b, 1):
            current.append(
                min(
                    previous[j] + skip,
                    current[-1] + _SOFT_COST.get(right, 1.0),
                    previous[j - 1] + (left != right),
                )
            )
        previous = current
    return 1.0 - previous[-1] / len(a)


def _key_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    score = _edit_score(a, b)
    folded_a = _COLLAPSE_DIGRAPH.sub(r"\1", a)
    folded_b = _COLLAPSE_DIGRAPH.sub(r"\1", b)
    if (folded_a, folded_b) != (a, b):
        score = max(score, _DIGRAPH_FACTOR * _edit_score(folded_a, folded_b))
    return score


def name_similarity(a: str | None, b: str | None) -> float:
    """Return 1 minus normalized Levenshtein edit distance on the two keys.

    An insertion, deletion, or substitution costs one, except that a marker
    ``i`` costs half (Latin spellings often omit the medial ya). If the keys
    differ by kh/k, sh/s, th/t, dh/d, or gh/g, the folded keys' score times
    0.95 is used when higher. ``عمرو`` keeps its own key, so it never equals
    ``عمر``. Divide the minimum
    cost by the longer key's length; two equal nonempty keys score 1.0. If
    either key is empty, return 0.0. The calculation is symmetric and uses
    two rows of dynamic programming storage, linear in the shorter key.
    """
    return _key_similarity(name_key(a), name_key(b))


@dataclass(frozen=True)
class DuplicateMatch(Generic[_Model]):
    """A model instance and its best qualifying score against another member."""

    obj: _Model
    score: float


@dataclass(frozen=True)
class DuplicateGroup(Generic[_Model]):
    """A connected group of potential matches in queryset order."""

    matches: tuple[DuplicateMatch[_Model], ...]


def _bounded_rows(queryset: QuerySet[_Model], limit: int) -> Iterator[_Model]:
    if not queryset.ordered and not queryset.query.is_sliced:
        queryset = queryset.order_by("pk")
    # Clone before slicing: an already evaluated QuerySet would return a list.
    bounded: QuerySet[_Model] = queryset.all()[:limit]
    return bounded.iterator(chunk_size=min(limit, 200) or 1)


def _validate_threshold(threshold: float) -> None:
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")


def _group_duplicates(
    rows: Iterable[_Model], fields: Sequence[str], threshold: float
) -> tuple[list[DuplicateGroup[_Model]], int]:
    _validate_threshold(threshold)
    # Index only the first row for each key. Later rows with the same key
    # join that component at 1.0 and need no repeated fuzzy comparisons.
    blocks: dict[str, dict[str, int]] = defaultdict(dict)
    objects: list[_Model] = []
    seen: set[Any] = set()
    scores: dict[int, float] = {}
    parents: list[int] = []

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for obj in rows:
        if obj.pk in seen:
            continue
        seen.add(obj.pk)
        index = len(objects)
        objects.append(obj)
        parents.append(index)
        keys = dict.fromkeys(name_key(getattr(obj, field)) for field in fields)
        keys.pop("", None)
        for key in keys:
            block = blocks[_block_prefix(key)]
            if key in block:
                # All fuzzy links for this key are handled by its representative.
                other = block[key]
                parents[root(index)] = root(other)
                scores[index] = scores[other] = 1.0
                continue
            for other_key, other in block.items():
                longer = max(len(key), len(other_key))
                # Half the length difference bounds the cost: a marker "i" costs 0.5.
                if 1.0 - abs(len(key) - len(other_key)) / (2 * longer) < threshold:
                    continue
                score = _key_similarity(key, other_key)
                if score >= threshold:
                    parents[root(index)] = root(other)
                    scores[index] = max(scores.get(index, 0.0), score)
                    scores[other] = max(scores.get(other, 0.0), score)
        # Index only after comparing, so alternate names never match themselves.
        for key in keys:
            blocks[_block_prefix(key)].setdefault(key, index)

    groups: dict[int, list[DuplicateMatch[_Model]]] = defaultdict(list)
    for index, obj in enumerate(objects):
        if index in scores:
            groups[root(index)].append(DuplicateMatch(obj, scores[index]))
    return [DuplicateGroup(tuple(matches)) for matches in groups.values()], len(objects)


def find_duplicates(
    queryset: QuerySet[_Model],
    fields: Sequence[str],
    *,
    threshold: float = _DEFAULT_THRESHOLD,
    limit: int = _DEFAULT_LIMIT,
) -> list[DuplicateGroup[_Model]]:
    """Group likely duplicates among at most ``limit`` queryset rows.

    ``fields`` names local text fields representing aliases. Compare distinct
    nonempty keys within each block, even across columns. To choose a block,
    fold a leading kh/sh/th/dh/gh and take the first two characters. This
    does not change the key used for scoring. Equal keys always meet, but
    other differences in the prefix can prevent a fuzzy match. Pairs meeting
    the inclusive threshold form edges; connected components become groups,
    so some group members may be linked only through other members.

    Rows and groups follow queryset order (primary key order if unordered
    and not already sliced). The SQL slice is applied before streaming rows
    with ``iterator()``; memory grows with the capped set, not the table.
    Duplicate SQL rows with the same primary key are only compared once.
    ``threshold`` must be in [0, 1] and ``limit`` must be nonnegative.
    """
    if limit < 0:
        raise ValueError("limit must be nonnegative")
    groups, _ = _group_duplicates(_bounded_rows(queryset, limit), fields, threshold)
    return groups


class DuplicateFinderAdminMixin(_Base):
    """Add a read-only duplicate report action for selected changelist rows.

    Set ``duplicate_fields`` to local model text fields. ``duplicate_limit``
    can lower (but not raise) the 500-row cap; ``duplicate_threshold`` is the
    minimum similarity. Both model and per-object change permission apply.
    """

    duplicate_fields: Sequence[str] = ()
    duplicate_limit: int = _DEFAULT_LIMIT
    duplicate_threshold: float = _DEFAULT_THRESHOLD

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.duplicate_fields and self.actions is not None:
            if "find_possible_duplicates" not in self.actions:
                self.actions = (*self.actions, "find_possible_duplicates")

    @action(permissions=["change"], description=gettext_lazy("Find possible duplicates"))
    def find_possible_duplicates(
        self, request: HttpRequest, queryset: QuerySet[Any]
    ) -> TemplateResponse:
        if not self.has_change_permission(request):
            raise PermissionDenied
        limit = max(0, min(self.duplicate_limit, _DEFAULT_LIMIT))
        rows = (
            obj
            for obj in _bounded_rows(queryset, limit)
            if self.has_change_permission(request, obj)
        )
        groups, count = _group_duplicates(rows, self.duplicate_fields, self.duplicate_threshold)
        opts = self.opts
        url_prefix = f"admin:{opts.app_label}_{opts.model_name}"
        site = self.admin_site.name
        report = [
            [
                {
                    "label": str(match.obj),
                    "values": [getattr(match.obj, field) for field in self.duplicate_fields],
                    "score": match.score,
                    "url": reverse(
                        f"{url_prefix}_change", args=[quote(match.obj.pk)], current_app=site
                    ),
                }
                for match in group.matches
            ]
            for group in groups
        ]
        request.current_app = site
        return TemplateResponse(
            request,
            "django_rtl_admin/duplicate_report.html",
            {
                **self.admin_site.each_context(request),
                "opts": opts,
                "title": gettext_lazy("Find possible duplicates"),
                "changelist_url": reverse(f"{url_prefix}_changelist", current_app=site),
                "field_labels": [
                    label_for_field(field, self.model, return_attr=False)
                    for field in self.duplicate_fields
                ],
                "groups": report,
                "count": count,
                "limit": limit,
            },
        )


def check_duplicate_admin(model_admin: ModelAdmin[Any]) -> list[CheckMessage]:
    """Validate duplicate field configuration on a registered admin."""
    fields = getattr(model_admin, "duplicate_fields", ())
    hint = "Set duplicate_fields to a list or tuple of CharField or TextField names."
    if not isinstance(fields, Sequence) or isinstance(fields, (str, bytes, bytearray)):
        return [
            Error(
                "duplicate_fields must be a sequence of field names.",
                hint=hint,
                obj=type(model_admin),
                id="rtl_admin.E009",
            )
        ]
    issues: list[CheckMessage] = []
    for name in fields:
        field = None
        if isinstance(name, str):
            try:
                field = model_admin.opts.get_field(name)
            except FieldDoesNotExist:
                pass
        if not isinstance(field, (models.CharField, models.TextField)):
            issues.append(
                Error(
                    f"duplicate_fields entry {name!r} is not a text field on "
                    f"{model_admin.opts.label}.",
                    hint=hint,
                    obj=type(model_admin),
                    id="rtl_admin.E009",
                )
            )
    return issues
