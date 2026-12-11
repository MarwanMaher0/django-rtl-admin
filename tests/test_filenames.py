"""Inspection is about the submitted name; storage and display are separate policies."""

import unicodedata
from dataclasses import FrozenInstanceError

import pytest

from django_rtl_admin.bidi import BIDI_CONTROL_CHARS, FSI, PDI
from django_rtl_admin.filenames import (
    FileNameInfo,
    display_filename,
    inspect_filename,
    safe_filename,
)


@pytest.mark.parametrize("control", sorted(BIDI_CONTROL_CHARS))
def test_direction_controls_never_hide_the_real_extension(control):
    raw = f"invoice_{control}fdp.exe"
    info = inspect_filename(raw)
    assert info.has_bidi_override and info.spoof_risk
    assert (info.base, info.ext) == (f"invoice_{control}fdp", ".exe")
    assert safe_filename(raw) == "invoice_fdp.exe"
    assert display_filename(raw) == FSI + "invoice_fdp" + PDI + ".exe"
    # Controls in the suffix must not be able to escape, either.
    assert display_filename(f"صورة.p{control}df") == FSI + "صورة" + PDI + ".pdf"


@pytest.mark.parametrize(
    "control", ["\x00", "\r", "\n", "\x7f", "\x85", "\u200b", "\u2028", "\u2029", "\udc80"]
)
def test_other_controls_are_removed_not_printed(control):
    name = "أ" + control + "ب.pdf"
    info = inspect_filename(name)
    assert info.has_control_chars and info.spoof_risk and not info.has_bidi_override
    assert safe_filename(name) == "أب.pdf"
    assert display_filename(name) == FSI + "أب" + PDI + ".pdf"


def test_inspect_does_not_normalize_or_trust_a_client_path():
    name = "dir\u202e/Cafe\u0301.tar.gz"
    info = inspect_filename(name)
    assert info == FileNameInfo(
        "Cafe\u0301.tar", ".gz", True, True, False, len(name.encode()), True
    )
    with pytest.raises(FrozenInstanceError):
        info.base = "changed"


@pytest.mark.parametrize(
    "name",
    [
        "تقرير.pdf",
        "پژوهش.txt",
        "می\u200cخواهم.txt",
        "👨\u200d👩\u200d👧.png",
        "Q4-المبيعات-۲۰۲۴.csv",
        "圖表-日本語.svg",
        "👍🏽.jpg",
        ".env",
        "تقرير",
    ],
)
def test_legal_unicode_is_not_a_spoof(name):
    info = inspect_filename(name)
    assert not (info.spoof_risk or info.reserved_on_windows or info.has_control_chars)
    assert info.byte_length == len(name.encode())
    assert safe_filename(name) == name
    assert display_filename(name) == FSI + info.base + PDI + info.ext


@pytest.mark.parametrize("name", ["", ".", "..", "...", " . .  ", "/", "\x00"])
def test_empty_names_are_nonempty_storage_components(name):
    assert safe_filename(name) == "file"
    assert safe_filename(name, max_length=1) == "f"


def test_none_is_an_empty_name():
    assert inspect_filename(None) == FileNameInfo("", "", False, False, False, 0, False)
    assert display_filename(None) == ""
    assert safe_filename(None) == safe_filename("") == "file"


def test_helpers_do_not_log_names(caplog):
    caplog.set_level("DEBUG")
    name = "private_invoice\u202egnp.exe"
    assert inspect_filename(name).spoof_risk
    safe_filename(name)
    display_filename(name)
    assert "private_invoice" not in caplog.text


def test_display_is_not_a_storage_rename():
    assert display_filename("dir\\<draft>تقرير.pdf") == FSI + "<draft>تقرير" + PDI + ".pdf"
    assert display_filename("") == display_filename("\u202e") == ""
    assert display_filename("a" * 110 + ".jpg") == FSI + "a" * 110 + PDI + ".jpg"


@pytest.mark.parametrize(
    "device",
    [
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CONIN$",
        "CONOUT$",
        "CLOCK$",
        *(f"{prefix}{n}" for prefix in ["COM", "LPT"] for n in "123456789¹²³"),
    ],
)
@pytest.mark.parametrize("ext", ["", ".txt", ".log.gz"])
def test_windows_device_aliases_on_any_os(device, ext):
    name = device.lower() + ext
    assert inspect_filename(name).reserved_on_windows
    assert not inspect_filename(name).spoof_risk
    assert safe_filename(name) == "_" + name


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("../report...", "report"),
        ("C:\\old\\فاتورة.pdf.  ", "فاتورة.pdf"),
        ('a:b<c>d"e|f?g*h', "a_b_c_d_e_f_g_h"),
        ("CON .x", "_CON .x"),
        ("NUL..", "_NUL"),
        ("..\\dir/COM10", "COM10"),
        ("auxiliary", "auxiliary"),
    ],
)
def test_portable_single_component(name, expected):
    assert safe_filename(name) == expected


def test_replacement_policy():
    assert safe_filename("A?ت.txt", replacement="-") == "A-ت.txt"
    assert safe_filename("A?ت.txt", keep_arabic=False, replacement="") == "A.txt"
    assert safe_filename("A?ت.txt", keep_arabic=False) == "A__.txt"
    for value in ("/", "\\", "\x00", "\u202e", "?"):
        with pytest.raises(ValueError, match="replacement"):
            safe_filename("document.txt", replacement=value)
    with pytest.raises(ValueError, match="replacement"):
        safe_filename("document.txt", replacement="ت", keep_arabic=False)


def test_canonically_equivalent_input_and_rejoined_marks_produce_nfc():
    name = "مُؤلّف-Café.txt"
    assert safe_filename(unicodedata.normalize("NFD", name)) == safe_filename(name) == name
    assert safe_filename("e\u200f\u0301.txt") == "é.txt"


def test_character_and_filesystem_limits_both_include_the_suffix():
    assert safe_filename("م" * 150 + ".pdf") == "م" * 96 + ".pdf"
    assert safe_filename("م" * 150 + ".pdf", max_length=300) == "م" * 125 + ".pdf"
    assert safe_filename("📸" * 110 + ".png") == "📸" * 62 + ".png"
    assert safe_filename("CONtractor.pdf", max_length=7) == "_CO.pdf"
    assert safe_filename("abc...xyz", max_bytes=6) == "ab.xyz"
    assert safe_filename("ab . x", max_length=5) == "ab. x"
    assert safe_filename(".صورة.png", max_bytes=5) == "_.png"
    assert safe_filename("ab   xyz", max_bytes=4) == "ab"


@pytest.mark.parametrize("unit", ["مِ", "مِّ", "👍🏽", "🇪🇬", "☀️", "👨\u200d👩\u200d👧"])
def test_no_partial_graphemes_even_when_only_the_base_code_point_would_fit(unit):
    unit = unicodedata.normalize("NFC", unit)
    name = "x" + unit + ".png"
    assert safe_filename(name, max_length=len(name) - 1) == "x.png"
    assert safe_filename(name, max_bytes=len(name.encode()) - 1) == "x.png"
    assert safe_filename(name, max_bytes=len(name.encode())) == name
    assert safe_filename(unit + ".png", max_bytes=5) == "_.png"


@pytest.mark.parametrize(
    "limits",
    [
        {"max_bytes": 0},
        {"max_length": -1},
        {"max_length": 1.5},
        {"max_length": 4},
        {"max_bytes": 3},
    ],
)
def test_impossible_budgets_fail_without_disclosing_the_name(limits):
    name = "private.pdf"
    with pytest.raises(ValueError) as error:
        safe_filename(name, **limits)
    assert name not in str(error.value)
