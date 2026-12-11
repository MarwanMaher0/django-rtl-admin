"""Django validation and admin integration for upload filenames."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from django import forms
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, ValidationError
from django.db.models import FileField
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from django.contrib.admin import ModelAdmin
    from django.core.checks import CheckMessage
    from django.db.models import Field as ModelField
    from django.forms import Field as FormField
    from django.http import HttpRequest
    from django.utils.functional import Promise

    _AdminBase = ModelAdmin[Any]
    _ListEntry = str | Callable[[Any], str | bool]
    _ListDisplay = list[_ListEntry] | tuple[_ListEntry, ...]
else:
    _AdminBase = object


@deconstructible(path="django_rtl_admin.filenames.SafeFileNameValidator")
class SafeFileNameValidator:
    """Reject misleading upload names without opening or renaming the file."""

    def __call__(self, value: Any) -> None:
        from .filenames import inspect_filename

        name = getattr(value, "name", value)
        if not name:
            return
        if inspect_filename(name).spoof_risk:
            raise ValidationError(
                _(
                    "This filename contains hidden control characters. "
                    "Rename the file and try again."
                ),
                code="unsafe_filename",
            )

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SafeFileNameValidator)

    def __hash__(self) -> int:
        return hash(SafeFileNameValidator)


@dataclass(frozen=True)
class _FileColumn:
    """Changelist columns match their link and sort declarations by field name."""

    admin_order_field: str
    short_description: str | Promise = field(compare=False)

    @property
    def __name__(self) -> str:
        return self.admin_order_field

    def __call__(self, obj: Any) -> str:
        from .filenames import display_filename

        uploaded = getattr(obj, self.admin_order_field)
        return display_filename(uploaded.name) if uploaded else ""


class SafeFileNameAdminMixin(_AdminBase):
    """Validate uploads and show isolated leaf names in configured list columns.

    Set ``safe_filename_fields`` to file field names. Set ``list_display`` as
    usual to put those columns on the changelist. Editable columns remain
    file inputs. This mixin never writes a sanitized name to storage.
    """

    safe_filename_fields: Sequence[str] = ()

    def formfield_for_dbfield(
        self, db_field: ModelField, request: HttpRequest, **kwargs: Any
    ) -> FormField | None:
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if (
            field is not None
            and isinstance(db_field, FileField)
            and db_field.name in self.safe_filename_fields
            and SafeFileNameValidator() not in field.validators
        ):
            field.validators.append(SafeFileNameValidator())
        return field

    def _protect_declared_fields(
        self, form: type[forms.ModelForm[Any]]
    ) -> type[forms.ModelForm[Any]]:
        # Declarative fields bypass formfield_for_dbfield; never append validators
        # to those shared instances. Other admins may use the same ModelForm.
        original_fields = form.base_fields
        replacements = {}
        for name, declared in original_fields.items():
            if (
                name in form.declared_fields
                and name in self.safe_filename_fields
                and isinstance(declared, forms.FileField)
                and SafeFileNameValidator() not in declared.validators
            ):
                copied = deepcopy(declared)
                copied.validators.append(SafeFileNameValidator())
                replacements[name] = copied
        if not replacements:
            return form
        protected_fields = {**original_fields, **replacements}
        subclass = cast("type[forms.ModelForm[Any]]", type(form.__name__, (form,), replacements))
        subclass.base_fields = protected_fields
        return subclass

    def get_form(
        self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any
    ) -> type[forms.ModelForm[Any]]:
        return self._protect_declared_fields(super().get_form(request, obj, change, **kwargs))

    def get_changelist_form(
        self, request: HttpRequest, **kwargs: Any
    ) -> type[forms.ModelForm[Any]]:
        return self._protect_declared_fields(super().get_changelist_form(request, **kwargs))

    def _file_columns(self, entries: _ListDisplay) -> _ListDisplay:
        if not self.safe_filename_fields:
            return entries
        result = []
        for entry in entries:
            if (
                isinstance(entry, str)
                and entry in self.safe_filename_fields
                and entry not in self.list_editable
            ):
                try:
                    model_field = self.model._meta.get_field(entry)
                except FieldDoesNotExist:
                    pass  # Reported by E017.
                else:
                    if isinstance(model_field, FileField):
                        entry = _FileColumn(entry, model_field.verbose_name)
            result.append(entry)
        return tuple(result)

    def get_list_display(self, request: HttpRequest) -> _ListDisplay:
        return self._file_columns(super().get_list_display(request))

    def get_list_display_links(
        self, request: HttpRequest, list_display: _ListDisplay
    ) -> _ListDisplay:
        links = super().get_list_display_links(request, list_display)
        return links if links is None else self._file_columns(links)

    def get_sortable_by(self, request: HttpRequest) -> _ListDisplay:
        sortable = super().get_sortable_by(request)
        return sortable if sortable is None else self._file_columns(sortable)


def check_safe_filename_admin(model_admin: ModelAdmin[Any]) -> list[CheckMessage]:
    """Report invalid upload field configuration on one registered admin."""
    fields = getattr(model_admin, "safe_filename_fields", ())
    hint = "List FileField or ImageField names on this model in safe_filename_fields."

    def issue(message: str) -> Error:
        return Error(message, obj=type(model_admin), hint=hint, id="rtl_admin.E017")

    if not isinstance(fields, Sequence) or isinstance(fields, (bytes, bytearray, str)):
        return [issue("safe_filename_fields must be a sequence of file field names.")]
    errors: list[CheckMessage] = []
    for name in fields:
        field = None
        if isinstance(name, str):
            try:
                field = model_admin.model._meta.get_field(name)
            except FieldDoesNotExist:
                pass
        if not isinstance(field, FileField) or not field.concrete:
            errors.append(
                issue(
                    f"safe_filename_fields entry {name!r} is not a file field on "
                    f"{model_admin.model._meta.label}."
                )
            )
    return errors
