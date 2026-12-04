"""Real Django prepopulation: new Unicode/Latin targets beside a stock SlugField."""

import pytest
from django.urls import reverse

from django_rtl_admin import arabic_slugify as legacy_slugify
from django_rtl_admin.slugs import arabic_slugify
from tests.testapp.models import SlugPreview

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.slug_preview_urls")]


@pytest.mark.parametrize("site", ["plain_preview", "mixin_preview"])
def test_arabic_slug_preview(open_admin, live_server_app, site):
    page = open_admin(reverse(f"{site}:testapp_slugpreview_add"), lang="ar")
    assert page.locator("html").get_attribute("dir") == "rtl"
    # Loaded once through Django's combined form/admin Media, after the plugin.
    head_scripts = page.locator("head script[src]").evaluate_all(
        "scripts => scripts.map(s => s.src.split('/').pop())"
    )
    assert head_scripts.count("arabic-slug.js") == 1
    assert head_scripts.index("prepopulate.js") < head_scripts.index("arabic-slug.js")
    source = page.locator("#id_title")
    unicode = page.locator("#id_unicode_slug")
    latin = page.locator("#id_latin_slug")
    legacy = page.locator("#id_legacy_slug")
    title = "مُحَمَّد ١٢"
    source.press_sequentially(title)
    assert unicode.input_value() == "محمد-12"
    assert latin.input_value() == "muhammad-12"
    # Blur triggers the stock plugin even if a Unicode character did not
    # produce a keyup event. Stock URLify downcodes Arabic differently.
    source.blur()
    assert legacy.input_value() == (legacy_slugify(title) if site == "mixin_preview" else "mhmd")

    # Exercise folds, vocalized/contextual romanization, paste, segment limits,
    # Python code-point lengths (astral letters) and punctuation-only fallback.
    for value in (
        "أ إ آ ٱ ؤ ئ ء ة ى__مِئَة ١۲",
        "عَبْد الرَّحْمَن / ﷲ / فُؤَاد",
        "سياحة__Café! ﻻ ڤ ۱۲۳",
        "ـَّ",
        "🙂?!",
        "طَبْعَة أولى " * 8,
        "𐐀" * 30 + " ثانٍ",
    ):
        source.fill(value)
        assert unicode.input_value() == arabic_slugify(value, mode="unicode", max_length=40)
        assert latin.input_value() == arabic_slugify(value, mode="latin", max_length=40)

    latin.fill("manual-url")
    source.fill("أَبْواب__القِراءة ۱۲")
    assert latin.input_value() == "manual-url"
    assert unicode.input_value() == "ابواب-القراءة-12"
    page.locator('input[name="_save"]').click()
    page.wait_for_url("**" + reverse(f"{site}:testapp_slugpreview_changelist"))
    with live_server_app.lock:
        obj = SlugPreview.objects.get()
        assert (obj.unicode_slug, obj.latin_slug) == ("ابواب-القراءة-12", "manual-url")
    assert not page.js_errors


def test_blank_post_uses_model_generation_not_legacy_form_wrapper(admin_client):
    response = admin_client.post(
        reverse("mixin_preview:testapp_slugpreview_add"),
        {"title": "أَبْواب__مُحَمَّد", "unicode_slug": "", "latin_slug": "", "legacy_slug": ""},
    )
    assert response.status_code == 302
    obj = SlugPreview.objects.get()
    assert obj.unicode_slug == "ابواب-محمد"
    assert obj.latin_slug == arabic_slugify(obj.title, mode="latin")
    assert obj.legacy_slug == legacy_slugify(obj.title)
