"""Translation integrity: extraction, catalog completeness and compilation.

The extractor, the `.po` parser and the catalog comparisons run on the
standard library alone so they also cover the no-Babel test cell. The
recompile-and-compare check prefers Babel and falls back to `msgfmt`, and
skips when neither is installed.
"""

import ast
import gettext as gettext_module
import pathlib
import re
import shutil
import subprocess

import pytest
from django.core.exceptions import ValidationError
from django.utils.translation import override

import django_rtl_admin

ROOT = pathlib.Path(django_rtl_admin.__file__).parent
LOCALE_DIR = ROOT / "locale"

SHIPPED_LOCALES = ("ar", "ckb", "fa", "he", "ug", "ur")

# The complete inventory of messages the package marks for translation.
EXPECTED_MSGIDS = {
    "Language",
    "Go",
    "Other",
    "Django site admin",
    "Django administration",
    "Remove from sorting",
    "Sorting priority: %(priority_number)s",
    "Toggle sorting",
    "Select all objects on this page for an action",
    "Delete?",
    "Change",
    "View",
    "View on site",
    "Bilingual / RTL admin",
    "Select this object for an action - {}",
    "Export selected rows as CSV",
    "Find possible duplicates",
    "No possible duplicates were found.",
    "Records compared: %(count)s (limit: %(limit)s).",
    "Matches are suggestions. Review each record before making changes.",
    "Duplicate group %(number)s",
    "Record",
    "Similarity",
    "Similarity is the best score against another record in the group.",
    "Import CSV",
    "Preview CSV import",
    "CSV file",
    "CSV import is not configured correctly.",
    "Enter a valid boolean value.",
    "Unknown header: %(header)s.",
    "Repeated header: %(header)s.",
    "Missing required header: %(header)s.",
    "The CSV file has no header row.",
    "The CSV file exceeds the %(limit)s row limit.",
    "This row does not have the same number of cells as the header.",
    "The CSV file has no data rows.",
    "This preview has expired. Upload the file again.",
    "The database rejected the import. No rows were saved.",
    "CSV import complete. Created: %(created)s. Skipped: %(skipped)s.",
    "The CSV file exceeds the %(limit)s byte limit.",
    "This file could not be read as CSV.",
    "Choose a CSV file to preview before saving.",
    "Preview file",
    "Row",
    "Validation",
    "Ready to import",
    "Confirm import",
    "Upload a different file",
    "Only rows without errors can be imported.",
    "Also searched for “%(term)s” using the other keyboard layout.",
    "arabic_search_fields must be a sequence of field names.",
    "Use a list or tuple, such as ('title',).",
    "Entry %(entry)s in arabic_search_fields is not a string.",
    "Replace this entry with a field path written as a string.",
    "The @ prefix is not supported in arabic_search_fields: %(entry)s.",
    "Use ^ for a prefix match, = for an exact match, or no prefix for a substring match.",
    "Unknown field %(field)s on %(model)s in arabic_search_fields entry %(entry)s.",
    "Check the field name on the indicated model.",
    "Entry %(entry)s in arabic_search_fields ends at a non-text field.",
    "Choose a CharField or TextField on this model or a related model.",
    "Entry %(entry)s in arabic_search_fields crosses non-relation field %(field)s.",
    "Use __ only to follow relations, not to append a lookup to a text field.",
    "%(delta)s ago",
    "%(delta)s from now",
    "duration\x04%(num)s second",
    "file size\x04%s KB",
    "file size\x04%s MB",
    "file size\x04%s GB",
    "file size\x04%s TB",
    "file size\x04%s PB",
    "Enter a valid phone number.",
    "Enter a valid mobile phone number.",
    "Phone numbers from this region are not allowed.",
    "national ID country\x04SA",
    "national ID country\x04EG",
    "national ID country\x04AE",
    "Use only digits, spaces or dashes in a national ID.",
    "A national ID for %(country)s must contain %(length)s digits.",
    "A Saudi ID must start with 1 (citizen) or 2 (resident).",
    "An Egyptian ID must start with century digit 2 or 3.",
    "The birth date in the Egyptian ID is not a valid calendar date.",
    "The birth date in the Egyptian ID cannot be in the future.",
    "The Egyptian ID contains an unknown governorate code.",
    "An Emirates ID must start with 784.",
    "The Emirates ID contains an invalid birth year.",
    "The national ID check digit is incorrect.",
    "This kind of national ID is not allowed.",
    "Use only Latin letters, digits, spaces, dashes or dots in an IBAN.",
    "The IBAN does not start with a supported two-letter country code.",
    "IBANs from this country are not allowed.",
    "The IBAN length is incorrect; expected %(length)s characters.",
    "The IBAN check digits are incorrect.",
    "Use only digits, spaces, dashes, dots or slashes in a tax number.",
    "A tax number for %(country)s must contain %(length)s digits.",
    "A tax number for %(country)s must start with %(prefix)s.",
    "A tax number for %(country)s must end with %(suffix)s.",
    "The tax number country must be SA, AE, BH, OM or EG.",
    "Use only digits and spaces in a Saudi VAT number.",
    "A Saudi VAT number must contain %(length)s digits.",
    "A Saudi VAT number must start with 3.",
    "A Saudi VAT number must end with 3.",
    "Use only Latin, Arabic-Indic or Persian digits and date separators.",
    "Enter the Hijri year, month and day using the same separator: slash, dash, dot or space.",
    "The Umm al-Qura year must be between 1343 and 1500 AH.",
    "The Hijri month must be between 1 and 12.",
    "This day does not exist in the selected Hijri month.",
    "The date must be on or after %(limit)s (Gregorian).",
    "The date must be on or before %(limit)s (Gregorian).",
    "This date is a weekend day or a public holiday; choose a business day instead.",
    "Any date",
    "Today",
    "This Hijri month",
    "Last Hijri month",
    "This Hijri year",
    "populate_from refers to missing field '%(field)s'.",
    "The plate country must be SA or EG.",
    "Enter a valid vehicle plate number.",
    "Use only plate letters, digits, spaces or dashes.",
    "Letters and digits must form two separate groups.",
    "A vehicle plate must contain 1 to 3 letters.",
    "A vehicle plate must contain 1 to 4 digits.",
    "Do not mix Arabic and Latin letters in one plate.",
    "The plate contains a letter not used on %(country)s plates.",
    "%(field)s (Arabic)",
    "%(field)s (English)",
    "The Arabic value is required.",
    "The English value is required.",
    "%(model_name)s with this %(field_label)s already exists: “%(conflict)s”.",
    "Another %(model_name)s with an equivalent %(field_label)s was saved at the same time. "
    "Choose a different value.",
    "This text needs %(segments)s SMS segments, exceeding the maximum of %(max_segments)s. "
    "Characters that force UCS-2: %(characters)s.",
    "This text needs %(segments)s SMS segments, exceeding the maximum of %(max_segments)s.",
    "%(encoding)s · %(segments)s segment(s) · %(remaining)s remaining",
    "Preview SMS segment counts",
    "Field",
    "Text",
    "Encoding",
    "Length",
    "Segments",
    "Remaining",
    "UCS-2 characters",
    "No text fields are configured.",
    "Latin",
    "Entry %(entry)s in %(setting)s is not a string.",
    "Unknown field %(field)s on %(model)s in %(setting)s.",
    "%(setting)s entry %(entry)s ends at a non-text field.",
    "%(setting)s must be a sequence of field name strings.",
    "Arabic ordering skipped: %(count)s rows exceed the in-memory sort limit of %(limit)s.",
    "Kunya",
    "Given name",
    "Father",
    "Grandfather",
    "Family name",
    "%(field)s (short)",
    "%(count)s deleted successfully.",
    "%(count)s updated successfully.",
    "This password is too common. It still matches a common password after changing "
    "the keyboard layout, the digits, a tatweel or diacritics.",
    "Your password can’t be a commonly used password, even when typed with the Arabic "
    "keyboard layout, with Arabic-Indic digits, a tatweel or diacritics.",
    "This password is too similar to the %(verbose_name)s, even after changing the "
    "keyboard layout or the digits.",
    "Your password can’t be too similar to your username or name, in either keyboard "
    "layout or with Arabic-Indic digits.",
    "This password is only a repeated or sequential run of digits, such as 12345678, "
    "even after converting Arabic-Indic or Persian digits.",
    "Your password can’t be only a repeated or sequential run of digits, such as "
    "12345678, in any digit script.",
}

