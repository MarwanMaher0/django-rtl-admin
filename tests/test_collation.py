"""Arabic collation: sort keys, the letter index, changelist ordering and E013."""

import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import django
import pytest
from django.apps import apps
from django.contrib import admin
from django.contrib.admin.sites import AdminSite, all_sites
from django.contrib.admin.views.main import ChangeList
from django.contrib.messages.storage.cookie import CookieStorage
from django.core.checks import Error, registry, run_checks
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, models, transaction
from django.db.models.functions import Collate, Lower
from django.test import RequestFactory, override_settings
from django.utils import translation

import django_rtl_admin
from django_rtl_admin import collation
from django_rtl_admin.checks import check_arabic_collation_fields
from django_rtl_admin.collation import (
    ARABIC_ALPHABET,
    ARABIC_ORDERING_ROW_LIMIT,
    ICU_COLLATION,
    ArabicLetterListFilter,
    ArabicOrderingAdminMixin,
    arabic_sort_key,
    check_arabic_collation_admin,
    first_letter,
)

from .testapp.models import Book, Category, Contact, Thing

pytestmark = pytest.mark.django_db

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def clear_icu_cache():
    collation._ICU_CACHE.clear()
    yield
    collation._ICU_CACHE.clear()


@pytest.fixture
def bad_site():
    site = AdminSite("bad_collation")
    yield site
    all_sites.remove(site)


def bind_filter(filter_class, model_admin=None, **query):
    """Bind a SimpleListFilter as ChangeList does on each Django series."""
    if model_admin is None:
        model_admin = admin.ModelAdmin(Book, AdminSite())
    request = RequestFactory().get("/", query)
    params = request.GET.dict() if django.VERSION < (5, 0) else dict(request.GET.lists())
    return filter_class(request, params, model_admin.model, model_admin), request


def create_books(titles):
    Book.objects.bulk_create([Book(title=title, isbn="x") for title in titles])


def changelist_request(rf, user, **query):
    request = rf.get("/", query)
    request.user = user
    request._messages = CookieStorage(request)
    return request


class OrderingAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
    arabic_ordering_fields = ("title",)
    list_display = ("title", "isbn", "price")


class TitleLetterFilter(ArabicLetterListFilter):
    field_name = "title"


# -- arabic_sort_key -------------------------------------------------------------


def test_hamza_forms_fold_to_alef_with_a_deterministic_tie_break():
    names = ["آمنة", "أحمد", "إبراهيم", "اسماء", "ٱلكتاب"]
    assert sorted(names, key=arabic_sort_key) == ["إبراهيم", "أحمد", "اسماء", "ٱلكتاب", "آمنة"]
    # Same primary weight as plain alef, still before ب.
    for name in names:
        assert arabic_sort_key(name)[0][0] == arabic_sort_key("ا")[0][0]
        assert arabic_sort_key(name) < arabic_sort_key("ب")
    # The tie-break is a total order: no two spellings compare equal.
    keys = [arabic_sort_key(name) for name in names]
    assert len(set(keys)) == len(keys)


def test_ta_marbuta_sorts_with_he():
    assert sorted(["فاطمة", "فاطمه", "فاطمت"], key=arabic_sort_key) == ["فاطمت", "فاطمه", "فاطمة"]
    assert arabic_sort_key("ة") > arabic_sort_key("ه")
    assert arabic_sort_key("ة") < arabic_sort_key("و")


def test_alef_maqsura_and_hamza_forms_sort_with_ye():
    assert sorted(["هدى", "هدي", "هدئ", "هدا"], key=arabic_sort_key) == ["هدا", "هدي", "هدى", "هدئ"]
    assert arabic_sort_key("علي") < arabic_sort_key("على")


def test_waw_hamza_sorts_with_waw():
    assert arabic_sort_key("ؤ") > arabic_sort_key("و")
    assert arabic_sort_key("ؤ") < arabic_sort_key("ي")
    assert sorted(["ؤلد", "ولد"], key=arabic_sort_key) == ["ولد", "ؤلد"]


def test_hamza_forms_interleave_with_plain_alef_on_multi_letter_names():
    # The variant rank must not dominate the letters after the first: a hamza
    # name whose second letter is earlier sorts before a longer plain-alef name.
    assert arabic_sort_key("أب") < arabic_sort_key("احمد")
    names = ["احمد", "أب", "ااا", "آمنة", "إبراهيم"]
    assert sorted(names, key=arabic_sort_key) == ["ااا", "أب", "إبراهيم", "احمد", "آمنة"]


def test_ta_marbuta_interleaves_with_longer_he_names():
    assert arabic_sort_key("فاطمة") < arabic_sort_key("فاطمهنا")
    names = ["فاطمهنا", "فاطمة", "فاطمه"]
    assert sorted(names, key=arabic_sort_key) == ["فاطمه", "فاطمة", "فاطمهنا"]


