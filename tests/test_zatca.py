"""ZATCA phase 1 QR payloads: TLV round trips, validator, consistency, filter, admin."""

import base64
import datetime
import re
from decimal import Decimal
from pathlib import Path
from types import ModuleType, SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError
from django.db import models
from django.template import Context, Template
from django.test import override_settings
from django.urls import include, path
from django.utils.safestring import SafeData
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import (
    SaudiVatNumberValidator,
    ZatcaQR,
    check_vat_consistency,
    decode_zatca_qr,
    encode_zatca_qr,
    zatca_payload_display,
)
from django_rtl_admin import zatca as zatca_module
from django_rtl_admin.templatetags import rtl_admin as tags

REPO_ROOT = Path(__file__).resolve().parents[1]

# The worked example from ZATCA's published QR-code guide: seller "Bobs
# Records", VAT number 310122393500003, 2022-04-25T15:30:00Z, total 1000.00
# and VAT 150.00.
DOCUMENTED_PAYLOAD = "AQxCb2JzIFJlY29yZHMCDzMxMDEyMjM5MzUwMDAwMwMUMjAyMi0wNC0yNVQxNTozMDowMFoEBzEwMDAuMDAFBjE1MC4wMA=="
DOCUMENTED_FIELDS = {
    "seller_name": "Bobs Records",
    "vat_number": "310122393500003",
    "timestamp": "2022-04-25T15:30:00Z",
    "total": "1000.00",
    "vat": "150.00",
}

RIYADH = ZoneInfo("Asia/Riyadh")
UTC = datetime.timezone.utc


def tlv_records(payload):
    """The raw (tag, length, value bytes) records of a Base64 payload."""
    data = base64.b64decode(payload)
    records = []
    position = 0
    while position < len(data):
        tag, length = data[position], data[position + 1]
        records.append((tag, length, data[position + 2 : position + 2 + length]))
        position += 2 + length
    return records


def b64(data):
    return base64.b64encode(data).decode("ascii")


def render(template, **context):
    return Template("{% load rtl_admin %}" + template).render(Context(context))


# -- encoding and round trips --------------------------------------------------


def test_the_documented_example_decodes_field_by_field():
    decoded = decode_zatca_qr(DOCUMENTED_PAYLOAD)
    assert decoded.problems == []
    assert decoded.seller_name == "Bobs Records"
    assert decoded.vat_number == "310122393500003"
    assert decoded.timestamp == "2022-04-25T15:30:00Z"
    assert decoded.total == "1000.00"
    assert decoded.vat == "150.00"


def test_encoding_the_documented_fields_reproduces_the_payload():
    assert encode_zatca_qr(**DOCUMENTED_FIELDS) == DOCUMENTED_PAYLOAD


def test_decoded_amounts_are_plain_strings_not_decimals():
    decoded = decode_zatca_qr(DOCUMENTED_PAYLOAD)
    assert isinstance(decoded.total, str)
    assert isinstance(decoded.vat, str)
    assert Decimal(decoded.total) == Decimal("1000.00")
    assert Decimal(decoded.vat) == Decimal("150.00")


@pytest.mark.parametrize("seller", ["Bobs Records", "مؤسسة الكتب السعودية", "متجر <b>الكتب</b>"])
def test_round_trips_keep_the_seller_name_and_count_utf8_bytes(seller):
    payload = encode_zatca_qr(
        seller_name=seller,
        vat_number="310122393500003",
        timestamp="2022-04-25T15:30:00Z",
        total="1000.00",
        vat="150.00",
    )
    records = tlv_records(payload)
    assert [tag for tag, _length, _raw in records] == [1, 2, 3, 4, 5]
    for _tag, length, raw in records:
        assert length == len(raw)
    name_length, name_raw = records[0][1], records[0][2]
    assert name_length == len(seller.encode("utf-8"))
    assert name_raw.decode("utf-8") == seller
    decoded = decode_zatca_qr(payload)
    assert decoded.problems == []
    assert decoded.seller_name == seller
    assert decoded.vat_number == "310122393500003"


def test_an_arabic_name_counts_two_bytes_per_letter():
    seller = "مؤسسة"  # 5 letters, 10 UTF-8 bytes
    payload = encode_zatca_qr(
        seller_name=seller,
        vat_number="310122393500003",
        timestamp="2022-04-25",
        total=1,
        vat=0,
    )
    tag, length, raw = tlv_records(payload)[0]
    assert (tag, length) == (1, 10)
    assert len(seller) == 5 and len(raw) == 10


