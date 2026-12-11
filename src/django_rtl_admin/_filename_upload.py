"""Migration-serializable ``upload_to`` callable for Django file fields."""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import FileField, Model
from django.utils import timezone


@dataclass(frozen=True)
class SafeUploadTo:
    """Build a relative storage path with a sanitized filename.

    ``FileField(upload_to=SafeUploadTo("receipts", date_path=True))`` stores
    files under ``receipts/YYYY/MM/DD/`` using the current local date. The
    prefix is a trusted relative directory, not a user-supplied filename;
    each component must already be NFC and portable (no silent renaming).
    The entire path fits the field's ``max_length`` (100 by default).
    """

    prefix: str = ""
    date_path: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.date_path, bool):
            raise TypeError("date_path must be a bool")
        if not isinstance(self.prefix, str):
            raise TypeError("prefix must be a string")
        # Don't silently point a configured directory at a different location.
        # Use the same portable component rules as the leaf, allowing just one
        # optional trailing slash. Empty components include absolute paths.
        from .filenames import safe_filename

        prefix = self.prefix.removesuffix("/")
        if self.prefix and any(
            not part or safe_filename(part, max_length=255) != part for part in prefix.split("/")
        ):
            raise ValueError("prefix must be a safe relative directory with '/' separators")
        object.__setattr__(self, "prefix", prefix)

    def __call__(self, instance: object, filename: str) -> str:
        from .filenames import safe_filename

        directories = f"{self.prefix}/" if self.prefix else ""
        if self.date_path:
            now = timezone.now()
            today = timezone.localdate(now) if timezone.is_aware(now) else now.date()
            directories += today.strftime("%Y/%m/%d/")
        # Django doesn't pass the field to upload_to. If the same callable is
        # shared between fields, use the tightest limit so either path fits.
        limit = 100
        if isinstance(instance, Model):
            limit = min(
                (
                    field.max_length
                    for field in instance._meta.fields
                    if isinstance(field, FileField)
                    and field.upload_to is self
                    and field.max_length is not None
                ),
                default=limit,
            )
        remaining = limit - len(directories)
        if remaining < 1:
            raise ValueError("Upload directories leave no room for a filename within max_length")
        return directories + safe_filename(filename, max_length=remaining)

    def deconstruct(self) -> tuple[str, tuple[()], dict[str, str | bool]]:
        """Use the public module path and omit defaults in generated migrations."""
        kwargs: dict[str, str | bool] = {}
        if self.prefix:
            kwargs["prefix"] = self.prefix
        if self.date_path:
            kwargs["date_path"] = self.date_path
        return "django_rtl_admin.filenames.SafeUploadTo", (), kwargs