def test_maqsura_and_yeh_hamza_interleave_with_longer_ye_names():
    assert arabic_sort_key("هدى") < arabic_sort_key("هدينا")
    assert arabic_sort_key("هدئ") < arabic_sort_key("هدينا")
    names = ["هدينا", "هدى", "هدي"]
    assert sorted(names, key=arabic_sort_key) == ["هدي", "هدى", "هدينا"]


@pytest.mark.parametrize(
    ("before", "persian", "after"),
    [("ب", "پ", "ت"), ("ج", "چ", "ح"), ("ز", "ژ", "س"), ("ك", "ک", "ل"), ("ي", "ی", None)],
)
def test_persian_letters_follow_their_base_letters(before, persian, after):
    assert arabic_sort_key(before) < arabic_sort_key(persian)
    if after is not None:
        assert arabic_sort_key(persian) < arabic_sort_key(after)
    assert arabic_sort_key("ک") < arabic_sort_key("گ") < arabic_sort_key("ل")


@pytest.mark.parametrize(
    ("base", "urdu", "after"),
    [("ت", "ٹ", "ث"), ("د", "ڈ", "ذ"), ("ر", "ڑ", "ز"), ("ن", "ں", "ه"), ("ه", "ھ", "و")],
)
def test_urdu_letters_follow_their_base_letters(base, urdu, after):
    assert arabic_sort_key(base) < arabic_sort_key(urdu) < arabic_sort_key(after)


def test_tashkeel_tatweel_and_bidi_controls_are_ignored():
    assert arabic_sort_key("مُحَمَّد") == arabic_sort_key("محمد")
    assert arabic_sort_key("محمــــد") == arabic_sort_key("محمد")
    assert arabic_sort_key("\u2067م\u200fحمد\u2069") == arabic_sort_key("محمد")
    assert arabic_sort_key("مَحْمَد\u0670") == arabic_sort_key("محمد")
    # A fully vocalised name sorts among its plain neighbours, not after them;
    # equal keys keep their input order (stable sort).
    names = ["نور", "مُحَمَّد", "مصر", "محمد"]
    assert sorted(names, key=arabic_sort_key) == ["مُحَمَّد", "محمد", "مصر", "نور"]


def test_latin_sorts_after_arabic_case_insensitively():
    names = ["Zoo", "apple", "Apple", "يوسف", "banana"]
    assert sorted(names, key=arabic_sort_key) == ["يوسف", "apple", "Apple", "banana", "Zoo"]


def test_other_characters_sort_after_latin_by_code_point():
    names = ["٣ كتب", "東京", "1st", "!x", "Zoo"]
    assert sorted(names, key=arabic_sort_key) == ["Zoo", "!x", "1st", "٣ كتب", "東京"]


def test_empty_and_none_sort_first():
    assert arabic_sort_key(None) == ((), ())
    assert arabic_sort_key("") == ((), ())
    assert arabic_sort_key("\u064f\u0640") == ((), ())  # marks only
    names = ["ا", None, "", "ب"]
    assert sorted(names, key=arabic_sort_key)[:2] in ([None, ""], ["", None])
    assert sorted(names, key=arabic_sort_key)[2:] == ["ا", "ب"]


def test_standalone_hamza_is_the_first_letter():
    assert arabic_sort_key("ء") < arabic_sort_key("ا")
    assert ARABIC_ALPHABET[0] == "ء"


def test_the_key_is_stable_and_hashable():
    names = ["أحمد", "احمد", "آمنة", "پدر", "Dune"]
    assert sorted(names, key=arabic_sort_key) == sorted(names, key=arabic_sort_key)
    assert len({arabic_sort_key(name) for name in names}) == len(names)
    shuffled = list(reversed(ARABIC_ALPHABET))
    assert sorted(shuffled, key=arabic_sort_key) == list(ARABIC_ALPHABET)


# -- first_letter ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "letter"),
    [
        ("أحمد", "ا"),
        ("إيمان", "ا"),
        ("آفاق", "ا"),
        ("ٱلكتاب", "ا"),
        ("فاطمة", "ف"),
        ("ةسم", "ه"),
        ("هدى", "ه"),
        ("ئيس", "ي"),
        ("ؤلد", "و"),
        ("پدر", "پ"),
        ("چرا", "چ"),
        ("ژاله", "ژ"),
        ("کتاب", "ک"),
        ("گربه", "گ"),
        ("یاس", "ی"),
        ("ٹوپی", "ت"),
        ("ڈول", "د"),
        ("ڑک", "ر"),
        ("ںور", "ن"),
        ("ھوا", "ه"),
        ("مُحَمَّد", "م"),
        ("ـَكتاب", "ك"),
        ("apple", "A"),
        ("Zoo", "Z"),
        ("٣ كتب", ""),
        ("#index", ""),
        ("東京", ""),
        ("", ""),
        (None, ""),
        ("\u064f", ""),
    ],
)
def test_first_letter(text, letter):
    assert first_letter(text) == letter


