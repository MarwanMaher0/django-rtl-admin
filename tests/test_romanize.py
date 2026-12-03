"""Tests for Arabic personal name romanization, filter, admin mixin, and check."""

from __future__ import annotations

import unicodedata

import pytest
from django.apps import apps
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.checks import Error, run_checks
from django.template import Context, Template
from django.test import RequestFactory, override_settings

import django_rtl_admin
from django_rtl_admin import BidiSafeAdminMixin, RomanizedNameMixin, checks, romanize_arabic
from django_rtl_admin.romanize import ICAO_TABLE, check_romanized_admin
from tests.testapp.models import Book, Category, Thing

# ---------------------------------------------------------------------------
# Full ICAO Doc 9303 Part 3 (8th ed., § B.5.4) table, letter by letter
# ---------------------------------------------------------------------------

ICAO_LETTER_CASES = [
    ("\u0621", "XE"),  # ء hamza
    ("\u0622", "XAA"),  # آ alef with madda above
    ("\u0623", "XAE"),  # أ alef with hamza above
    ("\u0624", "U"),  # ؤ waw with hamza above
    ("\u0625", "I"),  # إ alef with hamza below
    ("\u0626", "XI"),  # ئ yeh with hamza above
    ("\u0627", "A"),  # ا alef
    ("\u0628", "B"),  # ب beh
    ("\u0629", "XAH"),  # ة teh marbuta (word-final)
    ("\u062a", "T"),  # ت teh
    ("\u062b", "XTH"),  # ث theh
    ("\u062c", "J"),  # ج jeem
    ("\u062d", "XH"),  # ح hah
    ("\u062e", "XKH"),  # خ khah
    ("\u062f", "D"),  # د dal
    ("\u0630", "XDH"),  # ذ thal
    ("\u0631", "R"),  # ر reh
    ("\u0632", "Z"),  # ز zain
    ("\u0633", "S"),  # س seen
    ("\u0634", "XSH"),  # ش sheen
    ("\u0635", "XSS"),  # ص sad
    ("\u0636", "XDZ"),  # ض dad
    ("\u0637", "XTT"),  # ط tah
    ("\u0638", "XZZ"),  # ظ zah
    ("\u0639", "E"),  # ع ain
    ("\u063a", "G"),  # غ ghain
    ("\u0640", ""),  # ـ tatweel (not encoded)
    ("\u0641", "F"),  # ف feh
    ("\u0642", "Q"),  # ق qaf
    ("\u0643", "K"),  # ك kaf
    ("\u0644", "L"),  # ل lam
    ("\u0645", "M"),  # م meem
    ("\u0646", "N"),  # ن noon
    ("\u0647", "H"),  # ه heh
    ("\u0648", "W"),  # و waw
    ("\u0649", "XAY"),  # ى alef maksura
    ("\u064a", "Y"),  # ي yeh
    ("\u064b", ""),  # ً fathatan
    ("\u064c", ""),  # ٌ dammatan
    ("\u064d", ""),  # ٍ kasratan
    ("\u064e", ""),  # َ fatha
    ("\u064f", ""),  # ُ damma
    ("\u0650", ""),  # ِ kasra
    ("\u0652", ""),  # ْ sukun
    ("\u0670", ""),  # ٰ superscript alef
    ("\u0671", "XXA"),  # ٱ alef wasla
    ("\u06a4", "V"),  # ڤ veh
    ("\u06a5", "XF"),  # ڥ feh with three dots below
]


@pytest.mark.parametrize(("char", "expected"), ICAO_LETTER_CASES)
def test_icao_table_letter_by_letter(char, expected):
    assert romanize_arabic(char, scheme="icao") == expected
    assert romanize_arabic(char) == expected


def test_icao_table_completeness():
    # Every fixed code point in ICAO_TABLE matches romanize_arabic().
    for char, expected in ICAO_TABLE.items():
        assert romanize_arabic(char, scheme="icao") == expected


def test_icao_teh_marbuta_final_and_non_final():
    assert romanize_arabic("فاطمة", scheme="icao") == "FAXTTMXAH"
    assert romanize_arabic("فَاطِمَةٌ", scheme="icao") == "FAXTTMXAH"
    assert romanize_arabic("فاطمة-الزهراء", scheme="icao") == "FAXTTMXAH-ALZHRAXE"
    assert romanize_arabic("فاطمةالزهراء", scheme="icao") == "FAXTTMXTAALZHRAXE"
    assert romanize_arabic("مدرسةالعلوم", scheme="icao") == "MDRSXTAALELWM"


def test_icao_shadda_doubling_and_combining_order():
    # Standard single-letter and multi-letter escape doubling from Doc 9303.
    assert romanize_arabic("عبّاس", scheme="icao") == "EBBAS"
    assert romanize_arabic("فضّة", scheme="icao") == "FXDZXDZXAH"
    assert romanize_arabic("فوزيّ", scheme="icao") == "FWZYY"
    # Both typing orders: shadda before fatha and fatha before shadda (NFC).
    shadda_first = "مُحَم\u0651\u064eد"
    fatha_first = "مُحَم\u064e\u0651د"
    assert romanize_arabic(shadda_first, scheme="icao") == "MXHMMD"
    assert romanize_arabic(fatha_first, scheme="icao") == "MXHMMD"
    # Special case of اللّه: avoid tripling L.
    assert romanize_arabic("اللّه", scheme="icao") == "ALLH"
    assert romanize_arabic("اللَّيْث", scheme="icao") == "ALLYXTH"
    # Stray leading shadda is ignored safely.
    assert romanize_arabic("\u0651محمد", scheme="icao") == "MXHMD"
    assert romanize_arabic("\u0651", scheme="icao") == ""


