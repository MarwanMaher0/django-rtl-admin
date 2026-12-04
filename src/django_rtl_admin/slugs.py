"""Unicode-first Arabic URL slugs, and an opt-in model field for generating them."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from itertools import count
from typing import TYPE_CHECKING, Any, Literal

from django.core.checks import CheckMessage, Error
from django.core.exceptions import FieldDoesNotExist
from django.db import models, router
from django.utils.text import slugify
from django.utils.translation import gettext as _

from .formatting import _ARABIC_SLUG_INPUT, _SLUG_CLEANUP
from .romanize import romanize_arabic

if TYPE_CHECKING:
    from django.forms import Field as FormField

    _SlugField = models.SlugField[str, str]
else:
    _SlugField = models.SlugField

SlugMode = Literal["unicode", "latin"]
_UNICODE_FOLDS = {**_SLUG_CLEANUP, **str.maketrans("أإآٱؤئ", "ااااوي")}
_SEPARATORS = re.compile(r"[\W_]+")


def _check_mode(mode: SlugMode) -> None:
    if mode not in ("unicode", "latin"):
        raise ValueError(f"Unknown slug mode {mode!r}; expected 'unicode' or 'latin'.")


def _shorten(slug: str, limit: int | None) -> str:
    if limit is None or len(slug) <= limit:
        return slug
    boundary = slug.rfind("-", 0, limit + 1)
    return slug[: limit if boundary == -1 else boundary].rstrip("-_")


def arabic_slugify(
    text: str | None, *, mode: SlugMode = "unicode", max_length: int | None = None
) -> str:
    """Make a locale-independent slug, preferring whole segments when shortening.

    Unicode mode keeps letters and numbers, stripping tashkeel and tatweel,
    folding alef variants and hamza carriers, and converting both Arabic digit
    sets to ASCII. Latin mode uses the simple romanization *before* Django's
    ASCII slugifier, so explicitly written short vowels remain meaningful.
    Arabic input with no surviving characters gets the stable fallback ``arabic``.
    """
    _check_mode(mode)
    if max_length is not None and (not isinstance(max_length, int) or max_length < 1):
        raise ValueError("max_length must be a positive integer or None.")
    if not text:
        return ""
    if mode == "latin":
        slug = slugify(romanize_arabic(text, scheme="simple"))
    else:
        cleaned = unicodedata.normalize("NFKC", text).translate(_UNICODE_FOLDS)
        # Deleting a mark can reunite two composable characters (e.g. Hangul).
        cleaned = unicodedata.normalize("NFC", cleaned.lower())
        slug = _SEPARATORS.sub("-", cleaned).strip("-")
    if not slug and _ARABIC_SLUG_INPUT.search(text):
        slug = "arabic"
    return _shorten(slug, max_length)


class ArabicSlugField(_SlugField):
    """Generate an empty slug from ``populate_from`` on save; keep explicit slugs.

    ``unique=True`` checks all rows. Otherwise ``unique_with`` limits collision
    checks to matching values of those fields. Add a matching UniqueConstraint
    for database-enforced scoped uniqueness, especially under concurrent writes.
    """

    def __init__(
        self,
        *args: Any,
        mode: SlugMode = "unicode",
        populate_from: str | None = None,
        unique_with: Sequence[str] = (),
        **kwargs: Any,
    ) -> None:
        _check_mode(mode)
        self.mode = mode
        self.populate_from = populate_from
        if isinstance(unique_with, str):
            raise TypeError("unique_with must be a list or tuple of field names, not a string.")
        self.unique_with = tuple(unique_with)
        super().__init__(*args, allow_unicode=mode == "unicode", **kwargs)

    def formfield(self, **kwargs: Any) -> FormField | None:
        """Add preview media to the stock admin input; preserve custom widgets."""
        if kwargs.get("widget") is not None:
            from django.contrib.admin.widgets import AdminTextInputWidget

            from ._slug_widgets import _AdminSlugInput

            if kwargs["widget"] is AdminTextInputWidget:
                kwargs["widget"] = _AdminSlugInput
        field = super().formfield(**kwargs)
        if field is not None:
            field.widget.attrs["data-arabic-slug-mode"] = self.mode
        return field

    def deconstruct(self) -> tuple[str, str, Sequence[Any], dict[str, Any]]:
        name, path, args, kwargs = super().deconstruct()
        kwargs.pop("allow_unicode", None)  # Derived from mode, never a second source of truth.
        if self.mode != "unicode":
            kwargs["mode"] = self.mode
        if self.populate_from is not None:
            kwargs["populate_from"] = self.populate_from
        if self.unique_with:
            kwargs["unique_with"] = self.unique_with
        return name, path, args, kwargs

    def check(self, **kwargs: Any) -> list[CheckMessage]:
        issues = super().check(**kwargs)
        if self.populate_from is not None:
            try:
                self.model._meta.get_field(self.populate_from)
            except FieldDoesNotExist:
                issues.append(
                    Error(
                        _("populate_from refers to missing field '%(field)s'.")
                        % {"field": self.populate_from},
                        obj=self,
                        id="rtl_admin.E004",
                    )
                )
        return issues

    def pre_save(self, model_instance: models.Model, add: bool) -> Any:
        value = super().pre_save(model_instance, add)
        if value or self.populate_from is None:
            return value
        source = getattr(model_instance, self.populate_from)
        base = arabic_slugify(None if source is None else str(source), mode=self.mode)
        slug = _shorten(base, self.max_length)
        if slug and (self.unique or self.unique_with):
            rows = self._collision_scope(model_instance, add)
            for number in count(2):
                if not rows.filter(**{self.attname: slug}).exists():
                    break
                suffix = f"-{number}"
                room = None if self.max_length is None else self.max_length - len(suffix)
                if room is not None and room < 1:
                    raise ValueError("max_length is too small for a unique slug with a suffix.")
                slug = _shorten(base, room) + suffix
        setattr(model_instance, self.attname, slug)
        return slug

    def _collision_scope(self, instance: models.Model, add: bool) -> models.QuerySet[models.Model]:
        # Don't miss a collision hidden by a filtered default manager or a read replica.
        using = router.db_for_write(self.model, instance=instance)
        rows: models.QuerySet[models.Model] = self.model._base_manager.using(using)
        if not self.unique:
            for name in self.unique_with:
                field = self.model._meta.get_field(name)
                if not isinstance(field, models.Field) or not field.concrete or field.many_to_many:
                    raise ValueError(f"unique_with requires a concrete column, not {name!r}.")
                # For a ForeignKey use the local id, without fetching the related row.
                rows = rows.filter(**{field.attname: getattr(instance, field.attname)})
        return rows if add else rows.exclude(pk=instance.pk)
