"""Slug generation and persistence, independent of admin prepopulation."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from django.core.checks import Error
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, models
from django.db.migrations.writer import MigrationWriter
from django.test.utils import isolate_apps
from django.utils.module_loading import import_string
from django.utils.text import slugify

import django_rtl_admin
from django_rtl_admin import formatting, romanize_arabic
from django_rtl_admin.bidi import BIDI_CONTROL_CHARS
from django_rtl_admin.slugs import ArabicSlugField, arabic_slugify


def test_new_field_and_legacy_helper_public_imports():
    assert django_rtl_admin.ArabicSlugField is ArabicSlugField
    assert "ArabicSlugField" in django_rtl_admin.__all__
    assert django_rtl_admin.arabic_slugify is formatting.arabic_slugify
    assert django_rtl_admin.arabic_slugify("مُحَمَّد") == "mhmd"
    assert arabic_slugify("مُحَمَّد") == "محمد"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("أ إ آ ٱ ؤ ئ ء ة ى", "ا-ا-ا-ا-و-ي-ء-ة-ى"),
        ("ا\u0654 ا\u0655 و\u0654 ي\u0654", "ا-ا-و-ي"),
        ("مُقَـدِّمَةٌ،...الطَّبْعَةُ\tالثَّانِيَةُ", "مقدمة-الطبعة-الثانية"),
        ("---ﺍﻟﻜﺘﺎﺏ___Ｃａｆé / ﬁle!", "الكتاب-café-file"),
        ("كتاب٠١٢٣٤٥٦٧٨٩／دفتر۰۱۲۳۴۵۶۷۸۹", "كتاب0123456789-دفتر0123456789"),
        ("س🙂🙂ص ____ نص", "س-ص-نص"),
        ("عنوان #Hebrew שלום 日本語", "عنوان-hebrew-שלום-日本語"),
    ],
)
def test_unicode_mode_normalizes_script_and_collapses_separators(source, expected):
    assert arabic_slugify(source, mode="unicode") == expected
    assert arabic_slugify(expected, mode="unicode") == expected


def test_tashkeel_range_is_removed_including_superscript_alef():
    marks = "".join(chr(code) for code in range(0x064B, 0x0660)) + "\u0670"
    # Insert each mark between behs so these cannot compose into a hamza carrier.
    assert arabic_slugify("ب" + "ب".join(marks) + "ب") == "ب" * (len(marks) + 1)


def test_unicode_controls_are_removed_not_word_boundaries():
    for control in BIDI_CONTROL_CHARS:
        assert arabic_slugify(f"{control}كت{control}اب{control}", mode="unicode") == "كتاب"


@pytest.mark.parametrize(
    "source",
    [
        "مُحَمَّد",  # Written short vowels and shadda must reach the romanizer.
        "عبد الرَّحْمَن",
        "فُؤَاد",
        "Dr. \ufdf2 / Café_v2! ١٢۳۴",
    ],
)
def test_latin_mode_composes_simple_romanization_with_django_slugify(source):
    expected = slugify(romanize_arabic(source, scheme="simple"))
    assert arabic_slugify(source, mode="latin") == expected
    assert arabic_slugify(expected, mode="latin") == expected


@pytest.mark.parametrize("mode", ["unicode", "latin"])
@pytest.mark.parametrize(
    ("source", "expected"),
    [(None, ""), ("", ""), (" \t\n", ""), ("🙂!!!", ""), ("ـَّ", "arabic")],
)
def test_only_nonempty_arabic_input_gets_fallback(source, expected, mode):
    assert arabic_slugify(source, mode=mode) == expected


@pytest.mark.parametrize("mode", ["unicode", "latin"])
@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        (None, "one-two-three"),
        (13, "one-two-three"),
        (9, "one-two"),
        (7, "one-two"),
        (4, "one"),
        (2, "on"),
    ],
)
def test_length_limit_keeps_complete_segments_or_cuts_the_first(limit, expected, mode):
    assert arabic_slugify("ONE TWO THREE", mode=mode, max_length=limit) == expected


def test_unicode_max_length_counts_characters_including_for_fallback():
    assert arabic_slugify("مَكْتَبَة ضخمة", mode="unicode", max_length=3) == "مكت"
    assert arabic_slugify("ـَ", mode="unicode", max_length=3) == "ara"


def article_model(**slug_options):
    """Build in the caller's isolated app registry; never register a permanent model."""

    class SlugTestArticle(models.Model):
        title = models.CharField(max_length=100, blank=True)
        section = models.CharField(max_length=20, default="news")
        edition = models.IntegerField(default=1)
        slug = ArabicSlugField(**slug_options)

        class Meta:
            app_label = "testapp"

        def __str__(self):
            return self.title

    return SlugTestArticle


@contextmanager
def article_table(**slug_options):
    with isolate_apps("tests.testapp"):
        article = article_model(**slug_options)
        with connection.schema_editor() as editor:
            editor.create_model(article)
        try:
            yield article
        finally:
            with connection.schema_editor() as editor:
                editor.delete_model(article)


@pytest.mark.django_db(transaction=True)
def test_default_field_generates_only_when_blank_and_leaves_source_unchanged():
    with article_table(populate_from="title") as article:
        title = "أَلِف__بَاء ١٢"
        obj = article.objects.create(title=title)
        assert obj.slug == "الف-باء-12"
        obj.refresh_from_db()
        assert (obj.title, obj.slug) == (title, "الف-باء-12")
        obj.full_clean()

        obj.title = "Another title"
        obj.save()
        obj.refresh_from_db()
        assert obj.slug == "الف-باء-12"

        obj.slug = "Manually_SET"
        obj.save()
        obj.refresh_from_db()
        assert obj.slug == "Manually_SET"

        obj.slug = ""
        obj.save()
        obj.refresh_from_db()
        assert obj.slug == "another-title"
        assert article.objects.create(title=obj.title).slug == "another-title"