def test_first_letter_keeps_the_article_by_default():
    assert first_letter("الكتاب") == "ا"
    assert first_letter("الْكِتَاب") == "ا"
    assert first_letter("الأيام") == "ا"


@pytest.mark.parametrize(
    ("text", "letter"),
    [
        ("الكتاب", "ك"),
        ("الْكِتَاب", "ك"),
        ("الأيام", "ا"),
        ("ألكتاب", "ك"),
        ("إلى", "ي"),
        ("الله", "ل"),
        ("ال", ""),
        ("كتاب", "ك"),
        ("apple", "A"),
        (None, ""),
    ],
)
def test_first_letter_skips_the_article_when_asked(text, letter):
    assert first_letter(text, skip_article=True) == letter


# -- ArabicLetterListFilter ------------------------------------------------------


def test_lookups_list_the_whole_index_with_counts(django_assert_num_queries):
    create_books(["أحمد", "آفاق", "إيمان", "پدر", "مصر", "Dune", "apple", "٣ كتب", ""])
    with django_assert_num_queries(1) as queries:
        spec, _ = bind_filter(TitleLetterFilter)
        choices = spec.lookup_choices
    assert [value for value, _ in choices] == [*ARABIC_ALPHABET, "latin", "other"]
    labels = dict(choices)
    assert labels["ا"] == collation.isolate("ا (3)")
    assert labels["پ"] == collation.isolate("پ (1)")
    assert labels["م"] == collation.isolate("م (1)")
    assert labels["ب"] == collation.isolate("ب (0)")
    assert labels["latin"] == collation.isolate("Latin (2)")
    assert labels["other"] == collation.isolate("Other (2)")
    sql = queries.captured_queries[0]["sql"].upper()
    assert "COUNT" in sql and "FILTER" in sql


def test_the_group_labels_are_translated():
    create_books(["كتاب", "Dune", "!"])
    with translation.override("ar"):
        spec, _ = bind_filter(TitleLetterFilter)
        labels = dict(spec.lookup_choices)
        assert labels["latin"] == collation.isolate("لاتينية (1)")
        assert labels["other"] == collation.isolate("أخرى (1)")
    with translation.override("en"):
        spec, _ = bind_filter(TitleLetterFilter)
        labels = dict(spec.lookup_choices)
        assert labels["latin"] == collation.isolate("Latin (1)")
        assert labels["other"] == collation.isolate("Other (1)")


@pytest.mark.parametrize(
    ("bucket", "titles"),
    [
        ("ا", ["ابن", "آفاق", "إيمان", "أدب", "ٱلكتاب"]),
        ("ه", ["هواء", "ة"]),
        ("و", ["ورق", "ؤ"]),
        ("ي", ["يد", "ى", "ئ"]),
        ("ک", ["کتاب"]),
        ("ی", ["یاس"]),
        ("latin", ["Maps", "maps"]),
        ("other", ["", "٠١٢", "#index", "東京"]),
    ],
)
def test_selected_bucket_matches_the_folded_forms(bucket, titles, django_assert_num_queries):
    groups = {
        "ا": ["ابن", "آفاق", "إيمان", "أدب", "ٱلكتاب"],
        "ه": ["هواء", "ة"],
        "و": ["ورق", "ؤ"],
        "ي": ["يد", "ى", "ئ"],
        "ک": ["کتاب"],
        "ی": ["یاس"],
        "latin": ["Maps", "maps"],
        "other": ["", "٠١٢", "#index", "東京"],
    }
    create_books(title for group in groups.values() for title in group)
    spec, request = bind_filter(TitleLetterFilter, title__letter=bucket)
    with django_assert_num_queries(0):
        filtered = spec.queryset(request, Book.objects.all())
    with django_assert_num_queries(1) as queries:
        assert set(filtered.values_list("title", flat=True)) == set(titles)
    sql = queries.captured_queries[0]["sql"].upper()
    # istartswith on the folded forms: plain LIKE, no expression machinery.
    assert "LIKE" in sql and "REPLACE(" not in sql


