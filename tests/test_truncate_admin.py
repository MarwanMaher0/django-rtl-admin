"""The truncation filters in rendered templates and ``truncated_display`` in a changelist."""

import csv
import io
import re

import pytest
from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.template import Context, Template
from django.test import RequestFactory
from django.utils import translation
from django.utils.html import format_html
from django.utils.safestring import SafeData, mark_safe
from django.utils.translation import gettext_lazy

from django_rtl_admin import BidiSafeAdminMixin, export_as_csv, truncated_display
from django_rtl_admin.bidi import FSI, LRI, PDI, RLI
from django_rtl_admin.templatetags import rtl_admin as tags

from .testapp.models import Book, Category, Chapter, Thing

TITLE = "مُقَدِّمَة ابن خلدون في التاريخ"
MARKUP = "<b>مرحبا</b> بالعالم & أهله"


def wrapped(text):
    return FSI + text + PDI


def render(template, **context):
    return Template("{% load rtl_admin %}" + template).render(Context(context))


def render_raw(template, **context):
    return render("{% autoescape off %}" + template + "{% endautoescape %}", **context)


# -- filters, autoescape on ---------------------------------------------------


@pytest.mark.parametrize(
    "template,expected",
    [
        ("{{ v|bidi_truncatechars:6 }}", wrapped("مُقَدِّمَة…")),
        ("{{ v|bidi_truncatechars:'12' }}", wrapped("مُقَدِّمَة ابن خ…")),
        ("{{ v|bidi_truncatechars:1 }}", wrapped("…")),
        ("{{ v|bidi_truncatechars:0 }}", ""),
        ("{{ v|bidi_truncatechars:-3 }}", ""),
        ("{{ v|bidi_truncatechars:99 }}", TITLE),
        ("{{ v|bidi_truncatewords:2 }}", wrapped("مُقَدِّمَة ابن …")),
        ("{{ v|bidi_truncatewords:5 }}", TITLE),
        ("{{ v|bidi_truncatewords:0 }}", ""),
    ],
)
def test_filters_render_in_a_template(template, expected):
    assert render(template, v=TITLE) == expected


def test_filters_escape_after_cutting():
    # Ten characters of the *text* are kept; an entity is never cut in half.
    assert render("{{ v|bidi_truncatechars:11 }}", v=MARKUP) == wrapped("&lt;b&gt;مرحبا&lt;/…")
    assert render("{{ v|bidi_truncatechars:4 }}", v="a&b&c&d") == wrapped("a&amp;b…")
    assert render("{{ v|bidi_truncatewords:3 }}", v=MARKUP) == wrapped(
        "&lt;b&gt;مرحبا&lt;/b&gt; بالعالم &amp; …"
    )
    assert render("{{ v|bidi_truncatechars:5 }}", v='"it\'s" quoted') == wrapped("&quot;it&#x27;…")
    # Text that fits is still escaped, by the template engine.
    assert render("{{ v|bidi_truncatechars:50 }}", v="<i>قصير</i>") == "&lt;i&gt;قصير&lt;/i&gt;"


def test_filters_mark_only_escaped_output_as_safe():
    for name, length in (("bidi_truncatechars", 6), ("bidi_truncatewords", 2)):
        filter_func = tags.register.filters[name]
        assert filter_func.needs_autoescape
        # Not ``is_safe``: Django must not re-mark the output of a safe input.
        assert not getattr(filter_func, "is_safe", False)
        cut = filter_func(MARKUP, length)
        assert isinstance(cut, SafeData)
        assert "<" not in cut and "&lt;b&gt;" in cut
        raw = filter_func(MARKUP, length, autoescape=False)
        assert not isinstance(raw, SafeData)
        assert raw.startswith(FSI + "<b>")


def test_filters_leave_safe_markup_alone():
    link = format_html('<a href="/books/{}/">{}</a>', 7, TITLE)
    for template in ("{{ v|bidi_truncatechars:5 }}", "{{ v|bidi_truncatewords:1 }}"):
        assert render(template, v=link) == link
        assert render_raw(template, v=link) == link


def test_filters_cut_safe_text_between_entities():
    escaped = mark_safe("فلان &amp; علان &lt;وشركاه&gt;")
    assert render("{{ v|bidi_truncatechars:8 }}", v=escaped) == wrapped("فلان &amp; ع…")
    assert render("{{ v|bidi_truncatewords:3 }}", v=escaped) == wrapped("فلان &amp; علان …")
    assert render("{{ v|bidi_truncatechars:40 }}", v=escaped) == escaped
    assert tags.bidi_truncatechars(escaped, 40) is escaped
    # The entities are re-escaped even when the template does not escape.
    assert render_raw("{{ v|bidi_truncatechars:8 }}", v=escaped) == wrapped("فلان &amp; ع…")
    assert isinstance(tags.bidi_truncatechars(escaped, 8, autoescape=False), SafeData)


