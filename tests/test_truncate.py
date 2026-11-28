"""Bidi-safe truncation: grapheme clusters, balanced controls, ellipsis side."""

import re
import sys
import types
from pathlib import Path

import pytest

from django_rtl_admin import truncate, truncate_text
from django_rtl_admin.bidi import (
    ALM,
    FSI,
    LRE,
    LRI,
    LRM,
    LRO,
    PDF,
    PDI,
    RLE,
    RLI,
    RLM,
    RLO,
    text_direction,
)

ZWJ = "\u200d"
ZWNJ = "\u200c"
VS16 = "\ufe0f"
FAMILY = "👨" + ZWJ + "👩" + ZWJ + "👧" + ZWJ + "👦"
CODER = "👩🏽" + ZWJ + "💻"
HEART_ON_FIRE = "❤" + VS16 + ZWJ + "🔥"
ENGLAND = "🏴" + "".join(chr(0xE0000 + ord(char)) for char in "gbeng") + "\U000e007f"
KEYCAP_1 = "1" + VS16 + "\u20e3"
ISOLATE_OPENERS = (LRI, RLI, FSI)
EMBEDDING_OPENERS = (LRE, RLE, LRO, RLO)


def wrapped(text):
    """What ``isolate=True`` adds around a shortened value."""
    return FSI + text + PDI


@pytest.fixture(params=["regex", "fallback"])
def segmenter(request, monkeypatch):
    """Run a test once with ``regex`` and once with the package mocked away."""
    if request.param == "regex":
        pytest.importorskip("regex")
    else:
        monkeypatch.setitem(sys.modules, "regex", None)
    monkeypatch.setattr(truncate, "_GRAPHEME_PATTERN", truncate._load_grapheme_pattern())
    assert (truncate._GRAPHEME_PATTERN is None) == (request.param == "fallback")
    return request.param


def is_balanced(text):
    """Do the paired controls nest like brackets, with nothing left open?"""
    stack = []
    for char in text:
        if char in ISOLATE_OPENERS or char in EMBEDDING_OPENERS:
            stack.append(char)
        elif char == PDI:
            if not stack or stack.pop() not in ISOLATE_OPENERS:
                return False
        elif char == PDF:
            if not stack or stack.pop() not in EMBEDDING_OPENERS:
                return False
    return not stack


def units(text):
    """The counted units of ``text``, in order."""
    return [cluster for cluster, kind in truncate._tokenize(text) if kind == truncate._TEXT]


# -- characters ---------------------------------------------------------------