def test_a_value_may_fill_255_bytes_but_not_256():
    seller = "م" * 127 + "a"  # 255 UTF-8 bytes
    payload = encode_zatca_qr(
        seller_name=seller,
        vat_number="310122393500003",
        timestamp="2022-04-25",
        total=1,
        vat=0,
    )
    assert tlv_records(payload)[0][1] == 255
    assert decode_zatca_qr(payload).seller_name == seller
    with pytest.raises(ValueError, match="255 UTF-8 bytes"):
        encode_zatca_qr(
            seller_name=seller + "b",
            vat_number="310122393500003",
            timestamp="2022-04-25",
            total=1,
            vat=0,
        )


def test_the_vat_number_is_normalized_to_compact_ascii_digits():
    payload = encode_zatca_qr(
        seller_name="متجر",
        vat_number="\u2066٣١٠ ١٢٢ ٣٩٣ ٥٠٠ ٠٠٣\u2069",
        timestamp="2022-04-25",
        total=1,
        vat=0,
    )
    assert decode_zatca_qr(payload).vat_number == "310122393500003"


@pytest.mark.parametrize(
    "seller",
    ["", "   ", None, 42],
)
def test_a_missing_seller_name_is_rejected(seller):
    with pytest.raises(ValueError, match="seller_name"):
        encode_zatca_qr(
            seller_name=seller,
            vat_number="310122393500003",
            timestamp="2022-04-25",
            total=1,
            vat=0,
        )


def test_an_invalid_vat_number_is_rejected_by_the_encoder():
    with pytest.raises(ValueError, match="15 digits"):
        encode_zatca_qr(
            seller_name="متجر",
            vat_number="12345",
            timestamp="2022-04-25",
            total=1,
            vat=0,
        )


# -- amounts -------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [
        (Decimal("1000"), "1000.00"),
        (1000, "1000.00"),
        ("1000", "1000.00"),
        ("99.5", "99.50"),
        ("0.005", "0.01"),  # ROUND_HALF_UP, not banker's rounding
        ("0.004", "0.00"),
        ("1.005", "1.01"),
        ("2.675", "2.68"),
        (0.125, "0.13"),
        (2.675, "2.68"),  # Decimal(str(float)), not the binary float value
        ("-0.001", "0.00"),  # never "-0.00"
        ("-1150.00", "-1150.00"),  # credit notes
        ("1e3", "1000.00"),
        (" 42 ", "42.00"),
    ],
)
def test_amounts_are_quantized_to_two_decimals_with_ascii_digits(value, expected):
    payload = encode_zatca_qr(
        seller_name="متجر",
        vat_number="310122393500003",
        timestamp="2022-04-25",
        total=value,
        vat=value,
    )
    decoded = decode_zatca_qr(payload)
    assert decoded.total == expected
    assert decoded.vat == expected
    assert decoded.total.isascii() and decoded.vat.isascii()


@pytest.mark.parametrize(
    "value",
    ["abc", "", None, True, Decimal("NaN"), Decimal("Infinity"), float("nan"), 10**30, [1]],
)
def test_invalid_amounts_raise_value_error(value):
    with pytest.raises(ValueError):
        encode_zatca_qr(
            seller_name="متجر",
            vat_number="310122393500003",
            timestamp="2022-04-25",
            total=value,
            vat=0,
        )


# -- timestamps ----------------------------------------------------------------


def test_timestamps_accept_dates_naive_and_aware_datetimes_and_iso_strings():
    cases = [
        (datetime.date(2022, 4, 25), "2022-04-25"),
        (datetime.datetime(2022, 4, 25, 18, 30), "2022-04-25T18:30:00"),
        (datetime.datetime(2022, 4, 25, 18, 30, tzinfo=RIYADH), "2022-04-25T18:30:00+03:00"),
        (datetime.datetime(2022, 4, 25, 15, 30, tzinfo=UTC), "2022-04-25T15:30:00+00:00"),
        ("2022-04-25T15:30:00Z", "2022-04-25T15:30:00Z"),
        ("  2022-04-25T15:30:00Z  ", "2022-04-25T15:30:00Z"),
        ("2022-04-25", "2022-04-25"),
    ]
    for value, expected in cases:
        payload = encode_zatca_qr(
            seller_name="متجر",
            vat_number="310122393500003",
            timestamp=value,
            total=1,
            vat=0,
        )
        assert decode_zatca_qr(payload).timestamp == expected


