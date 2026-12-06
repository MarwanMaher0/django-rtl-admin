import csv
from io import BytesIO, StringIO
from types import SimpleNamespace

import pytest
from django import forms
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth.models import Permission
from django.core import signing
from django.core.checks import run_checks
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.urls import reverse

from django_rtl_admin import CsvImportAdminMixin, read_arabic_csv
from django_rtl_admin.checks import check_csv_import_fields
from tests.testapp.csv_import_urls import CsvThingAdmin, site
from tests.testapp.models import Thing


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "windows-1256"])
@pytest.mark.parametrize("delimiter", [",", ";", "\t", "،"])
def test_read_arabic_csv_detects_excel_encodings_and_delimiters(encoding, delimiter):
    data = f'\u200f الاسم {delimiter}المرجع\r\n " القاهرة{delimiter} مصر "{delimiter} \u200e AB-12 \r\n'
    stream = BytesIO(data.encode(encoding))
    assert list(read_arabic_csv(stream)) == [
        {"الاسم": f"القاهرة{delimiter} مصر", "المرجع": "AB-12"}
    ]
    assert not stream.closed


def test_text_stream_quoted_newlines_and_digit_glyphs_are_preserved():
    data = '\ufeffالاسم،رقم\n"\u061cأحمد\n\u2067علي\u2069"،١۲٣\n\n'
    assert list(read_arabic_csv(StringIO(data))) == [{"الاسم": "أحمد\nعلي", "رقم": "١۲٣"}]


def test_explicit_encoding_and_delimiter_and_current_stream_position():
    stream = BytesIO("prefixالاسم|الرقم\nدبي|12\n".encode("utf-16-le"))
    stream.seek(len("prefix".encode("utf-16-le")))
    assert list(read_arabic_csv(stream, encoding="utf-16-le", delimiter="|")) == [
        {"الاسم": "دبي", "الرقم": "12"},
    ]
    assert list(read_arabic_csv(BytesIO("الاسم\nدبي\n".encode()))) == [{"الاسم": "دبي"}]
    assert list(read_arabic_csv(BytesIO(b""))) == []


def test_utf8_bom_does_not_fall_back_when_file_is_invalid_utf8():
    with pytest.raises(UnicodeDecodeError):
        list(read_arabic_csv(BytesIO(b"\xef\xbb\xbf\xff")))


@pytest.mark.parametrize("text", ['a,b\n"c,d', "a,b\nc", "a,b\nc,d,e", "a,a\nc,d", "a,\nc,d"])
def test_parser_rejects_malformed_csv_instead_of_losing_data(text):
    with pytest.raises(csv.Error):
        list(read_arabic_csv(StringIO(text)))


@pytest.fixture
def csv_admin_fixture(settings):
    settings.ROOT_URLCONF = "tests.testapp.csv_import_urls"
    return site._registry[Thing]


@pytest.fixture
def import_url(csv_admin_fixture):
    return reverse("csv_import_admin:testapp_thing_csv_import")


def _upload(client, url, text):
    return client.post(url, {"file": SimpleUploadedFile("things.csv", text.encode("utf-8"))})


@pytest.mark.parametrize("language", ["ar", "en"])
@pytest.mark.parametrize("header", [" nAMe ; QUANTITY ; reference ", "الإِسْـم; الكميّة; المَرجِع"])
def test_aliases_are_independent_of_admin_language(
    admin_client, settings, import_url, language, header
):
    admin_client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
    changelist = admin_client.get(reverse("csv_import_admin:testapp_thing_changelist"))
    label = "استيراد CSV" if language == "ar" else "Import CSV"
    # Link text is translated even though header matching does not depend on the locale.
    assert import_url in changelist.content.decode()
    page = admin_client.get(import_url)
    assert page.context["title"] == label
    assert b"multipart/form-data" in page.content
    assert (b'dir="rtl"' if language == "ar" else b'dir="ltr"') in page.content
    response = _upload(admin_client, import_url, f"{header}\n\u200f دبي ;١۲٣; AB-٠۰\u202c\n")
    assert response.status_code == 200
    preview = response.context["preview"]
    assert not preview.header_errors
    assert preview.rows[0].cells == ["دبي", "123", "AB-00"]
    assert preview.valid == [{"name": "دبي", "quantity": "123", "reference": "AB-00"}]
    assert response.context["token"]
    assert not Thing.objects.exists()