CHAR_CASES = [
    # Arabic with harakat: a letter keeps its marks.
    pytest.param("مُقَدِّمَة ابن خلدون", 6, wrapped("مُقَدِّمَة…"), id="harakat"),
    pytest.param("كِتَابٌ", 3, wrapped("كِتَ…"), id="harakat-tanwin"),
    pytest.param("شَدَّة قوية", 3, wrapped("شَدَّ…"), id="shadda-with-vowel"),
    pytest.param("رَحْمٰن الرحيم", 4, wrapped("رَحْمٰ…"), id="dagger-alef"),
    pytest.param("اللّٰه أكبر", 4, wrapped("اللّٰ…"), id="three-marks-on-one-letter"),
    # Lam-alef is one unit, with or without marks on the lam.
    pytest.param("سلامة", 3, wrapped("سلا…"), id="lam-alef"),
    pytest.param("الْإِسْلَام دين", 5, wrapped("الْإِسْلَا…"), id="lam-alef-with-harakat"),
    pytest.param("لآلئ البحر", 2, wrapped("لآ…"), id="lam-alef-madda"),
    pytest.param("لأن الوقت ضيق", 3, wrapped("لأن…"), id="lam-alef-hamza"),
    pytest.param("لااب", 2, wrapped("لا…"), id="lam-alef-takes-one-alef"),
    pytest.param("ل" + ZWNJ + "ا ب", 2, wrapped("ل" + ZWNJ + "…"), id="lam-zwnj-alef"),
    pytest.param("الكتاب الجديد", 3, wrapped("ال…"), id="alef-lam-is-two"),
    # Persian: ZWNJ stays with the letter before it.
    pytest.param("می" + ZWNJ + "خواهم بروم", 4, wrapped("می" + ZWNJ + "خ…"), id="zwnj"),
    pytest.param("می" + ZWNJ + "خواهم", 3, wrapped("می" + ZWNJ + "…"), id="zwnj-at-the-cut"),
    pytest.param("کتاب" + ZWNJ + "های خوب", 6, wrapped("کتاب" + ZWNJ + "ه…"), id="zwnj-plural"),
    # Hebrew points and cantillation marks.
    pytest.param("שָׁלוֹם עוֹלָם", 3, wrapped("שָׁל…"), id="hebrew-points"),
    pytest.param("בְּרֵאשִׁית בָּרָא", 5, wrapped("בְּרֵאשִׁ…"), id="hebrew-dagesh"),
    pytest.param("עִבְרִית", 3, wrapped("עִבְ…"), id="hebrew-sheva"),
    # Emoji sequences.
    pytest.param(FAMILY + " عائلة سعيدة", 3, wrapped(FAMILY + " …"), id="emoji-zwj-family"),
    pytest.param(FAMILY * 3, 2, wrapped(FAMILY + "…"), id="emoji-zwj-run"),
    pytest.param(CODER + " مبرمجة ماهرة", 5, wrapped(CODER + " مب…"), id="emoji-skin-tone-zwj"),
    pytest.param(HEART_ON_FIRE * 3, 2, wrapped(HEART_ON_FIRE + "…"), id="emoji-variation-zwj"),
    pytest.param("👍🏽👍🏽👍🏽", 2, wrapped("👍🏽…"), id="emoji-skin-tone"),
    pytest.param("🇪🇬🇸🇦🇯🇴🇱🇧", 3, wrapped("🇪🇬🇸🇦…"), id="flags"),
    pytest.param("🇪🇬 مصر العربية", 4, wrapped("🇪🇬 م…"), id="flag-then-arabic"),
    pytest.param(ENGLAND * 2 + "ab", 2, wrapped(ENGLAND + "…"), id="subdivision-flag"),
    pytest.param(KEYCAP_1 * 3, 2, wrapped(KEYCAP_1 + "…"), id="keycap"),
    # Mixed Arabic and Latin.
    pytest.param("إصدار Django 5.2 الجديد", 12, wrapped("إصدار Djang…"), id="cut-in-a-latin-run"),
    pytest.param("Django للمبتدئين", 9, wrapped("Django ل…"), id="latin-first"),
    pytest.param("نسخة v1.2.3-beta", 9, wrapped("نسخة v1.…"), id="cut-in-a-version"),
    pytest.param("ISBN 978-0-13 للكتاب", 8, wrapped("ISBN 97…"), id="cut-in-a-number"),
    # Already isolated input keeps its isolate, with the ellipsis inside.
    pytest.param(RLI + "مرحبا بالعالم" + PDI, 5, RLI + "مرحب…" + PDI, id="inside-rli"),
    pytest.param(FSI + "مرحبا بالعالم" + PDI, 5, FSI + "مرحب…" + PDI, id="inside-fsi"),
    pytest.param(LRI + "978-0-13-468599-1" + PDI, 6, LRI + "978-0…" + PDI, id="inside-lri"),
    pytest.param(
        RLI + "أ " + LRI + "abc def" + PDI + " ب" + PDI,
        6,
        RLI + "أ " + LRI + "abc" + PDI + "…" + PDI,
        id="isolate-nested-in-isolate",
    ),
    pytest.param(
        "كتاب " + LRI + "v1.2.3-beta" + PDI + " الجديد",
        9,
        wrapped("كتاب " + LRI + "v1." + PDI + "…"),
        id="cut-inside-an-inner-isolate",
    ),
    pytest.param(
        "كتاب " + LRI + "v1.2.3" + PDI + " الجديد",
        6,
        wrapped("كتاب …"),
        id="cut-before-an-inner-isolate",
    ),
    pytest.param(
        "كتاب " + LRI + "v1" + PDI + " الجديد كليا",
        12,
        wrapped("كتاب " + LRI + "v1" + PDI + " الج…"),
        id="cut-after-an-inner-isolate",
    ),
    pytest.param(
        RLE + "مرحبا بالعالم" + PDF,
        5,
        wrapped(RLE + "مرحب…" + PDF),
        id="inside-an-embedding",
    ),
    pytest.param(
        RLO + "abc def ghi" + PDF,
        6,
        wrapped(RLO + "abc d…" + PDF),
        id="inside-an-override",
    ),
    pytest.param(
        RLI + "مرحبا" + PDI + " " + RLI + "بالعالم الكبير" + PDI,
        9,
        wrapped(RLM + RLI + "مرحبا" + PDI + " " + RLI + "با" + PDI + "…"),
        id="only-isolated-runs",
    ),
    pytest.param(
        FSI + RLI + "مرحبا" + PDI + " " + RLI + "بالعالم الكبير" + PDI + PDI,
        9,
        FSI + RLM + RLI + "مرحبا" + PDI + " " + RLI + "با" + PDI + "…" + PDI,
        id="only-isolated-runs-inside-fsi",
    ),
    pytest.param(
        LRI + "abc" + PDI + " " + RLI + "مرحبا بالعالم" + PDI,
        8,
        wrapped(LRI + "abc" + PDI + " " + RLI + "مرح" + PDI + "…"),
        id="isolated-runs-latin-first",
    ),
    # Unbalanced input.
    pytest.param("abc" + PDI + "def ghi", 5, wrapped("abcd…"), id="stray-pdi"),
    pytest.param(PDF + "abc def", 4, wrapped("abc…"), id="stray-pdf"),
    pytest.param(RLI + "مرحبا بالعالم", 5, RLI + "مرحب…" + PDI, id="unclosed-rli"),
    pytest.param(
        "مرحبا " + RLI + "بالعالم الكبير",
        9,
        wrapped("مرحبا " + RLI + "با" + PDI + "…"),
        id="unclosed-inner-rli",
    ),
    pytest.param(
        LRE + "abc" + PDI + " def ghi",
        6,
        wrapped(LRE + "abc d…" + PDF),
        id="pdi-cannot-close-an-embedding",
    ),
    pytest.param(
        RLI + "abc" + PDF + " def ghi" + PDI,
        6,
        RLI + "abc d…" + PDI,
        id="pdf-cannot-cross-an-isolate",
    ),
    pytest.param(
        RLI + "أب" + LRE + "cd" + PDI + " هوز حطي",
        6,
        wrapped(RLM + RLI + "أب" + LRE + "cd" + PDF + PDI + " …"),
        id="pdi-closes-the-embedding-inside",
    ),
    pytest.param(
        RLO + "abc" + LRO + "def" + RLI + "ghi jkl",
        8,
        wrapped(RLO + "abc" + LRO + "def" + RLI + "g" + PDI + PDF + "…" + PDF),
        id="three-unclosed-levels",
    ),
    # Marks are kept and never counted.
    pytest.param("abc" + RLM + "def ghi", 5, wrapped("abc" + RLM + "d…"), id="rlm-not-counted"),
    pytest.param(ALM + "123 456 789", 5, wrapped(ALM + "123 …"), id="alm-not-counted"),
    # Length 1 leaves room for the ellipsis alone.
    pytest.param("مرحبا", 1, wrapped("…"), id="length-1"),
    pytest.param(RLI + "مرحبا" + PDI, 1, RLI + "…" + PDI, id="length-1-isolated"),
    pytest.param("مرحبا", 2, wrapped("م…"), id="length-2"),
    pytest.param("مرحبا بالعالم", 6, wrapped("مرحبا…"), id="cut-before-a-space"),
    pytest.param("مرحبا بالعالم", 7, wrapped("مرحبا …"), id="cut-after-a-space"),
    pytest.param(12345678, 4, wrapped("123…"), id="number"),
]