def test_filters_chain_after_other_bidi_filters():
    note = "الإصدار v1.2.3 من <Django> الجديد"
    rendered = render('{{ v|bidi_runs:"rtl"|bidi_truncatechars:14 }}', v=note)
    assert rendered == wrapped("الإصدار " + LRI + "v1.2.3" + PDI + "…")
    rendered = render('{{ v|bidi_runs:"rtl"|bidi_truncatewords:4 }}', v=note)
    assert rendered == wrapped(
        "الإصدار " + LRI + "v1.2.3" + PDI + " من " + LRI + "&lt;Django&gt;" + PDI + " …"
    )
    rendered = render('{{ v|bidi_isolate:"rtl"|bidi_truncatechars:7 }}', v=note)
    assert rendered == RLI + "الإصدار…" + PDI


@pytest.mark.parametrize(
    "template,value,expected",
    [
        ("{{ v|bidi_truncatechars:6 }}", None, ""),
        ("{{ v|bidi_truncatewords:6 }}", None, ""),
        ("{{ v|bidi_truncatechars:4 }}", 1234567, wrapped("123…")),
        ("{{ v|bidi_truncatechars:8 }}", gettext_lazy("History of the Kings"), wrapped("History…")),
        ("{{ v|bidi_truncatechars:'abc' }}", "<b>مرحبا</b>", "&lt;b&gt;مرحبا&lt;/b&gt;"),
        ("{{ v|bidi_truncatewords:None }}", "واحد اثنان ثلاثة", "واحد اثنان ثلاثة"),
        ("{{ v|bidi_truncatechars:2.9 }}", "مرحبا", wrapped("م…")),
    ],
)
def test_filters_accept_odd_values_and_arguments(template, value, expected):
    assert render(template, v=value) == expected


# -- filters, autoescape off --------------------------------------------------


@pytest.mark.parametrize(
    "template,expected",
    [
        ("{{ v|bidi_truncatechars:11 }}", wrapped("<b>مرحبا</…")),
        ("{{ v|bidi_truncatewords:3 }}", wrapped("<b>مرحبا</b> بالعالم & …")),
        ("{{ v|bidi_truncatechars:99 }}", MARKUP),
        ("{{ v|bidi_truncatechars:'abc' }}", MARKUP),
        ("{{ v|bidi_truncatechars:0 }}", ""),
    ],
)
def test_filters_with_autoescape_off(template, expected):
    assert render_raw(template, v=MARKUP) == expected


# -- truncated_display --------------------------------------------------------


def test_truncated_display_keeps_the_column_attributes():
    column = truncated_display("title_ar", 30)
    assert callable(column)
    assert column.__name__ == "title_ar"
    assert column.admin_order_field == "title_ar"
    assert column.short_description == "title ar"

    related = truncated_display("publisher__name_ar", 30)
    assert related.__name__ == related.admin_order_field == "publisher__name_ar"
    assert related.short_description == "name ar"

    label = gettext_lazy("Title")
    custom = truncated_display("title", 30, description=label, ordering="isbn")
    assert custom.short_description is label
    assert custom.admin_order_field == "isbn"
    assert truncated_display("slug", 30, ordering=False).admin_order_field is None

    # "__str__" is a display name, not a relation path, and cannot be sorted by.
    text = truncated_display("__str__", 30)
    assert text.__name__ == "__str__"
    assert text.short_description == "str"
    assert text.admin_order_field is None


def test_truncated_display_validates_its_arguments_up_front():
    with pytest.raises(ValueError, match="requires a field name"):
        truncated_display("", 10)
    with pytest.raises(ValueError, match="length must not be negative"):
        truncated_display("title", -1)
    with pytest.raises(ValueError, match="unit must be"):
        truncated_display("title", 10, unit="letters")
    with pytest.raises(TypeError):
        truncated_display("title", "10")


@pytest.mark.django_db
def test_truncated_display_reads_fields_relations_choices_and_methods():
    category = Category.objects.create(name="تاريخ الحضارة الإسلامية")
    book = Book.objects.create(title=TITLE, isbn="978-9953-0-0001-1", category=category)
    chapter = Chapter.objects.create(book=book, number=1, title="الفصل الأول")

    assert truncated_display("title", 6)(book) == wrapped("مُقَدِّمَة…")
    assert truncated_display("title", 2, unit="words")(book) == wrapped("مُقَدِّمَة ابن…")
    assert truncated_display("title", 6, isolate=False, ellipsis="...")(book) == "مُقَدِّ..."
    assert truncated_display("title", 99)(book) == TITLE
    assert truncated_display("book__category__name", 6)(chapter) == wrapped("تاريخ…")
    assert truncated_display("status", 4)(book) == wrapped("Dra…")  # the label of "draft"
    assert truncated_display("__str__", 6)(book) == wrapped("مُقَدِّمَة…")
    thing = Thing.objects.create(name="Deep Learning With Python")
    assert truncated_display("slug", 9, ordering=False)(thing) == wrapped("deep-lea…")
    # None, on the field or on the way to it, is left for empty_value_display.
    orphan = Book.objects.create(title="كتاب", isbn="1")
    assert truncated_display("category__name", 6)(orphan) is None
    assert truncated_display("published_on", 6)(orphan) is None


