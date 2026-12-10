"""Word counts, WPM arithmetic, localized labels, and the template library."""

from dataclasses import FrozenInstanceError

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.template import Context, Template
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin.readtime import (
    DEFAULT_READING_WPM,
    ReadingTime,
    ReadingTimeAdminMixin,
    count_words,
    format_reading_time,
    reading_time,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(None, 0, id="none"),
        pytest.param("", 0, id="empty"),
        pytest.param(" \n\r\t\v\f", 0, id="ascii-whitespace"),
        pytest.param("\u00a0\u2003\u202f", 0, id="unicode-whitespace"),
        pytest.param("مرحبا\u00a0بكم\u2003اليوم\u202fهنا", 4, id="unicode-space-boundaries"),
        pytest.param("أهلاً  وسهلاً\nبكم\tجميعاً", 4, id="multiple-whitespace"),
        pytest.param("word", 1, id="english"),
        pytest.param("كتاب", 1, id="arabic"),
        pytest.param("你好 世界", 2, id="han-runs"),
        pytest.param("Привет мир", 2, id="cyrillic"),
        pytest.param("שלום עולם", 2, id="hebrew"),
        pytest.param("مُقَدِّمَةٌ فِي التَّارِيخِ", 3, id="tashkeel"),
        pytest.param("\u064e\u0650\u064f\u0651", 0, id="only-tashkeel"),
        pytest.param("قُرْآن،حَدِيث", 2, id="tashkeel-adjacent-to-punctuation"),
        pytest.param("cafe\u0301 nai\u0308ve", 2, id="latin-combining-marks"),
        pytest.param("الـعـربـيـة جـمـيـلـة", 2, id="tatweel-inside-words"),
        pytest.param("ـــ", 0, id="only-tatweel"),
        pytest.param("ـكتابـ", 1, id="leading-trailing-tatweel"),
        pytest.param("وَبِالْبَيْتِ فَسَنَكْتُبُ", 2, id="attached-arabic-prefixes"),
        pytest.param("مي\u200cروم", 1, id="zwnj"),
        pytest.param("كتا\u200dب", 1, id="zwj"),
        pytest.param("\u200c\u200d", 0, id="only-join-controls"),
        pytest.param("قر\u200fاءة \u2067كتاب\u2069", 2, id="bidi-controls"),
        pytest.param("ك\ufe77تاب", 1, id="presentation-form-vowel-mark"),
        pytest.param("أول،ثان", 2, id="arabic-comma"),
        pytest.param("أول؛ثان", 2, id="arabic-semicolon"),
        pytest.param("أول؟ثان", 2, id="arabic-question-mark"),
        pytest.param("أول۔ثان", 2, id="arabic-full-stop"),
        pytest.param("«الكتاب» (الثاني)", 2, id="quoted-words"),
        pytest.param("؟،؛۔…!", 0, id="only-punctuation"),
        pytest.param("well-known", 2, id="hyphen"),
        pytest.param("word—word", 2, id="em-dash"),
        pytest.param("snake_case", 1, id="underscore"),
        pytest.param("U.S.A.", 1, id="dotted-abbreviation"),
        pytest.param("v2.0", 1, id="dotted-version"),
        pytest.param("2.0beta 2_عربي.٣", 2, id="digit-leading-joined-runs"),
        pytest.param("د.أحمد،أول_ثان", 2, id="arabic-joined-runs"),
        pytest.param(".word_ _word.", 2, id="peripheral-connectors"),
        pytest.param("one..two three__four", 4, id="consecutive-connectors"),
        pytest.param("_ ... ___", 0, id="connectors-without-letters-or-digits"),
        pytest.param("It's John's", 2, id="straight-apostrophes"),
        pytest.param("l’été I’m", 2, id="curly-apostrophes"),
        pytest.param("'quoted' ’word’", 2, id="quotes-are-not-words"),
        pytest.param("a'2 2'a", 4, id="apostrophe-needs-two-letters"),
        pytest.param("a'Ⅲ Ⅲ'a", 4, id="apostrophe-also-separates-letter-from-nondecimal-numeral"),
        pytest.param("🚀💡🚲", 0, id="only-emoji"),
        pytest.param("إقلاع🚀هبوط", 2, id="emoji-between-words"),
        pytest.param("إصدار Django 5", 3, id="mixed-scripts-with-spaces"),
        pytest.param("Djangoعربي123", 1, id="mixed-script-alphanumeric-run"),
        pytest.param("A1 B٢", 2, id="letters-and-both-digit-sets"),
        pytest.param("123 456", 2, id="western-integers"),
        pytest.param("١٢٣ ٤٥٦", 2, id="arabic-indic-integers"),
        pytest.param("۱۲۳ ۴۵۶", 2, id="extended-arabic-indic-integers"),
        pytest.param("3.14 0.25", 2, id="western-decimals"),
        pytest.param("٣٫١٤ ٠٫٢٥", 2, id="arabic-indic-decimals"),
        pytest.param("1,234.56 12,345,678", 2, id="western-digit-grouping"),
        pytest.param("١٬٢٣٤٫٥٦ ١٢٬٣٤٥٬٦٧٨", 2, id="arabic-digit-grouping"),
        pytest.param("١,٢٣٤", 1, id="western-comma-with-arabic-indic-digits"),
        pytest.param("1,2,3", 3, id="comma-separated-integers"),
        pytest.param("1,23", 2, id="comma-before-two-digits"),
        pytest.param("1,2345", 2, id="comma-before-four-digits"),
        pytest.param("١،٢٣٤", 2, id="arabic-comma-is-punctuation-not-grouping"),
        pytest.param("1, 234", 2, id="grouping-cannot-cross-space"),
        pytest.param("١٫أ ب٬٢", 4, id="numeric-separator-needs-digits"),
        pytest.param("http://example.com/a", 1, id="http-url"),
        pytest.param("https://example.com/a?q=2&lang=ar#intro", 1, id="https-query-and-fragment"),
        pytest.param("ftp://example.com/archive/file.zip", 1, id="ftp-url"),
        pytest.param("www.example.com/path", 1, id="www-url"),
        pytest.param("example.com", 1, id="bare-domain"),
        pytest.param("https://example.com:8443/مقال", 1, id="url-with-port-and-arabic-path"),
        pytest.param("http://[::1]:8000/index", 1, id="url-with-ipv6"),
        pytest.param("(https://example.com/a_(b)), next", 2, id="url-with-parentheses"),
        pytest.param("رابط،https://example.com،آخر", 3, id="arabic-commas-around-url"),
        pytest.param("زر https://example.com/go؟ثم تابع", 4, id="arabic-question-mark-after-url"),
        pytest.param("https://example.com/go۔ثم", 2, id="arabic-full-stop-after-url"),
        pytest.param("(https://example.com/a), next", 2, id="punctuation-around-url"),
        pytest.param("user@example.com", 1, id="email"),
        pytest.param("first.last+tag@sub.example.co.uk", 1, id="email-with-subdomain-and-tag"),
        pytest.param("راسل؛user@example.com؛الآن", 3, id="arabic-semicolons-around-email"),
        pytest.param("user@example.com و https://example.com/", 3, id="mixed-url-and-email"),
        pytest.param("<em>مرحبا</em> بالعالم", 2, id="html-tags"),
        pytest.param('<p class="ignored words">نص</p>', 1, id="html-attributes"),
        pytest.param("مر<strong>حـ</strong>با", 1, id="html-inline-word-fragments"),
        pytest.param("<b>نص</b><i>متصل</i>", 1, id="adjacent-inline-elements"),
        pytest.param("<p>نص</p><p>آخر</p>", 2, id="adjacent-paragraphs"),
        pytest.param("<ul><li>أول</li><li>ثان</li></ul>", 2, id="adjacent-list-items"),
        pytest.param("أول<br>ثان<br />ثالث", 3, id="html-line-breaks"),
        pytest.param("<DIV>نص</DIV><DIV>آخر</DIV>", 2, id="uppercase-block-tags"),
        pytest.param(
            "<script>hidden text</script><style>.fake { display: none }</style>",
            0,
            id="hidden-html",
        ),
        pytest.param("مر<script>hidden text</script>حبا", 1, id="script-does-not-insert-space"),
        pytest.param("أول<!-- hidden text --> وثان", 2, id="html-comments"),
        pytest.param("one&nbsp;two &amp; three", 3, id="named-html-entities"),
        pytest.param("&#x0645;&#1585;&#1581;&#1576;&#1575;", 1, id="numeric-html-entities"),
        pytest.param("one&#32;two&#x20;three", 3, id="numeric-space-entities"),
        pytest.param("&lt;b&gt;word&lt;/b&gt;", 3, id="decoded-tags-remain-literal"),
        pytest.param("&amp;nbsp;", 1, id="entity-decoded-once"),
        pytest.param("one &unknownEntity; two", 3, id="unknown-html-entity-remains-literal"),
        pytest.param("<p>unclosed text", 2, id="unclosed-html-element"),
        pytest.param("a < b and c > d", 5, id="angle-brackets-in-plain-text"),
    ],
)
def test_count_words(text, expected):
    assert count_words(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("<p>مرحبا</p>", 3),
        ("<script>hidden text</script>", 4),
        ("word&nbsp;word", 3),
        ("أول<br>ثان", 3),
    ],
)
def test_count_words_can_treat_markup_as_literal_text(text, expected):
    assert count_words(text, strip_html=False) == expected