@pytest.mark.parametrize("value,length,expected", CHAR_CASES)
def test_truncate_chars(segmenter, value, length, expected):
    result = truncate_text(value, length)
    assert result == expected
    assert is_balanced(result)
    assert len(units(result)) <= length


# -- words --------------------------------------------------------------------

WORD_CASES = [
    pytest.param("واحد اثنان ثلاثة أربعة", 2, wrapped("واحد اثنان…"), id="arabic"),
    pytest.param("مُقَدِّمَة ابن خلدون", 1, wrapped("مُقَدِّمَة…"), id="harakat"),
    pytest.param(
        "می" + ZWNJ + "خواهم به خانه بروم", 2, wrapped("می" + ZWNJ + "خواهم به…"), id="zwnj"
    ),
    pytest.param("שָׁלוֹם עוֹלָם יָפֶה", 2, wrapped("שָׁלוֹם עוֹלָם…"), id="hebrew"),
    pytest.param("one  two\tthree four", 3, wrapped("one  two\tthree…"), id="spacing-kept"),
    pytest.param("واحد\u00a0اثنان\u2003ثلاثة", 2, wrapped("واحد\u00a0اثنان…"), id="unicode-spaces"),
    pytest.param("  واحد اثنان", 1, wrapped("  واحد…"), id="leading-space"),
    pytest.param("مرحبا، يا عالم!", 2, wrapped("مرحبا، يا…"), id="punctuation"),
    pytest.param(FAMILY + " 🇪🇬 مرحبا", 2, wrapped(FAMILY + " 🇪🇬…"), id="emoji-words"),
    pytest.param("إصدار Django 5.2 الجديد", 2, wrapped("إصدار Django…"), id="mixed"),
    pytest.param(
        "كتاب " + LRI + "v1.2.3 beta" + PDI + " الجديد",
        2,
        wrapped("كتاب " + LRI + "v1.2.3" + PDI + "…"),
        id="cut-inside-an-inner-isolate",
    ),
    pytest.param(
        RLI + "واحد اثنان ثلاثة" + PDI, 2, RLI + "واحد اثنان…" + PDI, id="already-isolated"
    ),
    pytest.param("واحد" + PDI + " اثنان ثلاثة", 2, wrapped("واحد اثنان…"), id="stray-pdi"),
    pytest.param("مر" + RLM + "حبا بكم جميعا", 1, wrapped("مر" + RLM + "حبا…"), id="mark-in-word"),
    pytest.param("واحد اثنان", 1, wrapped("واحد…"), id="length-1"),
]