# Duration wording only the Arabic catalog needs: Django's own unit strings
# put a number in front of the Arabic singular and dual. Other languages fall
# back to Django's strings, so their catalogs do not carry these.
DURATION_UNITS = ("year", "month", "week", "day", "hour", "minute", "second")
DURATION_PLURALS = {
    f"duration\x04{singular}": plural
    for unit in DURATION_UNITS
    for singular, plural in (
        (f"%(num)s {unit}", f"%(num)s {unit}s"),
        (f"%(num)s {unit} ago", f"%(num)s {unit}s ago"),
        (f"in %(num)s {unit}", f"in %(num)s {unit}s"),
    )
}
LOCALE_ONLY_MSGIDS = {"ar": set(DURATION_PLURALS) - EXPECTED_MSGIDS}

PLURAL_MSGIDS = DURATION_PLURALS
EXTRACTED_MSGIDS = (
    EXPECTED_MSGIDS
    | LOCALE_ONLY_MSGIDS["ar"]
    | {msgid.split("\x04")[0] + "\x04" + plural for msgid, plural in PLURAL_MSGIDS.items()}
)


# -- extraction ------------------------------------------------------------

TRANSLATE_TAG = re.compile(r"{%\s*trans(?:late)?\s+(?P<quote>[\"'])(?P<msg>.*?)(?P=quote)")
BLOCKTRANSLATE = re.compile(
    r"{%\s*blocktrans(?:late)?\b[^%]*%}(?P<body>.*?){%\s*endblocktrans(?:late)?\s*%}",
    re.DOTALL,
)
GETTEXT_CALL = re.compile(
    r"\b(?:gettext_lazy|gettext|_)\(\s*(?P<quote>[\"'])(?P<msg>.*?)(?P=quote)\s*\)"
)
# Function name -> (number of message arguments, whether a context comes first).
GETTEXT_FUNCS = {
    "_": (1, False),
    "gettext": (1, False),
    "gettext_lazy": (1, False),
    "ngettext": (2, False),
    "pgettext": (1, True),
    "pgettext_lazy": (1, True),
    "npgettext": (2, True),
}