def test_preview_reports_validation_and_row_shape_then_confirms_valid_rows_only(
    admin_client, admin_user, import_url
):
    response = _upload(
        admin_client,
        import_url,
        "Name,Quantity\nصالح,١٧\nخطأ,abc\nخانة واحدة\nمكرر,4,extra\n<script>,5\n",
    )
    assert b"&lt;script&gt;" in response.content
    assert b"<script>,5" not in response.content
    preview = response.context["preview"]
    assert [row.number for row in preview.rows] == [1, 2, 3, 4, 5]
    assert [bool(row.errors) for row in preview.rows] == [False, True, True, True, False]
    assert "whole number" in preview.rows[1].errors[0]
    assert "same number of cells" in preview.rows[2].errors[0]
    assert not Thing.objects.exists()
    assert not LogEntry.objects.exists()

    token = response.context["token"]
    result = admin_client.post(import_url, {"confirm": token, "name": "injected"}, follow=True)
    assert "Created: 2. Skipped: 3." in result.content.decode()
    assert set(Thing.objects.values_list("name", "quantity", "reference")) == {
        ("صالح", 17, ""),
        ("<script>", 5, ""),
    }
    assert set(
        LogEntry.objects.values_list("object_id", "user_id", "action_flag", "change_message")
    ) == {
        (str(pk), admin_user.pk, ADDITION, '[{"added": {}}]')
        for pk in Thing.objects.values_list("pk", flat=True)
    }
    replay = admin_client.post(import_url, {"confirm": token})
    assert "preview has expired" in replay.content.decode()
    assert Thing.objects.count() == LogEntry.objects.count() == 2


@pytest.mark.parametrize(
    ("header", "errors"),
    [
        ("Name,Other", ("Unknown header: Other.", "Missing required header: Quantity / الكمية.")),
        ("Name,الاسم", ("Repeated header: الاسم.", "Missing required header: Quantity / الكمية.")),
        ("Name,Quantity,", ("Unknown header:",)),
    ],
)
def test_structural_header_errors_block_confirmation(admin_client, import_url, header, errors):
    response = _upload(admin_client, import_url, f"{header}\nدبي,1\n")
    for error in errors:
        assert error in response.content.decode()
    assert response.context["preview"].rows
    assert not response.context["token"]
    assert not Thing.objects.exists()


def test_missing_header_empty_data_invalid_quoting_and_no_upload(admin_client, import_url):
    for text, error in [
        ("\n\n", "no header row"),
        ("Name,Quantity\n", "no data rows"),
        ('Name,Quantity\n"unclosed', "could not be read as CSV"),
    ]:
        response = _upload(admin_client, import_url, text)
        assert error in response.content.decode()
        assert not response.context["token"]
    response = admin_client.post(import_url)
    assert "required" in str(response.context["form"]["file"].errors)
    assert admin_client.put(import_url).status_code == 405


def test_row_limit_accepts_exact_limit_and_rejects_more(admin_client, import_url, monkeypatch):
    monkeypatch.setattr(CsvThingAdmin, "csv_import_max_rows", 2)
    response = _upload(admin_client, import_url, "Name,Quantity\na,1\nb,2\n")
    prior = response.context["token"]
    assert prior
    response = _upload(admin_client, import_url, "Name,Quantity\na,1\nb,2\nc,3\n")
    assert "exceeds the 2 row limit" in response.content.decode()
    assert not response.context["token"]
    assert (
        "preview has expired" in admin_client.post(import_url, {"confirm": prior}).content.decode()
    )
    assert not Thing.objects.exists()


def test_byte_limit_rejects_before_preview(admin_client, import_url, monkeypatch):
    monkeypatch.setattr(CsvThingAdmin, "csv_import_max_bytes", 5)
    response = _upload(admin_client, import_url, "Name,Quantity\na,1\n")
    assert "exceeds the 5 byte limit" in response.content.decode()
    assert not response.context["preview"]


