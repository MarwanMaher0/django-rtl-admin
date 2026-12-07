"""SMS segment counting for GSM-7 and UCS-2 text.

Arabic, Persian, emoji or even a single curly quote can move an SMS from the
GSM-7 alphabet (160 units in one segment, 153 per segment when split) to
UCS-2 (70 UTF-16 code units in one segment, 67 per segment when split), so a
message that looks short can be billed as several messages. This module
counts that in pure Python, with no new dependency and no raw SQL:

* :func:`sms_info` never raises and returns a frozen :class:`SmsInfo`.
* :class:`SmsSegmentsValidator` rejects text needing too many segments.
* :class:`SmsTextField` (model field) and :class:`SmsTextFormField` carry a
  ``max_segments`` option; the admin widget shows a live counter.
* :class:`SmsAdminMixin` adds that counter to listed fields and provides a
  preview action. System check ``rtl_admin.E012`` validates ``sms_fields``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from django import forms
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, PermissionDenied
from django.db import models
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.deconstruct import deconstructible
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import get_language_bidi, gettext, gettext_lazy

if TYPE_CHECKING:
    from django.contrib.admin import ModelAdmin
    from django.core.checks import CheckMessage
    from django.db.models import Field as ModelField
    from django.db.models import QuerySet
    from django.http import HttpRequest

    _Base = ModelAdmin[Any]
else:
    _Base = object

#: Encoding names returned by :func:`sms_info`.
SmsEncoding = Literal["gsm7", "ucs2"]

#: GSM-7 units available in a single (non-concatenated) message.
GSM7_SINGLE_LIMIT = 160
#: GSM-7 units per segment of a concatenated message (7 units are the header).
GSM7_SEGMENT_LIMIT = 153
#: UTF-16 units available in a single UCS-2 message.
UCS2_SINGLE_LIMIT = 70
#: UTF-16 units per segment of a concatenated UCS-2 message.
UCS2_SEGMENT_LIMIT = 67

#: The GSM 03.38 basic character set, in code order (the ESC code itself is
#: not a printable character and is therefore not included).
GSM7_BASIC_CHARACTERS = (
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ"
    "ÆæßÉ !\"#¤%&'()*+,-./"
    "0123456789:;<=>?¡"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿"
    "abcdefghijklmnopqrstuvwxyzäöñüà"
)

#: GSM 03.38 extension characters. Each is sent as ESC plus one code, so each
#: counts as two GSM-7 units.
GSM7_EXTENSION_CHARACTERS = "^{}\\[~]|€\f"

GSM7_BASIC = frozenset(GSM7_BASIC_CHARACTERS)
GSM7_EXTENSION = frozenset(GSM7_EXTENSION_CHARACTERS)
GSM7_ALL = GSM7_BASIC | GSM7_EXTENSION


@dataclass(frozen=True)
class SmsInfo:
    """The result of counting one SMS text with :func:`sms_info`.

    Attributes:
        encoding: ``"gsm7"`` when every character is in the GSM-7 basic or
            extension set, otherwise ``"ucs2"``.
        length: Length in encoding units. GSM-7 extension characters count
            as 2; characters outside the Basic Multilingual Plane count as
            2 UTF-16 code units.
        segments: Number of billed SMS segments (0 for empty text).
        per_segment_limit: Units allowed per segment for this text: the
            single-message limit (160 or 70) when ``segments <= 1``, or the
            concatenated limit (153 or 67) for longer texts.
        remaining: Free units in the current (last) segment.
        ucs2_characters: Distinct characters, in first-appearance order,
            that are not in the GSM-7 sets and therefore forced UCS-2.
            Empty for GSM-7 text.
    """

    encoding: str
    length: int
    segments: int
    per_segment_limit: int
    remaining: int
    ucs2_characters: tuple[str, ...] = ()

    @property
    def segment_limit(self) -> int:
        """Alias for :attr:`per_segment_limit`."""
        return self.per_segment_limit

    @property
    def forced_characters(self) -> tuple[str, ...]:
        """Alias for :attr:`ucs2_characters`."""
        return self.ucs2_characters

    @property
    def offending_characters(self) -> tuple[str, ...]:
        """Alias for :attr:`ucs2_characters`."""
        return self.ucs2_characters


def _segment_plan(length: int, single: int, segment: int) -> tuple[int, int, int]:
    if length <= 0:
        return 0, single, single
    if length <= single:
        return 1, single, single - length
    segments = (length + segment - 1) // segment
    return segments, segment, segments * segment - length


def sms_info(text: Any = "") -> SmsInfo:
    """Count the SMS segments needed for ``text``; never raises.

    ``None`` counts as empty text and non-string values are converted with
    ``str()`` (falling back to empty text if that fails). GSM-7 extension
    characters count as 2 units; any character outside the GSM-7 sets forces
    UCS-2, where astral characters count as 2 UTF-16 code units.
    """
    try:
        if text is None:
            value = ""
        elif isinstance(text, str):
            value = text
        else:
            value = str(text)
    except Exception:
        value = ""
    try:
        gsm_length = 0
        ucs2_length = 0
        offending: list[str] = []
        seen: set[str] = set()
        is_gsm7 = True
        for char in value:
            if char in GSM7_BASIC:
                gsm_length += 1
            elif char in GSM7_EXTENSION:
                gsm_length += 2
            else:
                is_gsm7 = False
                if char not in seen:
                    seen.add(char)
                    offending.append(char)
            ucs2_length += 2 if ord(char) > 0xFFFF else 1
        if is_gsm7:
            segments, limit, remaining = _segment_plan(
                gsm_length, GSM7_SINGLE_LIMIT, GSM7_SEGMENT_LIMIT
            )
            return SmsInfo("gsm7", gsm_length, segments, limit, remaining, ())
        segments, limit, remaining = _segment_plan(
            ucs2_length, UCS2_SINGLE_LIMIT, UCS2_SEGMENT_LIMIT
        )
        return SmsInfo("ucs2", ucs2_length, segments, limit, remaining, tuple(offending))
    except Exception:
        return SmsInfo("gsm7", 0, 0, GSM7_SINGLE_LIMIT, GSM7_SINGLE_LIMIT, ())


@deconstructible
class SmsSegmentsValidator:
    """Reject a value whose SMS needs more than ``max_segments`` segments.

    The translated error names the actual segment count and, for UCS-2 text,
    the distinct characters that forced UCS-2 encoding.
    """

    code = "sms_too_many_segments"

    def __init__(self, max_segments: int = 3) -> None:
        self.max_segments = max_segments

    def __call__(self, value: Any) -> None:
        from django.core.exceptions import ValidationError

        info = sms_info(value)
        try:
            too_many = info.segments > self.max_segments
        except Exception:
            too_many = True
        if not too_many:
            return
        params = {"segments": info.segments, "max_segments": self.max_segments}
        if info.ucs2_characters:
            raise ValidationError(
                gettext_lazy(
                    "This text needs %(segments)s SMS segments, exceeding the maximum of "
                    "%(max_segments)s. Characters that force UCS-2: %(characters)s."
                ),
                code=self.code,
                params={**params, "characters": "".join(info.ucs2_characters)},
            )
        raise ValidationError(
            gettext_lazy(
                "This text needs %(segments)s SMS segments, exceeding the maximum of "
                "%(max_segments)s."
            ),
            code=self.code,
            params=params,
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SmsSegmentsValidator):
            return NotImplemented
        return self.max_segments == other.max_segments

    def __hash__(self) -> int:
        return hash((type(self), self.max_segments))


def _counter_text(info: SmsInfo) -> str:
    template = gettext("%(encoding)s · %(segments)s segment(s) · %(remaining)s remaining")
    return template % {
        "encoding": "GSM-7" if info.encoding == "gsm7" else "UCS-2",
        "segments": info.segments,
        "remaining": info.remaining,
    }


def _counter_template() -> str:
    return gettext("%(encoding)s · %(segments)s segment(s) · %(remaining)s remaining")


class SmsTextarea(forms.Textarea):
    """Textarea with a server-rendered SMS counter updated by a small script.

    The initial count is rendered on the server, so it is readable without
    JavaScript. ``django_rtl_admin/js/sms-counter.js`` (no dependencies)
    recomputes it on every ``input`` event using the same GSM-7 tables.
    Logical CSS properties (``text-align: start`` and friends, in
    ``sms-counter.css``) mirror the counter correctly in RTL pages.
    """

    class Media:
        css = {"all": ("django_rtl_admin/css/sms-counter.css",)}
        js = ("django_rtl_admin/js/sms-counter.js",)

    def render(
        self, name: str, value: Any, attrs: dict[str, Any] | None = None, renderer: Any = None
    ) -> SafeString:
        html = super().render(name, value, attrs, renderer)
        text = "" if value is None else value if isinstance(value, str) else str(value)
        info = sms_info(text)
        widget_id = (attrs or {}).get("id", "")
        counter = format_html(
            '<div class="rtl-admin-sms-counter" data-sms-counter data-sms-for="{}" '
            'data-sms-template="{}" data-encoding="{}" data-segments="{}" '
            'data-remaining="{}" data-length="{}" dir="{}">{}</div>',
            widget_id,
            _counter_template(),
            info.encoding,
            info.segments,
            info.remaining,
            info.length,
            "rtl" if get_language_bidi() else "ltr",
            _counter_text(info),
        )
        return SafeString(str(html) + str(counter))


#: Convenient aliases for the admin widget.
SmsTextWidget = SmsTextarea
SmsCounterWidget = SmsTextarea


class SmsTextFormField(forms.CharField):
    """Form ``CharField`` that enforces ``max_segments`` and shows the counter."""

    def __init__(self, *args: Any, max_segments: int = 3, **kwargs: Any) -> None:
        self.max_segments = max_segments
        kwargs.setdefault("widget", SmsTextarea)
        super().__init__(*args, **kwargs)
        if not any(
            isinstance(v, SmsSegmentsValidator) and v.max_segments == max_segments
            for v in self.validators
        ):
            self.validators.append(SmsSegmentsValidator(max_segments))


class SmsTextField(models.TextField):
    """Model ``TextField`` that enforces ``max_segments`` on validation.

    Uses :class:`SmsTextFormField` (with the live counter widget) in forms.
    """

    def __init__(self, *args: Any, max_segments: int = 3, **kwargs: Any) -> None:
        self.max_segments = max_segments
        super().__init__(*args, **kwargs)
        if not any(
            isinstance(v, SmsSegmentsValidator) and v.max_segments == max_segments
            for v in self.validators
        ):
            self.validators.append(SmsSegmentsValidator(max_segments))

    def deconstruct(self) -> tuple[str, str, Sequence[Any], dict[str, Any]]:
        name, path, args, kwargs = super().deconstruct()
        # The validator is re-added from max_segments on reconstruction.
        validators = [
            v for v in kwargs.get("validators", []) if not isinstance(v, SmsSegmentsValidator)
        ]
        if validators:
            kwargs["validators"] = validators
        else:
            kwargs.pop("validators", None)
        if self.max_segments != 3:
            kwargs["max_segments"] = self.max_segments
        return name, path, args, kwargs

    def formfield(self, **kwargs: Any) -> Any:
        if self.choices is not None:
            return super().formfield(**kwargs)
        defaults: dict[str, Any] = {
            "form_class": SmsTextFormField,
            "max_segments": self.max_segments,
            "widget": SmsTextarea,
        }
        defaults.update(kwargs)
        return super().formfield(**defaults)


def _effective_max_segments(model_admin: Any, field: Any = None) -> Any:
    limit = getattr(model_admin, "sms_max_segments", None)
    if limit is None:
        limit = getattr(model_admin, "sms_segments_limit", None)
    if limit is None and field is not None:
        limit = getattr(field, "max_segments", None)
    return 3 if limit is None else limit


def check_sms_admin(model_admin: ModelAdmin[Any]) -> list[CheckMessage]:
    """Validate ``sms_fields``/segment limits on a registered admin (E012)."""
    issues: list[CheckMessage] = []
    hint = "Set sms_fields to a list or tuple of CharField or TextField names."
    fields = getattr(model_admin, "sms_fields", ())
    if not isinstance(fields, Sequence) or isinstance(fields, (str, bytes, bytearray)):
        return [
            Error(
                "sms_fields must be a sequence of field names.",
                hint=hint,
                obj=type(model_admin),
                id="rtl_admin.E012",
            )
        ]
    for name in fields:
        field: Any = None
        if isinstance(name, str):
            try:
                field = model_admin.opts.get_field(name)
            except FieldDoesNotExist:
                field = None
        if not isinstance(field, (models.CharField, models.TextField)):
            issues.append(
                Error(
                    f"sms_fields entry {name!r} is not a text field on {model_admin.opts.label}.",
                    hint=hint,
                    obj=type(model_admin),
                    id="rtl_admin.E012",
                )
            )
            continue
        limit = _effective_max_segments(model_admin, field)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            issues.append(
                Error(
                    f"max_segments for sms_fields entry {name!r} must be at least 1, "
                    f"got {limit!r}.",
                    hint="Set max_segments (sms_max_segments) to a positive integer.",
                    obj=type(model_admin),
                    id="rtl_admin.E012",
                )
            )
    # A bad global limit is reported even when every field is itself valid,
    # and also when sms_fields is empty but the attribute was set badly.
    global_limit = getattr(model_admin, "sms_max_segments", None)
    if global_limit is not None and (
        isinstance(global_limit, bool) or not isinstance(global_limit, int) or global_limit < 1
    ):
        if not issues:
            issues.append(
                Error(
                    f"sms_max_segments must be at least 1, got {global_limit!r}.",
                    hint="Set sms_max_segments to a positive integer.",
                    obj=type(model_admin),
                    id="rtl_admin.E012",
                )
            )
    return issues


class SmsAdminMixin(_Base):
    """Add SMS counters to ``sms_fields`` and a segment-count preview action.

    Set ``sms_fields`` to text field names on the model. Their change-form
    widgets become :class:`SmsTextarea` (live counter, server-rendered
    initial count) and gain an :class:`SmsSegmentsValidator` using
    ``sms_max_segments`` (default 3, or the model field's own
    ``max_segments`` for an :class:`SmsTextField`). The
    ``preview_sms_segments`` action shows, for every selected row and field,
    the encoding, length, segment count and remaining units. Invalid
    configuration is reported by system check ``rtl_admin.E012``.
    """

    sms_fields: Sequence[str] = ()
    sms_max_segments: int | None = None

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.sms_fields and self.actions is not None:
            if "preview_sms_segments" not in self.actions:
                self.actions = (*self.actions, "preview_sms_segments")

    def formfield_for_dbfield(
        self, db_field: ModelField, request: HttpRequest, **kwargs: Any
    ) -> forms.Field | None:
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if field is None or db_field.name not in tuple(self.sms_fields or ()):
            return field
        if not isinstance(field.widget, SmsTextarea):
            widget = SmsTextarea(attrs=dict(field.widget.attrs))
            # Keep an admin-supplied class (e.g. vLargeTextField) if present.
            field.widget = widget
        limit = _effective_max_segments(self, db_field)
        if isinstance(limit, int) and not isinstance(limit, bool) and limit >= 1:
            if not any(
                isinstance(v, SmsSegmentsValidator) and v.max_segments == limit
                for v in field.validators
            ):
                field.validators.append(SmsSegmentsValidator(limit))
        return field

    def preview_sms_segments(
        self, request: HttpRequest, queryset: QuerySet[Any]
    ) -> TemplateResponse:
        from django.contrib.admin.utils import label_for_field, quote

        if not self.has_view_permission(request):
            raise PermissionDenied
        rows: list[dict[str, Any]] = []
        field_names = [name for name in self.sms_fields if isinstance(name, str)]

        def _admin_url(view: str, *args: Any) -> str:
            from django.urls import NoReverseMatch

            try:
                return str(
                    reverse(
                        f"{self.admin_site.name}:{self.opts.app_label}_"
                        f"{self.opts.model_name}_{view}",
                        args=args,
                        current_app=self.admin_site.name,
                    )
                )
            except NoReverseMatch:
                return ""

        for obj in queryset:
            for name in field_names:
                value = getattr(obj, name, "")
                info = sms_info("" if value is None else value)
                rows.append(
                    {
                        "label": str(obj),
                        "url": _admin_url("change", quote(obj.pk)),
                        "field_label": label_for_field(name, self.model, self, return_attr=False),
                        "value": "" if value is None else str(value),
                        "encoding": "GSM-7" if info.encoding == "gsm7" else "UCS-2",
                        "length": info.length,
                        "segments": info.segments,
                        "remaining": info.remaining,
                        "ucs2_characters": "".join(info.ucs2_characters),
                    }
                )
        request.current_app = self.admin_site.name
        return TemplateResponse(
            request,
            "django_rtl_admin/sms_preview.html",
            {
                **self.admin_site.each_context(request),
                "opts": self.opts,
                "title": gettext("Preview SMS segment counts"),
                "changelist_url": _admin_url("changelist"),
                "rows": rows,
            },
        )

    # Equivalent of @admin.action(permissions=["view"], description=...),
    # applied without importing django.contrib.admin at module import time
    # (this module is also imported while INSTALLED_APPS is being populated).
    preview_sms_segments.short_description = gettext_lazy("Preview SMS segment counts")  # type: ignore[attr-defined]
    preview_sms_segments.allowed_permissions = ["view"]  # type: ignore[attr-defined]


__all__ = [
    "GSM7_BASIC",
    "GSM7_BASIC_CHARACTERS",
    "GSM7_EXTENSION",
    "GSM7_EXTENSION_CHARACTERS",
    "GSM7_SEGMENT_LIMIT",
    "GSM7_SINGLE_LIMIT",
    "UCS2_SEGMENT_LIMIT",
    "UCS2_SINGLE_LIMIT",
    "SmsAdminMixin",
    "SmsCounterWidget",
    "SmsEncoding",
    "SmsInfo",
    "SmsSegmentsValidator",
    "SmsTextField",
    "SmsTextFormField",
    "SmsTextWidget",
    "SmsTextarea",
    "check_sms_admin",
    "sms_info",
]