def test_other_includes_null_related_names():
    fiction = Category.objects.create(name="Fiction")
    Book.objects.create(title="Atlas", isbn="x", category=fiction)
    Book.objects.create(title="Orphan", isbn="x", category=None)

    class CategoryLetterFilter(ArabicLetterListFilter):
        field_name = "category__name"

    spec, request = bind_filter(CategoryLetterFilter, category_name__letter="other")
    assert spec.title == Category._meta.get_field("name").verbose_name
    assert spec.expected_parameters() == ["category_name__letter"]
    assert set(spec.queryset(request, Book.objects.all()).values_list("title", flat=True)) == {
        "Orphan"
    }
    spec, request = bind_filter(CategoryLetterFilter, category_name__letter="latin")
    assert set(spec.queryset(request, Book.objects.all()).values_list("title", flat=True)) == {
        "Atlas"
    }


def test_skip_article_moves_the_article_names_to_the_next_letter():
    create_books(["الكتاب", "الأيام", "أمل", "كلب", "الدوحة", "دوحة"])

    class ArticleFilter(TitleLetterFilter):
        skip_article = True

    expected = {"ك": {"الكتاب", "كلب"}, "ا": {"الأيام", "أمل"}, "د": {"الدوحة", "دوحة"}}
    for bucket, titles in expected.items():
        spec, request = bind_filter(ArticleFilter, title__letter=bucket)
        assert set(spec.queryset(request, Book.objects.all()).values_list("title", flat=True)) == (
            titles
        )
    spec, _ = bind_filter(ArticleFilter)
    labels = dict(spec.lookup_choices)
    assert labels["ك"] == collation.isolate("ك (2)")
    assert labels["ا"] == collation.isolate("ا (2)")


def test_unknown_bucket_leaves_the_queryset_alone():
    create_books(["كتاب"])
    spec, request = bind_filter(TitleLetterFilter, title__letter="not-a-bucket")
    assert list(spec.queryset(request, Book.objects.all())) == list(Book.objects.all())


def test_missing_field_name_is_reported():
    class NoFieldFilter(ArabicLetterListFilter):
        pass

    with pytest.raises(ImproperlyConfigured, match="field_name"):
        bind_filter(NoFieldFilter)


def test_reverse_related_filter_counts_each_book_once():
    category = Category.objects.create(name="أطالس")
    for title in ["Atlas", "Almanac"]:
        Book.objects.create(title=title, isbn="x", category=category)
    model_admin = admin.ModelAdmin(Category, AdminSite())

    class BookTitleLetterFilter(ArabicLetterListFilter):
        field_name = "book__title"

    spec, request = bind_filter(BookTitleLetterFilter, model_admin, book_title__letter="latin")
    labels = dict(spec.lookup_choices)
    assert labels["latin"] == collation.isolate("Latin (1)")
    assert list(spec.queryset(request, Category.objects.all())) == [category]


def test_counts_respect_the_admin_queryset():
    class PublishedAdmin(admin.ModelAdmin):
        def get_queryset(self, request):
            return super().get_queryset(request).filter(status="published")

    Book.objects.create(title="أبواب", isbn="x", status="published")
    Book.objects.create(title="إبرة", isbn="x", status="draft")
    spec, _ = bind_filter(TitleLetterFilter, PublishedAdmin(Book, AdminSite()))
    assert dict(spec.lookup_choices)["ا"] == collation.isolate("ا (1)")


def test_empty_queryset_lists_the_index_with_zero_counts():
    spec, request = bind_filter(TitleLetterFilter, title__letter="other")
    assert [value for value, _ in spec.lookup_choices] == [*ARABIC_ALPHABET, "latin", "other"]
    assert all(label.endswith("(0)\u2069") for _, label in spec.lookup_choices)
    assert list(spec.queryset(request, Book.objects.all())) == []


def test_filter_links_round_trip(admin_user, rf):
    class FilteredAdmin(OrderingAdmin):
        list_filter = (TitleLetterFilter,)

    create_books(["كتاب", "Dune"])
    request = changelist_request(rf, admin_user)
    changelist = FilteredAdmin(Book, AdminSite()).get_changelist_instance(request)
    (spec,) = changelist.filter_specs
    all_link, *links = spec.choices(changelist)
    assert "title__letter" not in all_link["query_string"]
    parsed = [parse_qs(urlsplit(link["query_string"]).query) for link in links]
    assert {"title__letter": ["ك"]} in parsed
    assert {"title__letter": ["latin"]} in parsed
    assert not any(link["selected"] for link in links)


# -- ArabicOrderingAdminMixin ----------------------------------------------------


def test_the_changelist_is_sorted_by_the_arabic_key(admin_user, rf):
    titles = ["يوسف", "أحمد", "آمنة", "إبراهيم", "اسماء", "پدر", "بشر", "Dune", "apple", "٣ كتب"]
    create_books(titles)
    request = changelist_request(rf, admin_user)
    cl = OrderingAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == sorted(titles, key=arabic_sort_key)