def test_confirmation_is_bound_to_session(admin_client, import_url, admin_user):
    from django.test import Client

    token = _upload(admin_client, import_url, "Name,Quantity\na,1\n").context["token"]
    other_client = Client()
    other_client.force_login(admin_user)
    result = other_client.post(import_url, {"confirm": token})
    assert "preview has expired" in result.content.decode()
    assert not Thing.objects.exists()


def test_confirmation_works_with_dummy_cache(admin_client, settings, import_url):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}
    preview = _upload(admin_client, import_url, "Name,Quantity\nدمشق,١٢\n")
    token = preview.context["token"]
    assert f'<input type="hidden" name="confirm" value="{token}">' in preview.content.decode()
    assert admin_client.post(import_url, {"confirm": token}).status_code == 302
    assert Thing.objects.get().quantity == 12


def test_tampered_token_is_refused_without_consuming_the_preview(admin_client, import_url):
    token = _upload(admin_client, import_url, "Name,Quantity\na,1\n").context["token"]
    payload, signature = token.rsplit(":", 1)
    altered = ("b" if signature.startswith("a") else "a") + signature[1:]
    result = admin_client.post(import_url, {"confirm": f"{payload}:{altered}"})
    assert "preview has expired" in result.content.decode()
    assert not Thing.objects.exists()
    assert not LogEntry.objects.exists()
    assert admin_client.post(import_url, {"confirm": token}).status_code == 302
    assert Thing.objects.count() == 1


def test_confirmation_expires_after_fifteen_minutes(admin_client, import_url, monkeypatch):
    now = signing.time.time()
    monkeypatch.setattr(signing, "time", SimpleNamespace(time=lambda: now))
    token = _upload(admin_client, import_url, "Name,Quantity\na,1\n").context["token"]
    monkeypatch.setattr(signing, "time", SimpleNamespace(time=lambda: now + 15 * 60 + 1))
    result = admin_client.post(import_url, {"confirm": token})
    assert "preview has expired" in result.content.decode()
    assert not Thing.objects.exists()
    assert not LogEntry.objects.exists()


@pytest.mark.parametrize("limit", ["csv_import_max_rows", "csv_import_max_bytes"])
def test_confirm_rechecks_current_limits(admin_client, import_url, monkeypatch, limit):
    token = _upload(admin_client, import_url, "Name,Quantity\na,1\nb,2\n").context["token"]
    monkeypatch.setattr(CsvThingAdmin, limit, 1)
    result = admin_client.post(import_url, {"confirm": token})
    assert "preview has expired" in result.content.decode()
    assert not Thing.objects.exists()


def test_custom_change_list_template_keeps_import_link(admin_client, csv_admin_fixture):
    changelist = admin_client.get(reverse("custom_csv_import_admin:testapp_thing_changelist"))
    url = reverse("custom_csv_import_admin:testapp_thing_csv_import")
    text = changelist.content.decode()
    assert "Custom CSV changelist" in text
    assert f'<a href="{url}">Import CSV</a>' in text


def test_custom_modelform_errors_and_confirmation_revalidation(
    admin_client, import_url, monkeypatch
):
    class UniqueNameForm(forms.ModelForm):
        unrelated = forms.CharField()  # Not allowed in the CSV or required by this importer.

        def clean_name(self):
            name = self.cleaned_data["name"]
            if Thing.objects.filter(name=name).exists():
                raise forms.ValidationError("Name is already present.")
            return name

    monkeypatch.setattr(CsvThingAdmin, "form", UniqueNameForm)
    Thing.objects.create(name="existing")
    response = _upload(admin_client, import_url, "Name,Quantity\nnew,1\nnew,2\nexisting,3\n")
    assert "Name is already present." in response.content.decode()
    assert not Thing.objects.filter(name="new").exists()
    result = admin_client.post(import_url, {"confirm": response.context["token"]}, follow=True)
    assert "Created: 1. Skipped: 2." in result.content.decode()
    assert Thing.objects.get(name="new").quantity == 1