# ---------------------------------------------------------------------------
# 75 real Arabic personal names and phrases — both schemes hand-checked
# ---------------------------------------------------------------------------

REAL_ARABIC_NAMES = [
    # Core given names & vocalization
    ("محمد", "MXHMD", "Mhmd"),
    ("مُحَمَّد", "MXHMMD", "Muhammad"),
    ("أحمد", "XAEXHMD", "Ahmd"),
    ("أَحْمَد", "XAEXHMD", "Ahmad"),
    ("إبراهيم", "IBRAHYM", "Ibrahim"),
    ("إسماعيل", "ISMAEYL", "Ismaail"),
    # Alef madda & hamza forms (أ إ آ ؤ ئ ء)
    ("آدم", "XAADM", "Adm"),
    ("آمنة", "XAAMNXAH", "Amna"),
    ("آية", "XAAYXAH", "Aya"),
    ("فؤاد", "FUAD", "Fu'ad"),
    ("لؤي", "LUY", "Lu'i"),
    ("رؤى", "RUXAY", "Ru'a"),
    ("مؤمن", "MUMN", "Mu'mn"),
    ("عائشة", "EAXIXSHXAH", "Aa'isha"),
    ("وائل", "WAXIL", "Wa'il"),
    ("سائد", "SAXID", "Sa'id"),
    ("فائزة", "FAXIZXAH", "Fa'iza"),
    ("أسماء", "XAESMAXE", "Asma"),
    ("علاء", "ELAXE", "Ala"),
    ("بهاء", "BHAXE", "Bha"),
    ("شيماء", "XSHYMAXE", "Shima"),
    # Final teh marbuta (ة)
    ("فاطمة", "FAXTTMXAH", "Fatma"),
    ("خديجة", "XKHDYJXAH", "Khdija"),
    ("سارة", "SARXAH", "Sara"),
    ("حبيبة", "XHBYBXAH", "Hbiba"),
    ("نادية", "NADYXAH", "Nadya"),
    ("مروة", "MRWXAH", "Mrwa"),
    ("راوية", "RAWYXAH", "Rawya"),
    # Alef maqsura (ى)
    ("مصطفى", "MXSSXTTFXAY", "Mstfa"),
    ("موسى", "MWSXAY", "Musa"),
    ("عيسى", "EYSXAY", "Aisa"),
    ("سلمى", "SLMXAY", "Slma"),
    ("ليلى", "LYLXAY", "Lila"),
    ("يحيى", "YXHYXAY", "Yhya"),
    ("أروى", "XAERWXAY", "Arwa"),
    ("سلوى", "SLWXAY", "Slwa"),
    # Shadda doubling
    ("عبّاس", "EBBAS", "Abbas"),
    ("عمّار", "EMMAR", "Ammar"),
    ("فضّة", "FXDZXDZXAH", "Fdda"),
    ("فوزيّ", "FWZYY", "Fuzyy"),
    ("بشّار", "BXSHXSHAR", "Bshshar"),
    ("ريّان", "RYYAN", "Ryyan"),
    ("فوّاز", "FWWAZ", "Fwwaz"),
    ("أيّوب", "XAEYYWB", "Ayyub"),
    # Abd al- compounds (Allah, sun letters, moon letters)
    ("عبد الله", "EBD ALLH", "Abd Allah"),
    ("عبد اللّه", "EBD ALLH", "Abd Allah"),
    ("عبد الرحمن", "EBD ALRXHMN", "Abd ar-Rhmn"),
    ("عَبْدُ الرَّحْمَن", "EBD ALRRXHMN", "Abdu ar-Rahman"),
    ("عبد العزيز", "EBD ALEZYZ", "Abd al-Aziz"),
    ("عبد الكريم", "EBD ALKRYM", "Abd al-Krim"),
    ("عبد السلام", "EBD ALSLAM", "Abd as-Slam"),
    ("عبد اللطيف", "EBD ALLXTTYF", "Abd al-Ltif"),
    ("عبد الصمد", "EBD ALXSSMD", "Abd as-Smd"),
    ("عبد الظاهر", "EBD ALXZZAHR", "Abd az-Zahr"),
    ("عبد الوهاب", "EBD ALWHAB", "Abd al-Whab"),
    ("عبد النور", "EBD ALNWR", "Abd an-Nur"),
    # All 14 sun letters (ت ث د ذ ر ز س ش ص ض ط ظ ل ن) at line start & mid-name
    ("التونسي", "ALTWNSY", "At-Tunsi"),
    ("الثقفي", "ALXTHQFY", "Ath-Thqfi"),
    ("الذهبي", "ALXDHHBY", "Adh-Dhhbi"),
    ("الرازي", "ALRAZY", "Ar-Razi"),
    ("الزهراني", "ALZHRANY", "Az-Zhrani"),
    ("الشافعي", "ALXSHAFEY", "Ash-Shafai"),
    ("الشَّمَّاع", "ALXSHXSHMMAE", "Ash-Shammaa"),
    ("الضبي", "ALXDZBY", "Ad-Dbi"),
    ("الطبري", "ALXTTBRY", "At-Tbri"),
    # Multi-word full names, patronymics, kunyas, and phrases
    ("صلاح الدين الأيوبي", "XSSLAXH ALDYN ALXAEYWBY", "Slah ad-Din al-Ayubi"),
    ("نور الدين محمود", "NWR ALDYN MXHMWD", "Nur ad-Din Mhmud"),
    ("فاطمة الزهراء", "FAXTTMXAH ALZHRAXE", "Fatma az-Zhra"),
    ("خالد بن الوليد", "XKHALD BN ALWLYD", "Khald Bn al-Wlid"),
    ("طارق بن زياد", "XTTARQ BN ZYAD", "Tarq Bn Zyad"),
    ("أبو بكر الصديق", "XAEBW BKR ALXSSDYQ", "Abu Bkr as-Sdiq"),
    ("يوسف القرضاوي", "YWSF ALQRXDZAWY", "Yusf al-Qrdawi"),
    ("عمر بن الخطاب", "EMR BN ALXKHXTTAB", "Amr Bn al-Khtab"),
    ("مـحـمـد الغزالي", "MXHMD ALGZALY", "Mhmd al-Ghzali"),
    ("شُكْرًا جَزِيلًا", "XSHKRA JZYLA", "Shukra Jazila"),
]


