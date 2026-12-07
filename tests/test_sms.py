"""SMS segment counting: GSM-7/UCS-2 info, validator, fields, widget, admin, check."""

from dataclasses import FrozenInstanceError

import pytest
from django import forms
from django.contrib import admin
from django.core.checks import Error, run_checks
from django.core.exceptions import ValidationError
from django.db.migrations.writer import MigrationWriter
from django.test import RequestFactory
from django.test.utils import isolate_apps
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import (
    SmsAdminMixin,
    SmsInfo,
    SmsSegmentsValidator,
    SmsTextarea,
    SmsTextField,
    SmsTextFormField,
    sms_info,
)
from django_rtl_admin.sms import (
    GSM7_BASIC_CHARACTERS,
    GSM7_EXTENSION_CHARACTERS,
    GSM7_SEGMENT_LIMIT,
    GSM7_SINGLE_LIMIT,
    UCS2_SEGMENT_LIMIT,
    UCS2_SINGLE_LIMIT,
    check_sms_admin,
)
from tests.testapp.models import SmsMessage


def test_public_api_exports():
    for name in (
        "SmsAdminMixin",
        "SmsInfo",
        "SmsSegmentsValidator",
        "SmsTextField",
        "SmsTextFormField",
        "SmsTextarea",
        "sms_info",
    ):
        assert hasattr(django_rtl_admin, name)
        assert name in django_rtl_admin.__all__


def test_info_is_frozen_and_documented():
    info = sms_info("Hello")
    assert isinstance(info, SmsInfo)
    assert SmsInfo.__doc__ and "encoding" in SmsInfo.__doc__
    with pytest.raises(FrozenInstanceError):
        info.segments = 9  # type: ignore[misc]
    assert info.segment_limit == info.per_segment_limit
    assert info.forced_characters == info.ucs2_characters == info.offending_characters


def test_gsm7_basic_table_every_character():
    for char in GSM7_BASIC_CHARACTERS:
        info = sms_info(char)
        assert info.encoding == "gsm7", repr(char)
        assert info.length == 1, repr(char)
        assert info.ucs2_characters == ()
    assert sms_info(GSM7_BASIC_CHARACTERS).encoding == "gsm7"
    # Capital C-cedilla is in the set; lowercase c-cedilla and ESC are not.
    assert sms_info("Ç").encoding == "gsm7"
    assert sms_info("ç").encoding == "ucs2"
    assert sms_info("\x1b").ucs2_characters == ("\x1b",)


def test_gsm7_extension_table_counts_two():
    for char in GSM7_EXTENSION_CHARACTERS:
        info = sms_info(char)
        assert info.encoding == "gsm7", repr(char)
        assert info.length == 2, repr(char)
    assert sms_info("a€b").length == 4
    assert sms_info("{x}").length == 5


@pytest.mark.parametrize(
    "text",
    ["مرحبا بالعالم", "سلام دنیا", "این یک پیام است", "مرحبا", "أهلا وسهلا بكم في المتجر"],
)
def test_arabic_and_persian_force_ucs2(text):
    info = sms_info(text)
    assert info.encoding == "ucs2"
    assert info.length == len(text)
    assert set(text.replace(" ", "")) <= set(info.ucs2_characters) | {" "}


def test_mixed_and_curly_quote_and_emoji():
    info = sms_info("Hello مرحبا")
    assert info.encoding == "ucs2"
    assert "م" in info.ucs2_characters
    # A single curly quote forces UCS-2 for otherwise Latin text.
    curly = sms_info("it’s")
    assert curly.encoding == "ucs2"
    assert curly.ucs2_characters == ("’",)
    emoji = sms_info("Hi 😀")
    assert emoji.encoding == "ucs2"
    assert emoji.ucs2_characters == ("😀",)
    assert emoji.length == 5  # H, i, space, plus 2 UTF-16 units


