"""Arabic normalization in Python, in the database, and on real admin changelists."""

from typing import Literal, get_type_hints

import django
import pytest
from django.contrib import admin
from django.core.checks import Error, run_checks
from django.db import connection
from django.db.models.functions import Upper
from django.db.models.lookups import IEndsWith
from django.test.utils import register_lookup
from django.urls import include, path, reverse

import django_rtl_admin
from django_rtl_admin import ArabicSearchMixin, arabic_search_expression, normalize_arabic
from tests.testapp.models import Book, Category, Thing

DIACRITICS = "".join(map(chr, range(0x064B, 0x0660))) + "\u0670"
COMPOSED = "آأإؤئ"
DECOMPOSED = "ا\u0653ا\u0654ا\u0655و\u0654ي\u0654"
FOLDED = "اااوي"
ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
EASTERN_ARABIC = "۰۱۲۳۴۵۶۷۸۹"
ASCII = "0123456789"


def test_public_search_exports():
    assert {"normalize_arabic", "arabic_search_expression", "ArabicSearchMixin"} <= set(
        django_rtl_admin.__all__
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, ""),
        ("", ""),
        ("آ", "ا"),
        ("أ", "ا"),
        ("إ", "ا"),
        ("ٱ", "ا"),
        ("ؤ", "و"),
        ("ئ", "ي"),
        ("ء", "ء"),
        ("ة", "ه"),
        ("ى", "ي"),
        (DIACRITICS, ""),
        ("\u0640", ""),
        (f"{ARABIC_INDIC}/{EASTERN_ARABIC}/{ASCII}", f"{ASCII}/{ASCII}/{ASCII}"),
        ("  فُـؤَاد، School #١2۳!  ", "  فواد، School #123!  "),
    ],
)
def test_normalization_and_idempotence(text, expected):
    normalized = normalize_arabic(text)
    assert normalized == expected
    assert normalize_arabic(normalized) == normalized


@pytest.mark.parametrize(
    ("option", "expected"),
    [
        (
            {"strip_tashkeel": False},
            ("ااااويء", "هي", DIACRITICS.replace("\u0653\u0654\u0655", ""), "", "123"),
        ),
        ({"strip_tatweel": False}, ("ااااويء", "هي", "", "ـ", "123")),
        ({"fold_hamza": False}, ("آأإٱؤئء", "هي", "", "", "123")),
        ({"fold_ta_marbuta": False}, ("ااااويء", "ةي", "", "", "123")),
        ({"fold_alef_maqsura": False}, ("ااااويء", "هى", "", "", "123")),
        ({"digits": "keep"}, ("ااااويء", "هي", "", "", "١2۳")),
        ({"digits": "ascii"}, ("ااااويء", "هي", "", "", "123")),
    ],
)
def test_each_option_changes_only_its_own_characters(option, expected):
    text = f"آأإٱؤئء|ةى|{DIACRITICS}|ـ|١2۳"
    normalized = normalize_arabic(text, **option)
    assert normalized == "|".join(expected)
    assert normalize_arabic(normalized, **option) == normalized


@pytest.mark.parametrize(
    ("fold_hamza", "strip_tashkeel", "expected_composed", "expected_decomposed"),
    [
        (True, True, FOLDED, FOLDED),
        (True, False, FOLDED, FOLDED),
        (False, True, COMPOSED, FOLDED),
        (False, False, COMPOSED, DECOMPOSED),
    ],
    ids=["both", "fold-hamza", "strip-tashkeel", "neither"],
)
def test_composed_and_decomposed_hamza(
    fold_hamza, strip_tashkeel, expected_composed, expected_decomposed
):
    options = {"fold_hamza": fold_hamza, "strip_tashkeel": strip_tashkeel}
    assert normalize_arabic(COMPOSED, **options) == expected_composed
    assert normalize_arabic(DECOMPOSED, **options) == expected_decomposed


def test_digits_annotation_and_runtime_validation():
    assert get_type_hints(normalize_arabic)["digits"] == Literal["ascii", "keep"]
    with pytest.raises(ValueError):
        normalize_arabic("١2۳", digits="arab")


@pytest.mark.django_db
def test_search_expression_matches_python_normalization():
    samples = [
        "",
        " Latin  ",
        COMPOSED,
        DECOMPOSED,
        f"آأإٱؤئءةىـ{DIACRITICS}",
        f"{ARABIC_INDIC}/{EASTERN_ARABIC}/{ASCII}",
    ]
    Thing.objects.bulk_create([Thing(name_ar=value) for value in samples])
    rows = Thing.objects.annotate(key=arabic_search_expression("name_ar")).values_list(
        "name_ar", "key"
    )
    assert dict(rows) == {value: normalize_arabic(value) for value in samples}