def test_the_python_sort_paginates(admin_user, rf):
    titles = ["يوسف", "أحمد", "آمنة", "إبراهيم", "اسماء", "پدر", "بشر", "Dune", "apple"]
    create_books(titles)

    class PagedAdmin(OrderingAdmin):
        list_per_page = 2

    ma = PagedAdmin(Book, AdminSite())
    expected = sorted(titles, key=arabic_sort_key)
    seen = []
    for page in range(1, 6):
        request = changelist_request(rf, admin_user, p=str(page))
        cl = ma.get_changelist_instance(request)
        seen.extend(book.title for book in cl.result_list)
    assert seen == expected
    request = changelist_request(rf, admin_user, all="")
    cl = ma.get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == expected


def test_descending_field(admin_user, rf):
    titles = ["أحمد", "بشر", "پدر", "Dune"]
    create_books(titles)

    class DescAdmin(OrderingAdmin):
        arabic_ordering_fields = ("-title",)

    request = changelist_request(rf, admin_user)
    cl = DescAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == sorted(
        titles, key=arabic_sort_key, reverse=True
    )


def test_multi_field_ordering(admin_user, rf):
    Thing.objects.create(name="z", name_ar="ب")
    Thing.objects.create(name="y", name_ar="ا")
    Thing.objects.create(name="x", name_ar="ا")

    class ThingAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        arabic_ordering_fields = ("name_ar", "name")
        list_display = ("name", "name_ar")

    request = changelist_request(rf, admin_user)
    cl = ThingAdmin(Thing, AdminSite()).get_changelist_instance(request)
    assert [(obj.name_ar, obj.name) for obj in cl.result_list] == [
        ("ا", "x"),
        ("ا", "y"),
        ("ب", "z"),
    ]


def test_related_ordering_field(admin_user, rf):
    atlas = Category.objects.create(name="أطالس")
    books = Category.objects.create(name="Books")
    Book.objects.create(title="Second", isbn="x", category=books)
    Book.objects.create(title="First", isbn="x", category=atlas)
    Book.objects.create(title="Orphan", isbn="x", category=None)

    class RelatedAdmin(OrderingAdmin):
        arabic_ordering_fields = ("category__name",)

    request = changelist_request(rf, admin_user)
    cl = RelatedAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == ["Orphan", "First", "Second"]


def test_clicking_a_configured_column_sorts_by_it(admin_user, rf):
    titles = ["أحمد", "بشر", "Dune"]
    create_books(titles)
    ma = OrderingAdmin(Book, AdminSite())
    # list_display indexes include the action checkbox column at 0.
    request = changelist_request(rf, admin_user, o="1")
    cl = ma.get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == sorted(titles, key=arabic_sort_key)
    request = changelist_request(rf, admin_user, o="-1")
    cl = ma.get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == sorted(
        titles, key=arabic_sort_key, reverse=True
    )


def test_clicking_another_column_sorts_normally(admin_user, rf):
    Book.objects.create(title="أحمد", isbn="x", price=30)
    Book.objects.create(title="بشر", isbn="x", price=10)
    Book.objects.create(title="Dune", isbn="x", price=20)
    request = changelist_request(rf, admin_user, o="3")
    cl = OrderingAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert [book.price for book in cl.result_list] == [10, 20, 30]


def test_mixed_clicked_ordering_stays_in_the_database(admin_user, rf):
    create_books(["أحمد", "بشر", "Dune"])
    # Click title, then shift-click price: a multi-column sort the Python
    # fallback does not claim, so the database keeps it.
    request = changelist_request(rf, admin_user, o="1.3")
    cl = OrderingAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == list(
        Book.objects.order_by("title", "price").values_list("title", flat=True)
    )


def test_over_the_row_limit_keeps_default_order_and_warns_once(admin_user, rf):
    titles = ["يوسف", "أحمد", "Dune"]
    create_books(titles)

    class LimitedAdmin(OrderingAdmin):
        arabic_ordering_row_limit = 2

    ma = LimitedAdmin(Book, AdminSite())
    request = changelist_request(rf, admin_user)
    cl = ma.get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == sorted(titles)  # code point order
    stored = list(request._messages)
    assert len(stored) == 1
    assert stored[0].level_tag == "warning"
    assert str(stored[0]) == (
        "Arabic ordering skipped: 3 rows exceed the in-memory sort limit of 2."
    )
    # A second changelist on the same request does not repeat the warning.
    ma.get_changelist_instance(request)
    assert len(list(request._messages)) == 1