def test_at_least_sixty_real_arabic_names():
    assert len(REAL_ARABIC_NAMES) >= 60


@pytest.mark.parametrize(("arabic", "expected_icao", "expected_simple"), REAL_ARABIC_NAMES)
def test_real_arabic_names_both_schemes(arabic, expected_icao, expected_simple):
    icao_out = romanize_arabic(arabic, scheme="icao")
    simple_out = romanize_arabic(arabic, scheme="simple")
    assert icao_out == expected_icao
    assert simple_out == expected_simple
    # ICAO pure Arabic output uses only uppercase ASCII A-Z and spaces.
    assert all(ch == " " or ("A" <= ch <= "Z") for ch in icao_out)
    # Simple pure Arabic output is plain ASCII letters, spaces, hyphens, and medial apostrophes.
    assert all(ch in " -'" or ("A" <= ch <= "Z") or ("a" <= ch <= "z") for ch in simple_out)


# ---------------------------------------------------------------------------
# Arabic presentation forms (U+FB50–U+FDFF and U+FE70–U+FEFC)
# ---------------------------------------------------------------------------

PRESENTATION_FORM_CASES = [
    ("\ufdf2", "ALLH", "Allah"),  # ﷲ Allah ligature
    ("\ufee3\ufea4\ufee4\ufeaa", "MXHMD", "Mhmd"),  # ﻣﺤﻤﺪ shaped Muhammad
    ("\ufed3\ufe8e\ufec3\ufee4\ufe94", "FAXTTMXAH", "Fatma"),  # ﻓﺎﻃﻤﺔ shaped Fatima
    ("\ufef5", "LXAA", "La"),  # ﻵ lam-alef with madda isolated
    ("\ufef6", "LXAA", "La"),  # ﻶ lam-alef with madda final
    ("\ufef7", "LXAE", "La"),  # ﻷ lam-alef with hamza above isolated
    ("\ufef8", "LXAE", "La"),  # ﻸ lam-alef with hamza above final
    ("\ufef9", "LI", "Li"),  # ﻹ lam-alef with hamza below isolated
    ("\ufefa", "LI", "Li"),  # ﻺ lam-alef with hamza below final
    ("\ufefb", "LA", "La"),  # ﻻ lam-alef isolated
    ("\ufefc", "LA", "La"),  # ﻼ lam-alef final
    ("\ufe91\ufefc\ufedd", "BLAL", "Blal"),  # ﺑﻼﻝ shaped Bilal using U+FEFC
    ("\ufecb\ufe92\ufeaa \ufdf2", "EBD ALLH", "Abd Allah"),  # ﻋﺒﺪ ﷲ shaped Abd Allah
]


@pytest.mark.parametrize(("text", "expected_icao", "expected_simple"), PRESENTATION_FORM_CASES)
def test_arabic_presentation_forms_folded_before_transliteration(
    text, expected_icao, expected_simple
):
    assert romanize_arabic(text, scheme="icao") == expected_icao
    assert romanize_arabic(text, scheme="simple") == expected_simple


def test_presentation_form_folding_does_not_nfkc_non_arabic_text():
    # Non-Arabic NFKC compatibility characters must remain untouched.
    sample = "x\u00b2 \u00bd \u2122 \ufb01 \uff21 \ufdf2"
    assert romanize_arabic(sample, scheme="icao") == "x\u00b2 \u00bd \u2122 \ufb01 \uff21 ALLH"
    assert romanize_arabic(sample, scheme="simple") == "x\u00b2 \u00bd \u2122 \ufb01 \uff21 Allah"


# ---------------------------------------------------------------------------
# Written short vowels (fatha, damma, kasra) & medial hamza in "simple"
# ---------------------------------------------------------------------------