@pytest.mark.django_db(transaction=True)
def test_postgresql_functional_index_for_substring_search():
    if connection.vendor != "postgresql":
        pytest.skip("The documented trigram index is PostgreSQL-specific")
    from django.contrib.postgres.indexes import GinIndex, OpClass
    from django.contrib.postgres.operations import TrigramExtension
    from django.test import modify_settings

    with modify_settings(INSTALLED_APPS={"append": "django.contrib.postgres"}):
        index = GinIndex(
            OpClass(Upper(arabic_search_expression("name_ar")), name="gin_trgm_ops"),
            name="thing_name_ar_trgm",
        )
        with connection.schema_editor() as editor:
            TrigramExtension().database_forwards("testapp", editor, None, None)
            editor.add_index(Thing, index)
        try:
            match = Thing.objects.create(name_ar="مَكْتَبَة")
            results, _ = site._registry[Thing].get_search_results(
                None, Thing.objects.all(), "مكتبه"
            )
            assert list(results) == [match]
        finally:
            with connection.schema_editor() as editor:
                editor.remove_index(Thing, index)


class BookSearchAdmin(ArabicSearchMixin, admin.ModelAdmin):
    # No ordinary search_fields: the mixin must still enable the admin search box.
    arabic_search_fields = ("title", "category__name")


class CategorySearchAdmin(ArabicSearchMixin, admin.ModelAdmin):
    arabic_search_fields = ("book__summary",)


class ThingSearchAdmin(ArabicSearchMixin, admin.ModelAdmin):
    search_fields = ("^reference", "=name", "note__iendswith")
    arabic_search_fields = ("name_ar",)


site = admin.AdminSite(name="arabic_search")
site.register(Book, BookSearchAdmin)
site.register(Category, CategorySearchAdmin)
site.register(Thing, ThingSearchAdmin)
urlpatterns = [path("admin/", site.urls), path("i18n/", include("django.conf.urls.i18n"))]


@pytest.fixture
def search(admin_client, settings):
    settings.ROOT_URLCONF = __name__

    def fetch(model, term):
        url = reverse(f"arabic_search:testapp_{model._meta.model_name}_changelist")
        response = admin_client.get(url, {"q": term})
        assert response.status_code == 200
        changelist = response.context["cl"]
        # Use a list, not a set, so duplicate rows fail the search assertions.
        results = list(changelist.result_list)
        assert changelist.result_count == len(results)
        return response, results

    return fetch


def test_arabic_fields_alone_enable_search_and_fold_both_sides(search):
    match = Book.objects.create(title="طبعة المدرَسـة ١2۳")
    other = Book.objects.create(title="طبعة المدرسة ١2٤")
    response, rows = search(Book, "إلْمَدْرَسَه ۱۲3")
    assert b'name="q"' in response.content
    assert rows == [match]
    match.refresh_from_db()
    assert match.title == "طبعة المدرَسـة ١2۳"  # Search keys don't replace the displayed spelling.
    assert set(search(Book, "")[1]) == {match, other}


def test_changelist_folds_alef_maqsura_in_stored_text_and_query(search):
    maqsura = Book.objects.create(title="سلمى")
    yeh = Book.objects.create(title="سلمي")
    Book.objects.create(title="سلمان")
    assert set(search(Book, "سلمي")[1]) == {maqsura, yeh}
    assert set(search(Book, "سلمى")[1]) == {maqsura, yeh}


@pytest.mark.parametrize("field", ["title", "category__name"])
@pytest.mark.parametrize(
    ("prefix", "hits"),
    [
        ("", ("whole", "start", "middle", "literal_start", "literal_middle")),
        ("^", ("whole", "start", "literal_start")),
        ("=", ("whole",)),
    ],
    ids=["substring", "startswith", "exact"],
)
def test_changelist_uses_normalized_match_mode_on_shared_field(
    search, monkeypatch, field, prefix, hits
):
    monkeypatch.setattr(BookSearchAdmin, "arabic_search_fields", (prefix + field,))
    monkeypatch.setattr(BookSearchAdmin, "search_fields", (field, "^" + field))
    query, spelling = "إِدارة١A", "آدَارَة۱a"
    values = {
        "whole": spelling,
        "start": f"{spelling} جديد",
        "middle": f"دليل {spelling} جديد",
        # Raw ^field or field lookups on this path would loosen the Arabic match.
        "literal_start": f"{query} جديد",
        "literal_middle": f"دليل {query} جديد",
        "unrelated": "دليل",
    }
    books = {}
    for key, value in values.items():
        if field == "title":
            books[key] = Book.objects.create(title=value)
        else:
            books[key] = Book.objects.create(
                title=key, category=Category.objects.create(name=value)
            )
    assert set(search(Book, query)[1]) == {books[key] for key in hits}