def test_the_warning_is_translated(admin_user, rf):
    create_books(["يوسف", "أحمد", "Dune"])

    class LimitedAdmin(OrderingAdmin):
        arabic_ordering_row_limit = 2

    request = changelist_request(rf, admin_user)
    with translation.override("ar"):
        LimitedAdmin(Book, AdminSite()).get_changelist_instance(request)
    (message,) = list(request._messages)
    assert str(message) == ("تم تخطي الترتيب العربي: 3 سجلًا تتجاوز حد الفرز في الذاكرة البالغ 2.")


def test_no_warning_under_the_limit(admin_user, rf):
    create_books(["أحمد", "بشر"])
    request = changelist_request(rf, admin_user)
    OrderingAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert list(request._messages) == []


def test_the_default_limit_is_documented():
    assert ARABIC_ORDERING_ROW_LIMIT == 2000
    assert OrderingAdmin.arabic_ordering_row_limit == ARABIC_ORDERING_ROW_LIMIT


@override_settings(RTL_ADMIN={"ARABIC_ORDERING": False})
def test_the_setting_disables_the_mixin(admin_user, rf):
    request = changelist_request(rf, admin_user)
    assert OrderingAdmin(Book, AdminSite()).get_changelist(request) is ChangeList


def test_empty_fields_keep_the_stock_changelist(admin_user, rf):
    class PlainAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        pass

    request = changelist_request(rf, admin_user)
    assert PlainAdmin(Book, AdminSite()).get_changelist(request) is ChangeList


def test_a_custom_changelist_is_composed(admin_user, rf):
    class CustomChangeList(ChangeList):
        pass

    class CustomBase(admin.ModelAdmin):
        def get_changelist(self, request, **kwargs):
            return CustomChangeList

    class CustomAdmin(ArabicOrderingAdminMixin, CustomBase):
        arabic_ordering_fields = ("title",)

    request = changelist_request(rf, admin_user)
    changelist_class = CustomAdmin(Book, AdminSite()).get_changelist(request)
    assert issubclass(changelist_class, CustomChangeList)
    assert issubclass(changelist_class, collation._ArabicCollationChangeList)


def test_no_default_ordering_uses_the_configured_fields(admin_user, rf):
    Contact.objects.create(name="يوسف", phone="1")
    Contact.objects.create(name="أحمد", phone="2")
    Contact.objects.create(name="Dune", phone="3")

    class ContactAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        arabic_ordering_fields = ("name",)
        list_display = ("name",)

    request = changelist_request(rf, admin_user)
    cl = ContactAdmin(Contact, AdminSite()).get_changelist_instance(request)
    assert [obj.name for obj in cl.result_list] == ["أحمد", "يوسف", "Dune"]


def test_ordering_expressions(admin_user, rf):
    titles = ["أحمد", "بشر", "Dune"]
    create_books(titles)

    class ExpressionAdmin(OrderingAdmin):
        list_display = ("title", "reversed_title")

        @admin.display(ordering=models.F("title").desc())
        def reversed_title(self, obj):
            return obj.title

    request = changelist_request(rf, admin_user, o="2")
    cl = ExpressionAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == sorted(
        titles, key=arabic_sort_key, reverse=True
    )

    class OpaqueAdmin(OrderingAdmin):
        list_display = ("title", "lower_title")

        @admin.display(ordering=Lower("title"))
        def lower_title(self, obj):
            return obj.title.lower()

    request = changelist_request(rf, admin_user, o="2")
    cl = OpaqueAdmin(Book, AdminSite()).get_changelist_instance(request)
    assert [book.title for book in cl.result_list] == list(
        Book.objects.order_by(Lower("title")).values_list("title", flat=True)
    )


def test_list_editable_formset_over_sorted_rows(admin_user, rf):
    titles = ["أحمد", "بشر", "Dune"]
    create_books(titles)

    class EditableAdmin(OrderingAdmin):
        list_display = ("title", "isbn")
        list_editable = ("isbn",)

    ma = EditableAdmin(Book, AdminSite())
    request = changelist_request(rf, admin_user)
    cl = ma.get_changelist_instance(request)
    # The public formset path exists on every supported Django; the sorted rows
    # stand in for the queryset without queryset-only attributes.
    formset_class = ma.get_changelist_formset(request)
    formset = formset_class(queryset=cl.result_list)
    assert [form.instance.title for form in formset.forms] == sorted(titles, key=arabic_sort_key)


def test_the_changelist_interleaves_alef_forms_not_blocks(admin_user, rf):
    titles = ["امل", "آمال", "اسماء", "أحمد", "إبرة", "ابر"]
    create_books(titles)
    request = changelist_request(rf, admin_user)
    cl = OrderingAdmin(Book, AdminSite()).get_changelist_instance(request)
    # Plain alef, hamza-below, hamza-above and madda names interleave letter by
    # letter instead of grouping into one block per alef form.
    assert [book.title for book in cl.result_list] == [
        "ابر",
        "إبرة",
        "أحمد",
        "اسماء",
        "آمال",
        "امل",
    ]