@pytest.mark.django_db(transaction=True)
def test_database_failure_rolls_back_all_writes(admin_client, import_url, monkeypatch):
    save = CsvThingAdmin.save_model

    def fail_on_second(model_admin, request, obj, form, change):
        save(model_admin, request, obj, form, change)
        if obj.name == "second":
            first = Thing.objects.get(name="first")
            assert LogEntry.objects.filter(object_id=str(first.pk), action_flag=ADDITION).exists()
            raise IntegrityError("Write rejected")

    monkeypatch.setattr(CsvThingAdmin, "save_model", fail_on_second)
    response = _upload(admin_client, import_url, "Name,Quantity\nfirst,1\nsecond,2\n")
    result = admin_client.post(import_url, {"confirm": response.context["token"]})
    assert "No rows were saved" in result.content.decode()
    assert not Thing.objects.exists()
    assert not LogEntry.objects.exists()


def test_add_permission_required_for_link_upload_and_confirm(client, django_user_model, import_url):
    staff = django_user_model.objects.create_user(username="staff", is_staff=True)
    staff.user_permissions.add(Permission.objects.get(codename="view_thing"))
    client.force_login(staff)
    changelist = client.get(reverse("csv_import_admin:testapp_thing_changelist"))
    assert changelist.status_code == 200
    assert import_url not in changelist.content.decode()
    assert client.get(import_url).status_code == 403
    assert _upload(client, import_url, "Name,Quantity\na,1\n").status_code == 403
    add = Permission.objects.get(codename="add_thing")
    staff.user_permissions.add(add)
    token = _upload(client, import_url, "Name,Quantity\na,1\n").context["token"]
    assert token
    staff.user_permissions.remove(add)
    assert client.post(import_url, {"confirm": token}).status_code == 403
    assert not Thing.objects.exists()


def test_user_with_add_only_can_confirm(client, django_user_model, import_url):
    staff = django_user_model.objects.create_user(username="staff", is_staff=True)
    staff.user_permissions.add(Permission.objects.get(codename="add_thing"))
    client.force_login(staff)
    response = _upload(client, import_url, "Name,Quantity\na,1\n")
    assert not response.context["changelist_url"]
    result = client.post(import_url, {"confirm": response.context["token"]})
    assert result.url == import_url
    assert Thing.objects.filter(name="a").exists()


def test_checkbox_values_and_optional_omission(admin_client, import_url, monkeypatch):
    monkeypatch.setattr(CsvThingAdmin, "csv_import_fields", {"name": "Name", "is_active": "Active"})
    response = _upload(admin_client, import_url, "Name,Active\nOn,١\nOff,۰\nInvalid,maybe\n")
    assert "Enter a valid boolean value." in response.content.decode()
    admin_client.post(import_url, {"confirm": response.context["token"]})
    assert dict(Thing.objects.values_list("name", "is_active")) == {"On": True, "Off": False}

    response = _upload(admin_client, import_url, "Name\nDefault\n")
    admin_client.post(import_url, {"confirm": response.context["token"]})
    assert Thing.objects.get(name="Default").is_active is True


def test_system_check_reports_bad_model_fields(csv_admin_fixture, monkeypatch):
    assert not check_csv_import_fields(None)
    monkeypatch.setattr(CsvThingAdmin, "csv_import_fields", {"made_up": "Unknown", "id": "ID"})
    errors = [error for error in run_checks() if error.id == "rtl_admin.E008"]
    assert len(errors) == 2
    assert {error.obj for error in errors} == {CsvThingAdmin}
    assert "made_up" in errors[0].msg
    assert not check_csv_import_fields([])
    assert isinstance(csv_admin_fixture, CsvImportAdminMixin)


@pytest.mark.parametrize(
    "mapping", [{"made_up": "Name"}, {"note": "Note"}, {"name": "اسم", "reference": "إسم"}, {}]
)
def test_misconfigured_or_disabled_import_is_not_confirmable(
    admin_client, import_url, monkeypatch, mapping
):
    monkeypatch.setattr(CsvThingAdmin, "csv_import_fields", mapping)
    monkeypatch.setattr(CsvThingAdmin, "readonly_fields", ("note",))
    response = _upload(admin_client, import_url, "Name,Quantity\na,1\n")
    if mapping:
        assert "not configured correctly" in response.content.decode()
        assert not response.context["token"]
    else:
        assert response.status_code == 404