SIMPLE_VOWEL_AND_HAMZA_CASES = [
    ("مُحَمَّد", "MXHMMD", "Muhammad"),
    ("مُحَم\u064e\u0651د", "MXHMMD", "Muhammad"),  # fatha before shadda
    ("عُمَر", "EMR", "Umar"),
    ("حَسَن", "XHSN", "Hasan"),
    ("حُسَيْن", "XHSYN", "Husain"),
    ("فَاطِمَة", "FAXTTMXAH", "Fatima"),
    ("خَالِد", "XKHALD", "Khalid"),
    ("سَعِيد", "SEYD", "Said"),
    ("طَارِق", "XTTARQ", "Tariq"),
    ("زَيْنَب", "ZYNB", "Zainab"),
    ("مَرْيَم", "MRYM", "Maryam"),
    ("يُوسُف", "YWSF", "Yusuf"),
    ("إِبْرَاهِيم", "IBRAHYM", "Ibrahim"),
    ("عُثْمَان", "EXTHMAN", "Uthman"),
    ("أُسَامَة", "XAESAMXAH", "Usama"),
    ("رُقَيَّة", "RQYYXAH", "Ruqayya"),
    ("عَائِشَة", "EAXIXSHXAH", "A'isha"),
    ("فُؤَاد", "FUAD", "Fu'ad"),
    ("مَأْمُون", "MXAEMWN", "Ma'mun"),
    ("مَسْؤُول", "MSUWL", "Mas'ul"),
    ("بِئْر", "BXIR", "Bi'r"),
    ("لُؤَيّ", "LUYY", "Lu'ayy"),
    ("بَرَاءَة", "BRAXEXAH", "Bara'a"),
    ("قِرَاءَة", "QRAXEXAH", "Qira'a"),
    ("إِسْرَاء", "ISRAXE", "Isra"),
    ("أَسْمَاء", "XAESMAXE", "Asma"),
    ("شَيْء", "XSHYXE", "Shai"),
    ("مَآثِر", "MXAAXTHR", "Mathir"),
    ("لَآلِئ", "LXAALXI", "Lali"),
    ("بِإِذْن", "BIXDHN", "Bi'idhn"),
    ("لُؤْلُؤ", "LULU", "Lu'lu"),
    ("فَعَّلَ", "FEEL", "Faaala"),
    ("الْأَمِين", "ALXAEMYN", "Al-Amin"),
]


@pytest.mark.parametrize(
    ("arabic", "expected_icao", "expected_simple"), SIMPLE_VOWEL_AND_HAMZA_CASES
)
def test_simple_written_short_vowels_and_medial_hamza(arabic, expected_icao, expected_simple):
    assert romanize_arabic(arabic, scheme="simple") == expected_simple
    # ICAO continues to omit short vowels and never emits apostrophes.
    assert romanize_arabic(arabic, scheme="icao") == expected_icao
    assert "'" not in romanize_arabic(arabic, scheme="icao")


def test_simple_no_guess_rule_when_short_vowels_omitted():
    # Without written harakat, "simple" does not invent short vowels.
    assert romanize_arabic("محمد", scheme="simple") == "Mhmd"
    assert romanize_arabic("عمر", scheme="simple") == "Amr"
    assert romanize_arabic("حسن", scheme="simple") == "Hsn"
    assert romanize_arabic("خالد", scheme="simple") == "Khald"
    assert romanize_arabic("فاطمة", scheme="simple") == "Fatma"
    assert romanize_arabic("سعيد", scheme="simple") == "Said"
    # Initial and final hamza never emit a leading or trailing apostrophe.
    for word in ("أحمد", "إبراهيم", "أسماء", "علاء", "إسراء", "شيء", "بدء", "ماء"):
        out = romanize_arabic(word, scheme="simple")
        assert not out.startswith("'")
        assert not out.endswith("'")


# ---------------------------------------------------------------------------
# Edge cases: mixed text, digits, Unicode normalization, empty, None, errors
# ---------------------------------------------------------------------------


def test_mixed_arabic_and_latin_text():
    assert romanize_arabic("Dr. محمد Ali", scheme="icao") == "Dr. MXHMD Ali"
    assert romanize_arabic("Dr. محمد Ali", scheme="simple") == "Dr. Mhmd Ali"
    assert romanize_arabic("ID-42: أحمد (مصر)", scheme="icao") == "ID-42: XAEXHMD (MXSSR)"
    assert romanize_arabic("ID-42: أحمد (مصر)", scheme="simple") == "ID-42: Ahmd (Msr)"
    assert romanize_arabic("John Smith", scheme="icao") == "John Smith"
    assert romanize_arabic("John Smith", scheme="simple") == "John Smith"
    assert romanize_arabic("Ελληνικά / 日本語 🎉", scheme="icao") == "Ελληνικά / 日本語 🎉"
    assert romanize_arabic("Ελληνικά / 日本語 🎉", scheme="simple") == "Ελληνικά / 日本語 🎉"


def test_digits_ascii_arabic_indic_and_persian():
    assert romanize_arabic("٠١٢٣٤٥٦٧٨٩", scheme="icao") == "0123456789"
    assert romanize_arabic("٠١٢٣٤٥٦٧٨٩", scheme="simple") == "0123456789"
    assert romanize_arabic("۰۱۲۳۴۵۶۷۸۹", scheme="icao") == "0123456789"
    assert romanize_arabic("۰۱۲۳۴۵۶۷۸۹", scheme="simple") == "0123456789"
    assert romanize_arabic("شارع ١٥ مايو ٢٠٢٦", scheme="icao") == "XSHARE 15 MAYW 2026"
    assert romanize_arabic("شارع ١٥ مايو ٢٠٢٦", scheme="simple") == "Shara 15 Mayu 2026"
    assert romanize_arabic("فاطمة١٢٣", scheme="icao") == "FAXTTMXAH123"
    assert romanize_arabic("فاطمة١٢٣", scheme="simple") == "Fatma123"


