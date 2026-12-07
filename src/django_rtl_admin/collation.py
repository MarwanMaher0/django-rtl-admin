"""Arabic collation: dictionary-order sort keys, a letter index and changelist tools.

The database orders text by code point, which scatters hamza forms, ta marbuta,
alef maqsura and the Persian letters across the alphabet.  This module provides:

* ``arabic_sort_key`` -- a stable, hashable key in Arabic alphabetical order;
* ``first_letter`` -- the index letter of a name (optional ``al-`` article skip);
* ``ArabicLetterListFilter`` -- a changelist letter index with per-letter counts;
* ``ArabicOrderingAdminMixin`` -- changelist ordering by ``arabic_sort_key``,
  using a PostgreSQL ICU collation when the backend has one and an in-memory
  sort under ``ARABIC_ORDERING_ROW_LIMIT`` rows otherwise;
* ``check_arabic_collation_admin`` -- the ``rtl_admin.E013`` system check.

No new dependency: everything runs on Django and the standard library.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial, reduce
from operator import or_
from string import ascii_lowercase, ascii_uppercase
from typing import TYPE_CHECKING, Any, cast

from django.contrib import messages
from django.contrib.admin import SimpleListFilter
from django.contrib.admin.utils import (
    NotRelationField,
    get_fields_from_path,
    get_model_from_relation,
    lookup_spawns_duplicates,
)
from django.contrib.admin.views.main import ORDER_VAR, ChangeList
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured
from django.db import connections, models, transaction
from django.db.models import CharField, Count, F, Q, TextField, Value
from django.db.models.functions import Collate
from django.db.utils import DatabaseError
from django.utils.translation import gettext

from .bidi import BIDI_CONTROL_CHARS, isolate
from .conf import rtl_settings

if TYPE_CHECKING:
    from django.contrib.admin import ModelAdmin
    from django.db.backends.base.base import BaseDatabaseWrapper
    from django.db.models import Model, QuerySet
    from django.db.models.expressions import Combinable
    from django.http import HttpRequest

    _Base = ModelAdmin[Any]
else:
    _Base = object

#: The PostgreSQL ICU collation used for database-side Arabic ordering, when
#: the server was built with ICU and the collation exists.  Detected at runtime
#: (see ``_icu_collation_available``); never created or required by this package.
ICU_COLLATION = "ar-x-icu"

#: Maximum number of rows the Python fallback sorts in memory.  Above it the
#: changelist keeps its default ordering and shows one admin warning.  Override
#: per admin with ``ArabicOrderingAdminMixin.arabic_ordering_row_limit``.
ARABIC_ORDERING_ROW_LIMIT = 2000

# Dictionary (hijāʾī) order.  Each group starts with its index letter; the
# remaining members fold onto it for the primary order and keep a fixed
# variant rank as the deterministic tie-break.  Persian and Urdu letters sit
# right after their base letters: ب پ, ج چ, ز ژ, ك ک گ, ي ی.
_LETTER_GROUPS: tuple[str, ...] = (
    "ء",
    "اأإآٱ",  # alef and its hamza forms
    "ب",
    "پ",  # Persian pe
    "تٹ",  # Urdu Tteh
    "ث",
    "ج",
    "چ",  # Persian tche
    "ح",
    "خ",
    "دڈ",  # Urdu Ddal
    "ذ",
    "رڑ",  # Urdu Rreh
    "ز",
    "ژ",  # Persian je
    "س",
    "ش",
    "ص",
    "ض",
    "ط",
    "ظ",
    "ع",
    "غ",
    "فڤ",  # ve
    "ق",
    "ك",
    "ک",  # Persian keheh
    "گ",  # gaf
    "ل",
    "م",
    "نں",  # Urdu noon ghunna
    "هةھہۀ",  # ta marbuta, Urdu and Persian he forms
    "وؤۇۆۈۋ",  # hamza and Uyghur/Uzbek waw forms
    "يىئےێ",  # maqsura, hamza, Urdu and Kurdish yeh forms
    "ی",  # Persian yeh
)

#: The index letters, in order: the Arabic alphabet with the Persian letters.
ARABIC_ALPHABET = "".join(group[0] for group in _LETTER_GROUPS)

# Tashkeel (U+064B–U+065F, including the combining hamza marks), superscript
# alef, tatweel and the bidi controls carry no primary weight.
_IGNORED = frozenset(map(chr, range(0x064B, 0x0660))) | {"\u0670", "\u0640"} | BIDI_CONTROL_CHARS
_STRIP_TABLE = str.maketrans(dict.fromkeys(_IGNORED, ""))

# Per-character weight: (letter position, variant rank).  The sort key compares
# every letter position first and only then the variant ranks, so folded forms
# interleave letter by letter instead of forming blocks.  Latin letters follow
# the whole Arabic alphabet (lowercase before uppercase); every other character
# follows Latin with a distinct position ordered by code point.  Distinct
# characters never tie, so the key is a total order and two names compare equal
# only when they differ solely in ignored marks.
_WEIGHTS: dict[str, tuple[int, int]] = {
    char: (primary, secondary)
    for primary, group in enumerate(_LETTER_GROUPS)
    for secondary, char in enumerate(group)
}
_LATIN_PRIMARY = len(_LETTER_GROUPS)
for _index, _letter in enumerate(ascii_lowercase):
    _WEIGHTS[_letter] = (_LATIN_PRIMARY + _index, 0)
    _WEIGHTS[_letter.upper()] = (_LATIN_PRIMARY + _index, 1)
_OTHER_PRIMARY = _LATIN_PRIMARY + len(ascii_lowercase)

_CHAR_TO_BUCKET = {char: group[0] for group in _LETTER_GROUPS for char in group}
_ALEF_FORMS = _LETTER_GROUPS[1]
_ARTICLE_PREFIXES = tuple(form + "ل" for form in _ALEF_FORMS)


def arabic_sort_key(text: str | None) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Return a stable sort key in Arabic alphabetical order.

    The key is ``(primaries, secondaries)``: the primary weight of every letter,
    compared across the whole name first, then the variant rank of every letter
    as a tie-break.  Hamza forms of alef (أ إ آ ٱ) fold onto ا for the primary
    pass, so they interleave with plain-alef names letter by letter; the fixed
    variant rank (ا, then أ, إ, آ, ٱ) only separates names that are equal on
    every folded letter.  ة folds onto ه, ى and ئ onto ي, ؤ onto و the same way.
    Tashkeel, tatweel and bidi controls are ignored, so names differing only in
    them compare equal.  Persian and Urdu letters sort right after their base
    letters, and Latin letters sort after the whole Arabic alphabet
    (case-insensitive, lowercase first).  Everything else follows Latin by code
    point.  ``None`` and the empty string return ``((), ())``, which sorts before
    any name.
    """
    primaries: list[int] = []
    secondaries: list[int] = []
    if text:
        for char in text.translate(_STRIP_TABLE):
            primary, secondary = _WEIGHTS.get(char, (_OTHER_PRIMARY + ord(char), 0))
            primaries.append(primary)
            secondaries.append(secondary)
    return tuple(primaries), tuple(secondaries)