def test_public_reading_time_exports():
    for public in (
        ReadingTime,
        count_words,
        reading_time,
        format_reading_time,
        ReadingTimeAdminMixin,
    ):
        assert getattr(django_rtl_admin, public.__name__) is public
    assert django_rtl_admin.DEFAULT_READING_WPM == DEFAULT_READING_WPM == 200
    assert "DEFAULT_READING_WPM" in django_rtl_admin.__all__


@pytest.mark.parametrize(
    ("words", "wpm", "minutes", "seconds"),
    [
        (0, 200, 0, 0),
        (1, 200, 0, 1),  # nonempty text takes at least one second
        (5, 200, 0, 1),  # 1.5 seconds rounds down
        (10, 200, 0, 3),
        (196, 200, 0, 58),
        (199, 200, 0, 59),
        (200, 200, 1, 0),
        (201, 200, 1, 0),
        (204, 200, 1, 1),
        (399, 200, 1, 59),
        (400, 200, 2, 0),
        (125, 60, 2, 5),
        (3, 2, 1, 30),
        (1, 10**25, 0, 1),  # cheap with integer arithmetic, even at immense speeds
    ],
)
def test_reading_time_boundaries(words, wpm, minutes, seconds):
    assert reading_time("كلمة " * words, wpm=wpm) == ReadingTime(words, minutes, seconds)


