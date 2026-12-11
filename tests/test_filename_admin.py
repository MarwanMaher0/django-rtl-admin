"""Validate upload names and exercise the actual admin upload form."""

import pytest
from django import forms
from django.apps import apps
from django.contrib import admin
from django.core.checks import Error, run_checks
from django.core.exceptions import ValidationError
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from django.db.migrations.writer import MigrationWriter
from django.test import RequestFactory
from django.test.utils import isolate_apps
from django.urls import reverse
from django.utils.translation import override

from django_rtl_admin._filename_admin import check_safe_filename_admin
from django_rtl_admin.filenames import SafeFileNameValidator, display_filename

from .testapp.filename_urls import Attachment, AttachmentAdmin, site

pytestmark = pytest.mark.urls("tests.testapp.filename_urls")


@pytest.fixture(autouse=True)
def restore_language():
    # LocaleMiddleware activates the requested language on the test thread.
    # Scope the whole request (including template rendering) to this test.
    with override("en"):
        yield


def test_validator_does_not_rename_or_read_upload():
    upload = SimpleUploadedFile("تقرير 2026.pdf", b"test content")
    assert SafeFileNameValidator()(upload) is None
    assert upload.name == "تقرير 2026.pdf"
    assert upload.tell() == 0


@pytest.mark.parametrize("value", ["", None, "نسخة.pdf", "draft/Report تقرير.csv"])
def test_validator_accepts_empty_and_non_spoofed_names(value):
    SafeFileNameValidator()(value)


@pytest.mark.parametrize("name", ["می\u200cخواهم.txt", "👨\u200d👩\u200d👧.png"])
def test_admin_upload_field_accepts_join_controls_without_renaming(name):
    form_class = site._registry[Attachment].get_form(
        RequestFactory().get("/"), fields=("document",)
    )
    field = form_class().fields["document"]
    assert SafeFileNameValidator() in field.validators
    assert field.clean(SimpleUploadedFile(name, b"test content")).name == name


def test_validator_checks_raw_name_including_discarded_directories():
    with pytest.raises(ValidationError) as exc:
        SafeFileNameValidator()("\u202e/notes.txt")
    assert exc.value.code == "unsafe_filename"


def test_validator_migration_uses_public_path():
    validator = SafeFileNameValidator()
    expression, imports = MigrationWriter.serialize(validator)
    assert expression == "django_rtl_admin.filenames.SafeFileNameValidator()"
    assert imports == {"import django_rtl_admin.filenames"}
    assert len({validator, SafeFileNameValidator()}) == 1
    assert validator != object()


def test_only_configured_form_fields_gain_validation():
    model_admin = site._registry[Attachment]
    request = RequestFactory().get("/")
    fields = model_admin.get_form(request, fields=("title", "document", "other")).base_fields
    validator = SafeFileNameValidator()
    assert fields["document"].validators.count(validator) == 1
    assert validator not in fields["title"].validators
    assert validator not in fields["other"].validators
    assert validator not in Attachment._meta.get_field("document").validators


def test_declared_field_is_protected_without_changing_shared_model_form():
    class SharedForm(forms.ModelForm):
        document = forms.FileField(label="Custom label")

        class Meta:
            model = Attachment
            fields = ["document"]

    class CustomAdmin(AttachmentAdmin):
        form = SharedForm

    model_admin = CustomAdmin(Attachment, site)
    request = RequestFactory().get("/")
    for make_form in (model_admin.get_form, model_admin.get_changelist_form):
        form = make_form(request, fields=["document"], form=SharedForm)(
            {}, files={"document": SimpleUploadedFile("تقرير\u2066.txt", b"content")}
        )
        assert form.fields["document"].label == "Custom label"
        assert form.fields["document"].validators.count(SafeFileNameValidator()) == 1
        assert not form.is_valid()
        assert form.errors.as_data()["document"][0].code == "unsafe_filename"
    assert SafeFileNameValidator() not in SharedForm.base_fields["document"].validators


def test_arabic_changelist_shows_isolated_escaped_leaf_and_keeps_links(admin_client):
    row = Attachment.objects.create(title="Filename", document="documents/أ\u202e<ب>.pdf")
    response = admin_client.get(
        reverse("filename_admin:testapp_attachment_changelist"), HTTP_ACCEPT_LANGUAGE="ar"
    )
    assert response.status_code == 200
    html = response.content.decode()
    assert "\u2068أ&lt;ب&gt;\u2069.pdf</a>" in html
    assert "\u202e" not in html
    assert reverse("filename_admin:testapp_attachment_change", args=[row.pk]) in html
    cl = response.context["cl"]
    column = next(item for item in cl.list_display if getattr(item, "__name__", "") == "document")
    assert column in cl.list_display_links
    assert column in cl.sortable_by
    assert column.admin_order_field == "document"
    assert column.short_description == Attachment._meta.get_field("document").verbose_name
    assert column(row) == display_filename(row.document.name)
    assert column(Attachment()) == ""