def first_letter(text: str | None, *, skip_article: bool = False) -> str:
    """Return the index letter of a name, or ``""`` when there is none.

    The result is an ``ARABIC_ALPHABET`` letter or an uppercase Latin letter.
    Tashkeel, tatweel and bidi controls are stripped first.  Hamza forms index
    under ا, ة under ه, ى and ئ under ي, and Urdu variants under their base
    letter; Persian پ چ ژ ک گ ی keep their own index letters.  With
    ``skip_article=True`` a leading ``al-`` article (any alef form + ل) is
    skipped, so الكتاب indexes under ك; it is off by default.  Names starting
    with a digit, punctuation or any other non-letter return ``""``.
    """
    stripped = (text or "").translate(_STRIP_TABLE)
    if skip_article and stripped.startswith(_ARTICLE_PREFIXES):
        stripped = stripped[2:]
    if not stripped:
        return ""
    char = stripped[0]
    bucket = _CHAR_TO_BUCKET.get(char)
    if bucket is not None:
        return bucket
    if char in ascii_lowercase or char in ascii_uppercase:
        return char.upper()
    return ""


_LATIN = "latin"
_OTHER = "other"


class ArabicLetterListFilter(SimpleListFilter):
    """A changelist letter index: the Arabic alphabet, Latin and Other, with counts.

    Set ``field_name`` (a local or related text field path) on a subclass and
    put it in ``ModelAdmin.list_filter``.  Every bucket is always listed with
    its count against the admin's base queryset, computed in one aggregate
    query.  Selecting a letter filters in the database with ``istartswith`` on
    the folded forms of that letter -- no raw SQL.  ``skip_article = True``
    indexes names under the letter after a leading ``al-`` article.  Matching
    is on the stored leading characters: a name that begins with tashkeel or
    tatweel before its first letter falls into Other.
    """

    field_name: str = ""
    skip_article: bool = False

    def __init__(
        self,
        request: HttpRequest,
        params: dict[str, list[str]],
        model: type[Model],
        model_admin: ModelAdmin[Any],
    ) -> None:
        if not self.field_name:
            raise ImproperlyConfigured("ArabicLetterListFilter requires a field_name.")
        if self.title is None:
            self.title = get_fields_from_path(model, self.field_name)[-1].verbose_name
        if self.parameter_name is None:
            self.parameter_name = self.field_name.replace("__", "_") + "__letter"
        super().__init__(request, params, model, model_admin)

    def _startswith(self, *prefixes: str) -> Q:
        return reduce(or_, (Q(**{f"{self.field_name}__istartswith": p}) for p in prefixes))

    def _bucket_queries(self) -> dict[str, Q]:
        queries: dict[str, Q] = {}
        for group in _LETTER_GROUPS:
            letter = group[0]
            query = self._startswith(*group)
            if self.skip_article:
                # Names with the article index under the following letter,
                # including names whose post-article letter folds back to ا.
                with_article = self._startswith(
                    *(prefix + form for prefix in _ARTICLE_PREFIXES for form in group)
                )
                if letter == "ا":
                    query = (query & ~self._startswith(*_ARTICLE_PREFIXES)) | with_article
                else:
                    query |= with_article
            queries[letter] = query
        latin = self._startswith(*ascii_lowercase)
        if self.skip_article:
            latin |= self._startswith(
                *(prefix + char for prefix in _ARTICLE_PREFIXES for char in ascii_lowercase)
            )
        queries[_LATIN] = latin
        known = reduce(or_, queries.values())
        # NULL never matches istartswith, and NOT NULL is not true either:
        # null and empty names belong to Other explicitly.
        queries[_OTHER] = (
            ~known
            | Q(**{f"{self.field_name}__isnull": True})
            | Q(**{f"{self.field_name}__exact": ""})
        )
        return queries

    def lookups(self, request: HttpRequest, model_admin: ModelAdmin[Any]) -> list[tuple[str, str]]:
        queries = self._bucket_queries()
        self._queries = queries
        # Prefixed aliases never clash with model field names.
        counts = model_admin.get_queryset(request).aggregate(
            **{
                f"_rtl_letter_{bucket}": Count("pk", filter=query, distinct=True)
                for bucket, query in queries.items()
            }
        )
        choices = []
        for bucket in queries:
            if bucket == _LATIN:
                label = gettext("Latin")
            elif bucket == _OTHER:
                label = gettext("Other")
            else:
                label = bucket
            choices.append((bucket, isolate(f"{label} ({counts[f'_rtl_letter_{bucket}']})")))
        return choices

    def queryset(self, request: HttpRequest, queryset: QuerySet[Any]) -> QuerySet[Any]:
        bucket = self.value()
        queries = getattr(self, "_queries", None) or self._bucket_queries()
        if not isinstance(bucket, str) or bucket not in queries:
            return queryset
        result: QuerySet[Any] = queryset.filter(queries[bucket])
        if lookup_spawns_duplicates(queryset.model._meta, self.field_name):
            result = result.distinct()
        return result


