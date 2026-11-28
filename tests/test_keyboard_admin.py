"""Wrong-layout searches through real admin URLs, templates and middleware."""

import pytest
from django.contrib import admin
from django.urls import include, path

from django_rtl_admin import BidiSafeAdminMixin, WrongLayoutSearchMixin
from django_rtl_admin.bidi import FSI, PDI

from .testapp.models import Book, Chapter

pytestmark = [pytest.mark.django_db, pytest.mark.urls(__name__)]

NOTICE = "Also searched for “%(term)s” using the other keyboard layout."
AR_NOTICE = "تم البحث أيضًا عن «%(term)s» باستخدام تخطيط لوحة المفاتيح الآخر."


class SearchAdmin(admin.ModelAdmin):
    search_fields = ("title", "chapter__title")
    list_filter = ("status",)


class KeyboardAdmin(WrongLayoutSearchMixin, SearchAdmin):
    pass


class BidiKeyboardAdmin(WrongLayoutSearchMixin, BidiSafeAdminMixin, SearchAdmin):
    pass


class ChapterAdmin(admin.ModelAdmin):
    autocomplete_fields = ("book",)


def admin_urls(name, book_admin):
    site = admin.AdminSite(name=name)
    site.register(Book, book_admin)
    site.register(Chapter, ChapterAdmin)
    return path(f"{name}/", site.urls)


urlpatterns = [
    admin_urls("plain", KeyboardAdmin),
    admin_urls("bidi", BidiKeyboardAdmin),
    path("i18n/", include("django.conf.urls.i18n")),
]


@pytest.fixture(params=["plain", "bidi"])
def site_name(request):
    return request.param


def search(client, site_name, term, *, language="en", **filters):
    response = client.get(
        f"/{site_name}/testapp/book/",
        {"q": term, **filters},
        headers={"accept-language": language},
    )
    assert response.status_code == 200
    return response


def assert_books(response, *expected):
    cl = response.context["cl"]
    assert cl.result_count == len(expected)
    assert sorted(book.pk for book in cl.result_list) == sorted(book.pk for book in expected)


def test_suspicious_query_unites_matches_without_duplicate_books(admin_client, site_name):
    typed, swapped = "ghb,kd", "لالاوني"
    literal = Book.objects.create(title=typed)
    alternate = Book.objects.create(title="Collected chapters")
    for number in (1, 2):
        Chapter.objects.create(book=alternate, title=swapped, number=number)
    both = Book.objects.create(title=f"{typed} / {swapped}")
    Book.objects.create(title=swapped, status="published")  # Outside the changelist filter.

    response = search(admin_client, site_name, typed, status__exact="draft")
    assert_books(response, literal, alternate, both)
    assert response.content.decode().count(NOTICE % {"term": FSI + swapped + PDI}) == 1


@pytest.mark.parametrize(("language", "notice"), [("en", NOTICE), ("ar", AR_NOTICE)])
def test_fallback_renders_one_notice_in_the_ui_language(admin_client, site_name, language, notice):
    book = Book.objects.create(title="سلام")
    response = search(admin_client, site_name, "sghl", language=language)
    assert_books(response, book)
    html = response.content.decode()
    assert html.count(notice % {"term": FSI + "سلام" + PDI}) == 1
    if language == "ar":
        assert "Also searched for" not in html


def test_reverse_fallback_uses_the_lam_alef_key(admin_client, site_name):
    book = Book.objects.create(title="sbl")
    response = search(admin_client, site_name, "سلام")
    assert_books(response, book)
    assert NOTICE % {"term": FSI + "sbl" + PDI} in response.content.decode()


def test_short_literal_hit_does_not_trigger_the_no_hits_fallback(admin_client, site_name):
    literal = Book.objects.create(title="sghl")
    Book.objects.create(title="سلام")
    response = search(admin_client, site_name, "sghl")
    assert_books(response, literal)
    assert "Also searched for" not in response.content.decode()


def test_notice_describes_the_search_not_a_guaranteed_hit(admin_client, site_name):
    literal = Book.objects.create(title="ghb,kd")
    response = search(admin_client, site_name, "ghb,kd")
    assert_books(response, literal)
    assert NOTICE % {"term": FSI + "لالاوني" + PDI} in response.content.decode()


def test_alternate_search_honors_bidi_folding(admin_client):
    book = Book.objects.create(title="سَلَام")
    assert_books(search(admin_client, "plain", "sghl"))
    assert_books(search(admin_client, "bidi", "sghl"), book)


def test_autocomplete_does_not_queue_a_notice_for_the_next_page(admin_client, site_name):
    book = Book.objects.create(title="سلام")
    response = admin_client.get(
        f"/{site_name}/autocomplete/",
        {"app_label": "testapp", "model_name": "chapter", "field_name": "book", "term": "sghl"},
    )
    assert response.status_code == 200
    next_page = search(admin_client, site_name, "")
    assert_books(next_page, book)
    assert "Also searched for" not in next_page.content.decode()
