"""Opt-in, spelling-insensitive Arabic text search for Django's admin."""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from django.core.checks import Error
from django.core.exceptions import EmptyResultSet, FieldDoesNotExist, ImproperlyConfigured
from django.db.backends.signals import connection_created
from django.db.models import CharField, Expression, Func, Lookup, TextField, Value
from django.db.models.functions import Replace
from django.db.models.lookups import IContains, IExact, IStartsWith
from django.dispatch import receiver
from django.utils.translation import gettext

from .formatting import DIGITS

if TYPE_CHECKING:
    from django.contrib.admin import ModelAdmin
    from django.db.backends.base.base import BaseDatabaseWrapper
    from django.db.models import Model
    from django.db.models.sql.compiler import SQLCompiler, _AsSqlType
    from django.http import HttpRequest

    _Base = ModelAdmin[Any]
else:
    _Base = object

_HAMZA = {"آ": "ا", "أ": "ا", "إ": "ا", "ٱ": "ا", "ؤ": "و", "ئ": "ي"}
# These also occur in _TASHKEEL, so the default SQL expression (and indexes
# built from it) already drops them. Python must fold them even if vowels stay.
_COMBINING_HAMZA = dict.fromkeys("\u0653\u0654\u0655", "")
_LETTERS = {**_HAMZA, "ة": "ه", "ى": "ي"}
_TASHKEEL = dict.fromkeys(map(chr, range(0x064B, 0x0660)), "") | {"\u0670": ""}
_DIGITS = dict(zip(DIGITS["arab"] + DIGITS["arabext"], DIGITS["latn"] * 2, strict=True))
_MARKS_AND_DIGITS = {**_TASHKEEL, "ـ": "", **_DIGITS}
_DEFAULT_RULES = {**_LETTERS, **_MARKS_AND_DIGITS}


@lru_cache(maxsize=64)
def _table(
    hamza: bool, ta: bool, maqsura: bool, tashkeel: bool, tatweel: bool, digits: str
) -> dict[int, str]:
    rules: dict[str, str] = {}
    if hamza:
        rules.update(_HAMZA)
        rules.update(_COMBINING_HAMZA)
    if ta:
        rules["ة"] = "ه"
    if maqsura:
        rules["ى"] = "ي"
    if tashkeel:
        rules.update(_TASHKEEL)
    if tatweel:
        rules["ـ"] = ""
    if digits == "ascii":
        rules.update(_DIGITS)
    elif digits != "keep":
        raise ValueError("digits must be 'ascii' or 'keep'")
    return str.maketrans(rules)


def normalize_arabic(
    text: str | None,
    *,
    fold_hamza: bool = True,
    fold_ta_marbuta: bool = True,
    fold_alef_maqsura: bool = True,
    strip_tashkeel: bool = True,
    strip_tatweel: bool = True,
    digits: Literal["ascii", "keep"] = "ascii",
) -> str:
    """Return an idempotent search key, not a new display spelling.

    * ``fold_hamza``: آ, أ, إ and ٱ → ا; ؤ → و; ئ → ي. Also delete combining
      maddah and hamza (U+0653–U+0655), even when keeping other diacritics.
      Standalone ء is unchanged.
    * ``fold_ta_marbuta``: ة → ه.
    * ``fold_alef_maqsura``: ى → ي.
    * ``strip_tashkeel``: delete U+064B–U+065F and superscript alef U+0670.
    * ``strip_tatweel``: delete the elongation character ـ (U+0640).
    * ``digits="ascii"``: map ٠١٢٣٤٥٦٧٨٩ and ۰۱۲۳۴۵۶۷۸۹ to 0123456789 by value.
      Use ``"keep"`` to leave all digits alone.

    None and the empty string return ``""``. No case, whitespace, punctuation
    or other Unicode normalization is applied. No settings or database needed.
    """
    table = _table(
        fold_hamza, fold_ta_marbuta, fold_alef_maqsura, strip_tashkeel, strip_tatweel, digits
    )
    return (text or "").translate(table)


# SQLite before 3.46 has a small fixed parser stack: a chain of 51 REPLACEs
# won't parse, even on a short value. Keep the letter folds as REPLACEs but
# compact the marks and digits into one deterministic function on those builds.
_SQLITE_FUNCTION = "rtl_admin_search_marks_digits"
_SQLITE_TABLE = str.maketrans(_MARKS_AND_DIGITS)


def _marks_and_digits(value: str | None) -> str | None:
    return value.translate(_SQLITE_TABLE) if value is not None else None


@receiver(connection_created)
def _register_sqlite_function(connection: BaseDatabaseWrapper, **kwargs: Any) -> None:
    if connection.vendor == "sqlite" and connection.get_database_version() < (3, 46):
        connection.connection.create_function(
            _SQLITE_FUNCTION, 1, _marks_and_digits, deterministic=True
        )


class _ArabicSearchKey(Func):
    arity = 1

    def as_sql(
        self, compiler: SQLCompiler, connection: BaseDatabaseWrapper, *args: Any, **kwargs: Any
    ) -> _AsSqlType:
        expr = self.source_expressions[0]
        rules = _DEFAULT_RULES
        if connection.vendor == "sqlite" and connection.get_database_version() < (3, 46):
            expr = Func(expr, function=_SQLITE_FUNCTION, output_field=TextField())
            rules = _LETTERS
        for source, target in rules.items():
            expr = Replace(expr, Value(source), Value(target), output_field=TextField())
        return compiler.compile(expr)