def test_reading_time_only_counts_visible_words_by_default():
    text = "<p>word</p><script>hidden</script>"
    assert reading_time(text, wpm=60) == ReadingTime(1, 0, 1)
    assert reading_time(text, wpm=60, strip_html=False) == ReadingTime(6, 0, 6)
    assert reading_time("<p>&nbsp;</p><script>hidden</script>") == ReadingTime(0, 0, 0)


def test_missing_text_has_an_empty_estimate():
    assert count_words(None, strip_html=False) == 0
    assert reading_time(None) == ReadingTime(words=0, minutes=0, seconds=0)


def test_reading_time_result_is_frozen():
    result = reading_time("One word")
    assert result == ReadingTime(words=2, minutes=0, seconds=1)
    with pytest.raises(FrozenInstanceError):
        result.words = 0


def test_reading_time_uses_project_wpm_with_a_per_call_override(settings):
    text = "word " * 100
    assert reading_time(text) == ReadingTime(100, 0, 30)
    settings.RTL_ADMIN_READING_WPM = 100
    assert reading_time(text) == ReadingTime(100, 1, 0)
    assert reading_time(text, wpm=50) == ReadingTime(100, 2, 0)
    assert reading_time(text) == ReadingTime(100, 1, 0)


@pytest.mark.parametrize("bad_wpm", [0, -10, True, False, 200.0, "200", []])
def test_reading_time_rejects_a_bad_explicit_wpm(bad_wpm):
    with pytest.raises(ValueError):
        reading_time("text", wpm=bad_wpm)