def test_empty_none_whitespace_and_diacritic_only():
    for scheme in ("icao", "simple"):
        assert romanize_arabic("", scheme=scheme) == ""
        assert romanize_arabic(None, scheme=scheme) == ""
        assert romanize_arabic("   ", scheme=scheme) == "   "
        assert romanize_arabic("ـَُِ", scheme=scheme) == ""


def test_nfd_decomposed_hamza_and_madda():
    nfd_ahmad = unicodedata.normalize("NFD", "أحمد")
    nfd_adam = unicodedata.normalize("NFD", "آدم")
    nfd_fuad = unicodedata.normalize("NFD", "فؤاد")
    nfd_wail = unicodedata.normalize("NFD", "وائل")
    assert romanize_arabic(nfd_ahmad, scheme="icao") == "XAEXHMD"
    assert romanize_arabic(nfd_adam, scheme="icao") == "XAADM"
    assert romanize_arabic(nfd_fuad, scheme="icao") == "FUAD"
    assert romanize_arabic(nfd_wail, scheme="icao") == "WAXIL"
    assert romanize_arabic(nfd_ahmad, scheme="simple") == "Ahmd"


def test_simple_multiline_and_short_al_and_non_final_teh_marbuta():
    assert romanize_arabic("الرازي\nالشافعي", scheme="simple") == "Ar-Razi\nAsh-Shafai"
    assert romanize_arabic("الرازي\r\nDr. الشافعي", scheme="simple") == "Ar-Razi\r\nDr. ash-Shafai"
    assert romanize_arabic("ال", scheme="simple") == "Al"
    assert romanize_arabic("ٱلرحمن", scheme="simple") == "Ar-Rhmn"
    assert romanize_arabic("ٱلله", scheme="simple") == "Allah"
    assert romanize_arabic("فاطمةالزهراء", scheme="simple") == "Fatmtalzhra"
    assert romanize_arabic("اللَّيْث", scheme="simple") == "Al-Laith"
    assert romanize_arabic("ء", scheme="simple") == ""
    assert romanize_arabic("عللّه", scheme="simple") == "Allh"


def test_punctuation_whitespace_tatweel_and_foreign_letters():
    assert romanize_arabic("الـشمس", scheme="icao") == "ALXSHMS"
    assert romanize_arabic("الـشمس", scheme="simple") == "Ash-Shms"
    assert romanize_arabic("ڤيينا", scheme="icao") == "VYYNA"
    assert romanize_arabic("ڤيينا", scheme="simple") == "Viina"
    assert romanize_arabic("ڥاريس", scheme="icao") == "XFARYS"
    assert romanize_arabic("ڥاريس", scheme="simple") == "Faris"
    assert (
        romanize_arabic("أحمد،  فاطمة\t(القاهرة)", scheme="icao")
        == "XAEXHMD،  FAXTTMXAH\t(ALQAHRXAH)"
    )
    assert romanize_arabic("أحمد،  فاطمة\t(القاهرة)", scheme="simple") == "Ahmd،  Fatma\t(al-Qahra)"
    assert romanize_arabic("(الرازي)", scheme="simple") == "(Ar-Razi)"
    assert romanize_arabic("أحمد - الشافعي", scheme="simple") == "Ahmd - ash-Shafai"


def test_simple_contextual_waw_yeh_and_ain_with_vowels():
    # Waw/yeh act as consonants when initial, geminated, or carrying a written short vowel.
    assert romanize_arabic("وَلِيد", scheme="simple") == "Walid"
    assert romanize_arabic("يَاسِر", scheme="simple") == "Yasir"
    assert romanize_arabic("قَوِيّ", scheme="simple") == "Qawiyy"
    assert romanize_arabic("حَيَاة", scheme="simple") == "Hayaa"
    assert romanize_arabic("عَادِل", scheme="simple") == "Adil"
    assert romanize_arabic("عُبَيْد", scheme="simple") == "Ubaid"
    assert romanize_arabic("عِيسَى", scheme="simple") == "Isa"
    assert romanize_arabic("عّام", scheme="simple") == "Aaam"


def test_invalid_scheme_raises_value_error():
    with pytest.raises(ValueError, match="Unknown romanization scheme"):
        romanize_arabic("أحمد", scheme="unknown")  # type: ignore[arg-type]


def test_public_exports():
    assert "romanize_arabic" in django_rtl_admin.__all__
    assert "RomanizedNameMixin" in django_rtl_admin.__all__
    assert "romanize_arabic" in dir(django_rtl_admin)
    assert "RomanizedNameMixin" in dir(django_rtl_admin)
    assert django_rtl_admin.romanize_arabic is romanize_arabic
    assert django_rtl_admin.RomanizedNameMixin is RomanizedNameMixin


# ---------------------------------------------------------------------------
# |romanize template filter
# ---------------------------------------------------------------------------


def _render(template_source: str, context: dict[str, object] | None = None) -> str:
    tpl = Template("{% load rtl_admin %}" + template_source)
    return tpl.render(Context(context or {}))


