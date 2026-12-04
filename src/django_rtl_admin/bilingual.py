"""Bilingual (Arabic/English) model fields, template helpers, and admin mixin.

Arab admin sites routinely store names, titles and descriptions twice — once in
Arabic (``<name>_ar``) and once in English (``<name>_en``).  ``BilingualField``
contributes those two ordinary Django columns to a model through
``contribute_to_class()`` so migrations stay plain and stable, and attaches a
read-only descriptor that resolves the active language with a predictable
fallback order:

1. The active language (``ar*`` prefers ``<name>_ar``; ``en*`` prefers
   ``<name>_en``).  When the active language is neither Arabic nor English — or
   when translations are inactive — ``settings.LANGUAGE_CODE`` decides if it is
   Arabic or English, defaulting to English first otherwise.
2. The other column, if the preferred side is empty or whitespace-only.
3. The empty string ``""`` when both sides are empty.

Pair ``BilingualField`` with ``BilingualAdminMixin`` on a ``ModelAdmin`` to
group each ``(<name>_ar, <name>_en)`` pair into a single labelled row with
``dir="rtl" lang="ar"`` and ``dir="ltr" lang="en"``, enforce the required side
with a translated validation message, and let ``search_fields``,
``list_display``, ``list_display_links``, ``sortable_by``, ``ordering``,
``fields``, ``fieldsets`` and ``exclude`` refer to the logical field name.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import FunctionType
from typing import TYPE_CHECKING, Any, Literal, cast, overload

from django.apps import apps
from django.conf import settings
from django.core.checks import CheckMessage, Error
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.db.models.constants import LOOKUP_SEP
from django.utils.text import capfirst
from django.utils.translation import get_language, gettext, gettext_lazy

if TYPE_CHECKING:
    from django.apps import AppConfig
    from django.contrib.admin import ModelAdmin
    from django.db.models.expressions import Combinable
    from django.forms import Field as FormField
    from django.http import HttpRequest
    from django.utils.functional import Promise

    _Display = str | Callable[[Any], Any]
    _ListDisplay = list[_Display] | tuple[_Display, ...]
    _Base = ModelAdmin[Any]
else:
    _Base = object

RequiredSide = Literal["ar", "en"] | None

_VALID_REQUIRED: tuple[str | None, ...] = ("ar", "en", None)
_BILINGUAL_REGISTRY_ATTR = "_rtl_admin_bilingual_fields"
_BILINGUAL_OWNER_ATTR = "_rtl_admin_bilingual_owner"
_SEARCH_PREFIXES = ("^", "=", "@")

_REQUIRED_AR_MESSAGE = gettext_lazy("The Arabic value is required.")
_REQUIRED_EN_MESSAGE = gettext_lazy("The English value is required.")


def _language_bucket(code: str | None) -> Literal["ar", "en"] | None:
    """Map a language tag to ``"ar"``, ``"en"``, or ``None`` for any other language."""
    if not code:
        return None
    base = code.replace("_", "-").strip().lower().split("-", 1)[0]
    if base == "ar":
        return "ar"
    if base == "en":
        return "en"
    return None


def _language_order(language: str | None = None) -> tuple[Literal["ar", "en"], Literal["ar", "en"]]:
    """Return ``("ar", "en")`` or ``("en", "ar")`` for the active or given language.

    Active Arabic locales (``ar``, ``ar-eg``, ``ar-sa``, …) pick Arabic first;
    English locales (``en``, ``en-gb``, …) pick English first.  Any third
    language (or ``None`` when translations are inactive) falls back to
    ``settings.LANGUAGE_CODE`` when it is Arabic or English, and to
    ``("en", "ar")`` otherwise.
    """
    bucket = _language_bucket(language if language is not None else get_language())
    if bucket is None:
        default_lang = str(getattr(settings, "LANGUAGE_CODE", "") or "")
        bucket = _language_bucket(default_lang)
    if bucket == "ar":
        return ("ar", "en")
    return ("en", "ar")


def _clean_text(value: Any) -> str:
    """Return ``value`` as ``str`` (preserving ``SafeData``) if non-blank, else ``""``."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    return text if text.strip() else ""