@pytest.mark.parametrize("value,length,expected", WORD_CASES)
def test_truncate_words(segmenter, value, length, expected):
    result = truncate_text(value, length, unit="words")
    assert result == expected
    assert is_balanced(result)


# -- text that fits -----------------------------------------------------------


@pytest.mark.parametrize(
    "value,length,unit",
    [
        pytest.param("مُقَدِّمَة", 5, "chars", id="harakat-exact"),
        pytest.param("سلام", 3, "chars", id="lam-alef-exact"),
        pytest.param(FAMILY, 1, "chars", id="emoji-exact"),
        pytest.param("🇪🇬🇸🇦", 2, "chars", id="flags-exact"),
        pytest.param("می" + ZWNJ + "خواهم", 7, "chars", id="zwnj-exact"),
        pytest.param("שָׁלוֹם", 4, "chars", id="hebrew-exact"),
        pytest.param("مرحبا", 50, "chars", id="short"),
        pytest.param("", 0, "chars", id="empty-length-0"),
        pytest.param("", 5, "words", id="empty-words"),
        pytest.param(RLI + "مرحبا" + PDI, 5, "chars", id="isolated-exact"),
        pytest.param("كتاب " + LRI + "v1.2" + PDI, 9, "chars", id="inner-isolate-exact"),
        pytest.param(RLI + LRE + "abc" + PDF + PDI, 3, "chars", id="nested-exact"),
        pytest.param(LRM + RLM + ALM, 0, "chars", id="only-marks"),
        pytest.param("واحد اثنان", 2, "words", id="words-exact"),
        pytest.param("  واحد   اثنان  ", 2, "words", id="words-exact-with-spacing"),
        pytest.param("   ", 0, "words", id="whitespace-has-no-words"),
    ],
)
def test_text_that_fits_is_returned_unchanged(segmenter, value, length, unit):
    assert truncate_text(value, length, unit=unit) is value


@pytest.mark.parametrize(
    "value,expected",
    [
        pytest.param("abc" + PDI, "abc", id="stray-pdi"),
        pytest.param(PDF + "abc", "abc", id="stray-pdf"),
        pytest.param(RLI + "abc", RLI + "abc" + PDI, id="unclosed-isolate"),
        pytest.param(RLO + "abc", RLO + "abc" + PDF, id="unclosed-override"),
        pytest.param(LRE + "abc" + PDI, LRE + "abc" + PDF, id="wrong-closer"),
        pytest.param(RLI + "a" + LRE + "b" + PDI, RLI + "a" + LRE + "b" + PDF + PDI, id="implied"),
        pytest.param(PDI + PDI + RLI + RLI + "a" + PDI, RLI + RLI + "a" + PDI + PDI, id="both"),
    ],
)
def test_text_that_fits_but_is_unbalanced_is_repaired(segmenter, value, expected):
    result = truncate_text(value, 20)
    assert result == expected
    assert is_balanced(result)
    assert not is_balanced(value)