def test_romanize_template_filter():
    assert _render("{{ name|romanize }}", {"name": "أحمد"}) == "XAEXHMD"
    assert _render('{{ name|romanize:"icao" }}', {"name": "فاطمة"}) == "FAXTTMXAH"
    assert _render('{{ name|romanize:"simple" }}', {"name": "عبد الرحمن"}) == "Abd ar-Rhmn"
    assert _render('{{ name|romanize:"simple" }}', {"name": "مُحَمَّد"}) == "Muhammad"
    assert _render('{{ name|romanize:"simple" }}', {"name": "فُؤَاد"}) == "Fu&#x27;ad"
    assert _render("{{ name|romanize }}", {"name": "\ufdf2"}) == "ALLH"
    assert _render('{{ name|romanize:"simple" }}', {"name": "\ufdf2"}) == "Allah"
    assert _render('{{ name|romanize:"" }}', {"name": "محمد"}) == "MXHMD"
    assert _render("{{ name|romanize }}", {"name": None}) == ""
    assert _render("{{ name|romanize }}", {"name": ""}) == ""
    assert _render("{{ num|romanize }}", {"num": 123}) == "123"
    # Unknown scheme falls back to the original string unchanged.
    assert _render('{{ name|romanize:"bogus" }}', {"name": "أحمد"}) == "أحمد"
    # Auto-escaping remains active on filter output.
    assert _render("{{ val|romanize }}", {"val": "<b>أحمد</b>"}) == "&lt;b&gt;XAEXHMD&lt;/b&gt;"


# ---------------------------------------------------------------------------
# RomanizedNameMixin on ModelAdmin
# ---------------------------------------------------------------------------


def _staff_request(path: str = "/"):
    request = RequestFactory().get(path)
    user_model = get_user_model()
    request.user = user_model(username="staff", is_staff=True, is_superuser=True, is_active=True)
    return request


def test_romanized_name_mixin_has_no_dynamic_getattr():
    assert "__getattr__" not in RomanizedNameMixin.__dict__


@pytest.mark.django_db
def test_romanized_name_mixin_list_display_and_readonly():
    site = AdminSite(name="romanize_test_1")

    class ThingRomanizedAdmin(RomanizedNameMixin, admin.ModelAdmin):
        list_display = ("name", "name_ar")
        romanized_fields = ("name_ar",)

    # Real attribute is visible on the class itself for admin.E108 and IDEs.
    assert hasattr(ThingRomanizedAdmin, "name_ar_romanized")
    assert callable(ThingRomanizedAdmin.name_ar_romanized)

    site.register(Thing, ThingRomanizedAdmin)
    model_admin = site._registry[Thing]
    assert model_admin.check() == []
    request = _staff_request()

    list_display = list(model_admin.get_list_display(request))
    assert list_display[:2] == ["name", "name_ar"]
    column = list_display[2]
    assert callable(column)
    assert column.short_description == "name_ar (Latin)"
    assert column.admin_order_field == "name_ar"
    assert column.__name__ == "name_ar_romanized"

    # Readonly fields exposes the same real column function.
    readonly = model_admin.get_readonly_fields(request)
    assert readonly == (column,)

    # Unrelated attributes raise AttributeError cleanly.
    with pytest.raises(AttributeError):
        _ = model_admin.unknown_romanized
    with pytest.raises(AttributeError):
        _ = model_admin.not_a_real_attr

    thing = Thing.objects.create(name="Saladin", name_ar="صلاح الدين الأيوبي")
    assert column(thing) == "XSSLAXH ALDYN ALXAEYWBY"
    assert model_admin.name_ar_romanized(thing) == "XSSLAXH ALDYN ALXAEYWBY"

    empty_thing = Thing.objects.create(name="Empty", name_ar="")
    assert column(empty_thing) == ""

    # None attribute value returns "" safely.
    class _Stub:
        name_ar = None

    assert column(_Stub()) == ""
    assert model_admin.name_ar_romanized(_Stub()) == ""

    # Switching scheme takes effect on both the column callable and class method.
    model_admin.romanize_scheme = "simple"
    assert column(thing) == "Slah ad-Din al-Ayubi"
    assert model_admin.name_ar_romanized(thing) == "Slah ad-Din al-Ayubi"


@pytest.mark.django_db
def test_romanized_name_mixin_preserves_existing_custom_method():
    site = AdminSite(name="romanize_test_custom")

    class CustomMethodAdmin(RomanizedNameMixin, admin.ModelAdmin):
        list_display = ("name", "name_ar")
        romanized_fields = ("name_ar",)

        def name_ar_romanized(self, obj):
            return f"CUSTOM:{obj.name_ar}"

        name_ar_romanized.short_description = "Custom Latin"  # type: ignore[attr-defined]

    site.register(Thing, CustomMethodAdmin)
    model_admin = site._registry[Thing]
    assert model_admin.check() == []

    request = _staff_request()
    thing = Thing.objects.create(name="Custom", name_ar="محمد")
    assert model_admin.name_ar_romanized(thing) == "CUSTOM:محمد"
    assert list(model_admin.get_list_display(request)) == ["name", "name_ar", "name_ar_romanized"]
    assert model_admin.get_readonly_fields(request) == ("name_ar_romanized",)

    # Also verify rendering in changelist and change form uses the user's method.
    user_model = get_user_model()
    superuser = user_model.objects.create_superuser("cust_admin", "cust@example.com", "pass1234")
    rf = RequestFactory()
    list_req = rf.get("/admin/testapp/thing/")
    list_req.user = superuser
    list_resp = model_admin.changelist_view(list_req)
    list_resp.render()
    assert "CUSTOM:محمد" in list_resp.content.decode()

    change_req = rf.get(f"/admin/testapp/thing/{thing.pk}/change/")
    change_req.user = superuser
    change_resp = model_admin.changeform_view(change_req, object_id=str(thing.pk))
    change_resp.render()
    assert "CUSTOM:محمد" in change_resp.content.decode()