@pytest.mark.parametrize(
    "text,expected",
    [
        ("", SmsInfo("gsm7", 0, 0, 160, 160, ())),
        (None, SmsInfo("gsm7", 0, 0, 160, 160, ())),
        (123, SmsInfo("gsm7", 3, 1, 160, 157, ())),
    ],
)
def test_sms_info_never_raises(text, expected):
    assert sms_info(text) == expected


def test_sms_info_never_raises_for_bad_str():
    class Bad:
        def __str__(self):
            raise RuntimeError("boom")

    assert sms_info(Bad()).segments == 0
    assert sms_info(object()).encoding in {"gsm7", "ucs2"}


@pytest.mark.parametrize(
    ("text", "encoding", "length", "segments", "limit", "remaining"),
    [
        ("a" * 160, "gsm7", 160, 1, 160, 0),
        ("a" * 161, "gsm7", 161, 2, 153, 145),
        ("a" * 306, "gsm7", 306, 2, 153, 0),
        ("a" * 307, "gsm7", 307, 3, 153, 152),
        ("€" * 80, "gsm7", 160, 1, 160, 0),
        ("€" * 81, "gsm7", 162, 2, 153, 144),
        ("م" * 70, "ucs2", 70, 1, 70, 0),
        ("م" * 71, "ucs2", 71, 2, 67, 63),
        ("م" * 134, "ucs2", 134, 2, 67, 0),
        ("م" * 135, "ucs2", 135, 3, 67, 66),
        ("😀" * 35, "ucs2", 70, 1, 70, 0),
        ("😀" * 36, "ucs2", 72, 2, 67, 62),
    ],
)
def test_segment_boundaries_exactly(text, encoding, length, segments, limit, remaining):
    info = sms_info(text)
    assert (info.encoding, info.length, info.segments, info.per_segment_limit, info.remaining) == (
        encoding,
        length,
        segments,
        limit,
        remaining,
    )


def test_astral_and_bmp_ucs2_lengths():
    assert sms_info("𝄞").length == 2  # musical symbol, astral
    assert sms_info("𐍈").length == 2  # Gothic letter, astral
    assert sms_info("a😀b").length == 4
    assert sms_info("é").encoding == "gsm7"  # in GSM-7 basic set


def test_validator_passes_and_fails_gsm():
    validator = SmsSegmentsValidator(1)
    validator("a" * 160)
    with pytest.raises(ValidationError) as exc:
        validator("a" * 161)
    assert exc.value.code == "sms_too_many_segments"
    assert "2" in exc.value.messages[0]
    assert "1" in exc.value.messages[0]


def test_validator_messages_in_en_and_ar():
    validator = SmsSegmentsValidator(max_segments=1)
    with override("en"):
        with pytest.raises(ValidationError) as en_exc:
            validator("مرحبا " * 20)
        en_msg = en_exc.value.messages[0]
    assert "2" in en_msg
    assert "م" in en_msg and "SMS segments" in en_msg
    with override("ar"):
        with pytest.raises(ValidationError) as ar_exc:
            validator("مرحبا " * 20)
        ar_msg = ar_exc.value.messages[0]
    assert ar_msg != en_msg
    assert "م" in ar_msg
    assert "2" in ar_msg


def test_validator_deconstructible_and_equal():
    assert SmsSegmentsValidator(2) == SmsSegmentsValidator(2)
    assert SmsSegmentsValidator(2) != SmsSegmentsValidator(3)
    assert hash(SmsSegmentsValidator(2)) == hash(SmsSegmentsValidator(2))
    _name, args, kwargs = SmsSegmentsValidator(2).deconstruct()
    assert SmsSegmentsValidator(*args, **kwargs).max_segments == 2


class _SmsForm(forms.Form):
    body = SmsTextFormField(max_segments=1, required=False)


def test_form_field_enforces_and_uses_widget():
    form = _SmsForm({"body": "a" * 161})
    assert not form.is_valid()
    assert "2" in str(form.errors["body"])
    ok = _SmsForm({"body": "Hello"})
    assert ok.is_valid()
    assert isinstance(ok.fields["body"].widget, SmsTextarea)