def bilingual(
    value_ar: Any,
    value_en: Any,
    *,
    language: str | None = None,
) -> str:
    """Pick the Arabic or English value for the active language, with fallback.

    Fallback order:

    1. The value matching ``language`` (or Django's active language when
       ``language`` is ``None``).  For a language other than Arabic or English,
       ``settings.LANGUAGE_CODE`` is checked next, defaulting to English first.
    2. The other language's value if the preferred side is ``None``, empty, or
       whitespace-only.
    3. ``""`` if both values are empty or whitespace-only.

    Non-empty ``SafeString`` values keep their safe type; plain values are
    returned as ``str``.
    """
    ar_text = _clean_text(value_ar)
    en_text = _clean_text(value_en)
    first, _second = _language_order(language)
    if first == "ar":
        return ar_text or en_text
    return en_text or ar_text


@dataclass(frozen=True)
class _BilingualSpec:
    """Metadata stored on a model class for each declared ``BilingualField``."""

    name: str
    ar_field_name: str
    en_field_name: str
    verbose_name: str | Promise
    required: Any
    help_text: str | Promise
    field_class: type[models.Field[Any, Any]]
    clashes: tuple[str, ...] = ()


class BilingualDescriptor:
    """Read-only descriptor returning the active-language value for a ``BilingualField``."""

    def __init__(self, spec: _BilingualSpec) -> None:
        self.spec = spec
        self.name = spec.name
        self.ar_field_name = spec.ar_field_name
        self.en_field_name = spec.en_field_name
        self.short_description = spec.verbose_name

    @overload
    def __get__(self, instance: None, owner: type[Any] | None = None) -> BilingualDescriptor: ...

    @overload
    def __get__(self, instance: Any, owner: type[Any] | None = None) -> str: ...

    def __get__(self, instance: Any, owner: type[Any] | None = None) -> BilingualDescriptor | str:
        if instance is None:
            return self
        return bilingual(
            getattr(instance, self.ar_field_name, ""),
            getattr(instance, self.en_field_name, ""),
        )

    def __set__(self, instance: Any, value: Any) -> None:
        raise AttributeError(
            f"Cannot set read-only bilingual attribute {self.name!r} on "
            f"{type(instance).__name__}; assign {self.ar_field_name!r} or "
            f"{self.en_field_name!r} instead."
        )

    def __delete__(self, instance: Any) -> None:
        raise AttributeError(
            f"Cannot delete read-only bilingual attribute {self.name!r} on "
            f"{type(instance).__name__}."
        )


def _existing_field_names(cls: type[models.Model]) -> set[str]:
    """Collect field names already attached to ``cls`` or its parent models."""
    names: set[str] = set()
    opts = cls._meta
    for collection in (opts.local_fields, opts.local_many_to_many, opts.private_fields):
        for field in collection:
            names.add(field.name)
    for base in cls.__mro__[1:]:
        base_meta = getattr(base, "_meta", None)
        if base_meta is None:
            continue
        for collection in (
            base_meta.local_fields,
            base_meta.local_many_to_many,
            base_meta.private_fields,
        ):
            for field in collection:
                names.add(field.name)
    return names


def get_bilingual_fields(model: type[models.Model]) -> dict[str, _BilingualSpec]:
    """Return ``{logical_name: spec}`` for ``model`` and all its base models."""
    specs: dict[str, _BilingualSpec] = {}
    for cls in reversed(model.__mro__):
        own = cls.__dict__.get(_BILINGUAL_REGISTRY_ATTR)
        if own:
            specs.update(own)
    return specs