@pytest.mark.parametrize("unit", ["chars", "words"])
@pytest.mark.parametrize("value", ["مرحبا", RLI + "مرحبا بالعالم" + PDI, "abc" + PDI, FAMILY])
def test_length_zero_is_empty(segmenter, unit, value):
    assert truncate_text(value, 0, unit=unit) == ""


def test_none_is_empty_and_other_values_are_stringified():
    assert truncate_text(None, 5) == ""
    assert truncate_text(None, 0, unit="words") == ""
    assert truncate_text(42, 5) == "42"
    assert truncate_text(3.14159, 3) == wrapped("3.…")


# -- options ------------------------------------------------------------------


def test_isolate_false_adds_no_wrapper():
    assert truncate_text("مرحبا بالعالم", 5, isolate=False) == "مرحب…"
    assert truncate_text("واحد اثنان ثلاثة", 2, unit="words", isolate=False) == "واحد اثنان…"
    inner = "كتاب " + LRI + "v1.2.3" + PDI + " الجديد"
    assert truncate_text(inner, 8, isolate=False) == "كتاب " + LRI + "v1" + PDI + "…"
    # An isolate that was already there is kept; an embedding is not an isolate.
    assert truncate_text(RLI + "مرحبا بالعالم" + PDI, 5, isolate=False) == RLI + "مرحب…" + PDI
    assert truncate_text(RLE + "مرحبا بالعالم" + PDF, 5, isolate=False) == RLE + "مرحب…" + PDF


@pytest.mark.parametrize(
    "length,ellipsis,expected",
    [
        (8, "...", wrapped("مرحبا...")),
        (8, " [المزيد]", wrapped(" [المزيد")),
        (2, "...", wrapped("..")),
        (5, "", wrapped("مرحبا")),
        (5, "…" + PDI, wrapped("مرحب…")),
        (5, RLO + "…", wrapped("مرحب…")),
        (5, "…" + RLM, wrapped("مرحب…" + RLM)),
        (5, "\u2026\ufe0e", wrapped("مرحب\u2026\ufe0e")),
    ],
)
def test_custom_ellipsis_counts_towards_the_length(segmenter, length, ellipsis, expected):
    result = truncate_text("مرحبا بالعالم", length, ellipsis=ellipsis)
    assert result == expected
    assert is_balanced(result)


def test_custom_ellipsis_in_words_mode_is_appended_as_given():
    assert truncate_text("واحد اثنان ثلاثة", 2, unit="words", ellipsis=" …") == wrapped(
        "واحد اثنان …"
    )
    assert truncate_text("واحد اثنان ثلاثة", 1, unit="words", ellipsis="") == wrapped("واحد")


def test_invalid_arguments_are_rejected():
    with pytest.raises(ValueError, match="unit must be 'chars' or 'words'"):
        truncate_text("مرحبا", 3, unit="graphemes")
    with pytest.raises(ValueError, match="length must not be negative"):
        truncate_text("مرحبا", -1)
    with pytest.raises(TypeError):
        truncate_text("مرحبا", 2.5)
    with pytest.raises(TypeError):
        truncate_text("مرحبا", "3")


# -- the direction of the result ----------------------------------------------


def fsi_direction(text):
    """The direction a browser resolves for an ``FSI``-wrapped ``text``.

    UAX #9 rules P2 and P3: the first strong character, skipping whatever
    sits inside a nested isolate; left-to-right when there is none.
    """
    assert text[0] == FSI and text[-1] == PDI
    depth = 0
    for char in text[1:-1]:
        if char in ISOLATE_OPENERS:
            depth += 1
        elif char == PDI:
            depth -= 1
        elif depth == 0 and text_direction(char, "") in ("ltr", "rtl"):
            return text_direction(char)
    return "ltr"