def test_widget_initial_render_en_and_ar():
    field = SmsTextFormField(max_segments=3)
    html = field.widget.render("body", "مرحبا", attrs={"id": "id_body"})
    assert "GSM-7" not in html
    assert "UCS-2" in html
    assert "data-sms-counter" in html
    assert 'data-encoding="ucs2"' in html
    assert 'data-segments="1"' in html
    assert "sms-counter.js" in str(field.widget.media)
    with override("ar"):
        arabic_html = field.widget.render("body", "Hello", attrs={"id": "id_body"})
        assert 'dir="rtl"' in arabic_html
        assert "GSM-7" in arabic_html
    with override("en"):
        english_html = field.widget.render("body", "Hello", attrs={"id": "id_body"})
        assert 'dir="ltr"' in english_html
        # Server-rendered initial count is readable without JS.
        assert "1 segment(s)" in english_html and "155 remaining" in english_html


def test_widget_media_and_counter_for_empty():
    html = SmsTextarea().render("body", None, attrs={"id": "id_body"})
    assert 'data-segments="0"' in html
    assert "160 remaining" in html


def test_model_field_formfield_deconstruct_and_validation():
    field = SmsTextField(max_segments=2)
    assert field.max_segments == 2
    form_field = field.formfield()
    assert isinstance(form_field, SmsTextFormField)
    assert form_field.max_segments == 2
    assert isinstance(form_field.widget, SmsTextarea)
    _, _, _, kwargs = field.deconstruct()
    assert kwargs.get("max_segments") == 2
    serialized, _imports = MigrationWriter.serialize(field)
    assert "max_segments=2" in serialized
    # Model validation uses the segment validator.
    msg = SmsMessage(name="x", body="م" * 210)
    with pytest.raises(ValidationError) as exc:
        msg.full_clean()
    assert "body" in exc.value.message_dict


def test_model_field_default_deconstruct_omits_max_segments():
    _, _, _, kwargs = SmsTextField().deconstruct()
    assert "max_segments" not in kwargs


@pytest.mark.django_db
def test_sms_message_roundtrip():
    obj = SmsMessage.objects.create(name="a", body="مرحبا", note="Hello")
    obj.refresh_from_db()
    assert obj.body == "مرحبا"


def _make_admin(model, **attrs):
    attrs.setdefault("sms_fields", ("body", "note"))
    cls = type("TestSmsAdmin", (SmsAdminMixin, admin.ModelAdmin), attrs)
    return cls(model, admin.AdminSite())


@pytest.mark.django_db
def test_admin_mixin_adds_counter_and_validator():
    model_admin = _make_admin(SmsMessage)
    assert "preview_sms_segments" in model_admin.actions
    factory = RequestFactory()
    request = factory.get("/admin/")
    form_class = model_admin.get_form(request)
    widget = form_class.base_fields["body"].widget
    assert isinstance(widget, SmsTextarea)
    assert isinstance(form_class.base_fields["note"].widget, SmsTextarea)
    html = str(form_class()["body"])
    assert "data-sms-counter" in html


@pytest.mark.django_db
def test_admin_preview_action():
    first = SmsMessage.objects.create(name="first", body="Hello", note="")
    SmsMessage.objects.create(name="second", body="مرحبا بالعالم", note="")
    model_admin = _make_admin(SmsMessage)
    factory = RequestFactory()
    request = factory.get("/admin/")
    from django.contrib.auth import get_user_model

    request.user = get_user_model().objects.create_superuser("root", "r@example.com", "pw")
    response = model_admin.preview_sms_segments(request, SmsMessage.objects.all())
    content = response.render().content.decode()
    assert "GSM-7" in content and "UCS-2" in content
    assert str(first.pk) in content or "first" in content
    assert "second" in content


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.sms_urls")
def test_admin_preview_via_client(admin_client):
    obj = SmsMessage.objects.create(name="hello", body="Hello world", note="")
    changelist = "/sms-admin/testapp/smsmessage/"
    response = admin_client.post(
        changelist,
        {"action": "preview_sms_segments", "_selected_action": [str(obj.pk)]},
    )
    assert response.status_code == 200
    content = response.content.decode()
    assert "GSM-7" in content and "hello" in content
    # The change form on the isolated site shows the live counter.
    change = admin_client.get(f"{changelist}{obj.pk}/change/")
    assert change.status_code == 200
    assert "data-sms-counter" in change.content.decode()
    assert "sms-counter.js" in change.content.decode()