class TruncatedBookAdmin(admin.ModelAdmin):
    list_display = (truncated_display("title", 10), "isbn", truncated_display("category__name", 6))


@pytest.fixture
def books(db):
    history = Category.objects.create(name="تاريخ الحضارة")
    Book.objects.create(title="موسم الهجرة إلى الشمال", isbn="1", category=history)
    Book.objects.create(title="ألف ليلة وليلة <b>", isbn="2")
    Book.objects.create(title="الأيام", isbn="3", category=history)


def changelist(model_admin, user, **query):
    request = RequestFactory().get("/admin/testapp/book/", query)
    request.user = user
    return model_admin.get_changelist_instance(request)


def test_truncated_display_column_in_a_changelist(admin_user, books):
    cl = changelist(TruncatedBookAdmin(Book, AdminSite()), admin_user)
    # Both truncated columns are sortable, on the field they display.
    assert cl.list_display[0] == "action_checkbox"
    assert cl.get_ordering_field(cl.list_display[1]) == "title"
    assert cl.get_ordering_field(cl.list_display[3]) == "category__name"

    ascending = changelist(TruncatedBookAdmin(Book, AdminSite()), admin_user, o="1")
    assert [book.isbn for book in ascending.result_list] == ["2", "3", "1"]
    descending = changelist(TruncatedBookAdmin(Book, AdminSite()), admin_user, o="-1")
    assert [book.isbn for book in descending.result_list] == ["1", "3", "2"]


def cells(html, name):
    return re.findall(
        rf'<t[dh] class="field-{name}[^"]*">(?:<a [^>]*>)?(.*?)(?:</a>)?</t[dh]>', html
    )


def test_truncated_display_renders_in_the_admin_changelist(admin_client, books, monkeypatch):
    monkeypatch.setattr(admin.site._registry[Book], "list_display", TruncatedBookAdmin.list_display)
    monkeypatch.setattr(admin.site._registry[Book], "bidi_arabic_ordering", ())
    with translation.override("en"):
        html = admin_client.get("/admin/testapp/book/?o=1").content.decode()
    # The cells keep Django's CSS classes, are escaped once and stay balanced.
    assert cells(html, "title") == [
        wrapped("ألف ليلة …"),
        "الأيام",
        wrapped("موسم الهج…"),
    ]
    assert cells(html, "category__name") == ["-", wrapped("تاريخ…"), wrapped("تاريخ…")]
    assert "<b>" not in html.split('id="result_list"')[1]
    # The headers keep their labels and their sort links.
    title_header = re.search(
        r'<th scope="col" class="([^"]*column-title[^"]*)">(.*?)</th>', html, re.S
    )
    assert "sortable" in title_header[1] and "sorted ascending" in title_header[1]
    assert re.search(r'<a [^>]*href="\?o=-1"[^>]*>Title</a>', title_header[2])
    category_header = re.search(
        r'<th scope="col" class="([^"]*column-category__name[^"]*)">(.*?)</th>', html, re.S
    )
    assert "sortable" in category_header[1]
    assert re.search(r'<a [^>]*href="\?o=[^"]*3[^"]*"[^>]*>Name</a>', category_header[2])


def test_truncated_display_passes_through_the_bidi_mixin(admin_user, books):
    class MixedAdmin(BidiSafeAdminMixin, TruncatedBookAdmin):
        pass

    model_admin = MixedAdmin(Book, AdminSite())
    request = RequestFactory().get("/admin/testapp/book/")
    request.user = admin_user
    title, isbn, category = model_admin.get_list_display(request)
    assert title is TruncatedBookAdmin.list_display[0]
    assert category is TruncatedBookAdmin.list_display[2]
    assert isbn != "isbn"  # the mixin wraps plain field names only
    book = Book.objects.get(isbn="1")
    assert title(book) == wrapped("موسم الهج…")


def test_csv_export_reads_the_full_value_of_a_truncated_column(admin_user, books):
    model_admin = TruncatedBookAdmin(Book, AdminSite())
    request = RequestFactory().post("/admin/testapp/book/")
    request.user = admin_user
    response = export_as_csv(model_admin, request, Book.objects.filter(isbn="1"))
    text = b"".join(response.streaming_content).decode("utf-8-sig")
    assert list(csv.reader(io.StringIO(text))) == [
        ["title", "ISBN", "name"],
        ["موسم الهجرة إلى الشمال", "1", "تاريخ الحضارة"],
    ]
