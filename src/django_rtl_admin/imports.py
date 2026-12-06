"""Arabic-aware CSV parsing and an opt-in, two-step admin importer."""

from __future__ import annotations

import csv
import io
from codecs import BOM_UTF8
from dataclasses import dataclass
from itertools import islice
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.core import signing
from django.core.checks import Error
from django.core.exceptions import PermissionDenied
from django.db import DataError, IntegrityError, router, transaction
from django.http import Http404, HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.translation import gettext, gettext_lazy

from .bidi import strip_isolates
from .formatting import transliterate_digits
from .search import normalize_arabic

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence
    from typing import IO

    from django.contrib.admin import ModelAdmin
    from django.http import HttpRequest, HttpResponse
    from django.urls import URLPattern

    _Base = ModelAdmin[Any]
else:
    _Base = object

__all__ = ["CsvImportAdminMixin", "read_arabic_csv"]

_DELIMITERS = (",", ";", "\t", "،")
_PREVIEW_TIMEOUT = 15 * 60


def _decode(data: bytes | str, encoding: str | None) -> str:
    if isinstance(data, str):
        return data
    if encoding is not None:
        return data.decode(encoding)
    if data.startswith(BOM_UTF8):
        return data.decode("utf-8-sig")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("windows-1256")


def _records(text: str, delimiter: str) -> Iterator[list[str]]:
    reader = csv.reader(
        io.StringIO(text, newline=""), delimiter=delimiter, skipinitialspace=True, strict=True
    )
    for row in reader:
        if row:
            yield [cell.strip() for cell in row]


def _sniff_delimiter(text: str) -> str:
    # csv.Sniffer's frequency heuristic only counts ASCII; try parsing logical
    # records with each candidate instead, so quoted separators don't count.
    best, best_score = ",", (0, 0, 0)
    for delimiter in _DELIMITERS:
        records = _records(text, delimiter)
        try:
            width = len(next(records, []))
        except csv.Error:
            continue
        if width < 2:
            continue
        matches = mismatches = 0
        try:
            for record in islice(records, 8):
                if len(record) == width:
                    matches += 1
                else:
                    mismatches += 1
        except csv.Error:
            mismatches += 1
        score = (matches + 1, -mismatches, width)
        if score > best_score:
            best, best_score = delimiter, score
    return best


def _csv_records(
    data: bytes | str, encoding: str | None, delimiter: str | None
) -> Iterator[list[str]]:
    text = strip_isolates(_decode(data, encoding).removeprefix("\ufeff"))
    return _records(text, _sniff_delimiter(text) if delimiter is None else delimiter)


def read_arabic_csv(
    file: IO[bytes] | IO[str], *, encoding: str | None = None, delimiter: str | None = None
) -> Iterator[dict[str, str]]:
    """Yield header-keyed rows from an open binary or text file.

    Without an explicit encoding, a UTF-8 BOM selects UTF-8 with BOM; otherwise
    try strict UTF-8, then Windows-1256. Text streams are already decoded; open
    them with ``newline=''``. An explicit delimiter bypasses detection of comma,
    semicolon, tab and Arabic comma. Single-column files default to comma.

    Bidi controls and outer whitespace are stripped; digits and other spelling
    are retained. Empty files yield nothing. Missing/duplicate column names,
    invalid quoting and rows with the wrong number of cells raise ``csv.Error``.
    The stream is read from its current position and is not closed.
    """
    records = _csv_records(file.read(), encoding, delimiter)
    headers = next(records, None)
    if headers is None:
        return
    if "" in headers or len(set(headers)) != len(headers):
        raise csv.Error("CSV headers must be nonempty and unique.")
    for cells in records:
        if len(cells) != len(headers):
            raise csv.Error("CSV row has a different number of cells than the header.")
        yield dict(zip(headers, cells))  # noqa: B905 - the widths are checked above


def _header_key(value: str) -> str:
    return normalize_arabic(strip_isolates(value)).strip().casefold()


def _check_csv_import_admin(model_admin: ModelAdmin[Any]) -> list[Error]:
    if not isinstance(model_admin, CsvImportAdminMixin):
        return []
    allowed = {
        field.name
        for field in (*model_admin.opts.fields, *model_admin.opts.many_to_many)
        if field.editable and not field.primary_key
    }
    return [
        Error(
            f"csv_import_fields names an unknown or non-importable field {name!r} "
            f"on {model_admin.opts.label}.",
            hint="Use an editable model field other than a primary key.",
            obj=model_admin.__class__,
            id="rtl_admin.E008",
        )
        for name in model_admin.csv_import_fields
        if name not in allowed
    ]


class _UploadForm(forms.Form):
    file = forms.FileField(
        label=gettext_lazy("CSV file"),
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,text/csv"}),
    )


class _ImportError(ValueError):
    """An error safe to display in the admin."""


@dataclass
class _PreviewRow:
    number: int
    cells: list[str]
    errors: list[str]


