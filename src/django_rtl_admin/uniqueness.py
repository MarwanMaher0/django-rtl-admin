"""Uniqueness that survives Arabic spelling variants, for models, forms and the admin.

``unique=True`` compares stored strings byte for byte, so ``محمد`` and
``مُحَمَّد`` (the same name with tashkeel) or ``أحمد`` and ``احمد`` can both be
saved. This module compares a normalized key instead:

* :func:`arabic_unique_key` computes the key in Python.
* :class:`ArabicUniqueValidator` rejects a value whose key matches another row,
  on a model field or a form field.
* :class:`ArabicUniqueConstraint` adds a functional unique index on the key, so
  the database also refuses duplicates written concurrently or outside forms.
* :class:`ArabicUniqueAdminMixin` turns that database error into a form error.
* System check ``rtl_admin.E010`` reports either one on a non-text field.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

from django.apps import apps
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, FieldError, ImproperlyConfigured
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DEFAULT_DB_ALIAS, IntegrityError, models, router, transaction
from django.db.models import (
    BaseConstraint,
    CharField,
    Expression,
    F,
    Func,
    Q,
    TextField,
    UniqueConstraint,
    Value,
)
from django.db.models.functions import Replace
from django.db.models.signals import class_prepared
from django.utils.deconstruct import deconstructible
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _

from .bidi import BIDI_CONTROL_CHARS, isolate, strip_isolates
from .search import arabic_search_expression, normalize_arabic

if TYPE_CHECKING:
    from django.apps import AppConfig
    from django.contrib.admin import ModelAdmin
    from django.core.checks import CheckMessage
    from django.db.backends.base.base import BaseDatabaseWrapper
    from django.db.models.sql.compiler import SQLCompiler, _AsSqlType
    from django.forms import BaseFormSet, ModelForm
    from django.http import HttpRequest, HttpResponse
    from django.utils.functional import _StrOrPromise

    _Base = ModelAdmin[Any]
    _AnyField = models.Field[Any, Any]
else:
    _Base = object
    _AnyField = models.Field

UNIQUE_MESSAGE = _("%(model_name)s with this %(field_label)s already exists: “%(conflict)s”.")
RACE_MESSAGE = _(
    "Another %(model_name)s with an equivalent %(field_label)s was saved at the same time. "
    "Choose a different value."
)


def arabic_unique_key(value: str | None) -> str:
    """Return the key two values must not share.

    The key is ``normalize_arabic(strip_isolates(value))`` with the defaults:

    * every Unicode ``Bidi_Control`` character is removed: ALM (U+061C), LRM,
      RLM, the embeddings and overrides (U+202A–U+202E) and the isolates
      (U+2066–U+2069);
    * آ, أ, إ and ٱ become ا; ؤ becomes و; ئ becomes ي;
    * ة becomes ه and ى becomes ي;
    * tashkeel (U+064B–U+065F, including the combining maddah and hamza
      U+0653–U+0655) and the superscript alef U+0670 are removed;
    * tatweel ـ (U+0640) is removed;
    * Arabic-Indic ٠–٩ and Persian ۰–۹ digits become ASCII 0–9.

    Nothing else changes: no case folding, whitespace or Unicode normalization,
    and Persian ی and ک stay distinct from ي and ك. ``None`` gives ``""``.
    """
    return normalize_arabic(strip_isolates(value) if value else "")


# -- The key as a database expression ------------------------------------------
#
# The rules are derived from arabic_unique_key() itself, so SQL can never fold a
# character Python keeps. Every rule maps one character to one or none.
_RULES: dict[str, str] = {
    char: key
    for char in sorted({chr(cp) for cp in range(0x0600, 0x0700)} | BIDI_CONTROL_CHARS)
    if (key := arabic_unique_key(char)) != char
}

# PostgreSQL: one TRANSLATE() applies every rule. Characters in the source list
# with no counterpart in the target list are deleted.
_TRANSLATE_FROM = "".join(char for char, key in _RULES.items() if key) + "".join(
    char for char, key in _RULES.items() if not key
)
_TRANSLATE_TO = "".join(key for key in _RULES.values() if key)

# SQLite and other backends: nested REPLACE() calls. SQLite before 3.46 has a
# fixed 100-entry parser stack, about 29 nested calls in an index, and the index
# must parse on every SQLite that later opens the file. So only the most common
# variants run in SQL there; arabic_unique_key() in the validator covers the rest.
_PORTABLE_CHARS = (
    "آأإٱؤئةى"  # alef and hamza forms, ta marbuta, alef maqsura
    "\u0640"  # tatweel
    "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652"  # the eight common harakat
    "\u0653\u0654\u0655"  # combining maddah and hamza above/below
    "\u0670"  # superscript alef
    "\u061c\u200e\u200f"  # ALM, LRM and RLM
)
_PORTABLE_RULES: tuple[tuple[str, str], ...] = tuple(
    (char, _RULES[char]) for char in sorted(_PORTABLE_CHARS)
)

#: Characters the database folds in an :class:`ArabicUniqueConstraint`, per backend.
SQL_NORMALIZED_CHARS: Mapping[str, frozenset[str]] = {
    "postgresql": frozenset(_RULES),
    "sqlite": frozenset(_PORTABLE_CHARS),
}


class _ArabicUniqueKey(Func):
    """The key of a text column, for a functional unique index."""

    arity = 1

    def as_sql(
        self, compiler: SQLCompiler, connection: BaseDatabaseWrapper, *args: Any, **kwargs: Any
    ) -> _AsSqlType:
        expr: Expression = self.source_expressions[0]
        for source, target in _PORTABLE_RULES:
            expr = Replace(expr, Value(source), Value(target), output_field=TextField())
        return compiler.compile(expr)

    def as_postgresql(
        self, compiler: SQLCompiler, connection: BaseDatabaseWrapper, *args: Any, **kwargs: Any
    ) -> _AsSqlType:
        translate = Func(
            self.source_expressions[0],
            Value(_TRANSLATE_FROM),
            Value(_TRANSLATE_TO),
            function="TRANSLATE",
            output_field=TextField(),
        )
        return compiler.compile(translate)


# -- Finding the conflicting row -------------------------------------------------

_STRIPPED_ALIAS = "rtl_admin_unique_stripped"
_KEY_ALIAS = "rtl_admin_unique_key"
# Rows whose SQL key matches are re-checked in Python; a backend with a
# case- or accent-insensitive collation can return a few false candidates.
_CANDIDATES = 20


def _without_bidi_controls(field_name: str) -> Expression | F:
    expr: Expression | F = F(field_name)
    for char in sorted(BIDI_CONTROL_CHARS):
        expr = Replace(expr, Value(char), Value(""), output_field=TextField())
    return expr


def _conflict(
    rows: models.QuerySet[Any],
    field_name: str,
    value: object,
    *,
    instance: models.Model | None = None,
    scope: Sequence[str] = (),
    condition: Q | Mapping[str, Any] | None = None,
) -> str | None:
    """Return the stored value of another row with the same key, or None."""
    model = rows.model
    for name in scope:
        scope_field = model._meta.get_field(name)
        if instance is None:
            raise ImproperlyConfigured(
                f"Scoped Arabic uniqueness on {model._meta.label}.{field_name} needs the "
                "model instance being validated; pass instance= or filter queryset= instead."
            )
        attname = getattr(scope_field, "attname", name)
        scope_value = getattr(instance, attname)
        if scope_value is None:
            # NULL is distinct from every value, as in the unique index.
            return None
        rows = rows.filter(**{attname: scope_value})
    if isinstance(condition, Q):
        rows = rows.filter(condition)
    elif condition is not None:
        rows = rows.filter(**condition)
    if isinstance(instance, model) and not instance._state.adding and instance.pk is not None:
        rows = rows.exclude(pk=instance.pk)

    key = arabic_unique_key(str(value))
    candidates = (
        rows.alias(**{_STRIPPED_ALIAS: _without_bidi_controls(field_name)})
        .alias(**{_KEY_ALIAS: arabic_search_expression(_STRIPPED_ALIAS)})
        .filter(**{_KEY_ALIAS: key})
        .order_by("pk")
        .values_list(field_name, flat=True)
    )
    for candidate in candidates[:_CANDIDATES]:
        if candidate is not None and arabic_unique_key(str(candidate)) == key:
            return str(candidate)
    return None


def _attname(model: type[models.Model], field_name: str) -> str:
    return str(getattr(model._meta.get_field(field_name), "attname", field_name))


def _params(
    model: type[models.Model], field_name: str, value: object, conflict: str
) -> dict[str, Any]:
    opts = model._meta
    field = opts.get_field(field_name)
    return {
        "model_name": capfirst(opts.verbose_name),
        "field_label": getattr(field, "verbose_name", field_name),
        "conflict": isolate(conflict, "auto"),
        "value": value,
    }


# -- Validator ---------------------------------------------------------------------

# Set while a model field with an ArabicUniqueValidator cleans its value, so the
# validator knows the model, the field and the instance being edited.
_CLEANING: ContextVar[tuple[_AnyField, models.Model | None] | None] = ContextVar(
    "rtl_admin_unique_cleaning", default=None
)


class _CleanWithInstance:
    """Instance-level ``Field.clean`` that exposes the model instance to validators."""

    __slots__ = ("field",)

    def __init__(self, field: _AnyField) -> None:
        self.field = field

    def __call__(self, value: Any, model_instance: models.Model | None) -> Any:
        token = _CLEANING.set((self.field, model_instance))
        try:
            return type(self.field).clean(self.field, value, model_instance)
        finally:
            _CLEANING.reset(token)


@deconstructible(path="django_rtl_admin.uniqueness.ArabicUniqueValidator")
class ArabicUniqueValidator:
    """Reject a value whose :func:`arabic_unique_key` matches another row.

    On a model field, ``validators=[ArabicUniqueValidator()]`` compares against
    every row of the model (through ``_base_manager``) during ``full_clean()``,
    which ModelForms and the admin call. The instance being edited is excluded.

    * ``scope``: field names whose values must also match, such as
      ``("tenant",)`` for uniqueness per tenant. A ``None`` scope value skips
      the check, as NULL does in a unique index.
    * ``condition``: a ``Q`` object or a dict of lookups that filters the rows
      compared against, such as ``Q(is_archived=False)``.

    On a form field, pass ``queryset`` (already filtered to the scope you need)
    and ``field_name``, plus ``instance`` when editing an existing row.

    The error message names the stored spelling it collides with. Its params
    are ``model_name``, ``field_label``, ``conflict`` and ``value``.
    """

    message: _StrOrPromise = UNIQUE_MESSAGE
    code = "arabic_unique"

    def __init__(
        self,
        field_name: str | None = None,
        *,
        queryset: models.QuerySet[Any] | None = None,
        scope: Sequence[str] = (),
        condition: Q | Mapping[str, Any] | None = None,
        instance: models.Model | None = None,
        message: _StrOrPromise | None = None,
        code: str | None = None,
    ) -> None:
        if isinstance(scope, str):
            raise TypeError("scope must be a list or tuple of field names, not a string.")
        self.field_name = field_name
        self.queryset = queryset
        self.scope = tuple(scope)
        self.condition = condition
        self.instance = instance
        if message is not None:
            self.message = message
        if code is not None:
            self.code = code

    def __call__(self, value: Any) -> None:
        cleaning = _CLEANING.get()
        instance = self.instance
        if self.queryset is not None:
            rows = self.queryset.all()
            field_name = self.field_name or (cleaning[0].name if cleaning else None)
            if field_name is None:
                raise ImproperlyConfigured(
                    "ArabicUniqueValidator(queryset=...) on a form field needs field_name."
                )
            if instance is None and cleaning is not None:
                instance = cleaning[1]
        elif cleaning is not None:
            field, cleaned_instance = cleaning
            instance = instance if instance is not None else cleaned_instance
            model = field.model
            field_name = self.field_name or field.name
            using = router.db_for_write(model, instance=instance)
            rows = model._base_manager.using(using).all()
        else:
            # Neither a queryset nor a model instance: nothing to compare against.
            return
        conflict = _conflict(
            rows,
            field_name,
            value,
            instance=instance,
            scope=self.scope,
            condition=self.condition,
        )
        if conflict is not None:
            raise DjangoValidationError(
                self.message,
                code=self.code,
                params=_params(rows.model, field_name, value, conflict),
            )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ArabicUniqueValidator):
            return NotImplemented
        return (
            self.field_name == other.field_name
            and self.queryset is other.queryset
            and self.scope == other.scope
            and self.condition == other.condition
            and self.instance is other.instance
            and self.message == other.message
            and self.code == other.code
        )

    def __hash__(self) -> int:
        return hash((type(self), self.field_name, self.scope, self.code))


def _has_unique_validator(field: object) -> bool:
    return any(isinstance(v, ArabicUniqueValidator) for v in getattr(field, "validators", ()))


def _expose_instance_to_validators(sender: type[models.Model], **kwargs: Any) -> None:
    for field in sender._meta.local_fields:
        if not _has_unique_validator(field):
            continue
        current = field.__dict__.get("clean")
        # Field.__copy__ (abstract inheritance) copies the attribute along.
        if not (isinstance(current, _CleanWithInstance) and current.field is field):
            setattr(field, "clean", _CleanWithInstance(field))  # noqa: B010


class_prepared.connect(
    _expose_instance_to_validators, dispatch_uid="django_rtl_admin.uniqueness.validators"
)


# -- Constraint --------------------------------------------------------------------


class ArabicUniqueConstraint(UniqueConstraint):
    """A unique index on the normalized key of one text field, optionally per scope.

    ::

        class Meta:
            constraints = [
                ArabicUniqueConstraint("name", scope=("tenant",), name="author_name_ar_unique"),
            ]

    The index is ``UNIQUE (key(name), tenant_id)``, optionally partial through
    ``condition``. PostgreSQL computes the full :func:`arabic_unique_key` with
    one ``TRANSLATE()``. SQLite and other backends fold the characters in
    ``SQL_NORMALIZED_CHARS["sqlite"]`` with nested ``REPLACE()`` calls: letter
    forms, tatweel, common harakat, combining hamza, superscript alef, ALM, LRM
    and RLM. Digits, rarer marks and the other bidi controls are compared only
    in Python, by :meth:`validate` and :class:`ArabicUniqueValidator`.

    ``validate()`` (called by ``Model.full_clean()``, ModelForms and the admin)
    always applies the full key and reports the error on the field, naming the
    conflicting value.
    """

    def __init__(
        self,
        field_name: str,
        *,
        name: str,
        scope: Sequence[str] = (),
        condition: Q | None = None,
        violation_error_message: _StrOrPromise | None = None,
        violation_error_code: str | None = None,
    ) -> None:
        if not isinstance(field_name, str) or not field_name:
            raise TypeError("ArabicUniqueConstraint needs the name of one text field.")
        if isinstance(scope, str):
            raise TypeError("scope must be a list or tuple of field names, not a string.")
        self.field_name = field_name
        self.scope = tuple(scope)
        extra: dict[str, Any] = {}
        if violation_error_code is not None:
            # Django 5.0+; passing it on 4.2 raises TypeError as Django would.
            extra["violation_error_code"] = violation_error_code
        super().__init__(
            _ArabicUniqueKey(F(field_name), output_field=TextField()),
            *(F(field) for field in self.scope),
            name=name,
            condition=condition,
            violation_error_message=violation_error_message,
            **extra,
        )

    def deconstruct(self) -> Any:
        path, _expressions, kwargs = super().deconstruct()
        if self.scope:
            kwargs["scope"] = self.scope
        return path, (self.field_name,), kwargs

    def __eq__(self, other: object) -> bool:
        if isinstance(other, ArabicUniqueConstraint):
            return (
                self.field_name == other.field_name
                and self.scope == other.scope
                and super().__eq__(other)
            )
        if isinstance(other, BaseConstraint):
            return False
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        parts = [f"field_name={self.field_name!r}", f"name={self.name!r}"]
        if self.scope:
            parts.append(f"scope={self.scope!r}")
        if self.condition is not None:
            parts.append(f"condition={self.condition}")
        return f"<{type(self).__qualname__}: {' '.join(parts)}>"

    def _uses_default_message(self) -> bool:
        return bool(self.violation_error_message == self.default_violation_error_message)

    def conflicting_value(
        self,
        model: type[models.Model],
        instance: models.Model,
        using: str = DEFAULT_DB_ALIAS,
    ) -> str | None:
        """Return the stored value that ``instance`` collides with, or None."""
        value = getattr(instance, _attname(model, self.field_name))
        if value is None:
            return None
        rows = model._base_manager.using(using).all()
        if self.condition is not None:
            rows = rows.filter(self.condition)
        return _conflict(rows, self.field_name, value, instance=instance, scope=self.scope)

    def validate(
        self,
        model: type[models.Model],
        instance: models.Model,
        exclude: Any = None,
        using: str = DEFAULT_DB_ALIAS,
    ) -> None:
        exclude = set(exclude or ())
        if self.field_name in exclude or exclude.intersection(self.scope):
            return
        if self.condition is not None:
            against = {
                field.name: Value(getattr(instance, field.attname), output_field=field)
                for field in model._meta.concrete_fields
                if field.name not in exclude
            }
            if model._meta.pk is not None and model._meta.pk.name not in exclude:
                against["pk"] = Value(instance.pk, output_field=model._meta.pk)
            try:
                if not self.condition.check(against, using=using):
                    return
            except FieldError:
                # The condition refers to an excluded field.
                return
        conflict = self.conflicting_value(model, instance, using)
        if conflict is None:
            return
        value = getattr(instance, _attname(model, self.field_name))
        code = getattr(self, "violation_error_code", None) or ArabicUniqueValidator.code
        if self._uses_default_message():
            error = DjangoValidationError(
                UNIQUE_MESSAGE, code=code, params=_params(model, self.field_name, value, conflict)
            )
        else:
            error = DjangoValidationError(self.get_violation_error_message(), code=code)
        raise DjangoValidationError({self.field_name: [error]})


# -- System check ----------------------------------------------------------------


def _is_text_field(field: object) -> bool:
    return isinstance(field, (CharField, TextField))


def check_arabic_unique_model(model: type[models.Model]) -> list[CheckMessage]:
    """``rtl_admin.E010``: Arabic uniqueness declared on a field that is not text."""
    issues: list[CheckMessage] = []
    label = model._meta.label
    for constraint in model._meta.constraints:
        if not isinstance(constraint, ArabicUniqueConstraint):
            continue
        try:
            field = model._meta.get_field(constraint.field_name)
        except FieldDoesNotExist:
            continue  # Django reports the missing field as models.E012.
        if not _is_text_field(field):
            issues.append(
                Error(
                    f"ArabicUniqueConstraint {constraint.name!r} targets "
                    f"{label}.{constraint.field_name}, which is not a text field.",
                    hint="Point the constraint at a CharField or TextField, or a subclass.",
                    obj=model,
                    id="rtl_admin.E010",
                )
            )
    for field in model._meta.local_fields:
        if _has_unique_validator(field) and not _is_text_field(field):
            issues.append(
                Error(
                    f"ArabicUniqueValidator is attached to {label}.{field.name}, "
                    "which is not a text field.",
                    hint="Attach it to a CharField or TextField, or a subclass, or remove it.",
                    obj=field,
                    id="rtl_admin.E010",
                )
            )
    return issues


def check_arabic_unique_models(
    app_configs: Sequence[AppConfig] | None = None,
) -> list[CheckMessage]:
    """Run ``rtl_admin.E010`` across installed models, or those of ``app_configs``."""
    if app_configs is None:
        candidates = apps.get_models()
    else:
        candidates = [model for config in app_configs for model in config.get_models()]
    return [issue for model in candidates for issue in check_arabic_unique_model(model)]


# -- Admin -------------------------------------------------------------------------

_RACE_ATTR = "_rtl_admin_arabic_unique_race"


class _ArabicUniqueRace(IntegrityError):
    """An ArabicUniqueConstraint fired on save; carries the form error to show."""

    def __init__(self, field_name: str | None, error: DjangoValidationError) -> None:
        super().__init__(" ".join(error.messages))
        self.field_name = field_name
        self.error = error


def _constraint_for(
    exc: IntegrityError, model: type[models.Model]
) -> ArabicUniqueConstraint | None:
    text = str(exc)
    diag = getattr(exc.__cause__, "diag", None)
    reported = getattr(diag, "constraint_name", None)
    for klass in (model, *model._meta.get_parent_list()):
        for constraint in klass._meta.constraints:
            if not isinstance(constraint, ArabicUniqueConstraint):
                continue
            name = constraint.name
            if reported == name or any(
                quoted in text for quoted in (f'"{name}"', f"'{name}'", f".{name}'")
            ):
                return constraint
    return None


def _race_error(
    model: type[models.Model],
    constraint: ArabicUniqueConstraint,
    obj: models.Model | None,
    using: str,
) -> DjangoValidationError:
    field_name = constraint.field_name
    if obj is not None:
        conflict = constraint.conflicting_value(model, obj, using)
        if conflict is not None:
            value = getattr(obj, _attname(model, field_name))
            return DjangoValidationError(
                UNIQUE_MESSAGE,
                code=ArabicUniqueValidator.code,
                params=_params(model, field_name, value, conflict),
            )
    field = model._meta.get_field(field_name)
    return DjangoValidationError(
        RACE_MESSAGE,
        code=ArabicUniqueValidator.code,
        params={
            "model_name": model._meta.verbose_name,
            "field_label": getattr(field, "verbose_name", field_name),
        },
    )


def _with_race_error(form_class: type[ModelForm[Any]], race: _ArabicUniqueRace) -> Any:
    class RaceForm(form_class):  # type: ignore[valid-type,misc]
        def clean(self) -> Any:
            cleaned = super().clean()
            target = race.field_name if race.field_name in self.fields else None
            if target is None or not self.has_error(target):
                self.add_error(target, race.error)
            return cleaned

    RaceForm.__name__ = RaceForm.__qualname__ = form_class.__name__
    return RaceForm


class ArabicUniqueAdminMixin(_Base):
    """Show Arabic uniqueness errors on the form instead of a server error.

    Validation errors from :class:`ArabicUniqueValidator` and
    :class:`ArabicUniqueConstraint` already appear on the field. This mixin
    handles the race the validator cannot see: two saves of equivalent values
    at the same moment. When the database rejects the second one, the form is
    shown again with the error on the field, naming the value saved first. On a
    ``list_editable`` changelist the error is shown as a message instead.
    """

    def get_form(
        self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any
    ) -> Any:
        form = super().get_form(request, obj, change, **kwargs)
        race = getattr(request, _RACE_ATTR, None)
        return form if race is None else _with_race_error(form, race)

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> None:
        model = type(obj)
        using = router.db_for_write(model, instance=obj)
        try:
            with transaction.atomic(using=using):
                super().save_model(request, obj, form, change)
        except IntegrityError as exc:
            constraint = _constraint_for(exc, model)
            if constraint is None:
                raise
            raise _ArabicUniqueRace(
                constraint.field_name, _race_error(model, constraint, obj, using)
            ) from exc

    def save_formset(
        self, request: HttpRequest, form: Any, formset: BaseFormSet[Any], change: bool
    ) -> None:
        model = getattr(formset, "model", None)
        using = router.db_for_write(model) if model is not None else DEFAULT_DB_ALIAS
        try:
            with transaction.atomic(using=using):
                super().save_formset(request, form, formset, change)
        except IntegrityError as exc:
            constraint = _constraint_for(exc, model) if model is not None else None
            if model is None or constraint is None:
                raise
            # The failing inline row is unknown; report it on the parent form.
            raise _ArabicUniqueRace(None, _race_error(model, constraint, None, using)) from exc

    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except _ArabicUniqueRace as race:
            # The other save has committed and this one was rolled back. Render
            # the same submission again, with the error added to the form.
            setattr(request, _RACE_ATTR, race)
            try:
                return super().changeform_view(request, object_id, form_url, extra_context)
            except _ArabicUniqueRace as again:
                return self._race_redirect(request, again)

    def changelist_view(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        try:
            return super().changelist_view(request, extra_context)
        except _ArabicUniqueRace as race:
            return self._race_redirect(request, race)

    def _race_redirect(self, request: HttpRequest, race: _ArabicUniqueRace) -> HttpResponse:
        from django.contrib import messages
        from django.http import HttpResponseRedirect

        self.message_user(request, " ".join(race.error.messages), messages.ERROR)
        return HttpResponseRedirect(request.get_full_path())