@pytest.mark.django_db
def test_romanized_name_mixin_explicit_list_display_passes_admin_e108():
    site = AdminSite(name="romanize_test_e108")

    class ExplicitListAdmin(RomanizedNameMixin, admin.ModelAdmin):
        list_display = ("name", "name_ar_romanized")
        readonly_fields = ("name_ar_romanized",)
        romanized_fields = ("name_ar",)
        romanize_scheme = "simple"

    site.register(Thing, ExplicitListAdmin)
    model_admin = site._registry[Thing]
    # Django's admin.E108 and admin.E035 checks pass because the attribute exists on the class.
    assert model_admin.check() == []
    thing = Thing.objects.create(name="Vowelled", name_ar="مُحَمَّد")
    assert model_admin.name_ar_romanized(thing) == "Muhammad"


@pytest.mark.django_db
def test_romanized_name_mixin_multiple_fields_and_views():
    site = AdminSite(name="romanize_test_multi")

    class MultiFieldAdmin(RomanizedNameMixin, admin.ModelAdmin):
        list_display = ("name", "name_ar", "note")
        romanized_fields = ("name_ar", "note")
        romanize_scheme = "simple"

    site.register(Thing, MultiFieldAdmin)
    model_admin = site._registry[Thing]
    assert model_admin.check() == []
    request = _staff_request()
    ld = list(model_admin.get_list_display(request))
    ro = model_admin.get_readonly_fields(request)
    assert len(ld) == 5
    assert [c.__name__ for c in ld[3:]] == ["name_ar_romanized", "note_romanized"]
    assert [c.__name__ for c in ro] == ["name_ar_romanized", "note_romanized"]

    thing = Thing.objects.create(name="Multi", name_ar="فُؤَاد", note="عُمَر")
    assert ld[3](thing) == "Fu'ad"
    assert ld[4](thing) == "Umar"


@pytest.mark.django_db
def test_romanized_name_mixin_changelist_and_changeform_views():
    site = AdminSite(name="romanize_test_views")

    class SimpleThingAdmin(RomanizedNameMixin, BidiSafeAdminMixin, admin.ModelAdmin):
        list_display = ("name", "name_ar")
        romanized_fields = ("name_ar",)
        romanize_scheme = "simple"

    site.register(Thing, SimpleThingAdmin)
    model_admin = site._registry[Thing]
    thing = Thing.objects.create(name="Fatima", name_ar="فاطمة الزهراء")

    user_model = get_user_model()
    superuser = user_model.objects.create_superuser("rom_admin", "rom@example.com", "pass1234")

    rf = RequestFactory()
    list_req = rf.get("/admin/testapp/thing/")
    list_req.user = superuser
    changelist_response = model_admin.changelist_view(list_req)
    changelist_response.render()
    changelist_html = changelist_response.content.decode()
    assert "Name_ar (Latin)" in changelist_html
    assert "Fatma az-Zhra" in changelist_html

    change_req = rf.get(f"/admin/testapp/thing/{thing.pk}/change/")
    change_req.user = superuser
    change_response = model_admin.changeform_view(change_req, object_id=str(thing.pk))
    change_response.render()
    change_html = change_response.content.decode()
    assert "Name_ar (Latin)" in change_html
    assert "Fatma az-Zhra" in change_html
    assert 'name="name_ar_romanized"' not in change_html


def test_romanized_name_mixin_empty_fields_and_reverse_mro():
    site = AdminSite(name="romanize_test_empty")

    class EmptyRomanizedAdmin(BidiSafeAdminMixin, RomanizedNameMixin, admin.ModelAdmin):
        list_display = ("name", "name_ar")
        romanized_fields = ()

    site.register(Thing, EmptyRomanizedAdmin)
    model_admin = site._registry[Thing]
    request = _staff_request()
    assert len(model_admin.get_list_display(request)) == 2
    assert model_admin.get_readonly_fields(request) == ()


def test_romanized_name_mixin_deduplicates_and_guards_malformed_fields():
    site = AdminSite(name="romanize_test_dedup")

    class ExplicitAdmin(RomanizedNameMixin, admin.ModelAdmin):
        list_display = ("name_ar", "name_ar_romanized")
        readonly_fields = ("name_ar_romanized",)
        romanized_fields = ("name_ar",)

    site.register(Thing, ExplicitAdmin)
    request = _staff_request()
    explicit = site._registry[Thing]
    assert list(explicit.get_list_display(request)) == ["name_ar", "name_ar_romanized"]
    assert explicit.get_readonly_fields(request) == ("name_ar_romanized",)

    class MalformedAdmin(RomanizedNameMixin, admin.ModelAdmin):
        list_display = ("name",)
        romanized_fields = "name_ar"  # type: ignore[assignment]

    malformed = MalformedAdmin(Thing, site)
    assert list(malformed.get_list_display(request)) == ["name"]
    assert malformed.get_readonly_fields(request) == ()


