"""Keycap-level examples independent of the converter's tables."""

import pytest

from django_rtl_admin import detect_wrong_layout, swap_layout

# US key, Arabic 101 base, shifted US key, Arabic 101 Shift. Use code points
# for the free-standing combining marks so their identities are legible here.
KEYS = [
    ("a", "ش", "A", "\u0650"),
    ("b", "لا", "B", "لآ"),
    ("c", "ؤ", "C", "}"),
    ("d", "ي", "D", "]"),
    ("e", "ث", "E", "\u064f"),
    ("f", "ب", "F", "["),
    ("g", "ل", "G", "لأ"),
    ("h", "ا", "H", "أ"),
    ("i", "ه", "I", "÷"),
    ("j", "ت", "J", "ـ"),
    ("k", "ن", "K", "،"),
    ("l", "م", "L", "/"),
    ("m", "ة", "M", "’"),
    ("n", "ى", "N", "آ"),
    ("o", "خ", "O", "×"),
    ("p", "ح", "P", "؛"),
    ("q", "ض", "Q", "\u064e"),
    ("r", "ق", "R", "\u064c"),
    ("s", "س", "S", "\u064d"),
    ("t", "ف", "T", "لإ"),
    ("u", "ع", "U", "‘"),
    ("v", "ر", "V", "{"),
    ("w", "ص", "W", "\u064b"),
    ("x", "ء", "X", "\u0652"),
    ("y", "غ", "Y", "إ"),
    ("z", "ئ", "Z", "~"),
    ("`", "ذ", "~", "\u0651"),
    ("[", "ج", "{", "<"),
    ("]", "د", "}", ">"),
    (";", "ك", ":", ":"),
    ("'", "ط", '"', '"'),
    (",", "و", "<", ","),
    (".", "ز", ">", "."),
    ("/", "ظ", "?", "؟"),
    ("\\", "\\", "|", "|"),
    ("-", "-", "_", "_"),
    ("=", "=", "+", "+"),
    ("1", "1", "!", "!"),
    ("2", "2", "@", "@"),
    ("3", "3", "#", "#"),
    ("4", "4", "$", "$"),
    ("5", "5", "%", "%"),
    ("6", "6", "^", "^"),
    ("7", "7", "&", "&"),
    ("8", "8", "*", "*"),
    ("9", "9", "(", ")"),
    ("0", "0", ")", "("),
]


@pytest.mark.parametrize(("en", "ar"), [(k[i], k[i + 1]) for k in KEYS for i in (0, 2)])
def test_base_and_shift_keys_in_both_directions(en, ar):
    assert swap_layout(en, source="en", target="ar") == ar
    assert swap_layout(ar, source="ar", target="en") == en


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ""),
        ("\t\n  ", "\t\n  "),
        ("🙂 Ж １", "🙂 Ж １"),
        ("ghb,kd", "لالاوني"),
        ("مرحبا", "lvpfh"),
        ("sku-012", "سنع-012"),
        ("سنع-012", "sku-012"),
        # One direction for the entire term, preserving other scripts.
        ("hi كتب🙂", "hi ;jf🙂"),
        ("lvpfh ص", "مرحبا ص"),
        ("aس", "شس"),  # A tie defaults to the US source.
        (";", "ك"),
        ("؟", "?"),
        ("د.ج", "]>["),  # . is shared; it is interpreted on the source layout.
        ("لا لإ لأ لآ", "b T G B"),
        ("ﻻﻼ ﻹﻺ ﻷﻸ ﻵﻶ", "bb TT GG BB"),
    ],
)
def test_auto_and_mixed_input(text, expected):
    assert swap_layout(text) == expected


def test_multi_key_round_trip_and_ambiguous_lam_alef():
    assert swap_layout(swap_layout("sku-007 lvpfh")) == "sku-007 lvpfh"
    assert swap_layout("gh") == swap_layout("b") == "لا"
    assert swap_layout("لا") == "b"


def test_mac_arabic_pc_number_row_and_canonical_reverse():
    assert swap_layout("sku-0123456789%_", target="ar-mac") == "سنع-٠١٢٣٤٥٦٧٨٩٪ـ"
    assert swap_layout("سنع-٠١٢٣٤٥٦٧٨٩٪ـ", source="ar-mac") == "sku-0123456789%J"
    assert swap_layout("٠١٢٣٤٥٦٧٨٩٪") == "0123456789%"


@pytest.mark.parametrize("layout", ["en", "ar", "ar-mac"])
def test_no_op_for_same_layout(layout):
    assert swap_layout("SKU-٤", source=layout, target=layout) == "SKU-٤"


@pytest.mark.parametrize("kwargs", [{"source": "fr"}, {"target": "unknown"}])
def test_unknown_layout_raises(kwargs):
    with pytest.raises(ValueError, match="source and target"):
        swap_layout("", **kwargs)


def test_explicit_direction_resolves_shared_punctuation():
    assert swap_layout("[", target="en") == "F"
    assert swap_layout("[", source="en") == "ج"


@pytest.mark.parametrize(
    "text",
    ["ghb,kd", "lvpfh", "بحث ghb,kd", "gh]b", "سنع-42", "سنع-٤٢", "ٍ،‘-٩"],
)
def test_suspect_tokens(text):
    assert detect_wrong_layout(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        " \t",
        "!?",
        "١٢٣",
        "hello,world",
        "كتاب جديد",
        "sku-42",
        "CTRL",
        "myths",
        "sghl",
        "x,y",
        "غ-٢",
        "مكتبة-بيروت",
        "ABC عربي",
    ],
)
def test_ordinary_or_insufficient_evidence(text):
    assert not detect_wrong_layout(text)