# -- changelist ordering ---------------------------------------------------------

_WARNING_ATTR = "_rtl_admin_collation_warning"
_ICU_CACHE: dict[str, bool] = {}


def _probe_icu_collation(alias: str) -> bool:
    """Ask the database whether ``ICU_COLLATION`` exists, without raw SQL.

    PostgreSQL rejects an unknown collation at parse time, so a LIMIT 1 probe
    over the contenttypes table (a contrib.admin dependency) answers even when
    the table is empty.  The ORDER BY forces a comparison, which backends like
    SQLite only reject when the collation is actually used.  The probe runs in
    its own atomic block so a rejection rolls back to a savepoint instead of
    aborting an open transaction (``ATOMIC_REQUESTS``).
    """
    from django.contrib.contenttypes.models import ContentType

    try:
        with transaction.atomic(using=alias):
            list(
                ContentType.objects.using(alias)
                .annotate(_rtl_collation_probe=Collate(Value("ا"), ICU_COLLATION))
                .order_by("_rtl_collation_probe")
                .values_list("_rtl_collation_probe", flat=True)[:1]
            )
    except DatabaseError:
        return False
    return True


def _icu_collation_available(connection: BaseDatabaseWrapper) -> bool:
    """Whether this connection can order by the documented ICU collation."""
    if connection.vendor != "postgresql":
        return False
    if not getattr(connection.features, "supports_collation_on_textfield", False):
        return False
    if connection.alias not in _ICU_CACHE:
        _ICU_CACHE[connection.alias] = _probe_icu_collation(connection.alias)
    return _ICU_CACHE[connection.alias]