def test_riyadh_and_utc_timestamps_describe_the_same_instant():
    riyadh = datetime.datetime(2022, 4, 25, 18, 30, tzinfo=RIYADH)
    utc = riyadh.astimezone(UTC)
    payloads = [
        encode_zatca_qr(
            seller_name="متجر",
            vat_number="310122393500003",
            timestamp=value,
            total=1,
            vat=0,
        )
        for value in (riyadh, utc, "2022-04-25T15:30:00Z")
    ]
    instants = [
        datetime.datetime.fromisoformat(decode_zatca_qr(p).timestamp.replace("Z", "+00:00"))
        for p in payloads
    ]
    assert instants[0] == instants[1] == instants[2]


@pytest.mark.parametrize("value", ["25/04/2022", "yesterday", "", 12345, None])
def test_invalid_timestamps_raise_value_error(value):
    with pytest.raises(ValueError, match="timestamp"):
        encode_zatca_qr(
            seller_name="متجر",
            vat_number="310122393500003",
            timestamp=value,
            total=1,
            vat=0,
        )


# -- the Saudi VAT number validator --------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "310122393500003",
        "310 122 393 500 003",
        "٣١٠١٢٢٣٩٣٥٠٠٠٠٣",
        "٣١٠ ١٢٢ ٣٩٣ ٥٠٠ ٠٠٣",
        "\u2066310122393500003\u2069",
        "300000000000003",
    ],
)
def test_valid_saudi_vat_numbers(value):
    SaudiVatNumberValidator()(value)


@pytest.mark.parametrize(
    "value,code",
    [
        ("31012239350000", "invalid_length"),  # 14 digits
        ("3101223935000033", "invalid_length"),  # 16 digits
        ("410122393500003", "invalid_prefix"),
        ("310122393500002", "invalid_suffix"),
        ("31O122393500003", "invalid_characters"),  # letter O
        ("310-122-393-500-003", "invalid_characters"),  # dashes are not spaces
        ("", "invalid_characters"),
        (None, "invalid_characters"),
        (310122393500003, "invalid_characters"),
    ],
)
def test_invalid_saudi_vat_numbers_raise_with_a_code(value, code):
    with pytest.raises(ValidationError) as exc:
        SaudiVatNumberValidator()(value)
    assert exc.value.code == code


def test_validator_messages_in_english_and_arabic():
    cases = [
        (
            "12345",
            "invalid_length",
            "A Saudi VAT number must contain 15 digits.",
            "يجب أن يتكوّن رقم التسجيل الضريبي السعودي من 15 خانة.",
        ),
        (
            "410122393500003",
            "invalid_prefix",
            "A Saudi VAT number must start with 3.",
            "يجب أن يبدأ رقم التسجيل الضريبي السعودي بـ3.",
        ),
        (
            "310122393500002",
            "invalid_suffix",
            "A Saudi VAT number must end with 3.",
            "يجب أن ينتهي رقم التسجيل الضريبي السعودي بـ3.",
        ),
        (
            "abc",
            "invalid_characters",
            "Use only digits and spaces in a Saudi VAT number.",
            "استخدم الأرقام والمسافات فقط في رقم التسجيل الضريبي السعودي.",
        ),
    ]
    for value, code, english, arabic in cases:
        for language, expected in (("en", english), ("ar", arabic)):
            with override(language):
                with pytest.raises(ValidationError) as exc:
                    SaudiVatNumberValidator()(value)
                assert exc.value.code == code
                assert exc.value.messages == [expected]


def test_the_validator_is_migration_serializable():
    validator = SaudiVatNumberValidator()
    path, args, kwargs = validator.deconstruct()
    assert path == "django_rtl_admin.zatca.SaudiVatNumberValidator"
    assert args == () and kwargs == {}
    assert validator == SaudiVatNumberValidator()
    assert hash(validator) == hash(SaudiVatNumberValidator())
    assert validator != object()


# -- VAT consistency -----------------------------------------------------------