class BilingualField:
    """Model-class helper contributing ``<name>_ar`` and ``<name>_en`` columns.

    Declare it on a Django model like a regular field::

        class Product(models.Model):
            title = BilingualField(max_length=200, required="ar")
            summary = BilingualField(field_class=models.TextField, required=None)

    ``contribute_to_class()`` adds two ordinary Django columns (``title_ar``
    and ``title_en``) directly to the model and installs a read-only
    :class:`BilingualDescriptor` at ``title``.  Because only the two standard
    columns live in ``_meta.local_fields``, ``makemigrations`` records only
    those columns and produces no changes on subsequent runs.

    Parameters
    ----------
    verbose_name:
        Logical human-readable label for the pair (used by
        :class:`BilingualAdminMixin` for form labels).  Defaults to the
        attribute name with underscores replaced by spaces.
    max_length:
        Passed to both generated columns when provided.
    required:
        Which side is required: ``"ar"``, ``"en"``, or ``None`` (default).
        Sets ``blank=False`` on the required column and ``blank=True`` on the
        optional one(s).  Any other value is reported by system check
        ``rtl_admin.E007``.
    field_class:
        Column class to contribute: ``models.CharField`` (default) or
        ``models.TextField`` (or a subclass of either).
    help_text:
        Help text shown once for the pair in :class:`BilingualAdminMixin`.
    db_index:
        Passed to both generated columns.
    default:
        Default string value for both columns (defaults to ``""``).
    editable:
        Passed to both generated columns (defaults to ``True``).
    """

    def __init__(
        self,
        verbose_name: str | Promise | None = None,
        *,
        max_length: int | None = None,
        required: Any = None,
        field_class: type[models.Field[Any, Any]] = models.CharField,
        help_text: str | Promise = "",
        db_index: bool = False,
        default: str = "",
        editable: bool = True,
    ) -> None:
        if not (
            isinstance(field_class, type)
            and issubclass(field_class, (models.CharField, models.TextField))
        ):
            raise TypeError(
                "BilingualField.field_class must be models.CharField or models.TextField."
            )
        self.verbose_name = verbose_name
        self.max_length = max_length
        self.required = required
        self.field_class = field_class
        self.help_text = help_text
        self.db_index = db_index
        self.default = default
        self.editable = editable
        # Reserve two consecutive creation counters so the generated columns sort
        # at this declaration's position among the model's other fields.
        self.creation_counter = models.Field.creation_counter
        models.Field.creation_counter += 2

    def _build_column(self, *, blank: bool, owner_tag: tuple[str, str]) -> models.Field[Any, Any]:
        kwargs: dict[str, Any] = {
            "blank": blank,
            "default": self.default,
            "db_index": self.db_index,
            "editable": self.editable,
        }
        if self.max_length is not None:
            kwargs["max_length"] = self.max_length
        column: models.Field[Any, Any] = self.field_class(**kwargs)
        column.creation_counter = self.creation_counter + (0 if owner_tag[1] == "ar" else 1)
        setattr(column, _BILINGUAL_OWNER_ATTR, owner_tag)
        return column

    def contribute_to_class(
        self, cls: type[models.Model], name: str, private_only: bool = False
    ) -> None:
        ar_name = f"{name}_ar"
        en_name = f"{name}_en"
        existing = _existing_field_names(cls)

        clashes: list[str] = []
        if name in existing:
            clashes.append(name)
        if ar_name in existing:
            clashes.append(ar_name)
        if en_name in existing:
            clashes.append(en_name)

        label: str | Promise = (
            self.verbose_name if self.verbose_name is not None else name.replace("_", " ")
        )
        spec = _BilingualSpec(
            name=name,
            ar_field_name=ar_name,
            en_field_name=en_name,
            verbose_name=label,
            required=self.required,
            help_text=self.help_text,
            field_class=self.field_class,
            clashes=tuple(clashes),
        )

        # Keep a per-class registry dict so subclasses never mutate a parent's dict.
        registry: dict[str, _BilingualSpec] = cls.__dict__.get(_BILINGUAL_REGISTRY_ATTR, None)
        if registry is None:
            registry = {}
            setattr(cls, _BILINGUAL_REGISTRY_ATTR, registry)
        registry[name] = spec

        if ar_name not in existing:
            ar_field = self._build_column(
                blank=self.required != "ar",
                owner_tag=(name, "ar"),
            )
            cls.add_to_class(ar_name, ar_field)

        if en_name not in existing:
            en_field = self._build_column(
                blank=self.required != "en",
                owner_tag=(name, "en"),
            )
            cls.add_to_class(en_name, en_field)

        setattr(cls, name, BilingualDescriptor(spec))


# ---------------------------------------------------------------------------
# System check (rtl_admin.E007)
# ---------------------------------------------------------------------------


def _model_fields_by_name(model: type[models.Model]) -> dict[str, list[Any]]:
    """Group every forward field on ``model`` (local + inherited) by field name."""
    grouped: dict[str, list[Any]] = {}
    opts = model._meta
    seen_ids: set[int] = set()
    for field in (
        *opts.local_fields,
        *opts.local_many_to_many,
        *opts.private_fields,
        *opts.fields,
        *opts.many_to_many,
    ):
        if id(field) in seen_ids:
            continue
        seen_ids.add(id(field))
        grouped.setdefault(field.name, []).append(field)
    return grouped