def arabic_search_expression(field_name: str) -> Expression:
    """Apply the default search rules to a field in a query or a functional index.

    Unlike ``normalize_arabic(None)``, SQL NULL remains NULL. Ordinary field
    indexes don't cover the computed key; expect a scan without a suitable index.
    """
    return _ArabicSearchKey(field_name, output_field=TextField())


class _ArabicLookup(Lookup):
    # Wrap, don't override, Django's lookups. Django still handles escaping
    # and backend-specific casing; only opted-in paths normalize their operands.
    comparison: ClassVar[type[Lookup]]
    prepare_rhs = False

    def as_sql(self, compiler: SQLCompiler, connection: BaseDatabaseWrapper) -> _AsSqlType:
        rhs: str | Expression
        if isinstance(self.rhs, str):
            rhs = normalize_arabic(self.rhs)
            if not rhs and self.rhs:
                # A nonempty term consisting only of marks isn't a wildcard.
                raise EmptyResultSet
        else:
            rhs = _ArabicSearchKey(self.rhs, output_field=TextField())
        lhs = _ArabicSearchKey(self.lhs, output_field=TextField())
        return compiler.compile(self.comparison(lhs, rhs))


class _ArabicContains(_ArabicLookup):
    lookup_name = "rtl_admin_arabic_contains"
    comparison = IContains


class _ArabicStartsWith(_ArabicLookup):
    lookup_name = "rtl_admin_arabic_startswith"
    comparison = IStartsWith


class _ArabicExact(_ArabicLookup):
    lookup_name = "rtl_admin_arabic_exact"
    comparison = IExact


_LOOKUPS = {"": _ArabicContains, "^": _ArabicStartsWith, "=": _ArabicExact}
for lookup in _LOOKUPS.values():
    CharField.register_lookup(lookup)
    TextField.register_lookup(lookup)


def _split_prefix(entry: str) -> tuple[str, str]:
    if entry.startswith(("^", "=", "@")):
        return entry[0], entry[1:]
    return "", entry


def _unsupported_prefix(entry: str) -> str:
    return gettext("The @ prefix is not supported in arabic_search_fields: %(entry)s.") % {
        "entry": repr(entry)
    }


class ArabicSearchMixin(_Base):
    """Add normalized substring, prefix, or exact searches on local or related text."""

    arabic_search_fields: Sequence[str] = ()

    def get_search_fields(self, request: HttpRequest) -> tuple[str, ...]:
        # Hand actual field paths to ModelAdmin, not annotation aliases. This
        # preserves its term splitting, shared joins, and duplicate detection
        # across Django versions without copying its lookup-building code.
        normal = super().get_search_fields(request)
        arabic_paths = set()
        lookups = []
        for entry in self.arabic_search_fields:
            prefix, path = _split_prefix(entry)
            if prefix == "@":
                raise ImproperlyConfigured(_unsupported_prefix(entry))
            arabic_paths.add(path)
            lookups.append(f"{path}__{_LOOKUPS[prefix].lookup_name}")
        return (
            *(field for field in normal if _split_prefix(field)[1] not in arabic_paths),
            *lookups,
        )


def _entry_problem(model: type[Model], entry: object) -> tuple[str, str] | None:
    from django.contrib.admin.utils import NotRelationField, get_model_from_relation

    if not isinstance(entry, str):
        return (
            gettext("Entry %(entry)s in arabic_search_fields is not a string.")
            % {"entry": repr(entry)},
            gettext("Replace this entry with a field path written as a string."),
        )
    prefix, path = _split_prefix(entry)
    if prefix == "@":
        return _unsupported_prefix(entry), gettext(
            "Use ^ for a prefix match, = for an exact match, or no prefix for a substring match."
        )

    parts = path.split("__")
    for i, name in enumerate(parts):
        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            return (
                gettext(
                    "Unknown field %(field)s on %(model)s in arabic_search_fields entry %(entry)s."
                )
                % {"field": repr(name), "model": model._meta.label, "entry": repr(entry)},
                gettext("Check the field name on the indicated model."),
            )
        if i < len(parts) - 1:
            try:
                model = get_model_from_relation(field)
            except NotRelationField:
                return (
                    gettext(
                        "Entry %(entry)s in arabic_search_fields crosses non-relation "
                        "field %(field)s."
                    )
                    % {"entry": repr(entry), "field": repr(name)},
                    gettext(
                        "Use __ only to follow relations, not to append a lookup to a text field."
                    ),
                )
    if not isinstance(field, (CharField, TextField)):
        return (
            gettext("Entry %(entry)s in arabic_search_fields ends at a non-text field.")
            % {"entry": repr(entry)},
            gettext("Choose a CharField or TextField on this model or a related model."),
        )
    return None


def check_arabic_search_admin(model_admin: ModelAdmin[Any]) -> list[Error]:
    """Check field paths on registered admins without evaluating a queryset."""
    paths = getattr(model_admin, "arabic_search_fields", ())
    if not isinstance(paths, Sequence) or isinstance(paths, (str, bytes, bytearray)):
        problems = [
            (
                gettext("arabic_search_fields must be a sequence of field names."),
                gettext("Use a list or tuple, such as ('title',)."),
            )
        ]
    else:
        problems = [
            problem for path in paths if (problem := _entry_problem(model_admin.model, path))
        ]
    return [
        Error(message, hint=hint, obj=type(model_admin), id="rtl_admin.E005")
        for message, hint in problems
    ]