@pytest.mark.parametrize(
    "total,vat,expected",
    [
        ("1000.00", "130.43", True),  # 1000 * 0.15 / 1.15 = 130.4347...
        ("1000.00", "130.44", True),  # one halala of rounding tolerance
        ("1000.00", "130.42", True),
        ("1000.00", "130.45", False),
        ("1000.00", "130.41", False),
        ("1000.00", "150.00", False),  # the guide's sample amounts do not reconcile
        ("115.00", "15.00", True),
        ("0.00", "0.00", True),
        ("0.00", "0.01", True),
        ("0.00", "0.02", False),
        ("0.03", "0.00", True),  # expected 0.0039 rounds to 0.00
        ("0.03", "0.01", True),
        ("-115.00", "-15.00", True),  # credit note
        (115, 15, True),
        (Decimal("115.00"), Decimal("15.00"), True),
    ],
)
def test_check_vat_consistency(total, vat, expected):
    assert check_vat_consistency(total, vat) is expected


def test_check_vat_consistency_with_other_rates():
    assert check_vat_consistency("100.00", "0.00", rate=0) is True
    assert check_vat_consistency("100.00", "0.01", rate=Decimal("0")) is True
    assert check_vat_consistency("100.00", "0.02", rate=0) is False
    assert check_vat_consistency("105.00", "5.00", rate="0.05") is True
    assert check_vat_consistency("105.00", "5.00", rate=0.05) is True
    assert check_vat_consistency("105.00", "15.00", rate="0.05") is False


@pytest.mark.parametrize("rate", ["-0.15", "abc", Decimal("NaN"), Decimal("Infinity"), None])
def test_invalid_rates_raise_value_error(rate):
    with pytest.raises(ValueError):
        check_vat_consistency("115.00", "15.00", rate=rate)


def test_invalid_amounts_raise_value_error_in_the_consistency_check():
    with pytest.raises(ValueError):
        check_vat_consistency("abc", "15.00")
    with pytest.raises(ValueError):
        check_vat_consistency("115.00", Decimal("NaN"))


# -- decoding malformed payloads -----------------------------------------------


def test_bad_base64_is_reported_without_raising():
    for value in ["not base64!!", "مرحبا", "AQ", 123, None]:
        decoded = decode_zatca_qr(value)
        assert decoded.problems == ["invalid base64"]
        assert decoded.seller_name is None


def test_an_empty_payload_reports_every_required_tag_as_missing():
    missing = [f"missing tag {tag}" for tag in range(1, 6)]
    assert decode_zatca_qr("") == ZatcaQR(problems=missing)
    assert decode_zatca_qr(b"") == ZatcaQR(problems=missing)


def test_a_truncated_last_record_keeps_the_earlier_fields():
    data = base64.b64decode(DOCUMENTED_PAYLOAD)
    decoded = decode_zatca_qr(b64(data[:-2]))
    assert decoded.seller_name == "Bobs Records"
    assert decoded.total == "1000.00"
    assert decoded.vat is None
    assert decoded.problems == [
        "truncated record for tag 5: declared 6 bytes, found 4",
        "missing tag 5",
    ]


def test_a_truncated_header_is_reported():
    data = base64.b64decode(DOCUMENTED_PAYLOAD)
    decoded = decode_zatca_qr(b64(data + b"\x01"))
    assert decoded.seller_name == "Bobs Records"
    assert decoded.problems == ["truncated record at byte 70: missing tag or length"]


def test_a_length_beyond_the_buffer_is_reported():
    decoded = decode_zatca_qr(b64(bytes((1, 200)) + b"short"))
    assert decoded.seller_name is None
    assert decoded.problems == [
        "truncated record for tag 1: declared 200 bytes, found 5",
        *[f"missing tag {tag}" for tag in range(1, 6)],
    ]


def test_unknown_tags_are_reported_and_skipped():
    data = base64.b64decode(DOCUMENTED_PAYLOAD) + bytes((6, 3)) + b"abc"
    decoded = decode_zatca_qr(b64(data))
    assert decoded.seller_name == "Bobs Records"
    assert decoded.vat == "150.00"
    assert decoded.problems == ["unknown tag 6"]


def test_invalid_utf8_leaves_the_field_none_and_parsing_continues():
    data = bytes((1, 2)) + b"\xff\xfe" + base64.b64decode(DOCUMENTED_PAYLOAD)[14:]
    decoded = decode_zatca_qr(b64(data))
    assert decoded.seller_name is None
    assert decoded.vat_number == "310122393500003"
    assert decoded.problems == ["invalid UTF-8 in tag 1", "missing tag 1"]