@pytest.mark.parametrize(
    "value,length,direction",
    [
        ("موسم الهجرة إلى الشمال", 12, "rtl"),
        ("إصدار Django 5.2 الجديد", 12, "rtl"),
        ("Django للمبتدئين في عشرة أيام", 14, "ltr"),
        ("שָׁלוֹם עוֹלָם יָפֶה", 8, "rtl"),
        ("کتاب" + ZWNJ + "های خوب فارسی", 9, "rtl"),
        ("2024-03-05 تاريخ النشر الأول", 14, "rtl"),
        (RLI + "مرحبا" + PDI + " " + RLI + "بالعالم الكبير" + PDI, 9, "rtl"),
        (RLI + "مرحبا" + PDI + " " + LRI + "big wide world" + PDI, 9, "rtl"),
        (LRI + "hello" + PDI + " " + RLI + "بالعالم الكبير" + PDI, 9, "ltr"),
        (RLI + "مرحبا" + PDI + " world of wonders", 9, "ltr"),
        (RLE + "مرحبا بالعالم الكبير" + PDF, 9, "rtl"),
        (FSI + RLI + "مرحبا" + PDI + " " + RLI + "بالعالم الكبير" + PDI + PDI, 9, "rtl"),
        (FSI + LRI + "hello" + PDI + " " + RLI + "بالعالم الكبير" + PDI + PDI, 9, "ltr"),
        ("12345 67890 12345", 9, "ltr"),
    ],
)
def test_the_wrapper_resolves_to_the_direction_of_the_text(segmenter, value, length, direction):
    result = truncate_text(value, length)
    assert fsi_direction(result) == direction
    # The ellipsis is the last visible thing in the result, so it is laid out
    # at the end of the line in that direction.
    assert result.rstrip(PDI + PDF).endswith("…")


# -- invariants over a corpus -------------------------------------------------

CORPUS = [
    "مُقَدِّمَة ابن خلدون في التاريخ",
    "الْإِسْلَام وَالسَّلَام",
    "می" + ZWNJ + "خواهم کتاب" + ZWNJ + "های خوب بخوانم",
    "שָׁלוֹם עוֹלָם",
    FAMILY + " " + CODER + " 🇪🇬🇸🇦 " + HEART_ON_FIRE + KEYCAP_1 + ENGLAND,
    "إصدار Django 5.2 الجديد v1.2.3",
    RLI + "مرحبا " + LRI + "big world" + PDI + " الكبير" + PDI,
    "abc" + PDI + RLI + "def" + LRE + "ghi" + PDI + PDF + RLO + "jkl mno",
    LRM + "abc" + RLM + " " + ALM + "١٢٣ def",
    "a\r\nb\tc  d",
]


@pytest.mark.parametrize("value", CORPUS)
@pytest.mark.parametrize("unit", ["chars", "words"])
def test_invariants_at_every_length(segmenter, value, unit):
    original = units(value)
    for length in range(len(original) + 2):
        for isolate in (True, False):
            result = truncate_text(value, length, unit=unit, isolate=isolate)
            assert is_balanced(result)
            kept = units(result)
            if result.rstrip(PDI + PDF).endswith("…"):
                kept = kept[:-1]
            # Never a split grapheme: whole units of the input, in order.
            assert kept == original[: len(kept)]
            if unit == "chars":
                assert len(units(result)) <= length
            # Shortening the result again changes nothing.
            assert truncate_text(result, length, unit=unit, isolate=isolate) == result


# -- grapheme clusters --------------------------------------------------------