def _term_name(term: Any) -> tuple[str, bool] | None:
    """The (field path, descending) a resolved ordering term sorts by."""
    expression = term.expression if isinstance(term, models.OrderBy) else term
    descending = bool(term.descending) if isinstance(term, models.OrderBy) else False
    if type(expression) is F:
        return expression.name, descending  # type: ignore[attr-defined]  # missing from django-stubs
    if isinstance(expression, str):
        return expression.removeprefix("-"), descending or expression.startswith("-")
    return None


def _field_value(obj: Model, path: str) -> str | None:
    value: Any = obj
    for part in path.split("__"):
        if value is None:
            return None
        value = getattr(value, part, None)
    return value if value is None or isinstance(value, str) else str(value)


def _row_sort_key(obj: Model, name: str) -> tuple[tuple[int, ...], tuple[int, ...]]:
    return arabic_sort_key(_field_value(obj, name))


class _SortedRows(list[Any]):
    """Python-sorted rows standing in for the queryset ``get_results`` reads.

    ``ordered`` (Django <= 6.0) and ``totally_ordered`` (Django 6.1+) keep
    ``BaseModelFormSet.get_queryset`` (behind ``list_editable``) from reaching
    for queryset-only attributes to add a deterministic ordering.
    """

    ordered = True
    totally_ordered = True

    def _clone(self) -> _SortedRows:
        return self