def test_field_values_across_relations_and_types():
    book = Book.objects.create(title="كتاب", isbn="x", price=12)
    assert collation._field_value(book, "title") == "كتاب"
    assert collation._field_value(book, "price") == "12"
    assert collation._field_value(book, "category__name") is None


# -- ICU collation detection and SQL ordering ------------------------------------


def test_icu_ordering_uses_collate_in_sql(admin_user, rf, monkeypatch):
    create_books(["كتاب"])
    request = changelist_request(rf, admin_user)
    cl = OrderingAdmin(Book, AdminSite()).get_changelist_instance(request)
    monkeypatch.setattr(collation, "_icu_collation_available", lambda connection: True)
    terms = cl.get_ordering(request, Book.objects.all())
    assert terms[-1] == "pk"
    assert all(isinstance(term, Collate) for term in terms[:-1])
    sql = str(Book.objects.order_by(*terms).query)
    assert f'COLLATE "{ICU_COLLATION}"' in sql
    assert cl._rtl_python_terms is None


def test_icu_ordering_descending_and_mixed(admin_user, rf, monkeypatch):
    create_books(["كتاب"])
    request = changelist_request(rf, admin_user)

    class DescAdmin(OrderingAdmin):
        arabic_ordering_fields = ("-title",)

    cl = DescAdmin(Book, AdminSite()).get_changelist_instance(request)
    monkeypatch.setattr(collation, "_icu_collation_available", lambda connection: True)
    terms = cl.get_ordering(request, Book.objects.all())
    assert terms[0].descending
    assert "DESC" in str(Book.objects.order_by(*terms).query)

    class MixedAdmin(OrderingAdmin):
        ordering = ("title", "price")

    request = changelist_request(rf, admin_user, o="1.3")
    cl = MixedAdmin(Book, AdminSite()).get_changelist_instance(request)
    terms = cl.get_ordering(request, Book.objects.all())
    assert isinstance(terms[0], Collate)
    assert terms[1] == "price"
    assert terms[2] == "-pk"


def test_sqlite_never_offers_the_icu_collation():
    assert collation._icu_collation_available(connection) is False


def test_the_probe_reports_a_missing_collation_without_raw_sql():
    # SQLite rejects the unknown collation; the probe swallows the error.
    assert collation._probe_icu_collation("default") is False


def test_a_failed_probe_leaves_an_open_transaction_usable():
    # Under ATOMIC_REQUESTS the probe runs inside a transaction; its savepoint
    # must absorb the rejection so later queries still work.
    with transaction.atomic():
        assert collation._probe_icu_collation("default") is False
        Book.objects.create(title="بعد الجس", isbn="x")
        assert Book.objects.filter(title="بعد الجس").exists()


def test_availability_gates_and_caches_the_probe(monkeypatch):
    calls = []

    def probe(alias):
        calls.append(alias)
        return True

    monkeypatch.setattr(collation, "_probe_icu_collation", probe)
    postgres = SimpleNamespace(
        vendor="postgresql",
        alias="fake_pg",
        features=SimpleNamespace(supports_collation_on_textfield=True),
    )
    assert collation._icu_collation_available(postgres) is True
    assert collation._icu_collation_available(postgres) is True
    assert calls == ["fake_pg"]
    no_feature = SimpleNamespace(
        vendor="postgresql",
        alias="fake_pg2",
        features=SimpleNamespace(supports_collation_on_textfield=False),
    )
    assert collation._icu_collation_available(no_feature) is False
    sqlite = SimpleNamespace(vendor="sqlite", alias="fake_sqlite", features=SimpleNamespace())
    assert collation._icu_collation_available(sqlite) is False
    assert calls == ["fake_pg"]
    monkeypatch.setattr(collation, "_probe_icu_collation", lambda alias: False)
    other = SimpleNamespace(
        vendor="postgresql",
        alias="fake_pg3",
        features=SimpleNamespace(supports_collation_on_textfield=True),
    )
    assert collation._icu_collation_available(other) is False


# -- rtl_admin.E013 ---------------------------------------------------------------


def test_the_check_is_registered_and_the_test_project_is_clean():
    assert check_arabic_collation_fields in registry.registry.get_checks()
    assert check_arabic_collation_fields([apps.get_app_config("testapp")]) == []
    assert check_arabic_collation_admin(admin.site._registry[Book]) == []