def _normalize_blocktranslate(body: str) -> str:
    text = " ".join(body.split())
    return re.sub(r"{{\s*(\w+)\s*}}", r"%(\1)s", text)


def _python_msgids(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    msgids: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        if name not in GETTEXT_FUNCS:
            continue
        count, has_context = GETTEXT_FUNCS[name]
        arguments = node.args
        prefix = ""
        if has_context:
            context = arguments[0]
            assert isinstance(context, ast.Constant) and isinstance(context.value, str)
            prefix = context.value + "\x04"
            arguments = arguments[1:]
        for argument in arguments[:count]:
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                msgids.add(prefix + argument.value)
    return msgids


def extract_msgids() -> set[str]:
    msgids: set[str] = set()
    for path in sorted(ROOT.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        msgids.update(match.group("msg") for match in TRANSLATE_TAG.finditer(text))
        msgids.update(match.group("msg") for match in GETTEXT_CALL.finditer(text))
        msgids.update(
            _normalize_blocktranslate(match.group("body"))
            for match in BLOCKTRANSLATE.finditer(text)
        )
    for path in sorted(ROOT.rglob("*.py")):
        if "locale" in path.parts:
            continue
        msgids.update(_python_msgids(path))
    return msgids


def test_extraction_finds_exactly_the_marked_messages():
    assert extract_msgids() == EXTRACTED_MSGIDS


# -- the .po parser ---------------------------------------------------------


def _unquote(lines: list[str]) -> str:
    return "".join(ast.literal_eval(line) for line in lines)


def parse_po(path: pathlib.Path) -> list[dict]:
    """Parse a `.po` file into `{msgid, msgstr, fuzzy}` dicts, header included.

    An entry with a `msgctxt` is keyed `context + "\\x04" + msgid`, the way
    gettext stores it in the compiled catalog.
    """
    entries: list[dict] = []
    field: str | tuple[str, int] | None = None
    fuzzy = False
    msgctxt: list[str] = []
    msgid: list[str] = []
    msgid_plural: list[str] = []
    msgstr: list[str] = []
    msgstr_plural: dict[int, list[str]] = {}
    plural_msgstr = re.compile(r"^msgstr\[(\d+)\]\s+(.*)$")

    def flush() -> None:
        nonlocal field, fuzzy, msgctxt, msgid, msgid_plural, msgstr, msgstr_plural
        if msgid or msgstr or msgid_plural or msgstr_plural:
            key = _unquote(msgid)
            if msgctxt:
                key = _unquote(msgctxt) + "\x04" + key
            entry = {"msgid": key, "msgstr": _unquote(msgstr), "fuzzy": fuzzy}
            if msgid_plural or msgstr_plural:
                entry["msgid_plural"] = _unquote(msgid_plural)
                entry["msgstr_plural"] = {
                    index: _unquote(lines) for index, lines in sorted(msgstr_plural.items())
                }
                if not entry["msgstr"] and 0 in entry["msgstr_plural"]:
                    entry["msgstr"] = entry["msgstr_plural"][0]
            entries.append(entry)
        field, fuzzy, msgctxt, msgid, msgid_plural, msgstr, msgstr_plural = (
            None,
            False,
            [],
            [],
            [],
            [],
            {},
        )

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("#"):
            if line.startswith("#,") and "fuzzy" in line:
                fuzzy = True
        elif not line:
            continue
        elif line.startswith("msgctxt "):
            flush()
            field = "msgctxt"
            msgctxt.append(line[len("msgctxt ") :])
        elif line.startswith("msgid "):
            if field != "msgctxt":
                flush()
            field = "msgid"
            msgid.append(line[len("msgid ") :])
        elif line.startswith("msgid_plural "):
            field = "msgid_plural"
            msgid_plural.append(line[len("msgid_plural ") :])
        elif (plural := plural_msgstr.match(line)) is not None:
            index = int(plural[1])
            field = ("plural", index)
            msgstr_plural[index] = [plural[2]]
        elif line.startswith("msgstr "):
            field = "msgstr"
            msgstr.append(line[len("msgstr ") :])
        elif line.startswith('"'):
            if field == "msgctxt":
                msgctxt.append(line)
            elif field == "msgid":
                msgid.append(line)
            elif field == "msgid_plural":
                msgid_plural.append(line)
            elif field == "msgstr":
                msgstr.append(line)
            elif isinstance(field, tuple):
                msgstr_plural[field[1]].append(line)
        else:
            field = None
    flush()
    return entries


def po_path(code: str) -> pathlib.Path:
    return LOCALE_DIR / code / "LC_MESSAGES" / "django.po"


def mo_path(code: str) -> pathlib.Path:
    return LOCALE_DIR / code / "LC_MESSAGES" / "django.mo"


def non_header_po_entries(code: str) -> dict[str, str]:
    return {
        entry["msgid"]: entry["msgstr"]
        for entry in parse_po(po_path(code))
        if entry["msgid"] and not entry["fuzzy"]
    }


def mo_entries(path: pathlib.Path) -> dict[str, str]:
    with open(path, "rb") as handle:
        # GNUTranslations exposes the compiled catalog dict here; the tests
        # compare entries rather than bytes because msgfmt and Babel lay out
        # the binary differently.
        catalog = gettext_module.GNUTranslations(handle)._catalog
    entries: dict[str, str] = {}
    for key, msgstr in catalog.items():
        if not key:
            continue
        if isinstance(key, tuple):
            # Plural entries are keyed as (msgid, plural_index); form 0 is the
            # entry the .po comparison pairs with ``msgstr``.
            msgid, index = key
            if index == 0:
                entries[msgid] = msgstr
        else:
            entries[key] = msgstr
    return entries


# -- shipped catalogs -------------------------------------------------------


def test_the_shipped_locales_are_the_documented_six():
    directories = sorted(path.name for path in LOCALE_DIR.iterdir() if path.is_dir())
    assert directories == sorted(SHIPPED_LOCALES)


@pytest.mark.parametrize("code", SHIPPED_LOCALES)
def test_each_locale_ships_both_a_po_and_a_mo(code):
    assert po_path(code).is_file()
    assert mo_path(code).is_file()


@pytest.mark.parametrize("code", SHIPPED_LOCALES)
def test_every_message_is_translated_without_fuzzy_flags(code):
    entries = {entry["msgid"]: entry for entry in parse_po(po_path(code)) if entry["msgid"]}
    expected = EXPECTED_MSGIDS | LOCALE_ONLY_MSGIDS.get(code, set())
    missing = expected - entries.keys()
    assert not missing, f"{code}: untranslated or missing: {sorted(missing)}"
    for msgid in sorted(expected):
        entry = entries[msgid]
        assert not entry["fuzzy"], f"{code}: {msgid!r} is flagged fuzzy"
        assert entry["msgstr"].strip(), f"{code}: {msgid!r} has an empty translation"
        source = msgid.rpartition("\x04")[2]
        assert entry["msgstr"] != source, f"{code}: {msgid!r} was left untranslated"


def _placeholders(text: str) -> tuple[list[str], int]:
    return sorted(re.findall(r"%\((\w+)\)s", text)), text.count("{}")


@pytest.mark.parametrize("code", SHIPPED_LOCALES)
def test_translations_preserve_interpolation_placeholders(code):
    for msgid, msgstr in non_header_po_entries(code).items():
        assert _placeholders(msgstr) == _placeholders(msgid), f"{code}: {msgid!r}"


@pytest.mark.parametrize("code", SHIPPED_LOCALES)
def test_the_po_header_declares_its_locale(code):
    header = next(entry for entry in parse_po(po_path(code)) if not entry["msgid"])
    language = re.search(r"^Language:\s*(\S+)\s*$", header["msgstr"], re.MULTILINE)
    assert language, f"{code}: the catalog header has no Language field"
    assert language.group(1) == code


@pytest.mark.parametrize("code", SHIPPED_LOCALES)
def test_the_shipped_mo_matches_the_po(code):
    compiled = mo_entries(mo_path(code))
    source = non_header_po_entries(code)
    assert compiled == source, f"{code}: django.mo is stale relative to django.po"


@pytest.mark.parametrize("code", SHIPPED_LOCALES)
def test_the_shipped_mo_translates_every_message(code):
    with open(mo_path(code), "rb") as handle:
        translations = gettext_module.GNUTranslations(handle)
    for msgid in sorted(EXPECTED_MSGIDS | LOCALE_ONLY_MSGIDS.get(code, set())):
        if msgid in PLURAL_MSGIDS:
            translated = translations.ngettext(msgid, PLURAL_MSGIDS[msgid], 2)
        else:
            translated = translations.gettext(msgid)
        assert translated != msgid, f"{code}: {msgid!r} missing from django.mo"
        assert translated.strip(), f"{code}: {msgid!r} compiles to an empty string"


@pytest.mark.parametrize(
    ("country", "length", "arabic_name"),
    [
        ("SA", 10, "المملكة العربية السعودية"),
        ("EG", 14, "مصر"),
        ("AE", 15, "الإمارات العربية المتحدة"),
    ],
)
def test_national_id_length_error_in_english_and_arabic(country, length, arabic_name):
    for language, expected in (
        ("en", f"A national ID for {country} must contain {length} digits."),
        ("ar", f"يجب أن يكون عدد خانات رقم الهوية الوطنية في {arabic_name} هو {length}."),
    ):
        with override(language):
            with pytest.raises(ValidationError) as exc:
                django_rtl_admin.validate_national_id("1", country=country)
            assert exc.value.code == "invalid_length"
            assert exc.value.messages == [expected]


# -- recompilation ----------------------------------------------------------


def _compile_po(po: pathlib.Path, target: pathlib.Path) -> None:
    try:
        from babel.messages.mofile import write_mo
        from babel.messages.pofile import read_po
    except ImportError:
        msgfmt = shutil.which("msgfmt")
        if msgfmt is None:
            pytest.skip("neither Babel nor msgfmt is available")
        subprocess.run([msgfmt, str(po), "-o", str(target)], check=True, capture_output=True)
        return
    with open(po, "rb") as handle:
        catalog = read_po(handle)
    with open(target, "wb") as handle:
        write_mo(handle, catalog)


@pytest.mark.parametrize("code", SHIPPED_LOCALES)
def test_recompiling_the_po_reproduces_the_shipped_mo(code, tmp_path):
    target = tmp_path / "django.mo"
    _compile_po(po_path(code), target)
    assert mo_entries(target) == mo_entries(mo_path(code)), (
        f"{code}: the committed django.mo was not compiled from django.po"
    )