def test_a_duplicate_tag_keeps_the_first_value():
    data = base64.b64decode(DOCUMENTED_PAYLOAD) + bytes((1, 5)) + b"Other"
    decoded = decode_zatca_qr(b64(data))
    assert decoded.seller_name == "Bobs Records"
    assert decoded.problems == ["duplicate tag 1"]


def test_missing_required_tags_are_reported():
    data = bytes((1, 4)) + b"Shop"
    decoded = decode_zatca_qr(b64(data))
    assert decoded.seller_name == "Shop"
    assert decoded.vat_number is None
    assert decoded.problems == [f"missing tag {tag}" for tag in range(2, 6)]


def test_decode_accepts_bytes_and_surrounding_whitespace():
    raw = DOCUMENTED_PAYLOAD.encode("ascii")
    assert decode_zatca_qr(raw).seller_name == "Bobs Records"
    assert decode_zatca_qr(b" \n" + raw + b"\t ").seller_name == "Bobs Records"
    assert decode_zatca_qr(" \n" + DOCUMENTED_PAYLOAD + "\t ").seller_name == "Bobs Records"


# -- the template filter -------------------------------------------------------


def test_the_filter_encodes_a_dict():
    assert render("{{ invoice|zatca_qr }}", invoice=DOCUMENTED_FIELDS) == DOCUMENTED_PAYLOAD


def test_the_filter_encodes_an_object():
    invoice = SimpleNamespace(**DOCUMENTED_FIELDS)
    assert render("{{ invoice|zatca_qr }}", invoice=invoice) == DOCUMENTED_PAYLOAD


def test_the_filter_keeps_html_in_the_seller_name_inside_the_payload():
    fields = {**DOCUMENTED_FIELDS, "seller_name": "<b>متجر & شركاه</b>"}
    output = render("{{ invoice|zatca_qr }}", invoice=fields)
    assert "<" not in output and "&" not in output
    assert output == encode_zatca_qr(**fields)
    assert decode_zatca_qr(output).seller_name == "<b>متجر & شركاه</b>"


def test_the_filter_output_is_safe_and_needs_no_escaping():
    filter_func = tags.register.filters["zatca_qr"]
    assert filter_func.is_safe
    output = tags.zatca_qr(DOCUMENTED_FIELDS)
    assert isinstance(output, SafeData)
    raw = render(
        "{% autoescape off %}{{ invoice|zatca_qr }}{% endautoescape %}", invoice=DOCUMENTED_FIELDS
    )
    assert raw == DOCUMENTED_PAYLOAD


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        {"seller_name": "متجر"},
        {**DOCUMENTED_FIELDS, "vat_number": "123"},
        {**DOCUMENTED_FIELDS, "total": "abc"},
        {**DOCUMENTED_FIELDS, "timestamp": "yesterday"},
        object(),
        "a string",
    ],
)
def test_the_filter_renders_empty_for_missing_or_invalid_input(value):
    assert render("{{ invoice|zatca_qr }}", invoice=value) == ""


# -- the admin display helper --------------------------------------------------