class _ArabicCollationChangeList(ChangeList):
    """Order by the ICU collation in SQL, or by ``arabic_sort_key`` in Python."""

    def get_ordering(self, request: HttpRequest, queryset: QuerySet[Any]) -> list[str | Combinable]:
        admin = cast("ArabicOrderingAdminMixin", self.model_admin)
        configured = [
            (name.removeprefix("-"), name.startswith("-")) for name in admin.arabic_ordering_fields
        ]
        names = {name for name, _ in configured}
        ordering = list(super().get_ordering(request, queryset))
        terms: list[tuple[str, bool]] | None
        if self.params.get(ORDER_VAR):
            # A clicked column header chooses the sort; honour it when it is
            # one of the configured fields.  Django appends a deterministic pk
            # tie-break, which neither enables nor disables the collation.
            parsed = [_term_name(term) for term in ordering]
            significant = [part for part in parsed if part is None or part[0] != "pk"]
            if significant and all(part is not None and part[0] in names for part in significant):
                terms = [part for part in significant if part is not None]
            else:
                terms = None
        else:
            terms = configured
        connection = connections[queryset.db]
        if terms is not None and _icu_collation_available(connection):
            self._rtl_python_terms = None
            return [
                *(
                    Collate(F(name), ICU_COLLATION).desc()
                    if descending
                    else Collate(F(name), ICU_COLLATION)
                    for name, descending in terms
                ),
                "pk",
            ]
        if terms is not None:
            # Keep the default SQL ordering: the Python sort below replaces it
            # under the row limit, and it stays in force above the limit.
            self._rtl_python_terms = terms
            return ordering
        # Ordering on other columns: fold only our fields, and only in SQL.
        self._rtl_python_terms = None
        if _icu_collation_available(connection):
            replaced: list[str | Combinable] = []
            changed = False
            has_pk = False
            for term in ordering:
                part = _term_name(term)
                if part is not None and part[0] == "pk":
                    has_pk = True
                if part is not None and part[0] in names:
                    key = Collate(F(part[0]), ICU_COLLATION)
                    replaced.append(key.desc() if part[1] else key)
                    changed = True
                else:
                    replaced.append(term)
            if changed:
                if not has_pk:
                    replaced.append("pk")
                return replaced
        return ordering

    def get_results(self, request: HttpRequest) -> None:
        terms = getattr(self, "_rtl_python_terms", None)
        if not terms:
            super().get_results(request)
            return
        admin = cast("ArabicOrderingAdminMixin", self.model_admin)
        limit = admin.arabic_ordering_row_limit
        # Load at most limit + 1 rows: enough to tell whether the whole filtered
        # set fits under the limit without pulling a huge table into memory.
        rows = list(self.queryset[: limit + 1])
        if len(rows) > limit:
            self._warn_over_limit(request, self.queryset.count(), limit)
            super().get_results(request)
            return
        # The set fits under the limit, so ``rows`` already holds every row.
        # Stable sorts, least significant term first; pk breaks exact ties.
        rows.sort(key=lambda obj: obj.pk)
        for name, descending in reversed(terms):
            rows.sort(key=partial(_row_sort_key, name=name), reverse=descending)
        original = self.queryset
        self.queryset = cast("QuerySet[Any]", _SortedRows(rows))
        try:
            super().get_results(request)
        finally:
            self.queryset = original

    def _warn_over_limit(self, request: HttpRequest, count: int, limit: int) -> None:
        if getattr(request, _WARNING_ATTR, False):
            return
        setattr(request, _WARNING_ATTR, True)
        self.model_admin.message_user(
            request,
            gettext(
                "Arabic ordering skipped: %(count)s rows exceed the in-memory "
                "sort limit of %(limit)s."
            )
            % {"count": count, "limit": limit},
            messages.WARNING,
        )