@pytest.mark.django_db
def test_admin_preview_renders_arabic_headers_and_empty_message():
    SmsMessage.objects.create(name="hello", body="Hello world", note="")
    model_admin = _make_admin(SmsMessage)
    factory = RequestFactory()
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_superuser("root2", "r2@example.com", "pw")
    with override("ar"):
        request = factory.get("/admin/")
        request.user = user
        response = model_admin.preview_sms_segments(request, SmsMessage.objects.all())
        content = response.render().content.decode()
        # Column headers come from the Arabic catalog, not hard-coded English.
        for header in ("السجل", "الحقل", "النص", "الترميز", "الطول", "المقاطع", "المتبقي"):
            assert header in content
        assert ">Field<" not in content and ">Encoding<" not in content
        # With no configured fields there are no rows, so the empty message
        # is rendered - also in Arabic.
        empty_admin = _make_admin(SmsMessage, sms_fields=())
        empty_response = empty_admin.preview_sms_segments(request, SmsMessage.objects.all())
        empty_content = empty_response.render().content.decode()
        assert "لم يتم إعداد أي حقول نصية." in empty_content
        assert "No text fields are configured." not in empty_content
    with override("en"):
        request = factory.get("/admin/")
        request.user = user
        response = model_admin.preview_sms_segments(request, SmsMessage.objects.all())
        content = response.render().content.decode()
        assert ">Field<" in content and ">Encoding<" in content


def test_check_valid_admin_passes():
    model_admin = _make_admin(SmsMessage)
    assert check_sms_admin(model_admin) == []


def test_check_missing_and_non_text_and_bad_limit():
    bad = _make_admin(SmsMessage, sms_fields=("missing", "name", "id"), sms_max_segments=0)
    # "name" is a CharField (valid); missing and id (non-text) plus limit fail.
    issues = check_sms_admin(bad)
    assert issues
    assert all(isinstance(i, Error) and i.id == "rtl_admin.E012" for i in issues)
    msgs = " ".join(i.msg for i in issues)
    assert "missing" in msgs


def test_check_bad_global_limit_only():
    bad = _make_admin(SmsMessage, sms_fields=("body",), sms_max_segments=0)
    issues = check_sms_admin(bad)
    assert len(issues) == 1 and issues[0].id == "rtl_admin.E012"


def test_check_non_sequence_sms_fields():
    bad = _make_admin(SmsMessage, sms_fields="body")
    issues = check_sms_admin(bad)
    assert len(issues) == 1 and issues[0].id == "rtl_admin.E012"


@isolate_apps("tests.testapp")
def test_check_registered_via_run_checks():
    class BadSmsAdmin(SmsAdminMixin, admin.ModelAdmin):
        sms_fields = ("nope",)

    site = admin.AdminSite(name="bad_sms_test_site")
    # Use an existing model to register against this isolated site.
    site.register(SmsMessage, BadSmsAdmin)
    try:
        issues = [e for e in run_checks() if e.id == "rtl_admin.E012"]
        assert issues
    finally:
        site.unregister(SmsMessage)