class Invoice(models.Model):
    seller = models.CharField(max_length=200)
    vat_id = models.CharField(max_length=15)
    issued_at = models.DateTimeField(null=True, blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    vat_amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.seller


PAYLOAD_COLUMN = zatca_payload_display(
    seller_name="seller",
    vat_number="vat_id",
    timestamp="issued_at",
    total="total",
    vat="vat_amount",
)


class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("seller", PAYLOAD_COLUMN)
    readonly_fields = (PAYLOAD_COLUMN,)


@pytest.fixture
def invoice(db):
    return Invoice.objects.create(
        seller="مؤسسة الكتب السعودية",
        vat_id="310122393500003",
        issued_at=datetime.datetime(2022, 4, 25, 15, 30, tzinfo=UTC),
        total=Decimal("1150.00"),
        vat_amount=Decimal("150.00"),
    )


def test_the_display_helper_sets_the_column_attributes():
    assert callable(PAYLOAD_COLUMN)
    assert PAYLOAD_COLUMN.__name__ == "zatca_payload"
    assert PAYLOAD_COLUMN.short_description == "ZATCA QR payload"
    assert PAYLOAD_COLUMN.admin_order_field is None


def test_the_display_helper_validates_its_arguments_up_front():
    with pytest.raises(TypeError, match="unknown ZATCA payload fields"):
        zatca_payload_display(seller="seller", colour="color")
    with pytest.raises(ValueError, match="non-empty strings"):
        zatca_payload_display(seller_name="")


def test_the_display_helper_encodes_a_model_instance(invoice):
    payload = PAYLOAD_COLUMN(invoice)
    decoded = decode_zatca_qr(payload)
    assert decoded.problems == []
    assert decoded.seller_name == "مؤسسة الكتب السعودية"
    assert decoded.vat_number == "310122393500003"
    assert decoded.total == "1150.00"
    assert decoded.vat == "150.00"
    assert datetime.datetime.fromisoformat(decoded.timestamp) == invoice.issued_at


def test_the_display_helper_defaults_to_fields_of_the_same_name():
    invoice = SimpleNamespace(**DOCUMENTED_FIELDS)
    assert zatca_payload_display()(invoice) == DOCUMENTED_PAYLOAD


def test_the_display_helper_reads_methods_and_returns_none_for_bad_rows(invoice):
    class Plain:
        seller_name = "متجر"
        vat_number = "310122393500003"
        timestamp = "2022-04-25"
        total = Decimal("115.00")

        def vat(self):
            return Decimal("15.00")

    assert decode_zatca_qr(zatca_payload_display()(Plain())).vat == "15.00"
    invoice.vat_id = "123"
    assert PAYLOAD_COLUMN(invoice) is None
    invoice.vat_id = "310122393500003"
    invoice.issued_at = None
    assert PAYLOAD_COLUMN(invoice) is None
    assert PAYLOAD_COLUMN(object()) is None


def invoice_urlconf():
    """A URLconf with its own admin site, independent of the default registry.

    ``admin.site.urls`` is built once at import time, so registering Invoice
    on the default site would 404 whenever an earlier test had already built
    the URL configuration.
    """
    site = AdminSite()
    site.register(Invoice, InvoiceAdmin)
    urlconf = ModuleType("tests.urls_zatca_invoice")
    urlconf.urlpatterns = [
        path("admin/", site.urls),
        path("i18n/", include("django.conf.urls.i18n")),
    ]
    return urlconf


def test_the_helper_renders_in_the_changelist_and_the_change_form(admin_client, invoice):
    with override_settings(ROOT_URLCONF=invoice_urlconf()), override("en"):
        changelist_response = admin_client.get("/admin/testapp/invoice/")
        change_response = admin_client.get(f"/admin/testapp/invoice/{invoice.pk}/change/")
    assert changelist_response.status_code == 200
    assert change_response.status_code == 200
    changelist = changelist_response.content.decode()
    change_form = change_response.content.decode()
    payload = PAYLOAD_COLUMN(invoice)
    assert payload in changelist
    assert "ZATCA QR payload" in changelist
    assert payload in change_form
    assert "ZATCA QR payload" in change_form


# -- public API and documentation ----------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "SaudiVatNumberValidator",
        "ZatcaQR",
        "check_vat_consistency",
        "decode_zatca_qr",
        "encode_zatca_qr",
        "zatca_payload_display",
    ],
)
def test_the_helpers_are_exported_from_the_package_root(name):
    assert name in django_rtl_admin.__all__
    assert getattr(django_rtl_admin, name) is getattr(zatca_module, name)


@pytest.mark.parametrize("page", ["docs/api.md", "docs/api.ar.md"])
def test_the_documented_examples_hold(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    section = text.split("{ #zatca-qr }", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```python\n(.*?)```", section, re.S)
    assert blocks
    with override("en"):
        for block in blocks:
            exec(compile(block, page, "exec"), {})


@pytest.mark.parametrize("name", ["README.md", "README.ar.md", "CHANGELOG.md"])
def test_the_feature_is_announced(name):
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    for word in ("encode_zatca_qr", "decode_zatca_qr", "zatca_qr", "SaudiVatNumberValidator"):
        assert word in text


def test_the_zatca_guide_exists_in_both_languages():
    for name in ("docs/zatca.md", "docs/zatca.ar.md"):
        assert (REPO_ROOT / name).is_file()