class ArabicOrderingAdminMixin(_Base):
    """Sort the changelist by ``arabic_sort_key`` on ``arabic_ordering_fields``.

    ``arabic_ordering_fields`` is a sequence of text field paths, optionally
    ``-``-prefixed for descending order.  They replace the admin's default
    changelist ordering.  On PostgreSQL with the documented ``ar-x-icu`` ICU
    collation (detected at runtime) the ordering happens in SQL via
    ``Collate``.  Otherwise the changelist is sorted in Python, which is
    limited to ``arabic_ordering_row_limit`` rows (default
    ``ARABIC_ORDERING_ROW_LIMIT``); above the limit the default ordering is
    kept and one admin warning is shown.  Clicking a column header sorts by
    that column: a configured field keeps the collation (in Python only when
    it is the sole sort key), any other column sorts normally.
    ``RTL_ADMIN["ARABIC_ORDERING"] = False`` disables the mixin.
    """

    arabic_ordering_fields: Sequence[str] = ()
    arabic_ordering_row_limit: int = ARABIC_ORDERING_ROW_LIMIT

    def get_changelist(self, request: HttpRequest, **kwargs: Any) -> type[ChangeList]:
        base = super().get_changelist(request, **kwargs)
        if not self.arabic_ordering_fields or not rtl_settings.ARABIC_ORDERING:
            return base
        return type(f"ArabicCollated{base.__name__}", (_ArabicCollationChangeList, base), {})


# -- system check ----------------------------------------------------------------


def _field_problem(model: type[Model], setting: str, entry: object) -> tuple[str, str] | None:
    if not isinstance(entry, str):
        return (
            gettext("Entry %(entry)s in %(setting)s is not a string.")
            % {"entry": repr(entry), "setting": setting},
            gettext("Replace this entry with a field path written as a string."),
        )
    path = entry.removeprefix("-")
    parts = path.split("__")
    field: Any = None
    for index, name in enumerate(parts):
        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            return (
                gettext("Unknown field %(field)s on %(model)s in %(setting)s.")
                % {"field": repr(name), "model": model._meta.label, "setting": setting},
                gettext("Check the field name on the indicated model."),
            )
        if index < len(parts) - 1:
            try:
                model = get_model_from_relation(field)
            except NotRelationField:
                return (
                    gettext("%(setting)s entry %(entry)s ends at a non-text field.")
                    % {"setting": setting, "entry": repr(entry)},
                    gettext("Choose a CharField or TextField on this model or a related model."),
                )
    if not isinstance(field, (CharField, TextField)):
        return (
            gettext("%(setting)s entry %(entry)s ends at a non-text field.")
            % {"setting": setting, "entry": repr(entry)},
            gettext("Choose a CharField or TextField on this model or a related model."),
        )
    return None


def check_arabic_collation_admin(model_admin: ModelAdmin[Any]) -> list[Error]:
    """``rtl_admin.E013``: ordering and letter-filter fields must be text fields."""
    setting = "arabic_ordering_fields"
    fields = getattr(model_admin, "arabic_ordering_fields", ())
    problems: list[tuple[str, str]] = []
    if not isinstance(fields, Sequence) or isinstance(fields, (str, bytes, bytearray)):
        problems.append(
            (
                gettext("%(setting)s must be a sequence of field name strings.")
                % {"setting": setting},
                gettext("Use a list or tuple, such as ('title',)."),
            )
        )
    else:
        problems.extend(
            problem
            for entry in fields
            if (problem := _field_problem(model_admin.model, setting, entry)) is not None
        )
    for entry in getattr(model_admin, "list_filter", ()) or ():
        filter_class = entry[1] if isinstance(entry, (tuple, list)) and len(entry) == 2 else entry
        if isinstance(filter_class, type) and issubclass(filter_class, ArabicLetterListFilter):
            problem = _field_problem(
                model_admin.model, "ArabicLetterListFilter.field_name", filter_class.field_name
            )
            if problem is not None:
                problems.append(problem)
    return [
        Error(message, hint=hint, obj=type(model_admin), id="rtl_admin.E013")
        for message, hint in problems
    ]


__all__ = [
    "ARABIC_ALPHABET",
    "ARABIC_ORDERING_ROW_LIMIT",
    "ICU_COLLATION",
    "ArabicLetterListFilter",
    "ArabicOrderingAdminMixin",
    "arabic_sort_key",
    "check_arabic_collation_admin",
    "first_letter",
]