def test_explicit_raw_lookup_on_normalized_path_is_still_searched(search, monkeypatch):
    monkeypatch.setattr(BookSearchAdmin, "arabic_search_fields", ("=title",))
    monkeypatch.setattr(BookSearchAdmin, "search_fields", ("title__iendswith",))
    query = "مدرسه"
    exact = Book.objects.create(title="مَدْرَسَة")
    suffix = Book.objects.create(title=f"دليل {query}")
    Book.objects.create(title=f"{query} جديدة")
    assert set(search(Book, query)[1]) == {exact, suffix}


@pytest.mark.parametrize("prefix", ["", "^", "="])
def test_marks_only_term_does_not_match_every_normalized_field(search, monkeypatch, prefix):
    monkeypatch.setattr(BookSearchAdmin, "arabic_search_fields", (prefix + "title",))
    monkeypatch.setattr(ThingSearchAdmin, "arabic_search_fields", (prefix + "name_ar",))
    term = "\u064e\u0651"
    Book.objects.create(title="أحمد")
    Book.objects.create(title=f"م{term}د")
    Book.objects.create(title=term)  # Even an empty normalized column must not match.
    assert search(Book, term)[1] == []

    raw_match = Thing.objects.create(name=term)
    Thing.objects.create(name_ar=term)
    assert search(Thing, term)[1] == [raw_match]


@pytest.mark.parametrize("quote", ['"', "'"])
def test_quoted_phrase_and_raw_term_must_both_match(search, quote):
    match = Thing.objects.create(name_ar="أحمَد بن علي", reference="REF-01")
    Thing.objects.create(name_ar="أحمد علي بن", reference="REF-02")  # Words, not the phrase.
    Thing.objects.create(name_ar="أحمد بن علي", reference="OTHER")  # Missing the raw term.
    Thing.objects.create(name_ar="ليلى", reference="REF-03")  # Missing the Arabic phrase.
    assert search(Thing, f"{quote}احمد بن{quote} ref")[1] == [match]


@pytest.mark.parametrize(
    ("field", "hit", "miss"),
    [
        ("reference", "Key-17", "not-Key-17"),  # ^ -> istartswith
        ("name", "Key", "Key-17"),  # = -> iexact
        ("note", "the KEY", "key notes"),  # explicit iendswith lookup
    ],
)
def test_normal_search_fields_keep_prefixes_and_explicit_lookups(search, field, hit, miss):
    match = Thing.objects.create(**{field: hit})
    Thing.objects.create(**{field: miss})
    assert search(Thing, "key")[1] == [match]


@pytest.mark.skipif(django.VERSION < (5, 2), reason="Django 5.2+ casts non-text __exact lookups")
def test_nontext_exact_lookup_keeps_django_search_semantics(search, monkeypatch):
    monkeypatch.setattr(ThingSearchAdmin, "search_fields", ("quantity__exact",))
    match = Thing.objects.create(name_ar="أحمَد", quantity=42)
    Thing.objects.create(name_ar="أحمَد", quantity=142)
    assert search(Thing, "احمد 42")[1] == [match]


def test_at_prefix_delegates_to_the_fields_search_lookup(search, monkeypatch):
    match = Thing.objects.create(note="the key")
    Thing.objects.create(note="key notes")
    monkeypatch.setattr(ThingSearchAdmin, "search_fields", ("@note",))
    # SQLite has no full-text `search` lookup. Give this field a temporary one
    # whose suffix semantics distinguish forwarding @ from a plain icontains.
    with register_lookup(Thing._meta.get_field("note"), IEndsWith, lookup_name="search"):
        assert search(Thing, "key")[1] == [match]


def test_raw_fields_neither_normalize_the_column_nor_receive_folded_query_terms(search):
    folded = Thing.objects.create(name_ar="إدارة")
    plain = Thing.objects.create(name="اداره")
    marked = Thing.objects.create(name="إِدَارَة")
    assert set(search(Thing, "اداره")[1]) == {folded, plain}
    assert set(search(Thing, "إِدَارَة")[1]) == {folded, marked}