def check_bilingual_model(model: type[models.Model]) -> list[CheckMessage]:
    """Validate all ``BilingualField`` declarations on ``model``."""
    specs = get_bilingual_fields(model)
    if not specs:
        return []

    issues: list[CheckMessage] = []
    fields_by_name = _model_fields_by_name(model)

    for spec in specs.values():
        if not (isinstance(spec.required, str) or spec.required is None) or (
            spec.required not in _VALID_REQUIRED
        ):
            issues.append(
                Error(
                    f"{model._meta.label}.{spec.name}: BilingualField.required must be "
                    f"'ar', 'en', or None, got {spec.required!r}.",
                    hint="Set required to 'ar', 'en', or None.",
                    obj=model,
                    id="rtl_admin.E007",
                )
            )

        clashing: list[str] = list(spec.clashes)
        if spec.name in fields_by_name and spec.name not in clashing:
            clashing.append(spec.name)

        for lang, col_name in (("ar", spec.ar_field_name), ("en", spec.en_field_name)):
            matches = fields_by_name.get(col_name, [])
            expected_tag = (spec.name, lang)
            owned = [f for f in matches if getattr(f, _BILINGUAL_OWNER_ATTR, None) == expected_tag]
            has_clash = len(matches) != 1 or len(owned) != 1
            if has_clash and col_name not in clashing:
                clashing.append(col_name)

        for clash_name in clashing:
            issues.append(
                Error(
                    f"{model._meta.label}.{spec.name}: BilingualField clashes with "
                    f"existing field {clash_name!r}.",
                    hint=(
                        f"Remove or rename the existing field {clash_name!r}, or "
                        f"rename the BilingualField {spec.name!r}."
                    ),
                    obj=model,
                    id="rtl_admin.E007",
                )
            )

    return issues


def check_bilingual_models(
    app_configs: Sequence[AppConfig] | None = None,
) -> list[CheckMessage]:
    """Run ``rtl_admin.E007`` checks across every installed model."""
    if app_configs is None:
        models_to_check = apps.get_models(include_auto_created=True)
    else:
        models_to_check = [
            model
            for app_config in app_configs
            for model in app_config.get_models(include_auto_created=True)
        ]
    issues: list[CheckMessage] = []
    for model in models_to_check:
        issues.extend(check_bilingual_model(model))
    return issues


# ---------------------------------------------------------------------------
# ModelAdmin mixin
# ---------------------------------------------------------------------------


def _resolve_bilingual_path(
    model: type[models.Model], path: str
) -> tuple[str, _BilingualSpec] | None:
    """Resolve ``"title"`` or ``"relation__title"`` to ``(prefix, spec)``."""
    if LOOKUP_SEP not in path:
        spec = get_bilingual_fields(model).get(path)
        return ("", spec) if spec is not None else None

    parts = path.split(LOOKUP_SEP)
    current_model: type[models.Model] = model
    for segment in parts[:-1]:
        try:
            field = current_model._meta.get_field(segment)
        except FieldDoesNotExist:
            return None
        related_model = getattr(field, "related_model", None)
        if related_model is None or not isinstance(related_model, type):
            return None
        current_model = related_model

    spec = get_bilingual_fields(current_model).get(parts[-1])
    if spec is None:
        return None
    prefix = LOOKUP_SEP.join(parts[:-1]) + LOOKUP_SEP
    return (prefix, spec)