# ---------------------------------------------------------------------------
# Django system check for romanized_fields and romanize_scheme (rtl_admin.E002)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scheme", ["icao", "simple"])
def test_check_romanized_fields_accepts_valid_admin(scheme):
    site = AdminSite(name=f"romanize_check_valid_{scheme}")

    class ValidAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = ("name_ar", "note")
        romanize_scheme = scheme

    site.register(Thing, ValidAdmin)
    try:
        assert check_romanized_admin(site._registry[Thing]) == []
        assert [e for e in checks.check_romanized_fields(None) if e.obj is ValidAdmin] == []
    finally:
        site.unregister(Thing)


@pytest.mark.parametrize("bad_scheme", ["zzz", "ICAO", "", None, 123])
def test_check_romanize_scheme_rejects_invalid_values(bad_scheme):
    site = AdminSite(name="romanize_check_scheme")

    class BadSchemeAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = ("name_ar",)
        romanize_scheme = bad_scheme  # type: ignore[assignment]

    site.register(Thing, BadSchemeAdmin)
    try:
        errors = [e for e in checks.check_romanized_fields(None) if e.obj is BadSchemeAdmin]
        assert len(errors) == 1
        assert isinstance(errors[0], Error)
        assert errors[0].id == "rtl_admin.E002"
        assert "romanize_scheme" in errors[0].msg
        assert repr(bad_scheme) in errors[0].msg

        global_errors = [
            e for e in run_checks() if e.id == "rtl_admin.E002" and e.obj is BadSchemeAdmin
        ]
        assert len(global_errors) == 1
    finally:
        site.unregister(Thing)


def test_check_romanized_admin_reports_both_bad_scheme_and_bad_field():
    site = AdminSite(name="romanize_check_both")

    class DoubleBadAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = ("missing_field",)
        romanize_scheme = "zzz"  # type: ignore[assignment]

    site.register(Thing, DoubleBadAdmin)
    try:
        errors = [e for e in checks.check_romanized_fields(None) if e.obj is DoubleBadAdmin]
        assert len(errors) == 2
        assert all(e.id == "rtl_admin.E002" for e in errors)
        messages = " ".join(e.msg for e in errors)
        assert "romanize_scheme" in messages
        assert "missing_field" in messages
    finally:
        site.unregister(Thing)


def test_check_romanized_fields_rejects_unknown_field():
    site = AdminSite(name="romanize_check_unknown")

    class BadAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = ("name_ar", "does_not_exist", "also_missing")

    site.register(Thing, BadAdmin)
    try:
        errors = [e for e in checks.check_romanized_fields(None) if e.obj is BadAdmin]
        assert len(errors) == 2
        assert all(isinstance(e, Error) and e.id == "rtl_admin.E002" for e in errors)
        assert "does_not_exist" in errors[0].msg
        assert "also_missing" in errors[1].msg

        # Also reported through Django's global run_checks().
        global_errors = [e for e in run_checks() if e.id == "rtl_admin.E002" and e.obj is BadAdmin]
        assert len(global_errors) == 2
    finally:
        site.unregister(Thing)


@pytest.mark.parametrize("bad_value", ["name_ar", b"name_ar", 42])
def test_check_romanized_fields_rejects_non_sequence(bad_value):
    site = AdminSite(name="romanize_check_type")

    class BadTypeAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = bad_value

    site.register(Thing, BadTypeAdmin)
    try:
        errors = [e for e in checks.check_romanized_fields(None) if e.obj is BadTypeAdmin]
        assert len(errors) == 1
        assert errors[0].id == "rtl_admin.E002"
        assert "must be a sequence" in errors[0].msg
    finally:
        site.unregister(Thing)


def test_check_romanized_fields_rejects_non_string_entry_and_reverse_relation():
    site = AdminSite(name="romanize_check_edge")

    class BadEntryAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = (123,)  # type: ignore[assignment]

    class ReverseRelAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = ("book",)

    site.register(Thing, BadEntryAdmin)
    site.register(Category, ReverseRelAdmin)
    try:
        entry_errors = [e for e in checks.check_romanized_fields(None) if e.obj is BadEntryAdmin]
        assert len(entry_errors) == 1
        assert entry_errors[0].id == "rtl_admin.E002"
        assert "non-string" in entry_errors[0].msg

        rel_errors = [e for e in checks.check_romanized_fields(None) if e.obj is ReverseRelAdmin]
        assert len(rel_errors) == 1
        assert rel_errors[0].id == "rtl_admin.E002"
        assert "non-concrete" in rel_errors[0].msg
    finally:
        site.unregister(Thing)
        site.unregister(Category)


def test_check_romanized_fields_app_configs_filter_and_no_admin():
    site = AdminSite(name="romanize_check_filter")

    class BadBookAdmin(RomanizedNameMixin, admin.ModelAdmin):
        romanized_fields = ("nonexistent",)

    site.register(Book, BadBookAdmin)
    try:
        auth_config = apps.get_app_config("auth")
        testapp_config = apps.get_app_config("testapp")
        assert [
            e for e in checks.check_romanized_fields([auth_config]) if e.obj is BadBookAdmin
        ] == []
        found = [
            e for e in checks.check_romanized_fields([testapp_config]) if e.obj is BadBookAdmin
        ]
        assert len(found) == 1
        assert found[0].id == "rtl_admin.E002"
    finally:
        site.unregister(Book)

    # Without django.contrib.admin installed, the check returns cleanly.
    installed = [app for app in apps.app_configs if app != "admin"]
    with override_settings(INSTALLED_APPS=[apps.app_configs[label].name for label in installed]):
        assert checks.check_romanized_fields(None) == []