@pytest.mark.django_db(transaction=True)
def test_without_a_source_the_field_does_not_invent_a_slug():
    with article_table() as article:
        assert article.objects.create(title="عنوان").slug == ""
        assert article.objects.create(title="عنوان", slug="My-Slug").slug == "My-Slug"


@pytest.mark.django_db(transaction=True)
def test_scoped_generation_matches_all_scope_fields_and_excludes_own_pk():
    with article_table(populate_from="title", unique_with=("section", "edition")) as article:

        def publish(section, edition):
            return article.objects.create(title="طَبْعَة", section=section, edition=edition)

        first = publish("news", 2)
        assert first.slug == "طبعة"
        assert publish("news", 2).slug == "طبعة-2"
        assert publish("news", 1).slug == "طبعة"
        assert publish("arts", 2).slug == "طبعة"
        assert publish("news", 2).slug == "طبعة-3"

        first.slug = ""
        first.save()
        first.refresh_from_db()
        assert first.slug == "طبعة"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("scope", [(), ("section",)])
def test_global_uniqueness_beats_any_scope_and_never_rewrites_manual_values(scope):
    with article_table(populate_from="title", unique=True, unique_with=scope) as article:
        assert article.objects.create(title="one", slug="كتاب").slug == "كتاب"
        assert article.objects.create(title="كتاب", section="arts").slug == "كتاب-2"
        with pytest.raises(IntegrityError):
            article.objects.create(title="two", slug="كتاب")


@pytest.mark.django_db(transaction=True)
def test_collision_suffix_reserves_space_as_its_number_grows():
    with article_table(populate_from="title", unique=True, max_length=8) as article:
        generated = [article.objects.create(title="abcdefghij").slug for _ in range(11)]
        assert generated == [
            "abcdefgh",
            *(f"abcdef-{n}" for n in range(2, 10)),
            "abcde-10",
            "abcde-11",
        ]
        assert list(article.objects.order_by("pk").values_list("slug", flat=True)) == generated


@pytest.mark.django_db(transaction=True)
def test_latin_field_uses_written_vowels_and_checks_shortened_candidates():
    with article_table(populate_from="title", mode="latin", max_length=8, unique=True) as article:
        obj = article.objects.create(title="مُحَمَّد")
        assert obj.slug == "muhammad"
        obj.full_clean()
        # A manual reservation of the first suffixed candidate must be consulted too.
        article.objects.create(slug="muhamm-2")
        assert article.objects.create(title="مُحَمَّد").slug == "muhamm-3"


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"populate_from": "title", "unique": True},
        {
            "mode": "latin",
            "unique_with": ["section", "edition"],
            "populate_from": "title",
            "max_length": 81,
            "blank": True,
            "db_index": False,
        },
    ],
)
def test_field_roundtrips_through_migration_deconstruction(options):
    field = ArabicSlugField(**options)
    name, path, args, kwargs = field.deconstruct()
    restored = import_string(path)(*args, **kwargs)
    assert isinstance(restored, ArabicSlugField)
    assert restored.deconstruct() == (name, path, args, kwargs)
    assert restored.mode == options.get("mode", "unicode")
    assert restored.populate_from == options.get("populate_from")
    assert tuple(restored.unique_with) == tuple(options.get("unique_with", ()))
    for attribute in ("max_length", "blank", "db_index", "unique", "allow_unicode"):
        assert getattr(restored, attribute) == getattr(field, attribute)
    assert restored.allow_unicode == (restored.mode == "unicode")
    serialized, imports = MigrationWriter.serialize(field)
    assert "ArabicSlugField(" in serialized
    assert any("django_rtl_admin" in line for line in imports)


@isolate_apps("tests.testapp")
@pytest.mark.parametrize("source", [None, "title", "typo"])
def test_model_check_uses_field_check_for_populate_from(source):
    article = article_model(populate_from=source)
    issues = article.check()
    if source != "typo":
        assert not issues
        return
    assert len(issues) == 1
    issue = issues[0]
    assert isinstance(issue, Error)
    assert issue.id == "rtl_admin.E004"
    assert issue.obj is article._meta.get_field("slug")
    assert "populate_from" in issue.msg and "typo" in issue.msg


def test_field_validators_and_preview_marker_follow_the_mode():
    unicode_field = ArabicSlugField().formfield()
    latin_field = ArabicSlugField(mode="latin").formfield()
    assert unicode_field.widget.attrs["data-arabic-slug-mode"] == "unicode"
    assert latin_field.widget.attrs["data-arabic-slug-mode"] == "latin"
    assert unicode_field.clean("الف-باء-12") == "الف-باء-12"
    with pytest.raises(ValidationError):
        latin_field.clean("الف-باء-12")


@pytest.mark.django_db(transaction=True)
def test_duplicate_with_no_room_for_suffix_fails_without_writing_an_invalid_slug():
    with article_table(populate_from="title", unique=True, max_length=2) as article:
        assert article.objects.create(title="طبعة").slug == "طب"
        with pytest.raises(ValueError, match="max_length"):
            article.objects.create(title="طبعة")
        assert article.objects.count() == 1


@pytest.mark.parametrize("limit", [0, -1, 1.5, "2"])
def test_helper_rejects_invalid_length_limits(limit):
    with pytest.raises(ValueError):
        arabic_slugify("كتاب", max_length=limit)


def test_helper_rejects_unknown_mode():
    with pytest.raises(ValueError):
        arabic_slugify("كتاب", mode="icao")
