"""Opt-in cleanup of Arabic-script display text and review of stored values."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
from typing import TYPE_CHECKING, Any, TypedDict, cast

from django import forms
from django.contrib import messages
from django.contrib.admin import action
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.utils import quote
from django.core import signing
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist, PermissionDenied, ValidationError
from django.db import DatabaseError, models, transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext, gettext_lazy

from .bidi import BIDI_CONTROL_CHARS
from .search import normalize_arabic

if TYPE_CHECKING:
    from collections.abc import Mapping

    from django.contrib.admin import ModelAdmin
    from django.db.models import QuerySet
    from django.http import HttpRequest

    _Admin = ModelAdmin[Any]
    _TextField = models.TextField[str | None, str | None]
else:
    _Admin = object
    _TextField = models.TextField


class TextFixRules(TypedDict, total=False):
    """Partial rule overrides: locale defaults to 'ar', all switches to True."""

    locale: str
    letter_variant: bool
    confusable: bool
    tatweel: bool
    whitespace: bool
    presentation_form: bool
    bidi_control: bool
    zero_width: bool


@dataclass(frozen=True)
class TextIssue:
    """A diagnostic with half-open code point offsets into the original text."""

    code: str
    start: int
    end: int
    found: str
    suggested: str


_ISSUE_NAMES = {
    "letter_variant": gettext_lazy("Persian or Urdu letter variant"),
    "confusable": gettext_lazy("Latin or Cyrillic lookalike"),
    "tatweel": gettext_lazy("tatweel (elongation mark)"),
    "whitespace": gettext_lazy("extra or nonstandard horizontal space"),
    "presentation_form": gettext_lazy("Arabic presentation form"),
    "bidi_control": gettext_lazy("bidirectional control character"),
    "zero_width": gettext_lazy("zero-width character"),
}
_VARIANTS = {"ک": "ك", "ی": "ي", "ہ": "ه"}
_LOOKALIKES = dict.fromkeys("lIІӀӏ", "ا") | dict.fromkeys("oOоО", "ه")
_ZERO_WIDTH = frozenset("\u00ad\u034f\u180e\u200b\u200c\u200d\u2060\ufeff") | frozenset(
    map(chr, range(0x2061, 0x2065))
)
_HORIZONTAL = re.compile(r"[\t \u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+")
_LIMIT = 500
_PREVIEW_SALT = "django_rtl_admin.textfix.preview"
_PREVIEW_MAX_AGE = 20 * 60


def _plain_str(value: object) -> str:
    # Bypass __str__ on subclasses and __class__ hooks on non-string objects.
    return str.__str__(cast(str, value)) if issubclass(type(value), str) else ""


def _locale_base(locale: object) -> str:
    return _plain_str(locale).strip().lower().replace("_", "-").split("-", 1)[0] or "ar"


def _presentation_form(ch: str) -> str:
    if not ("\ufb50" <= ch <= "\ufdff" or "\ufe70" <= ch <= "\ufefc"):
        return ch
    expanded = unicodedata.normalize("NFKC", ch)
    # Isolated tashkeel is encoded with a spacing placeholder in its decomposition.
    if "\ufe70" <= ch <= "\ufe7f":
        expanded = expanded.removeprefix(" ")
    return expanded


def _word_char(ch: str) -> bool:
    return ch.isalnum() or ch in "_\u200c\u200d" or unicodedata.category(ch).startswith("M")


def _arabic_letter(ch: str) -> bool:
    return ch.isalpha() and unicodedata.name(ch, "").startswith("ARABIC ")


def _analyze(value: object, rules: TextFixRules | None) -> tuple[str, list[TextIssue]]:
    if not (text := _plain_str(value)):
        return "", []
    options: Mapping[str, object] = rules if rules is not None else {}
    enabled = {code for code in _ISSUE_NAMES if options.get(code, True)}
    locale = _locale_base(options.get("locale"))
    issues: list[TextIssue] = []
    chars: list[str] = []
    origins: list[int] = []

    def report(code: str, start: int, end: int, replacement: str) -> None:
        issues.append(TextIssue(code, start, end, text[start:end], replacement))

    for i, ch in enumerate(text):
        expanded = _presentation_form(ch) if "presentation_form" in enabled else ch
        if expanded != ch:
            report("presentation_form", i, i + 1, expanded)
        for part in expanded:
            if "letter_variant" in enabled and locale not in {"fa", "ur"} and part in _VARIANTS:
                replacement = _VARIANTS[part]
                report("letter_variant", i, i + 1, replacement)
            elif "tatweel" in enabled and part == "ـ":
                replacement = normalize_arabic(
                    part,
                    fold_hamza=False,
                    fold_ta_marbuta=False,
                    fold_alef_maqsura=False,
                    strip_tashkeel=False,
                    digits="keep",
                )
                report("tatweel", i, i + 1, replacement)
            elif "bidi_control" in enabled and part in BIDI_CONTROL_CHARS:
                replacement = ""
                report("bidi_control", i, i + 1, replacement)
            elif (
                "zero_width" in enabled
                and part in _ZERO_WIDTH
                and not (locale == "fa" and part == "\u200c")
            ):
                replacement = ""
                report("zero_width", i, i + 1, replacement)
            else:
                replacement = part
            if replacement:
                chars.append(replacement)
                origins.append(i)

    if "confusable" in enabled:
        for word, items in groupby(enumerate(chars), key=lambda item: _word_char(item[1])):
            if not word:
                continue
            letters = [(index, ch) for index, ch in items if ch.isalpha()]
            foreign = [(index, ch) for index, ch in letters if not _arabic_letter(ch)]
            if len(letters) > 2 * len(foreign) and all(ch in _LOOKALIKES for _, ch in foreign):
                for index, ch in foreign:
                    i = origins[index]
                    chars[index] = _LOOKALIKES[ch]
                    report("confusable", i, i + 1, chars[index])

    cleaned = "".join(chars)
    if "whitespace" in enabled:

        def replace_space(match: re.Match[str]) -> str:
            start, end = match.span()
            replacement = " " if start > 0 and end < len(chars) else ""
            if match[0] != replacement:
                report("whitespace", origins[start], origins[end - 1] + 1, replacement)
            return replacement

        cleaned = _HORIZONTAL.sub(replace_space, cleaned)

    return cleaned, sorted(issues, key=lambda issue: issue.start)


def find_text_issues(value: object, *, locale: str = "ar") -> list[TextIssue]:
    """Find default-rule issues in source order; non-strings return an empty list.

    Offsets count Python characters, not bytes. Some spans can overlap, e.g.
    when a presentation form expands to a variant letter. Use fix_arabic_text,
    not independent edits of those spans, to apply the rules together.
    """
    return _analyze(value, {"locale": locale})[1]


def fix_arabic_text(value: object, *, rules: TextFixRules | None = None) -> str:
    """Apply the enabled TextFixRules; non-strings return an empty string.

    All rules are enabled by default. Persian/Urdu locales preserve their
    letter variants, and Persian preserves ZWNJ. This is not a search-key
    transform: hamzas, vowels, digits and line breaks are preserved.
    """
    return _analyze(value, rules)[0]


def _clean_value(value: str | None, rules: TextFixRules | None, strict: bool) -> str | None:
    if value is None:
        return None
    cleaned, issues = _analyze(value, rules)
    if strict and issues:
        raise ValidationError(
            [
                ValidationError(
                    gettext_lazy("Text contains %(issue)s."),
                    code=code,
                    params={"issue": _ISSUE_NAMES[code]},
                )
                for code in dict.fromkeys(issue.code for issue in issues)
            ]
        )
    return cleaned


class ArabicCleanFormFieldMixin(forms.CharField):
    """Put before a CharField subclass to clean input before form validation."""

    def __init__(
        self, *, rules: TextFixRules | None = None, strict: bool = False, **kwargs: Any
    ) -> None:
        self.rules = rules
        self.strict = strict
        # Inspect the original spaces before CharField can strip them.
        kwargs.setdefault("strip", False)
        super().__init__(**kwargs)

    def to_python(self, value: Any) -> str | None:
        cleaned = _clean_value(super().to_python(value), self.rules, self.strict)
        return self.empty_value if cleaned in self.empty_values else cleaned


class ArabicCleanTextField(_TextField):
    """A TextField that cleans on model validation and save, or rejects in strict mode."""

    def __init__(
        self, *args: Any, rules: TextFixRules | None = None, strict: bool = False, **kwargs: Any
    ) -> None:
        self.rules = rules
        self.strict = strict
        super().__init__(*args, **kwargs)

    def deconstruct(self) -> tuple[str, str, Sequence[Any], dict[str, Any]]:
        name, path, args, kwargs = super().deconstruct()
        if self.rules is not None:
            kwargs["rules"] = self.rules
        if self.strict:
            kwargs["strict"] = self.strict
        return name, path, args, kwargs

    def clean(self, value: Any, model_instance: models.Model | None) -> str | None:
        cleaned = _clean_value(self.to_python(value), self.rules, self.strict)
        return cast("str | None", super().clean(cleaned, model_instance))

    def pre_save(self, model_instance: models.Model, add: bool) -> Any:
        value = super().pre_save(model_instance, add)
        if hasattr(value, "resolve_expression"):
            return value
        cleaned = _clean_value(self.to_python(value), self.rules, self.strict)
        setattr(model_instance, self.attname, cleaned)
        return cleaned

    def formfield(self, **kwargs: Any) -> forms.Field | None:
        if self.choices is None:
            kwargs.setdefault("form_class", ArabicCleanFormFieldMixin)
            if issubclass(kwargs["form_class"], ArabicCleanFormFieldMixin):
                kwargs.setdefault("rules", self.rules)
                kwargs.setdefault("strict", self.strict)
                if self.null:
                    kwargs.setdefault("empty_value", None)
        return super().formfield(**kwargs)


@dataclass(frozen=True)
class _Change:
    field: models.CharField[Any, Any] | models.TextField[Any, Any]
    before: str
    after: str
    codes: tuple[str, ...]


@dataclass(frozen=True)
class _Record:
    obj: models.Model
    changes: tuple[_Change, ...]


def _signature(records: list[_Record]) -> str:
    snapshot = sorted(
        (str(record.obj.pk), change.field.name, change.before, change.after, change.codes)
        for record in records
        for change in record.changes
    )
    return sha256(json.dumps(snapshot, ensure_ascii=True).encode("ascii")).hexdigest()


def _show_controls(text: str) -> str:
    return "".join(
        f"[U+{ord(ch):04X}]" if ch in BIDI_CONTROL_CHARS or ch in _ZERO_WIDTH else ch for ch in text
    )


class _StalePreview(Exception):
    pass


class TextFixAdminMixin(_Admin):
    """Preview and confirm fixes on explicitly configured fields of selected records."""

    textfix_fields: Sequence[str] = ()
    textfix_rules: TextFixRules | None = None

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if (
            self.textfix_fields
            and self.actions is not None
            and "review_text_issues" not in self.actions
        ):
            self.actions = (*self.actions, "review_text_issues")

    def _textfix_records(
        self, request: HttpRequest, queryset: QuerySet[Any]
    ) -> tuple[list[_Record], bool]:
        fields = [_text_field(self, name) for name in dict.fromkeys(self.textfix_fields)]
        records: list[_Record] = []
        seen: set[Any] = set()
        count = 0
        for i, obj in enumerate(queryset.all()[: _LIMIT + 1]):
            if i == _LIMIT:
                return records, True
            if obj.pk in seen or not self.has_change_permission(request, obj):
                continue
            seen.add(obj.pk)
            changes = []
            for field in fields:
                if field is None:
                    continue
                value = getattr(obj, field.attname)
                if isinstance(value, str):
                    rules = (
                        field.rules
                        if isinstance(field, ArabicCleanTextField)
                        else self.textfix_rules
                    )
                    after, issues = _analyze(value, rules)
                    if after != value:
                        codes = tuple(dict.fromkeys(issue.code for issue in issues))
                        changes.append(_Change(field, value, after, codes))
            count += len(changes)
            if count > _LIMIT:
                return records, True
            if changes:
                records.append(_Record(obj, tuple(changes)))
        return records, False

    @action(permissions=["change"], description=gettext_lazy("Review text issues"))
    def review_text_issues(
        self, request: HttpRequest, queryset: QuerySet[Any]
    ) -> TemplateResponse | HttpResponseRedirect:
        if request.method != "POST" or not self.has_change_permission(request):
            raise PermissionDenied
        # Resolve the write alias without evaluating a locking query. An explicit
        # .using() on the admin queryset still takes precedence over the router.
        queryset = queryset.using(queryset.select_for_update().db)
        scope = [str(request.user.pk), self.admin_site.name, self.opts.label_lower, queryset.db]
        if "textfix_preview" in request.POST:
            return self._textfix_confirm(request, queryset, scope)

        if not queryset.ordered:
            queryset = queryset.order_by("pk")
        records, truncated = self._textfix_records(request, queryset)
        ids = [str(record.obj.pk) for record in records]
        token = (
            signing.dumps([scope, ids, _signature(records)], salt=_PREVIEW_SALT) if records else ""
        )
        request.current_app = self.admin_site.name
        url_name = f"admin:{self.opts.app_label}_{self.opts.model_name}_change"
        rows = [
            {
                "url": reverse(
                    url_name, args=[quote(record.obj.pk)], current_app=request.current_app
                ),
                "record": _show_controls(str(record.obj)),
                "field": change.field.verbose_name,
                "before": _show_controls(change.before),
                "after": _show_controls(change.after),
                "codes": ", ".join(change.codes),
            }
            for record in records
            for change in record.changes
        ]
        return TemplateResponse(
            request,
            "django_rtl_admin/textfix_preview.html",
            {
                **self.admin_site.each_context(request),
                "opts": self.opts,
                "title": gettext_lazy("Review text issues"),
                "changelist_url": request.get_full_path(),
                "rows": rows,
                "truncated": truncated,
                "ids": ids,
                "checkbox_name": ACTION_CHECKBOX_NAME,
                "preview_token": token,
            },
        )

    def _textfix_confirm(
        self, request: HttpRequest, queryset: QuerySet[Any], scope: list[str]
    ) -> HttpResponseRedirect:
        from django.contrib.admin.models import CHANGE, LogEntry
        from django.contrib.contenttypes.models import ContentType

        using = queryset.db
        try:
            signed_scope, ids, digest = signing.loads(
                request.POST["textfix_preview"], salt=_PREVIEW_SALT, max_age=_PREVIEW_MAX_AGE
            )
            if signed_scope != scope or not 0 < len(ids) <= _LIMIT:
                raise _StalePreview
            with transaction.atomic(using=using):
                # Lock base rows, not joined/possibly DISTINCT changelist rows. The
                # inner query still enforces the current admin queryset and selection.
                selected = queryset.filter(pk__in=ids).order_by().values("pk")
                locked_ids = list(
                    self.model._base_manager.using(using)
                    .filter(pk__in=selected)
                    .order_by("pk")
                    .select_for_update()
                    .values_list("pk", flat=True)
                )
                # Keep admin annotations for per-object permissions and previews.
                records, truncated = self._textfix_records(
                    request, queryset.filter(pk__in=locked_ids)
                )
                if truncated or _signature(records) != digest:
                    raise _StalePreview
                content_type = ContentType.objects.db_manager(using).get_for_model(
                    self.model, for_concrete_model=False
                )
                for record in records:
                    names = []
                    for change in record.changes:
                        if change.field.clean(change.after, record.obj) != change.after:
                            raise ValidationError("The clean value differs from the preview.")
                        setattr(record.obj, change.field.attname, change.after)
                        names.append(change.field.name)
                    record.obj.save(using=using, update_fields=names)
                    record.obj.refresh_from_db(using=using, fields=names)
                    if any(
                        getattr(record.obj, change.field.attname) != change.after
                        for change in record.changes
                    ):
                        raise ValidationError("The saved value differs from the preview.")
                    LogEntry.objects.using(using).create(
                        user_id=request.user.pk,
                        content_type=content_type,
                        object_id=str(record.obj.pk),
                        object_repr=str(record.obj)[:200],
                        action_flag=CHANGE,
                        change_message=json.dumps(
                            [
                                {
                                    "changed": {
                                        "fields": [
                                            str(c.field.verbose_name) for c in record.changes
                                        ]
                                    }
                                }
                            ]
                        ),
                    )
        except (signing.BadSignature, _StalePreview):
            self.message_user(
                request,
                gettext("This text preview is no longer valid. Review the selection again."),
                messages.ERROR,
            )
        except (DatabaseError, ValidationError):
            self.message_user(
                request,
                gettext("The text fixes could not be saved. No records were changed."),
                messages.ERROR,
            )
        else:
            self.message_user(
                request,
                gettext("Text fixes saved. Records changed: %(count)s.") % {"count": len(records)},
                messages.SUCCESS,
            )
        return HttpResponseRedirect(request.get_full_path())


def _text_field(
    model_admin: ModelAdmin[Any], name: object
) -> models.CharField[Any, Any] | models.TextField[Any, Any] | None:
    if isinstance(name, str):
        try:
            field = model_admin.opts.get_field(name)
        except FieldDoesNotExist:
            return None
        if isinstance(field, (models.CharField, models.TextField)) and not (
            field.primary_key or getattr(field, "generated", False)
        ):
            return field
    return None


def check_textfix_admin(model_admin: ModelAdmin[Any]) -> list[Error]:
    """Report invalid textfix_fields on a registered admin."""
    fields = getattr(model_admin, "textfix_fields", ())
    if not isinstance(fields, Sequence) or isinstance(fields, (str, bytes, bytearray)):
        problems = ["textfix_fields must be a sequence of field names."]
    else:
        problems = [
            f"textfix_fields entry {name!r} is not a writable text field on "
            f"{model_admin.opts.label}."
            for name in fields
            if _text_field(model_admin, name) is None
        ]
    return [
        Error(
            problem,
            hint="Use direct CharField or TextField names, excluding primary keys and "
            "generated fields.",
            obj=type(model_admin),
            id="rtl_admin.E011",
        )
        for problem in problems
    ]