@dataclass
class _Preview:
    headers: list[str]
    rows: list[_PreviewRow]
    header_errors: list[str]
    valid: list[dict[str, str]]
    columns: tuple[str, ...]


class CsvImportAdminMixin(_Base):
    """Add a preview-and-confirm CSV import to a ``ModelAdmin`` changelist.

    Set ``csv_import_fields`` to a mapping of editable model field names to
    accepted CSV header aliases (a string or sequence of strings per field).
    Add permission is required. No model instances are saved during preview.
    """

    csv_import_fields: Mapping[str, str | Sequence[str]] = {}
    csv_import_max_rows = 1000
    csv_import_max_bytes = 1_048_576
    change_list_template = "django_rtl_admin/csv_import/change_list.html"

    @property
    def _csv_import_url_name(self) -> str:
        return f"{self.opts.app_label}_{self.opts.model_name}_csv_import"

    def get_urls(self) -> list[URLPattern]:
        return [
            path(
                "import-csv/",
                self.admin_site.admin_view(self.csv_import_view),
                name=self._csv_import_url_name,
            ),
            *super().get_urls(),
        ]

    def _csv_url(self, name: str) -> str:
        return reverse(f"admin:{name}", current_app=self.admin_site.name)

    def changelist_view(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        context = dict(extra_context or {})
        if self.csv_import_fields and self.has_add_permission(request):
            context["csv_import_url"] = self._csv_url(self._csv_import_url_name)
        return super().changelist_view(request, context)

    def get_csv_import_form(self, request: HttpRequest) -> type[forms.ModelForm[Any]]:
        """Return a ModelForm for CSV cells, using model widgets and ``self.form``."""
        if _check_csv_import_admin(self):
            raise _ImportError(gettext("CSV import is not configured correctly."))
        fields = tuple(self.csv_import_fields)
        model_form = forms.modelform_factory(self.model, form=self.form, fields=fields)
        readonly = self.get_readonly_fields(request)
        for name in fields:
            field = model_form.base_fields.get(name)
            if (
                field is None
                or name in readonly
                or field.disabled
                or isinstance(
                    field.widget, (forms.MultiWidget, forms.FileInput, forms.SelectMultiple)
                )
            ):
                raise _ImportError(gettext("CSV import is not configured correctly."))
        return model_form

    def _csv_bound_form(
        self, model_form: type[forms.ModelForm[Any]], values: dict[str, str]
    ) -> forms.ModelForm[Any]:
        data: dict[str, Any] = values.copy()
        bound = model_form(data=data)
        invalid = []
        for name in list(bound.fields):
            if name not in values:
                # Also drops custom declared form fields outside the allowlist.
                del bound.fields[name]
                continue
            if isinstance(bound.fields[name].widget, forms.CheckboxInput):
                value = values[name].casefold()
                if value in {"1", "true", "yes", "on"}:
                    data[name] = True
                elif value in {"", "0", "false", "no", "off"}:
                    data[name] = False
                else:
                    invalid.append(name)
        for name in invalid:
            bound.add_error(name, gettext("Enter a valid boolean value."))
        return bound

    def _csv_columns(
        self, model_form: type[forms.ModelForm[Any]], headers: list[str]
    ) -> tuple[list[str | None], list[str]]:
        aliases: dict[str, str] = {}
        for name, names in self.csv_import_fields.items():
            for alias in (names,) if isinstance(names, str) else names:
                key = _header_key(alias)
                if not key or aliases.setdefault(key, name) != name:
                    raise _ImportError(gettext("CSV import is not configured correctly."))

        columns: list[str | None] = []
        seen: set[str] = set()
        errors = []
        for header in headers:
            matched = aliases.get(_header_key(header))
            if matched is None:
                errors.append(gettext("Unknown header: %(header)s.") % {"header": header})
            elif matched in seen:
                errors.append(gettext("Repeated header: %(header)s.") % {"header": header})
            else:
                seen.add(matched)
            columns.append(matched)

        for name, names in self.csv_import_fields.items():
            if name not in seen and model_form.base_fields[name].required:
                label = names if isinstance(names, str) else " / ".join(names)
                errors.append(gettext("Missing required header: %(header)s.") % {"header": label})
        return columns, errors

    def _csv_preview(self, request: HttpRequest, data: bytes) -> _Preview:
        records = _csv_records(data, None, None)
        headers = next(records, [])
        if not headers:
            raise _ImportError(gettext("The CSV file has no header row."))
        model_form = self.get_csv_import_form(request)
        columns, errors = self._csv_columns(model_form, headers)
        preview = _Preview(headers, [], errors, [], tuple(name for name in columns if name))
        for number, cells in enumerate(records, start=1):
            if number > self.csv_import_max_rows:
                raise _ImportError(
                    gettext("The CSV file exceeds the %(limit)s row limit.")
                    % {"limit": self.csv_import_max_rows}
                )
            cells = [transliterate_digits(cell) for cell in cells]
            row = _PreviewRow(number, cells, [])
            preview.rows.append(row)
            if len(cells) != len(headers):
                row.errors.append(
                    gettext("This row does not have the same number of cells as the header.")
                )
            elif not errors:
                values = {
                    name: value
                    for name, value in zip(columns, cells, strict=True)
                    if name is not None
                }
                bound = self._csv_bound_form(model_form, values)
                if bound.is_valid():
                    preview.valid.append(values)
                else:
                    row.errors.extend(
                        f"{bound[name].label}: {error}" if name in bound.fields else str(error)
                        for name, field_errors in bound.errors.items()
                        for error in field_errors
                    )
        if not preview.rows:
            preview.header_errors.append(gettext("The CSV file has no data rows."))
        return preview

    def _csv_confirm(self, request: HttpRequest, key: str, token: str) -> None:
        pending = request.session.get(key)
        if not token or not pending:
            raise _ImportError(gettext("This preview has expired. Upload the file again."))
        try:
            columns, valid, skipped, uploaded_size = signing.loads(
                token, salt=f"{key}:{pending}", max_age=_PREVIEW_TIMEOUT
            )
        except signing.BadSignature as exc:
            raise _ImportError(gettext("This preview has expired. Upload the file again.")) from exc
        # An older or tampered token must not consume a newer valid preview.
        request.session.pop(key)
        model_form = self.get_csv_import_form(request)
        if (
            not set(columns).issubset(self.csv_import_fields)
            or len(valid) + skipped > self.csv_import_max_rows
            or uploaded_size > self.csv_import_max_bytes
        ):
            raise _ImportError(gettext("This preview has expired. Upload the file again."))

        created = 0
        try:
            with transaction.atomic(using=router.db_for_write(self.model)):
                for values in valid:
                    form = self._csv_bound_form(model_form, values)
                    if not form.is_valid():
                        skipped += 1
                        continue
                    obj = self.save_form(request, form, change=False)
                    self.save_model(request, obj, form, change=False)
                    self.save_related(request, form, [], change=False)
                    self.log_addition(request, obj, [{"added": {}}])
                    created += 1
        except (IntegrityError, DataError) as exc:
            raise _ImportError(
                gettext("The database rejected the import. No rows were saved.")
            ) from exc
        self.message_user(
            request,
            gettext("CSV import complete. Created: %(created)s. Skipped: %(skipped)s.")
            % {"created": created, "skipped": skipped},
            level=messages.SUCCESS,
        )

    def csv_import_view(self, request: HttpRequest) -> HttpResponse:
        """Upload, preview or confirm a CSV import."""
        if not self.has_add_permission(request):
            raise PermissionDenied
        if not self.csv_import_fields:
            raise Http404
        if request.method not in {"GET", "POST"}:
            return HttpResponseNotAllowed(["GET", "POST"])

        request.current_app = self.admin_site.name
        import_url = self._csv_url(self._csv_import_url_name)
        changelist_url = (
            self._csv_url(f"{self.opts.app_label}_{self.opts.model_name}_changelist")
            if self.has_view_or_change_permission(request)
            else ""
        )
        key = f"rtl_admin:csv:{self.admin_site.name}:{self.opts.label_lower}"
        form = _UploadForm()
        preview = None
        token = error = ""
        try:
            if request.method == "POST" and "confirm" in request.POST:
                self._csv_confirm(request, key, request.POST["confirm"])
                return HttpResponseRedirect(changelist_url or import_url)
            if request.method == "POST":
                request.session.pop(key, None)
                form = _UploadForm(request.POST, request.FILES)
                if form.is_valid():
                    uploaded = form.cleaned_data["file"]
                    if uploaded.size > self.csv_import_max_bytes:
                        raise _ImportError(
                            gettext("The CSV file exceeds the %(limit)s byte limit.")
                            % {"limit": self.csv_import_max_bytes}
                        )
                    preview = self._csv_preview(request, uploaded.read())
                    if preview.valid:
                        nonce = uuid4().hex
                        token = signing.dumps(
                            (
                                preview.columns,
                                preview.valid,
                                len(preview.rows) - len(preview.valid),
                                uploaded.size,
                            ),
                            salt=f"{key}:{nonce}",
                            compress=True,
                        )
                        request.session[key] = nonce
        except (csv.Error, UnicodeError):
            error = gettext("This file could not be read as CSV.")
        except _ImportError as exc:
            error = str(exc)
        return TemplateResponse(
            request,
            "django_rtl_admin/csv_import/import.html",
            {
                **self.admin_site.each_context(request),
                "title": gettext("Preview CSV import") if preview else gettext("Import CSV"),
                "opts": self.opts,
                "form": form,
                "import_error": error,
                "preview": preview,
                "token": token,
                "import_url": import_url,
                "changelist_url": changelist_url,
            },
        )