def test_list_editable_stays_a_validated_file_input_with_no_change_links():
    class EditableAdmin(AttachmentAdmin):
        list_editable = ("document",)
        list_display_links = None

    model_admin = EditableAdmin(Attachment, site)
    request = RequestFactory().get("/")
    display = model_admin.get_list_display(request)
    assert "document" in display
    assert model_admin.get_list_display_links(request, display) is None
    form = model_admin.get_changelist_formset(request).form()
    assert isinstance(form.fields["document"].widget, forms.ClearableFileInput)
    assert form.fields["document"].validators.count(SafeFileNameValidator()) == 1


def test_arabic_admin_form_rejects_hidden_controls():
    # Bind the upload directly to the same form used by the view. Django's
    # stock multipart parser already strips non-printable characters; custom
    # upload handlers and non-HTTP callers can still supply the original name.
    upload = SimpleUploadedFile("تقرير\u202eabc.txt", b"test content")
    model_admin = site._registry[Attachment]
    with override("ar"):
        form_class = model_admin.get_form(RequestFactory().get("/"), fields=("title", "document"))
        form = form_class({"title": "Sample"}, files={"document": upload})
        assert not form.is_valid()
        [error] = form.errors.as_data()["document"]
        assert error.code == "unsafe_filename"
        message = error.messages[0]
        assert "اسم الملف" in message
        assert message in form.as_p()
        assert "\u202e" not in message


def test_admin_form_accepts_normal_arabic_upload(admin_client, monkeypatch):
    storage = InMemoryStorage()
    monkeypatch.setattr(Attachment._meta.get_field("document"), "storage", storage)
    response = admin_client.post(
        reverse("filename_admin:testapp_attachment_add"),
        {"title": "Sample", "document": SimpleUploadedFile("فاتورة.txt", b"test content")},
        HTTP_ACCEPT_LANGUAGE="ar",
    )
    assert response.status_code == 302
    saved = Attachment.objects.get()
    assert saved.document.name == "documents/فاتورة.txt"
    assert saved.document.storage is storage
    with storage.open(saved.document.name, "rb") as file:
        assert file.read() == b"test content"


def test_check_accepts_defaults_and_named_file_fields():
    assert check_safe_filename_admin(admin.ModelAdmin(Attachment, site)) == []
    assert check_safe_filename_admin(site._registry[Attachment]) == []


@isolate_apps("tests.testapp")
def test_model_validation_and_image_field_configuration():
    class Photo(models.Model):
        picture = models.ImageField(validators=[SafeFileNameValidator()])

        class Meta:
            app_label = "testapp"

        def __str__(self):
            return self.picture.name or ""

    class PhotoAdmin(AttachmentAdmin):
        safe_filename_fields = ("picture",)

    assert check_safe_filename_admin(PhotoAdmin(Photo, site)) == []
    photo = Photo(picture="receipts/تقرير\u200f.png")
    with pytest.raises(ValidationError) as exc:
        photo.full_clean()
    assert exc.value.error_dict["picture"][0].code == "unsafe_filename"
    assert photo.picture.name == "receipts/تقرير\u200f.png"


@pytest.mark.parametrize("bad", [None, "document", b"document", {"document"}, 4])
def test_check_requires_a_sequence_of_field_names(monkeypatch, bad):
    model_admin = site._registry[Attachment]
    monkeypatch.setattr(model_admin, "safe_filename_fields", bad)
    [error] = check_safe_filename_admin(model_admin)
    assert isinstance(error, Error)
    assert error.id == "rtl_admin.E017"
    assert "safe_filename_fields" in error.msg


def test_registered_check_reports_each_invalid_field_and_honors_app_filter(monkeypatch):
    monkeypatch.setattr(
        AttachmentAdmin, "safe_filename_fields", ("missing", "title", 42, "document")
    )
    issues = [issue for issue in run_checks() if issue.id == "rtl_admin.E017"]
    assert len(issues) == 3
    assert all(issue.obj is AttachmentAdmin for issue in issues)
    for field in ("missing", "title", 42):
        assert any(repr(field) in issue.msg for issue in issues)
    assert not any(
        issue.id == "rtl_admin.E017"
        for issue in run_checks(app_configs=[apps.get_app_config("auth")])
    )