def test_related_paths_report_duplicates_and_changelist_returns_unique_rows(search, rf):
    category = Category.objects.create(name="إدارَة")
    first = Book.objects.create(title="A", category=category, summary="فُؤاد")
    second = Book.objects.create(title="B", category=category, summary="فـؤاد")
    Book.objects.create(title="C")
    Category.objects.create(name="Unrelated")

    request = rf.get("/")
    _, forward_duplicates = site._registry[Book].get_search_results(
        request, Book.objects.all(), "اداره"
    )
    _, reverse_duplicates = site._registry[Category].get_search_results(
        request, Category.objects.all(), "فواد"
    )
    assert not forward_duplicates
    assert reverse_duplicates
    assert search(Book, "اداره")[1] == [first, second]
    assert search(Category, "فواد")[1] == [category]


def test_reverse_join_in_ordinary_search_fields_also_reports_duplicates(search, rf, monkeypatch):
    monkeypatch.setattr(CategorySearchAdmin, "arabic_search_fields", ("name",))
    monkeypatch.setattr(CategorySearchAdmin, "search_fields", ("book__title",))
    category = Category.objects.create(name="إدارة")
    Book.objects.create(title="Office manual", category=category)
    Book.objects.create(title="Office guide", category=category)
    Category.objects.create(name="إدارة أخرى")

    term = "اداره Office"
    _, duplicates = site._registry[Category].get_search_results(
        rf.get("/"), Category.objects.all(), term
    )
    assert duplicates
    assert search(Category, term)[1] == [category]


def test_registered_check_accepts_match_prefixes_on_local_and_related_paths(monkeypatch):
    monkeypatch.setattr(
        BookSearchAdmin, "arabic_search_fields", ("^title", "=category__name", "summary")
    )
    monkeypatch.setattr(CategorySearchAdmin, "arabic_search_fields", ("=name", "^book__summary"))
    assert not [issue for issue in run_checks() if issue.id == "rtl_admin.E005"]


@pytest.mark.parametrize(
    ("fields", "message", "hint"),
    [
        (
            "title",
            "arabic_search_fields must be a sequence of field names.",
            "Use a list or tuple, such as ('title',).",
        ),
        (
            (123,),
            "Entry 123 in arabic_search_fields is not a string.",
            "Replace this entry with a field path written as a string.",
        ),
        (
            ("@title",),
            "The @ prefix is not supported in arabic_search_fields: '@title'.",
            "Use ^ for a prefix match, = for an exact match, or no prefix for a substring match.",
        ),
        (
            ("unknown",),
            f"Unknown field 'unknown' on {Book._meta.label} in arabic_search_fields entry 'unknown'.",
            "Check the field name on the indicated model.",
        ),
        (
            ("^category__missing",),
            f"Unknown field 'missing' on {Category._meta.label} in arabic_search_fields entry '^category__missing'.",
            "Check the field name on the indicated model.",
        ),
        (
            ("price",),
            "Entry 'price' in arabic_search_fields ends at a non-text field.",
            "Choose a CharField or TextField on this model or a related model.",
        ),
        (
            ("category",),
            "Entry 'category' in arabic_search_fields ends at a non-text field.",
            "Choose a CharField or TextField on this model or a related model.",
        ),
        (
            ("=category__is_featured",),
            "Entry '=category__is_featured' in arabic_search_fields ends at a non-text field.",
            "Choose a CharField or TextField on this model or a related model.",
        ),
        (
            ("title__name",),
            "Entry 'title__name' in arabic_search_fields crosses non-relation field 'title'.",
            "Use __ only to follow relations, not to append a lookup to a text field.",
        ),
        (
            ("^category__name__icontains",),
            "Entry '^category__name__icontains' in arabic_search_fields crosses non-relation field 'name'.",
            "Use __ only to follow relations, not to append a lookup to a text field.",
        ),
    ],
    ids=[
        "sequence",
        "non-string-entry",
        "at-prefix",
        "unknown-local",
        "unknown-related",
        "non-text-local",
        "relation-as-endpoint",
        "non-text-related",
        "non-relation-local",
        "lookup-on-related-text",
    ],
)
def test_registered_check_explains_invalid_arabic_search_fields(monkeypatch, fields, message, hint):
    monkeypatch.setattr(BookSearchAdmin, "arabic_search_fields", fields)
    issues = [issue for issue in run_checks() if issue.id == "rtl_admin.E005"]
    assert len(issues) == 1
    assert isinstance(issues[0], Error)
    assert (issues[0].msg, issues[0].hint) == (message, hint)
