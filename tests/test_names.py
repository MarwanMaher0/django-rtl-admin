"""Arabic personal names: parsing, formatting, transliteration, field, widget, admin, E014."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest
from django.contrib import admin
from django.core.checks import Error, run_checks
from django.test import RequestFactory
from django.test.utils import isolate_apps
from django.urls import reverse
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import (
    STYLES,
    ArabicName,
    ArabicNameAdminMixin,
    ArabicNameField,
    ArabicNameWidget,
    format_arabic_name,
    is_laqab,
    is_nisba,
    split_arabic_name,
    transliterate_name,
)
from django_rtl_admin.names import check_arabic_name_admin
from tests.testapp import names_urls
from tests.testapp.names_models import Resident


def test_public_exports():
    expected = {
        "ArabicName",
        "ArabicNameAdminMixin",
        "ArabicNameField",
        "ArabicNameWidget",
        "STYLES",
        "format_arabic_name",
        "is_laqab",
        "is_nisba",
        "split_arabic_name",
        "transliterate_name",
    }
    assert expected <= set(django_rtl_admin.__all__)
    for name in expected:
        assert getattr(django_rtl_admin, name) is not None


# -- parsing ---------------------------------------------------------------
#
# (text, given, father, grandfather, family, kunya, prefix, ambiguous)

NAME_CASES = [
    # Four-part chains linked by بن / بنت.
    ("محمد بن علي بن أحمد الشمري", "محمد", "علي", "أحمد", "الشمري", "", "ال", False),
    ("خالد بن فهد بن مبارك الدوسري", "خالد", "فهد", "مبارك", "الدوسري", "", "ال", False),
    ("عبدالله بن محمد بن سالم العتيبي", "عبدالله", "محمد", "سالم", "العتيبي", "", "ال", False),
    ("عبدالرحمن بن سعيد بن حمد المطيري", "عبدالرحمن", "سعيد", "حمد", "المطيري", "", "ال", False),
    (
        "نور الدين بن علي بن محمود الجزائري",
        "نور الدين",
        "علي",
        "محمود",
        "الجزائري",
        "",
        "ال",
        False,
    ),
    ("يوسف بن إبراهيم بن خالد الكندي", "يوسف", "إبراهيم", "خالد", "الكندي", "", "ال", False),
    ("أحمد بن عبدالعزيز بن عمر الشهري", "أحمد", "عبدالعزيز", "عمر", "الشهري", "", "ال", False),
    (
        "سارة بنت أحمد بن ناصر القحطاني",
        "سارة",
        "أحمد",
        "ناصر",
        "القحطاني",
        "",
        "ال",
        False,
    ),
    (
        "فاطمة بنت محمد بن يوسف الزهراني",
        "فاطمة",
        "محمد",
        "يوسف",
        "الزهراني",
        "",
        "ال",
        False,
    ),
    ("منى بنت طارق بن سليم الحربي", "منى", "طارق", "سليم", "الحربي", "", "ال", False),
    ("زينب بنت سعيد بن ناصر", "زينب", "سعيد", "ناصر", "", "", "", False),
    # Three-part chains: given, father, family.
    ("محمد بن علي الشمري", "محمد", "علي", "", "الشمري", "", "ال", False),
    ("أحمد بن سعيد العتيبي", "أحمد", "سعيد", "", "العتيبي", "", "ال", False),
    ("زينب بنت سعيد الدوسري", "زينب", "سعيد", "", "الدوسري", "", "ال", False),
    ("علي بن حسن المقرئ", "علي", "حسن", "", "المقرئ", "", "ال", False),
    ("نورة بنت فهد الزهراني", "نورة", "فهد", "", "الزهراني", "", "ال", False),
    ("خديجة بنت عيسى المصري", "خديجة", "عيسى", "", "المصري", "", "ال", False),
    ("طارق بن ماجد الأنصاري", "طارق", "ماجد", "", "الأنصاري", "", "ال", False),
    ("محمد بن كريم الشمري", "محمد", "كريم", "", "الشمري", "", "ال", False),
    # Positional four-part names without connectors.
    ("محمد علي حسن الشمري", "محمد", "علي", "حسن", "الشمري", "", "ال", False),
    ("سارة أحمد محمد المصري", "سارة", "أحمد", "محمد", "المصري", "", "ال", False),
    ("خالد فهد مبارك الدوسري", "خالد", "فهد", "مبارك", "الدوسري", "", "ال", False),
    ("فاطمة سعيد ناصر القحطاني", "فاطمة", "سعيد", "ناصر", "القحطاني", "", "ال", False),
    ("يوسف إبراهيم خالد الكندي", "يوسف", "إبراهيم", "خالد", "الكندي", "", "ال", False),
    # Positional three-part names without connectors.
    ("محمد علي الشمري", "محمد", "علي", "", "الشمري", "", "ال", False),
    ("سارة أحمد المصري", "سارة", "أحمد", "", "المصري", "", "ال", False),
    ("أحمد محمد العتيبي", "أحمد", "محمد", "", "العتيبي", "", "ال", False),
    ("زينب سعيد الدوسري", "زينب", "سعيد", "", "الدوسري", "", "ال", False),
    ("محمد الشمري العراقي", "محمد", "الشمري", "", "العراقي", "", "ال", False),
    # Two-part names and a single name.
    ("محمد الشمري", "محمد", "", "", "الشمري", "", "ال", False),
    ("سارة المصري", "سارة", "", "", "المصري", "", "ال", False),
    ("خالد الدوسري", "خالد", "", "", "الدوسري", "", "ال", False),
    ("محمد", "محمد", "", "", "", "", "", False),
    ("سارة", "سارة", "", "", "", "", "", False),
    # Kunya: kept as the given name until a real name follows it.
    ("أبو بكر", "أبو بكر", "", "", "", "", "", False),
    ("أم كلثوم", "أم كلثوم", "", "", "", "", "", False),
    ("أم كلثوم الزهراني", "أم كلثوم", "", "", "الزهراني", "", "ال", False),
    ("أبو بكر محمد الشمري", "محمد", "", "", "الشمري", "أبو بكر", "ال", False),
    (
        "أبو بكر محمد بن علي الشمري",
        "محمد",
        "علي",
        "",
        "الشمري",
        "أبو بكر",
        "ال",
        False,
    ),
    ("أم هند بنت سعيد الدوسري", "أم هند", "سعيد", "", "الدوسري", "", "ال", False),
    ("أم هند بنت سعيد", "أم هند", "سعيد", "", "", "", "", False),
    (
        "Abu Bakr Muhammad Al-Otaibi",
        "Muhammad",
        "",
        "",
        "Al-Otaibi",
        "Abu Bakr",
        "Al-",
        False,
    ),
    ("Abu Bakr Al-Otaibi", "Abu Bakr", "", "", "Al-Otaibi", "", "Al-", False),
    ("Umm Kulthum", "Umm Kulthum", "", "", "", "", "", False),
    # Connector spellings: hamza, tashkeel and Latin forms.
    ("محمد إبن علي", "محمد", "علي", "", "", "", "", False),
    ("محمد ابن علي", "محمد", "علي", "", "", "", "", False),
    ("محمد بِن علي", "محمد", "علي", "", "", "", "", False),
    ("محمد ابْن علي", "محمد", "علي", "", "", "", "", False),
    ("Ahmed ibn Ali Al-Fahad", "Ahmed", "Ali", "", "Al-Fahad", "", "Al-", False),
    ("Fatima bint Muhammad", "Fatima", "Muhammad", "", "", "", "", False),
    ("Sara bint Ahmed Al-Masri", "Sara", "Ahmed", "", "Al-Masri", "", "Al-", False),
    ("Muhammad bin Ali", "Muhammad", "Ali", "", "", "", "", False),
    # Laqab compounds stay one element.
    ("عبد الله بن يوسف العمري", "عبد الله", "يوسف", "", "العمري", "", "ال", False),
    ("عبد الرحمن العمري", "عبد الرحمن", "", "", "العمري", "", "ال", False),
    ("نور الدين الجزائري", "نور الدين", "", "", "الجزائري", "", "ال", False),
    ("صلاح الدين الأيوبي", "صلاح الدين", "", "", "الأيوبي", "", "ال", False),
    ("زين العابدين حسن المصري", "زين العابدين", "حسن", "", "المصري", "", "ال", False),
    ("أحمد صلاح الدين", "أحمد", "", "", "صلاح الدين", "", "", False),
    # The written family prefix, attached to the family and reported apart.
    ("Sara Al-Masri", "Sara", "", "", "Al-Masri", "", "Al-", False),
    ("Sara al Masri", "Sara", "", "", "al Masri", "", "al", False),
    ("محمد آل فهد", "محمد", "", "", "آل فهد", "", "آل", False),
    ("أحمد بن عبدالعزيز آل سعود", "أحمد", "عبدالعزيز", "", "آل سعود", "", "آل", False),
    ("Al Fahad", "Al Fahad", "", "", "", "", "", False),
    ("Aal Rawi", "Aal Rawi", "", "", "", "", "", False),
    ("أحمد ال سعود", "أحمد", "", "", "ال سعود", "", "ال", False),
    ("Ahmad Al Saud", "Ahmad", "", "", "Al Saud", "", "Al", False),
    # A kunya that introduces a laqab compound keeps the whole compound.
    ("Abu Abd Allah", "Abu Abd Allah", "", "", "", "", "", False),
    (
        "Abu Abd Allah Muhammad bin Ali",
        "Muhammad",
        "Ali",
        "",
        "",
        "Abu Abd Allah",
        "",
        False,
    ),
    ("أبو عبد الله محمد بن علي", "محمد", "علي", "", "", "أبو عبد الله", "", False),
    ("Abd Al Rahman bin Auf", "Abd Al Rahman", "Auf", "", "", "", "", False),
    # A laqab given name in front of a chain cannot be laid out as written
    # and as ancestry at once: the parts keep the written order and the name
    # is flagged instead of being reordered silently.
    (
        "Shams al-Din Muhammad bin Ahmad",
        "Shams al-Din",
        "Ahmad",
        "",
        "Muhammad",
        "",
        "",
        True,
    ),
    ("شمس الدين محمد بن أحمد", "شمس الدين", "أحمد", "", "محمد", "", "", True),
    # Prefix words glued to the name they introduce, and tokens with no
    # letters that can only stay in raw.
    ("علي بن أبي طالب", "علي", "أبي طالب", "", "", "", "", False),
    ("Ali bin Abi Talib", "Ali", "Abi Talib", "", "", "", "", False),
    ("يوسف 123 علي", "يوسف", "", "", "علي", "", "", True),
    ("سعد أبو عبد الله", "سعد", "", "", "أبو عبد الله", "", "", True),
    ("محمد ـ علي", "محمد", "", "", "علي", "", "", True),
    ("ـ", "", "", "", "", "", "", True),
    # Mixed Latin names and names the parser refuses to guess.
    ("محمد John Smith", "محمد", "John", "", "Smith", "", "", False),
    ("John Smith", "John", "", "", "Smith", "", "", False),
    ("محمد بن", "محمد", "", "", "", "", "", True),
    ("بن", "", "", "", "", "", "", True),
    ("بن محمد", "", "محمد", "", "", "", "", True),
    ("محمد بن علي بن أحمد بن سعيد", "محمد", "علي", "أحمد", "", "", "", True),
    # In a linked chain the first unlinked element is the family, so the
    # extra words behind it are what makes these two ambiguous.
    ("محمد بن علي حسن يوسف بطيخ", "محمد", "علي", "", "حسن", "", "", True),
    (
        "محمد بن عبدالرحمن بن سعد العبدالله الفيفي",
        "محمد",
        "عبدالرحمن",
        "سعد",
        "العبدالله",
        "",
        "ال",
        True,
    ),
    ("محمد بن علي الشمري بن", "محمد", "علي", "", "الشمري", "", "ال", True),
    (
        "محمد بن علي بن أحمد الشمري الدوسري",
        "محمد",
        "علي",
        "أحمد",
        "الشمري",
        "",
        "ال",
        True,
    ),
    # Empty and whitespace-only input keeps its raw text.
    ("", "", "", "", "", "", "", False),
    ("   ", "", "", "", "", "", "", False),
]


def test_at_least_sixty_real_world_name_shapes():
    assert len(NAME_CASES) >= 60


@pytest.mark.parametrize(
    ("text", "given", "father", "grandfather", "family", "kunya", "prefix", "ambiguous"),
    NAME_CASES,
    ids=[row[0].strip() or "blank" for row in NAME_CASES],
)
def test_split_real_world_names(text, given, father, grandfather, family, kunya, prefix, ambiguous):
    name = split_arabic_name(text)
    assert name.given == given
    assert name.father == father
    assert name.grandfather == grandfather
    assert name.family == family
    assert name.kunya == kunya
    assert name.prefix == prefix
    assert name.ambiguous is ambiguous
    assert name.raw == text


@pytest.mark.parametrize("text", [row[0] for row in NAME_CASES])
def test_full_style_round_trips(text):
    first = split_arabic_name(text)
    second = split_arabic_name(format_arabic_name(first, "full"))
    # Every part survives; only `raw` differs, because formatting بنت as بن
    # is what a full style writes.
    without_raw = lambda name: dataclasses.replace(name, raw="")  # noqa: E731
    assert without_raw(first) == without_raw(second)
    assert second.raw == format_arabic_name(first, "full")


def test_raw_and_whitespace_are_kept_untouched():
    name = split_arabic_name("   ")
    assert name.raw == "   "
    assert format_arabic_name(name, "full") == "   "
    empty = split_arabic_name("")
    assert (empty.raw, empty.given, empty.family) == ("", "", "")
    assert format_arabic_name(empty, "short") == ""


def test_unknown_style_is_rejected_everywhere():
    with pytest.raises(ValueError, match="Unknown name style"):
        split_arabic_name("محمد", style="display")  # type: ignore[arg-type]
    name = split_arabic_name("محمد")
    with pytest.raises(ValueError, match="Unknown name style"):
        format_arabic_name(name, "display")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unknown name style"):
        transliterate_name(name, style="display")  # type: ignore[arg-type]
    assert STYLES == ("full", "quad", "triple", "short", "formal-letter")


# -- styles ----------------------------------------------------------------


def test_style_extraction_budgets():
    quad = split_arabic_name("محمد بن علي بن أحمد الشمري")
    triple = split_arabic_name("محمد بن علي بن أحمد الشمري", style="triple")
    assert (triple.given, triple.father, triple.grandfather) == ("محمد", "علي", "")
    assert triple.family == "الشمري"
    assert triple.raw == quad.raw
    assert triple.ambiguous is True  # the grandfather stayed in raw only

    short = split_arabic_name("محمد بن علي بن أحمد الشمري", style="short")
    assert (short.given, short.father, short.grandfather, short.family) == (
        "محمد",
        "",
        "",
        "الشمري",
    )
    assert short.ambiguous is True

    # A name that already fits the budget is not flagged.
    clean_short = split_arabic_name("محمد الشمري", style="short")
    assert clean_short == split_arabic_name("محمد الشمري")
    assert clean_short.ambiguous is False


def test_kunya_survives_as_a_short_style_extra():
    name = split_arabic_name("أبو بكر محمد الشمري", style="short")
    assert name.kunya == "أبو بكر"
    assert (name.given, name.family) == ("محمد", "الشمري")
    assert name.father == ""
    assert name.ambiguous is False


def test_format_arabic_name_kunya_name_in_every_style():
    name = split_arabic_name("أبو بكر محمد بن علي الشمري")
    assert format_arabic_name(name, "full") == "أبو بكر محمد بن علي الشمري"
    assert format_arabic_name(name, "quad") == "محمد بن علي الشمري"
    assert format_arabic_name(name, "triple") == "محمد بن علي الشمري"
    assert format_arabic_name(name, "short") == "محمد الشمري"
    assert format_arabic_name(name, "formal-letter") == "أبو بكر محمد علي الشمري"


def test_format_arabic_name_quad_name_in_every_style():
    name = split_arabic_name("محمد بن علي بن أحمد الشمري")
    assert format_arabic_name(name, "full") == "محمد بن علي بن أحمد الشمري"
    assert format_arabic_name(name, "quad") == "محمد بن علي بن أحمد الشمري"
    assert format_arabic_name(name, "triple") == "محمد بن علي الشمري"
    assert format_arabic_name(name, "short") == "محمد الشمري"
    assert format_arabic_name(name, "formal-letter") == "محمد علي أحمد الشمري"


def test_latin_only_names_join_with_bin():
    name = split_arabic_name("Ahmed ibn Ali Al-Fahad")
    assert format_arabic_name(name, "full") == "Ahmed bin Ali Al-Fahad"
    assert format_arabic_name(name, "quad") == "Ahmed bin Ali Al-Fahad"
    assert format_arabic_name(name, "triple") == "Ahmed bin Ali Al-Fahad"
    assert format_arabic_name(name, "short") == "Ahmed Al-Fahad"
    assert format_arabic_name(name, "formal-letter") == "Ahmed Ali Al-Fahad"


def test_ambiguous_names_keep_the_raw_text_in_every_style_but_short():
    name = split_arabic_name("محمد بن")
    assert name.ambiguous is True
    for style in ("full", "quad", "triple", "formal-letter"):
        assert format_arabic_name(name, style) == "محمد بن"
    assert format_arabic_name(name, "short") == "محمد"


def test_reported_defect_shapes_parse_exactly_as_written():
    # A kunya holding Abd Allah stays whole, and Allah is never a family.
    kunya = split_arabic_name("Abu Abd Allah")
    assert (kunya.kunya, kunya.given, kunya.family) == ("", "Abu Abd Allah", "")
    assert kunya.ambiguous is False
    chained = split_arabic_name("Abu Abd Allah Muhammad bin Ali")
    assert (chained.kunya, chained.given, chained.father, chained.family) == (
        "Abu Abd Allah",
        "Muhammad",
        "Ali",
        "",
    )
    assert chained.ambiguous is False
    assert format_arabic_name(chained, "full") == "Abu Abd Allah Muhammad bin Ali"

    # Abd + Al + name is one compound given name, like the hyphenated form.
    compound = split_arabic_name("Abd Al Rahman bin Auf")
    assert (compound.given, compound.father, compound.family) == ("Abd Al Rahman", "Auf", "")
    assert compound.ambiguous is False

    # A laqab given name before a chain keeps the written order and is
    # flagged, so no style reorders Ahmad in front of Muhammad.
    ordered = split_arabic_name("Shams al-Din Muhammad bin Ahmad")
    assert (ordered.given, ordered.father, ordered.family) == ("Shams al-Din", "Ahmad", "Muhammad")
    assert ordered.ambiguous is True
    for style in ("full", "quad", "triple", "formal-letter"):
        assert format_arabic_name(ordered, style) == "Shams al-Din Muhammad bin Ahmad"

    # Connector words used as names: bare Abi/Al glue to the word after
    # them, while mid-name Abu glues but flags the name.
    glued = split_arabic_name("علي بن أبي طالب")
    assert (glued.given, glued.father, glued.family) == ("علي", "أبي طالب", "")
    assert glued.ambiguous is False
    article = split_arabic_name("أحمد ال سعود")
    assert (article.given, article.family, article.prefix) == ("أحمد", "ال سعود", "ال")
    assert article.ambiguous is False
    mid_kunya = split_arabic_name("سعد أبو عبد الله")
    assert (mid_kunya.given, mid_kunya.family, mid_kunya.kunya) == ("سعد", "أبو عبد الله", "")
    assert mid_kunya.ambiguous is True
    assert format_arabic_name(mid_kunya, "full") == "سعد أبو عبد الله"

    # A bare Al/Abi with nothing after it cannot be placed: flagged, raw kept.
    for text in ("محمد آل", "محمد أبي", "Ahmad Al"):
        bare = split_arabic_name(text)
        assert bare.ambiguous is True, text
        assert bare.family == "", text
        assert format_arabic_name(bare, "full") == text

    # Digits and tatweel-only tokens are not parts either: they stay in raw.
    digits = split_arabic_name("يوسف 123 علي")
    assert (digits.given, digits.family) == ("يوسف", "علي")
    assert digits.ambiguous is True
    assert format_arabic_name(digits, "full") == "يوسف 123 علي"
    tatweel = split_arabic_name("محمد ـ علي")
    assert (tatweel.given, tatweel.family) == ("محمد", "علي")
    assert tatweel.ambiguous is True
    assert format_arabic_name(tatweel, "full") == "محمد ـ علي"


# -- transliteration -------------------------------------------------------


def test_transliterate_name_styles_and_schemes():
    name = split_arabic_name("محمد بن علي بن أحمد الشمري")
    assert transliterate_name(name) == "Mhmd bin Ali bin Ahmd Ash-Shmri"
    assert transliterate_name(name, style="short") == "Mhmd Ash-Shmri"
    assert transliterate_name(name, scheme="icao") == ("MXHMD bin ELY bin XAEXHMD ALXSHMRY")


def test_transliterate_name_latin_names_pass_through():
    name = split_arabic_name("Ahmed ibn Ali Al-Fahad")
    assert transliterate_name(name) == "Ahmed bin Ali Al-Fahad"
    assert transliterate_name(name, style="short") == "Ahmed Al-Fahad"


def test_transliterate_name_falls_back_to_the_raw_text():
    ambiguous = split_arabic_name("محمد بن")
    assert transliterate_name(ambiguous) == "Mhmd Bn"
    assert transliterate_name(ambiguous, style="short") == "Mhmd"
    assert transliterate_name(split_arabic_name("")) == ""


# -- laqab and nisba helpers ------------------------------------------------


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("عبد الرحمن", True),
        ("صلاح الدين", True),
        ("عَبْد الرحمن", True),
        ("Abd Al-Rahman", True),
        ("محمد", False),
        ("عبدالله", False),
        ("الدين", False),
    ],
)
def test_is_laqab(token, expected):
    assert is_laqab(token) is expected


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("المصري", True),
        ("Al-Shammari", True),
        ("Al-Masri", True),
        ("المصرية", True),
        ("الحسن", False),
        ("شمري", False),
        ("مصرية", False),
        ("صلاح الدين", False),
        ("قحطاني", False),
    ],
)
def test_is_nisba(token, expected):
    assert is_nisba(token) is expected


def test_name_properties_classify_the_parts():
    laqab_name = split_arabic_name("نور الدين الجزائري")
    assert laqab_name.laqab == "نور الدين"
    assert laqab_name.nisba is True  # الجزائري carries the article and ends in ي

    plain = split_arabic_name("محمد الحسن")
    assert plain.laqab == ""
    assert plain.nisba is False


# -- the frozen dataclass ---------------------------------------------------


def test_arabic_name_is_frozen_and_documented():
    assert dataclasses.is_dataclass(ArabicName)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ArabicName().given = "محمد"  # type: ignore[misc]
    fields = {field.name for field in dataclasses.fields(ArabicName)}
    assert fields == {
        "given",
        "father",
        "grandfather",
        "family",
        "kunya",
        "prefix",
        "raw",
        "ambiguous",
    }
    for attribute in fields:
        assert attribute in ArabicName.__doc__


# -- the form widget --------------------------------------------------------


def test_widget_lists_the_parts_under_the_input_in_english():
    widget = ArabicNameWidget()
    html = widget.render("full_name", "محمد بن علي الشمري", attrs={"id": "id_full_name"})
    assert 'id="id_full_name_parts"' in html
    assert 'dir="rtl"' in html
    assert 'class="rtl-admin-name-parts"' in html
    assert "<dt>Given name</dt><dd>محمد</dd>" in html
    assert "<dt>Father</dt><dd>علي</dd>" in html
    assert "<dt>Family name</dt><dd>الشمري</dd>" in html
    assert "<dt>Grandfather</dt>" not in html


def test_widget_labels_are_translated_into_arabic():
    widget = ArabicNameWidget()
    with override("ar"):
        html = widget.render("full_name", "محمد بن علي بن أحمد الشمري", {"id": "id_full_name"})
    assert "<dt>الاسم الأول</dt><dd>محمد</dd>" in html
    assert "<dt>الأب</dt><dd>علي</dd>" in html
    assert "<dt>الجد</dt><dd>أحمد</dd>" in html
    assert "<dt>اسم العائلة</dt><dd>الشمري</dd>" in html
    with override("en"):
        english = widget.render("full_name", "محمد بن علي بن أحمد الشمري")
    assert "<dt>Grandfather</dt>" in english


def test_widget_shows_nothing_without_a_value():
    widget = ArabicNameWidget()
    assert "rtl-admin-name-parts" not in widget.render("full_name", "", {"id": "id_full_name"})
    assert "rtl-admin-name-parts" not in widget.render("full_name", None, {"id": "id_full_name"})
    # Non-string values are stringified instead of crashing. A value that
    # holds no placeable part ("123") has no rows to list either.
    rendered = widget.render("full_name", 123, {"id": "id_full_name"})
    assert 'value="123"' in rendered
    assert "rtl-admin-name-parts" not in rendered
    with_parts = widget.render("full_name", "محمد 123", {"id": "id_full_name"})
    assert "rtl-admin-name-parts" in with_parts


def test_widget_media_ships_the_parts_stylesheet():
    css = str(ArabicNameWidget().media)
    assert "django_rtl_admin/css/name-parts.css" in css


# -- the model field --------------------------------------------------------


@pytest.mark.django_db
def test_field_stores_the_original_and_exposes_parts():
    resident = Resident.objects.create(full_name="محمد بن علي بن أحمد الشمري", city="الرياض")
    assert resident.full_name == "محمد بن علي بن أحمد الشمري"
    parts = resident.full_name_parts
    assert isinstance(parts, ArabicName)
    assert (parts.given, parts.father, parts.grandfather, parts.family) == (
        "محمد",
        "علي",
        "أحمد",
        "الشمري",
    )
    assert resident.full_name_parts == parts  # recomputed, still equal

    empty = Resident(full_name=None)
    assert empty.full_name_parts == ArabicName()


def test_field_is_a_charfield_with_the_parts_widget():
    field = Resident._meta.get_field("full_name")
    assert isinstance(field, ArabicNameField)
    assert isinstance(field, type(Resident._meta.get_field("city")))
    assert field.max_length == 200
    assert isinstance(field.formfield().widget, ArabicNameWidget)
    # The class attribute is the read-only descriptor itself.
    assert Resident.full_name_parts.field_name == "full_name"  # type: ignore[attr-defined]


def test_field_takes_over_the_admin_text_widget_and_keeps_its_styling():
    from django import forms
    from django.contrib.admin.widgets import AdminTextInputWidget

    field = Resident._meta.get_field("full_name")
    # The admin hands every text field its own input; the parts block is the
    # point of this field, so the widget takes over with the same styling.
    formfield = field.formfield(widget=AdminTextInputWidget)
    assert isinstance(formfield.widget, ArabicNameWidget)
    assert formfield.widget.attrs.get("class") == "vTextField"
    # A widget that is not a text input stays as the caller asked for it.
    assert isinstance(field.formfield(widget=forms.Textarea).widget, forms.Textarea)
    rendered = formfield.widget.render("full_name", "محمد بن علي الشمري", {"id": "id_full_name"})
    assert 'class="vTextField"' in rendered
    assert 'id="id_full_name_parts"' in rendered
    assert "rtl-admin-name-parts" in rendered


# -- the admin mixin --------------------------------------------------------


def _staff_request(path: str = "/"):
    request = RequestFactory().get(path)
    from django.contrib.auth import get_user_model

    request.user = get_user_model()(username="staff", is_staff=True, is_superuser=True)
    return request


def test_registered_admin_passes_its_own_checks():
    model_admin = names_urls.site._registry[Resident]
    assert model_admin.check() == []
    assert check_arabic_name_admin(model_admin) == []


@pytest.mark.django_db
def test_mixin_attaches_a_real_short_column_method():
    assert hasattr(names_urls.ResidentAdmin, "full_name_short")
    assert callable(names_urls.ResidentAdmin.full_name_short)

    request = _staff_request()
    model_admin = names_urls.site._registry[Resident]
    entries = list(model_admin.get_list_display(request))
    assert entries[:2] == ["full_name", "city"]
    column = entries[2]
    assert column.__name__ == "full_name_short"
    assert column.admin_order_field == "full_name"
    with override("en"):
        assert str(column.short_description) == "full_name (short)"
    with override("ar"):
        assert str(column.short_description) == "full_name (مختصر)"

    resident = Resident.objects.create(full_name="محمد بن علي بن أحمد الشمري")
    assert column(resident) == "محمد الشمري"
    # The class-attached method is the same column, callable as a real method.
    assert model_admin.full_name_short(resident) == "محمد الشمري"  # type: ignore[attr-defined]
    assert resident.full_name == "محمد بن علي بن أحمد الشمري"


def test_mixin_keeps_an_explicit_short_column_in_list_display():
    class ExplicitAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
        list_display = ("full_name", "full_name_short")
        arabic_name_fields = ("full_name",)

    site = admin.AdminSite(name="names_explicit_site")
    site.register(Resident, ExplicitAdmin)
    model_admin = site._registry[Resident]
    assert model_admin.check() == []
    entries = list(model_admin.get_list_display(_staff_request()))
    assert entries == ["full_name", "full_name_short"]
    site.unregister(Resident)


@pytest.mark.django_db
def test_mixin_keeps_a_user_defined_short_column():
    class CustomAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
        arabic_name_fields = ("full_name",)

        def full_name_short(self, obj):
            return "CUSTOM"

    site = admin.AdminSite(name="names_custom_site")
    site.register(Resident, CustomAdmin)
    model_admin = site._registry[Resident]
    assert model_admin.check() == []
    request = _staff_request()
    entries = list(model_admin.get_list_display(request))
    assert "full_name_short" in entries
    resident = Resident.objects.create(full_name="محمد الشمري")
    assert model_admin.full_name_short(resident) == "CUSTOM"  # type: ignore[attr-defined]
    site.unregister(Resident)


def test_malformed_name_fields_are_ignored_by_the_mixin():
    class BadAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
        arabic_name_fields = "full_name"  # a bare string, not a sequence

    site = admin.AdminSite(name="names_bad_site")
    site.register(Resident, BadAdmin)
    model_admin = site._registry[Resident]
    request = _staff_request()
    assert list(model_admin.get_list_display(request)) == ["__str__"]
    assert model_admin.get_search_fields(request) == ()
    assert model_admin._arabic_name_field_names() == ()  # type: ignore[attr-defined]
    site.unregister(Resident)


def test_search_fields_merge_the_name_once_without_mutating_the_admin():
    model_admin = names_urls.site._registry[Resident]
    request = _staff_request()
    before = model_admin.arabic_search_fields
    first = model_admin.get_search_fields(request)
    second = model_admin.get_search_fields(request)
    assert first == second
    assert first == ("city", "full_name__rtl_admin_arabic_contains")
    # The merged tuple is built per request on a copy: the admin's own
    # attribute never changes, so nothing leaks between requests.
    assert model_admin.arabic_search_fields == before
    assert "arabic_search_fields" not in vars(model_admin)


def test_get_search_fields_honours_an_explicit_arabic_search_fields():
    class ExplicitSearchAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
        arabic_name_fields = ("full_name",)
        arabic_search_fields = ("city",)
        search_fields = ("city",)

    site = admin.AdminSite(name="names_search_site")
    site.register(Resident, ExplicitSearchAdmin)
    model_admin = site._registry[Resident]
    request = _staff_request()
    assert model_admin.get_search_fields(request) == (
        "city__rtl_admin_arabic_contains",
        "full_name__rtl_admin_arabic_contains",
    )
    assert model_admin.arabic_search_fields == ("city",)
    assert "arabic_search_fields" not in vars(model_admin)
    site.unregister(Resident)


@pytest.mark.django_db
@pytest.mark.urls("tests.testapp.names_urls")
def test_changelist_search_folds_arabic_and_shows_the_short_column(admin_client):
    Resident.objects.create(full_name="محمد بن علي الشمري", city="الرياض")
    Resident.objects.create(full_name="مأمون العراقي", city="القاهرة")
    changelist = reverse("names_admin:testapp_resident_changelist")

    response = admin_client.get(changelist, {"q": "شَمْرِي"})
    assert response.status_code == 200
    content = response.content.decode()
    assert "محمد بن علي الشمري" in content
    assert "محمد الشمري" in content  # the short-style column
    assert "column-full_name_short" in content
    assert "Full_name (short)" in content  # capfirst of the translated header
    assert "مأمون العراقي" not in content

    # Hamza folds away on either side of the search.
    response = admin_client.get(changelist, {"q": "مامون"})
    assert "مأمون العراقي" in response.content.decode()

    # The stock lookup still searches the plain city field.
    response = admin_client.get(changelist, {"q": "الرياض"})
    content = response.content.decode()
    assert "محمد بن علي الشمري" in content
    assert "مأمون العراقي" not in content


# -- rtl_admin.E014 ---------------------------------------------------------


def _make_name_admin(**options):
    cls = type("ResidentNameAdmin", (ArabicNameAdminMixin, admin.ModelAdmin), dict(options))
    return cls(Resident, admin.AdminSite(name="names_check_site"))


def test_check_accepts_text_fields_and_admins_without_the_mixin():
    assert check_arabic_name_admin(_make_name_admin(arabic_name_fields=("full_name",))) == []
    assert check_arabic_name_admin(_make_name_admin(arabic_name_fields=("city", "full_name"))) == []
    # No arabic_name_fields attribute at all is fine.
    assert check_arabic_name_admin(admin.ModelAdmin(Resident, admin.site)) == []


@pytest.mark.parametrize(
    ("options", "message_part"),
    [
        ({"arabic_name_fields": "full_name"}, "must be a sequence of field names"),
        ({"arabic_name_fields": ("missing",)}, "names a missing field"),
        ({"arabic_name_fields": (123,)}, "names a missing field"),
        ({"arabic_name_fields": ("id",)}, "is not a text field"),
        ({"arabic_name_fields": ("full_name", "id")}, "is not a text field"),
    ],
)
def test_check_reports_e014(options, message_part):
    issues = check_arabic_name_admin(_make_name_admin(**options))
    assert issues
    assert all(isinstance(issue, Error) and issue.id == "rtl_admin.E014" for issue in issues)
    assert any(message_part in issue.msg for issue in issues)
    assert all("arabic_name_fields" in issue.msg for issue in issues)


def test_check_reports_every_bad_entry_together():
    issues = check_arabic_name_admin(
        _make_name_admin(arabic_name_fields=("missing", "id", "full_name"))
    )
    assert len(issues) == 2


def test_e014_messages_stay_english():
    # E014 follows the E012/E013 precedent: check messages are not translated.
    issues = check_arabic_name_admin(_make_name_admin(arabic_name_fields="full_name"))
    english = issues[0].msg
    with override("ar"):
        translated = check_arabic_name_admin(_make_name_admin(arabic_name_fields="full_name"))
    assert translated[0].msg == english
    assert english == "arabic_name_fields must be a sequence of field names."


@isolate_apps("tests.testapp")
def test_check_is_registered_and_runs_for_site_admins():
    class BadResidentAdmin(ArabicNameAdminMixin, admin.ModelAdmin):
        arabic_name_fields = ("nope",)

    site = admin.AdminSite(name="bad_names_test_site")
    site.register(Resident, BadResidentAdmin)
    try:
        issues = [issue for issue in run_checks() if issue.id == "rtl_admin.E014"]
        assert issues
        assert any("nope" in issue.msg for issue in issues)
        assert any("testapp.Resident" in issue.msg for issue in issues)
    finally:
        site.unregister(Resident)


# -- documentation -----------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]


def _python_blocks(text):
    return re.findall(r"```python\n(.*?)```", text, flags=re.S)


@pytest.mark.parametrize("page", ["docs/names.md", "docs/names.ar.md"])
def test_the_documented_names_examples_hold(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    blocks = _python_blocks(text)
    assert len(blocks) == 5
    for block in blocks:
        if "models.Model" in block:
            compile(block, page, "exec")  # a model needs an app to register itself in
            continue
        exec(compile(block, page, "exec"), {"__name__": page})


@pytest.mark.parametrize("page", ["docs/api.md", "docs/api.ar.md"])
def test_the_documented_api_section_holds(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    section = text.split("{ #arabic-personal-names }", 1)[1].split("\n## ", 1)[0]
    blocks = _python_blocks(section)
    assert blocks
    for block in blocks:
        exec(compile(block, page, "exec"), {"__name__": page})


@pytest.mark.parametrize(
    ("page", "marker"),
    [
        ("README.md", "### Parse a full Arabic name into its parts"),
        ("README.ar.md", "## تحليل الاسم العربي الكامل إلى أجزاءه"),
    ],
)
def test_the_documented_readme_example_holds(page, marker):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    assert marker in text
    section = text.split(marker, 1)[1].split("\n### ", 1)[0].split("\n## ", 1)[0]
    blocks = _python_blocks(section)
    assert blocks
    for block in blocks:
        exec(compile(block, page, "exec"), {"__name__": page})


@pytest.mark.parametrize("name", ["README.md", "README.ar.md", "CHANGELOG.md"])
def test_the_feature_is_announced(name):
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    for word in ("split_arabic_name", "ArabicNameField", "ArabicNameAdminMixin", "E014"):
        assert word in text
    if name != "CHANGELOG.md":
        assert "django-rtl-admin" in text
        assert "/names/" in text


def test_the_guide_exists_in_both_languages():
    for name in ("docs/names.md", "docs/names.ar.md"):
        assert (REPO_ROOT / name).is_file()


def test_the_system_checks_page_documents_e014():
    for name in ("docs/system-checks.md", "docs/system-checks.ar.md"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        assert "rtl_admin.E014" in text
        assert "#rtl_admine014-invalid-arabic_name_fields" in text
        assert "arabic_name_fields must be a sequence of field names." in text