GRAPHEME_CASES = [
    pytest.param("مُقَدِّمَة", ["مُ", "قَ", "دِّ", "مَ", "ة"], id="harakat"),
    pytest.param("שָׁלוֹם", ["שָׁ", "ל", "וֹ", "ם"], id="hebrew-points"),
    pytest.param("می" + ZWNJ + "خ", ["م", "ی" + ZWNJ, "خ"], id="zwnj"),
    pytest.param("به" + ZWJ + "ا", ["ب", "ه" + ZWJ, "ا"], id="zwj-between-letters"),
    pytest.param(FAMILY + "a", [FAMILY, "a"], id="emoji-zwj"),
    pytest.param(CODER + CODER, [CODER, CODER], id="emoji-skin-tone-zwj"),
    pytest.param(HEART_ON_FIRE + "❤" + VS16, [HEART_ON_FIRE, "❤" + VS16], id="variation-selector"),
    pytest.param("🙂" + ZWJ + "↔" + VS16, ["🙂" + ZWJ + "↔" + VS16], id="zwj-with-an-arrow"),
    pytest.param("👩" + ZWJ + ZWJ + "💻", ["👩" + ZWJ + ZWJ, "💻"], id="double-zwj"),
    pytest.param("🇪🇬🇸🇦🇯", ["🇪🇬", "🇸🇦", "🇯"], id="odd-regional-indicators"),
    pytest.param(ENGLAND + "🏴", [ENGLAND, "🏴"], id="tag-sequence"),
    pytest.param(KEYCAP_1 + "2", [KEYCAP_1, "2"], id="keycap"),
    pytest.param("a\r\nb\n\rc", ["a", "\r\n", "b", "\n", "\r", "c"], id="crlf"),
    pytest.param("e\u0301\u0327x", ["e\u0301\u0327", "x"], id="stacked-marks"),
    pytest.param("\u0301a", ["\u0301", "a"], id="leading-mark"),
    pytest.param("a\u200b\u0301", ["a", "\u200b", "\u0301"], id="mark-after-a-control"),
    pytest.param("\u0600١٢", ["\u0600١", "٢"], id="arabic-number-sign"),
    pytest.param(
        "\u1100\u1161\u11a8가각\u11a8", ["\u1100\u1161\u11a8", "가", "각\u11a8"], id="jamo"
    ),
    pytest.param("ก\u0e33ข", ["ก\u0e33", "ข"], id="thai-sara-am"),
    pytest.param("لا", ["ل", "ا"], id="lam-alef-is-two-clusters"),
    pytest.param("", [], id="empty"),
]


@pytest.mark.parametrize("text,expected", GRAPHEME_CASES)
def test_fallback_grapheme_clusters(text, expected):
    assert truncate._fallback_graphemes(text) == expected
    assert "".join(expected) == text


@pytest.mark.parametrize("text,expected", GRAPHEME_CASES)
def test_fallback_agrees_with_regex(text, expected):
    regex = pytest.importorskip("regex")
    assert regex.findall(r"\X", text) == expected


@pytest.mark.parametrize("text", CORPUS)
def test_fallback_agrees_with_regex_on_the_corpus(text):
    regex = pytest.importorskip("regex")
    for part in truncate._CONTROL_SPLIT.split(text)[::2]:
        assert truncate._fallback_graphemes(part) == regex.findall(r"\X", part)


def test_regex_is_optional(monkeypatch):
    # ``None`` in sys.modules makes ``import regex`` raise ImportError.
    monkeypatch.setitem(sys.modules, "regex", None)
    assert truncate._load_grapheme_pattern() is None
    monkeypatch.setattr(truncate, "_GRAPHEME_PATTERN", None)
    assert truncate._graphemes("مُقَدِّمَة") == ["مُ", "قَ", "دِّ", "مَ", "ة"]
    assert truncate_text("مُقَدِّمَة ابن خلدون", 5) == wrapped("مُقَدِّمَ…")


def test_regex_is_used_when_it_is_importable(monkeypatch):
    calls = []

    class Pattern:
        def findall(self, text):
            calls.append(text)
            return truncate._fallback_graphemes(text)

    def compile_pattern(pattern):
        calls.append(pattern)
        return Pattern()

    fake = types.ModuleType("regex")
    fake.compile = compile_pattern
    monkeypatch.setitem(sys.modules, "regex", fake)
    monkeypatch.setattr(truncate, "_GRAPHEME_PATTERN", truncate._load_grapheme_pattern())
    assert calls == [r"\X"]
    # Lam-alef is joined after segmentation, whichever segmenter ran.
    assert truncate._graphemes("سَلَام") == ["سَ", "لَا", "م"]
    assert truncate_text("سلامة عليكم", 3) == wrapped("سلا…")
    assert calls == [r"\X", "سَلَام", "سلامة عليكم", "…"]


# -- documentation ------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["README.md", "README.ar.md", "docs/api.md", "docs/api.ar.md"])
def test_documented_examples_hold(segmenter, name):
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    assert "truncate_text" in text and "truncated_display" in text
    assert "placeholder" not in text.lower()
    blocks = [
        block
        for block in re.findall(r"```python\n(.*?)```", text, flags=re.S)
        if "assert truncate_text(" in block
    ]
    assert blocks
    for block in blocks:
        # Everything up to the admin class is plain, runnable assertions.
        exec(block.split("@admin.register")[0], {})