class BilingualAdminMixin(_Base):
    """``ModelAdmin`` mixin for models declaring :class:`BilingualField` pairs.

    - Groups each ``(<name>_ar, <name>_en)`` pair into a single labelled admin
      form row, whether ``fields``/``fieldsets`` are auto-generated or list
      either the logical name (``"title"``) or both column names.
    - Sets ``dir="rtl" lang="ar"`` on the Arabic input and ``dir="ltr" lang="en"``
      on the English input, with translated ``"<Field> (Arabic)"`` and
      ``"<Field> (English)"`` labels.
    - Enforces ``required="ar"`` / ``required="en"`` with a translated
      validation message on the required side.
    - Expands logical bilingual names in ``search_fields``, ``list_display``,
      ``list_display_links``, ``sortable_by``, ``exclude``, ``readonly_fields``,
      and ``ordering``, including the values returned by ``get_*`` hooks that a
      subclass overrides.  A logical name in ``readonly_fields`` makes both
      columns read-only.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # An overridden hook that returns a logical name would bypass the mixin's
        # expansion.  Wrap such hooks on the class (they stay ordinary bound
        # methods, as Django's admin checks expect) and expand their result.
        for name in _EXPANDING_HOOKS:
            owner = next((k for k in cls.__mro__ if name in k.__dict__), None)
            if owner is None or owner is BilingualAdminMixin:
                continue
            func = owner.__dict__[name]
            if not isinstance(func, FunctionType) or getattr(func, _HOOK_WRAPPED_ATTR, False):
                continue
            setattr(cls, name, _wrap_hook(name, func))

    def _bilingual_specs(self) -> dict[str, _BilingualSpec]:
        return get_bilingual_fields(self.model)

    def _bilingual_column_map(self) -> dict[str, tuple[_BilingualSpec, Literal["ar", "en"]]]:
        mapping: dict[str, tuple[_BilingualSpec, Literal["ar", "en"]]] = {}
        for spec in self._bilingual_specs().values():
            mapping[spec.ar_field_name] = (spec, "ar")
            mapping[spec.en_field_name] = (spec, "en")
        return mapping

    # -- system checks -----------------------------------------------------

    def check(self, **kwargs: Any) -> list[CheckMessage]:
        specs = self._bilingual_specs()
        if not specs or not self.ordering:
            return super().check(**kwargs)

        base_checks_cls = self.checks_class

        class _BilingualChecks(base_checks_cls):  # type: ignore[valid-type, misc]
            def _check_ordering_item(
                self, obj: Any, field_name: Any, label: str
            ) -> list[CheckMessage]:
                if isinstance(field_name, str) and field_name.removeprefix("-") in specs:
                    return []
                return cast(
                    "list[CheckMessage]",
                    super()._check_ordering_item(obj, field_name, label),
                )

        return cast("list[CheckMessage]", _BilingualChecks().check(self, **kwargs))

    # -- form layout and widget configuration ------------------------------

    def formfield_for_dbfield(
        self, db_field: models.Field[Any, Any], request: HttpRequest, **kwargs: Any
    ) -> FormField | None:
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        if formfield is None:
            return None
        match = self._bilingual_column_map().get(db_field.name)
        if match is None:
            return formfield
        spec, lang = match
        field_label = capfirst(str(spec.verbose_name))
        if lang == "ar":
            formfield.widget.attrs["dir"] = "rtl"
            formfield.widget.attrs["lang"] = "ar"
            formfield.label = gettext("%(field)s (Arabic)") % {"field": field_label}
            if spec.required == "ar":
                formfield.required = True
                formfield.error_messages = {
                    **formfield.error_messages,
                    "required": _REQUIRED_AR_MESSAGE,
                }
            if spec.help_text and not formfield.help_text:
                formfield.help_text = str(spec.help_text)
        else:
            formfield.widget.attrs["dir"] = "ltr"
            formfield.widget.attrs["lang"] = "en"
            formfield.label = gettext("%(field)s (English)") % {"field": field_label}
            if spec.required == "en":
                formfield.required = True
                formfield.error_messages = {
                    **formfield.error_messages,
                    "required": _REQUIRED_EN_MESSAGE,
                }
        return formfield

    def _group_fields(
        self,
        fields: Sequence[Any],
        *,
        readonly: set[Any],
        excluded: set[str],
    ) -> list[Any]:
        specs = self._bilingual_specs()
        if not specs:
            return list(fields)

        col_to_spec = self._bilingual_column_map()
        top_level_strings = {item for item in fields if isinstance(item, str)}
        consumed: set[str] = set()
        grouped: list[Any] = []

        for item in fields:
            if isinstance(item, str):
                if item in consumed:
                    continue
                if item in specs and item not in readonly:
                    spec = specs[item]
                    pair = tuple(
                        col
                        for col in (spec.ar_field_name, spec.en_field_name)
                        if col not in excluded
                    )
                    if len(pair) == 2:
                        grouped.append(pair)
                    elif len(pair) == 1:
                        grouped.append(pair[0])
                    consumed.update(pair)
                    continue
                match = col_to_spec.get(item)
                if match is not None:
                    spec, _lang = match
                    if (
                        spec.ar_field_name in top_level_strings
                        and spec.en_field_name in top_level_strings
                        and spec.ar_field_name not in excluded
                        and spec.en_field_name not in excluded
                    ):
                        grouped.append((spec.ar_field_name, spec.en_field_name))
                        consumed.add(spec.ar_field_name)
                        consumed.add(spec.en_field_name)
                        continue
                grouped.append(item)
            elif isinstance(item, (tuple, list)):
                expanded_row: list[Any] = []
                for sub in item:
                    if isinstance(sub, str) and sub in specs and sub not in readonly:
                        spec = specs[sub]
                        for col in (spec.ar_field_name, spec.en_field_name):
                            if col not in excluded and col not in expanded_row:
                                expanded_row.append(col)
                    else:
                        expanded_row.append(sub)
                grouped.append(tuple(expanded_row))
            else:
                grouped.append(item)

        return grouped

    def _expand_pairs(self, names: Sequence[Any]) -> tuple[Any, ...]:
        """Replace each logical bilingual name with its two columns."""
        specs = self._bilingual_specs()
        expanded: list[Any] = []
        for name in names:
            spec = specs.get(name) if isinstance(name, str) else None
            if spec is not None:
                expanded.extend((spec.ar_field_name, spec.en_field_name))
            else:
                expanded.append(name)
        return tuple(dict.fromkeys(expanded))

    def _expand_exclude(self, excluded: Any) -> Any:
        if excluded is None or not self._bilingual_specs():
            return excluded
        return self._expand_pairs(excluded)

    def _expand_readonly(self, readonly: Any) -> Any:
        if not readonly or not self._bilingual_specs():
            return readonly
        return self._expand_pairs(readonly)

    def get_exclude(
        self, request: HttpRequest, obj: Any = None
    ) -> list[str] | tuple[str, ...] | None:
        return cast(
            "list[str] | tuple[str, ...] | None",
            self._expand_exclude(super().get_exclude(request, obj)),
        )

    def get_readonly_fields(
        self, request: HttpRequest, obj: Any = None
    ) -> list[str] | tuple[str, ...]:
        return cast(
            "list[str] | tuple[str, ...]",
            self._expand_readonly(super().get_readonly_fields(request, obj)),
        )

    def _group_for_request(
        self, fields: Sequence[Any], request: HttpRequest, obj: Any
    ) -> list[Any]:
        readonly = set(self.get_readonly_fields(request, obj))
        excluded = set(self.get_exclude(request, obj) or ())
        return self._group_fields(fields, readonly=readonly, excluded=excluded)

    def _group_fieldsets(
        self, fieldsets: Sequence[Any], request: HttpRequest, obj: Any
    ) -> list[tuple[Any, Any]]:
        if not self._bilingual_specs():
            return list(fieldsets)
        result: list[tuple[Any, Any]] = []
        for title, opts in fieldsets:
            new_opts: dict[str, Any] = dict(opts)
            if "fields" in new_opts:
                new_opts["fields"] = self._group_for_request(new_opts["fields"], request, obj)
            result.append((title, new_opts))
        return result

    def get_fields(self, request: HttpRequest, obj: Any = None) -> list[Any]:
        return self._group_for_request(super().get_fields(request, obj), request, obj)

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> list[tuple[Any, Any]]:
        return self._group_fieldsets(super().get_fieldsets(request, obj), request, obj)

    # -- changelist search, display, and ordering --------------------------

    def get_search_fields(self, request: HttpRequest) -> list[str] | tuple[str, ...]:
        return cast(
            "list[str] | tuple[str, ...]", self._expand_search(super().get_search_fields(request))
        )

    def _expand_search(self, fields: Any) -> Any:
        if not fields:
            return fields
        expanded: list[str] = []
        for raw in fields:
            entry = str(raw)
            prefix = entry[0] if entry and entry[0] in _SEARCH_PREFIXES else ""
            path = entry[1:] if prefix else entry
            resolved = _resolve_bilingual_path(self.model, path)
            if resolved is not None:
                rel_prefix, spec = resolved
                expanded.append(f"{prefix}{rel_prefix}{spec.ar_field_name}")
                expanded.append(f"{prefix}{rel_prefix}{spec.en_field_name}")
            else:
                expanded.append(entry)
        return tuple(dict.fromkeys(expanded))

    def _expand_display_sequence(self, entries: _ListDisplay) -> tuple[_Display, ...]:
        specs = self._bilingual_specs()
        if not specs:
            return tuple(entries)
        bidi_wrappers: dict[str, Any] = getattr(self, "_bidi_wrappers", {})
        bidi_entry: Callable[..., _Display] | None = getattr(self, "_bidi_entry", None)
        expanded: list[_Display] = []
        for entry in entries:
            if isinstance(entry, str) and entry in specs:
                spec = specs[entry]
                for col in (spec.ar_field_name, spec.en_field_name):
                    if col not in expanded:
                        expanded.append(col)
                continue
            name = getattr(entry, "__name__", None)
            if (
                callable(entry)
                and isinstance(name, str)
                and name in specs
                and bidi_wrappers.get(name) is entry
                and bidi_entry is not None
            ):
                spec = specs[name]
                for col in (spec.ar_field_name, spec.en_field_name):
                    wrapped = bidi_entry(col)
                    if wrapped not in expanded:
                        expanded.append(wrapped)
                continue
            if entry not in expanded:
                expanded.append(entry)
        return tuple(expanded)

    def get_list_display(self, request: HttpRequest) -> _ListDisplay:
        return self._expand_display_sequence(super().get_list_display(request))

    def get_list_display_links(
        self, request: HttpRequest, list_display: _ListDisplay
    ) -> _ListDisplay:
        return cast(
            "_ListDisplay",
            self._expand_optional_display(super().get_list_display_links(request, list_display)),
        )

    def get_sortable_by(self, request: HttpRequest) -> _ListDisplay:
        return cast("_ListDisplay", self._expand_optional_display(super().get_sortable_by(request)))

    def _expand_optional_display(self, entries: Any) -> Any:
        return None if entries is None else self._expand_display_sequence(entries)

    def get_ordering(
        self, request: HttpRequest
    ) -> list[str | Combinable] | tuple[str | Combinable, ...]:
        return cast(
            "list[str | Combinable] | tuple[str | Combinable, ...]",
            self._expand_ordering(super().get_ordering(request)),
        )

    def _expand_ordering(self, ordering: Any) -> Any:
        if not ordering:
            return ordering
        first, _second = _language_order()
        expanded: list[str | Combinable] = []
        for term in ordering:
            if isinstance(term, str):
                desc = term.startswith("-")
                sign = "-" if desc else ""
                path = term[1:] if desc else term
                resolved = _resolve_bilingual_path(self.model, path)
                if resolved is not None:
                    rel_prefix, spec = resolved
                    cols = (
                        (spec.ar_field_name, spec.en_field_name)
                        if first == "ar"
                        else (spec.en_field_name, spec.ar_field_name)
                    )
                    for col in cols:
                        item = f"{sign}{rel_prefix}{col}"
                        if item not in expanded:
                            expanded.append(item)
                    continue
            if term not in expanded:
                expanded.append(term)
        return tuple(expanded)


# Hooks whose overridden results are expanded by ``BilingualAdminMixin.__init_subclass__``.
_EXPANDING_HOOKS = (
    "get_exclude",
    "get_readonly_fields",
    "get_fields",
    "get_fieldsets",
    "get_search_fields",
    "get_list_display",
    "get_list_display_links",
    "get_sortable_by",
    "get_ordering",
)
_HOOK_WRAPPED_ATTR = "_rtl_admin_bilingual_wrapped"


def _expand_hook_result(
    admin_obj: Any, name: str, result: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> Any:
    """Expand logical bilingual names in ``result`` returned by the ``name`` hook."""
    if name == "get_exclude":
        return admin_obj._expand_exclude(result)
    if name == "get_readonly_fields":
        return admin_obj._expand_readonly(result)
    if name == "get_search_fields":
        return admin_obj._expand_search(result)
    if name == "get_ordering":
        return admin_obj._expand_ordering(result)
    if name in ("get_fields", "get_fieldsets"):
        request = args[0] if args else kwargs.get("request")
        obj = args[1] if len(args) > 1 else kwargs.get("obj")
        if name == "get_fields":
            return admin_obj._group_for_request(result, request, obj)
        return admin_obj._group_fieldsets(result, request, obj)
    # get_list_display, get_list_display_links, get_sortable_by
    if not admin_obj._bilingual_specs():
        return result
    return admin_obj._expand_optional_display(result)


def _wrap_hook(name: str, func: Callable[..., Any]) -> Callable[..., Any]:
    """Return ``func`` (an overridden admin hook) with its result expanded."""

    @functools.wraps(func)
    def hook(self: Any, *args: Any, **kwargs: Any) -> Any:
        return _expand_hook_result(self, name, func(self, *args, **kwargs), args, kwargs)

    setattr(hook, _HOOK_WRAPPED_ATTR, True)
    return hook