@pytest.mark.parametrize("bad_wpm", [0, -10, True, False, 200.0, "200", [], None])
def test_reading_time_names_a_misconfigured_project_setting(settings, bad_wpm):
    settings.RTL_ADMIN_READING_WPM = bad_wpm
    with pytest.raises(ImproperlyConfigured, match="RTL_ADMIN_READING_WPM"):
        reading_time("text")
    assert reading_time("text", wpm=1) == ReadingTime(1, 1, 0)


@pytest.mark.parametrize(
    ("minutes", "english", "arabic"),
    [
        (0, "less than a minute", "أقل من دقيقة"),
        (1, "1 minute", "دقيقة"),
        (2, "2 minutes", "دقيقتان"),
        (3, "3 minutes", "٣ دقائق"),
        (10, "10 minutes", "١٠ دقائق"),
        (11, "11 minutes", "١١ دقيقةً"),
        (100, "100 minutes", "١٠٠ دقيقة"),
    ],
)
def test_format_reading_time_uses_requested_language(minutes, english, arabic):
    with override("ar"):
        assert format_reading_time(minutes, language="en") == english
    with override("en"):
        assert format_reading_time(minutes, language="ar") == arabic


@pytest.mark.parametrize(
    ("language", "label"), [("ar", "٣ دقائق"), ("ar-eg", "٣ دقائق"), ("en", "3 minutes")]
)
def test_format_reading_time_uses_active_language(language, label):
    with override(language):
        assert format_reading_time(3) == label


@pytest.mark.parametrize(("language", "label"), [("de", "2 Minuten"), ("ur", "2 منٹ")])
def test_format_reading_time_localizes_minutes_in_other_languages(language, label):
    assert format_reading_time(2, language=language) == label


@pytest.mark.parametrize(("language", "expected"), [("en", "2 minutes"), ("ar", "دقيقتان")])
def test_template_filter_counts_html_text_and_localizes(language, expected):
    template = Template("{% load rtl_readtime %}{{ value|reading_time }}")
    text = "<p>" + "قِرَاءَة " * 400 + "</p><script>hidden</script>"
    with override(language):
        assert template.render(Context({"value": text})) == expected


@pytest.mark.parametrize(
    ("argument", "speed"), [("100", None), ('"100"', None), ("speed", 100), ("speed", "100")]
)
def test_template_filter_can_override_project_wpm(settings, argument, speed):
    settings.RTL_ADMIN_READING_WPM = 400
    template = Template("{% load rtl_readtime %}{{ value|reading_time:" + argument + " }}")
    with override("en"):
        assert template.render(Context({"value": "word " * 200, "speed": speed})) == "2 minutes"


@pytest.mark.parametrize("argument", ['""', '"abc"', '"0"', '"-1"', "0", "-1"])
def test_template_filter_ignores_invalid_wpm_arguments(settings, argument):
    template = Template("{% load rtl_readtime %}{{ value|reading_time:" + argument + " }}")
    context = Context({"value": "word " * 200})
    with override("en"):
        # No project override: the default is 200 WPM.
        assert template.render(context) == "1 minute"
        settings.RTL_ADMIN_READING_WPM = 100
        assert template.render(context) == "2 minutes"


def test_template_filter_uses_whole_minutes_and_project_wpm(settings):
    settings.RTL_ADMIN_READING_WPM = 100
    template = Template("{% load rtl_readtime %}{{ value|reading_time }}")
    with override("en"):
        assert template.render(Context({"value": "word " * 99})) == "less than a minute"
        assert template.render(Context({"value": "word " * 100})) == "1 minute"
        assert template.render(Context({"value": ""})) == "less than a minute"