def test_extra_branches():
    from django.core.exceptions import PermissionDenied

    # Choices keep Django's choice field; a non-numeric limit never validates.
    choices_field = SmsTextField(choices=[("a", "A")])
    assert isinstance(choices_field.formfield(), forms.TypedChoiceField)
    with pytest.raises(ValidationError):
        SmsSegmentsValidator("x")("hello")  # type: ignore[arg-type]
    # Non-string widget values and non-string sms_fields entries are handled.
    assert "123" in SmsTextarea().render("body", 123, attrs={"id": "id_body"})
    bad = _make_admin(SmsMessage, sms_fields=(123,))
    assert check_sms_admin(bad)[0].id == "rtl_admin.E012"
    # The preview action enforces view permission when called directly.
    model_admin = _make_admin(SmsMessage)
    model_admin.has_view_permission = lambda request, obj=None: False  # type: ignore[method-assign]
    request = RequestFactory().get("/admin/")
    with pytest.raises(PermissionDenied):
        model_admin.preview_sms_segments(request, SmsMessage.objects.none())


def test_js_counter_file_exists_and_has_tables():
    from pathlib import Path

    import django_rtl_admin

    js = (
        Path(django_rtl_admin.__file__).parent / "static/django_rtl_admin/js/sms-counter.js"
    ).read_text(encoding="utf-8")
    assert "GSM-7" in js and "UCS-2" in js
    assert "160" in js and "153" in js and "70" in js and "67" in js
    assert "import " not in js and "require(" not in js
    css = (
        Path(django_rtl_admin.__file__).parent / "static/django_rtl_admin/css/sms-counter.css"
    ).read_text(encoding="utf-8")
    assert "margin-inline-start" in css and "text-align: start" in css


def _decode_js_string_assignment(js, name):
    import re

    match = re.search(rf"var {name} = (.*?);\n", js, re.DOTALL)
    assert match, f"var {name} not found in sms-counter.js"
    literals = re.findall(r"'((?:\\.|[^'\\])*)'", match.group(1))
    assert literals, f"var {name} has no string literals"
    escapes = {
        "n": "\n",
        "r": "\r",
        "f": "\f",
        "t": "\t",
        "b": "\b",
        "v": "\v",
        "0": "\0",
        "\\": "\\",
        "'": "'",
        '"': '"',
        "/": "/",
    }
    decoded = []
    for literal in literals:
        chars = []
        index = 0
        while index < len(literal):
            char = literal[index]
            if char != "\\":
                chars.append(char)
                index += 1
                continue
            index += 1
            assert index < len(literal), "trailing backslash in JS string literal"
            escaped = literal[index]
            if escaped == "x":
                chars.append(chr(int(literal[index + 1 : index + 3], 16)))
                index += 3
            elif escaped == "u":
                chars.append(chr(int(literal[index + 1 : index + 5], 16)))
                index += 5
            else:
                assert escaped in escapes, f"unhandled JS escape \\{escaped}"
                chars.append(escapes[escaped])
                index += 1
        decoded.append("".join(chars))
    return "".join(decoded)


def test_js_tables_match_python_tables():
    """The JS counter cannot drift from the server-side GSM-7 tables."""
    import re
    from pathlib import Path

    import django_rtl_admin

    js = (
        Path(django_rtl_admin.__file__).parent / "static/django_rtl_admin/js/sms-counter.js"
    ).read_text(encoding="utf-8")
    assert _decode_js_string_assignment(js, "BASIC") == GSM7_BASIC_CHARACTERS
    assert _decode_js_string_assignment(js, "EXTENSION") == GSM7_EXTENSION_CHARACTERS
    gsm = re.search(r"plan\(gsmLength, (\d+), (\d+)\)", js)
    ucs2 = re.search(r"plan\(ucs2Length, (\d+), (\d+)\)", js)
    assert gsm and (int(gsm.group(1)), int(gsm.group(2))) == (
        GSM7_SINGLE_LIMIT,
        GSM7_SEGMENT_LIMIT,
    )
    assert ucs2 and (int(ucs2.group(1)), int(ucs2.group(2))) == (
        UCS2_SINGLE_LIMIT,
        UCS2_SEGMENT_LIMIT,
    )