def test_bad_ordering_fields_are_reported(bad_site):
    class BadAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        arabic_ordering_fields = ("price", "missing", "category__name", 10, "title")

    bad_site.register(Book, BadAdmin)
    errors = [error for error in run_checks() if error.id == "rtl_admin.E013"]
    assert len(errors) == 3
    assert all(error.obj is BadAdmin for error in errors)
    assert errors[0] == Error(
        "arabic_ordering_fields entry 'price' ends at a non-text field.",
        hint="Choose a CharField or TextField on this model or a related model.",
        obj=BadAdmin,
        id="rtl_admin.E013",
    )
    assert errors[1] == Error(
        "Unknown field 'missing' on testapp.Book in arabic_ordering_fields.",
        hint="Check the field name on the indicated model.",
        obj=BadAdmin,
        id="rtl_admin.E013",
    )
    assert errors[2] == Error(
        "Entry 10 in arabic_ordering_fields is not a string.",
        hint="Replace this entry with a field path written as a string.",
        obj=BadAdmin,
        id="rtl_admin.E013",
    )


def test_a_bare_string_is_reported(bad_site):
    class BadAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        arabic_ordering_fields = "title"

    bad_site.register(Book, BadAdmin)
    errors = [error for error in check_arabic_collation_fields(None) if error.obj is BadAdmin]
    assert errors == [
        Error(
            "arabic_ordering_fields must be a sequence of field name strings.",
            hint="Use a list or tuple, such as ('title',).",
            obj=BadAdmin,
            id="rtl_admin.E013",
        )
    ]


def test_bad_letter_filter_fields_are_reported(bad_site):
    class MissingFilter(ArabicLetterListFilter):
        field_name = "missing"

    class NonTextFilter(ArabicLetterListFilter):
        field_name = "price"

    class BadAdmin(admin.ModelAdmin):
        list_filter = (MissingFilter, ("title", NonTextFilter), "status")

    bad_site.register(Book, BadAdmin)
    errors = [error for error in check_arabic_collation_fields(None) if error.obj is BadAdmin]
    assert [error.msg for error in errors] == [
        "Unknown field 'missing' on testapp.Book in ArabicLetterListFilter.field_name.",
        "ArabicLetterListFilter.field_name entry 'price' ends at a non-text field.",
    ]
    assert all(error.id == "rtl_admin.E013" for error in errors)


def test_crossing_a_non_relation_is_reported(bad_site):
    class BadAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        arabic_ordering_fields = ("price__whatever",)

    bad_site.register(Book, BadAdmin)
    errors = [error for error in check_arabic_collation_fields(None) if error.obj is BadAdmin]
    assert len(errors) == 1
    assert "ends at a non-text field" in errors[0].msg


def test_the_check_respects_app_configs(bad_site):
    class BadAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        arabic_ordering_fields = ("missing",)

    bad_site.register(Book, BadAdmin)
    assert check_arabic_collation_fields([apps.get_app_config("auth")]) == []


def test_the_check_messages_are_translated():
    class BadAdmin(ArabicOrderingAdminMixin, admin.ModelAdmin):
        arabic_ordering_fields = ("missing",)

    with translation.override("ar"):
        (error,) = check_arabic_collation_admin(BadAdmin(Book, AdminSite()))
    assert error.msg == "حقل غير معروف 'missing' في testapp.Book ضمن arabic_ordering_fields."


# -- documentation ----------------------------------------------------------------


def test_the_collation_guide_exists_in_both_languages():
    for name in ("docs/collation.md", "docs/collation.ar.md"):
        assert (REPO_ROOT / name).is_file()


@pytest.mark.parametrize("page", ["docs/api.md", "docs/api.ar.md"])
def test_the_documented_examples_hold(page):
    text = (REPO_ROOT / page).read_text(encoding="utf-8")
    section = text.split("{ #arabic-collation }", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```python\n(.*?)```", section, re.S)
    assert blocks
    for block in blocks:
        exec(compile(block, page, "exec"), {})


@pytest.mark.parametrize(
    "name", ["first_letter", "ArabicLetterListFilter", "ArabicOrderingAdminMixin"]
)
def test_the_new_names_are_exported_from_the_package_root(name):
    assert name in django_rtl_admin.__all__
    assert getattr(django_rtl_admin, name) is getattr(collation, name)


def test_the_existing_sort_key_public_api_is_unchanged():
    from django_rtl_admin import formatting

    assert django_rtl_admin.arabic_sort_key is formatting.arabic_sort_key
    assert collation.arabic_sort_key is not formatting.arabic_sort_key


@pytest.mark.parametrize("name", ["README.md", "README.ar.md", "CHANGELOG.md"])
def test_the_feature_is_announced(name):
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    for word in ("ArabicLetterListFilter", "ArabicOrderingAdminMixin", "first_letter", "E013"):
        assert word in text
    if name != "CHANGELOG.md":
        assert "/api/#arabic-collation" in text
