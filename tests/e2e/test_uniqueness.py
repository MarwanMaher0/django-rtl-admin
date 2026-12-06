"""Add a name that differs from an existing one only by tashkeel and see the error."""

import pytest
from django.urls import reverse

from tests.testapp.models import Publisher

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.uniqueness_urls")]

FSI, PDI = "\u2068", "\u2069"


@pytest.mark.parametrize(
    ("lang", "direction", "message"),
    [
        ("en", "ltr", f"Publisher with this name already exists: “{FSI}محمد علي{PDI}”."),
        ("ar", "rtl", f"Publisher بهذا name موجود مسبقًا: «{FSI}محمد علي{PDI}»."),
    ],
)
def test_duplicate_differing_only_by_tashkeel_is_rejected(
    open_admin, live_server_app, snapshot, lang, direction, message
):
    with live_server_app.lock:
        Publisher.objects.create(name="محمد علي")

    add_url = reverse("uniqueness_admin:testapp_publisher_add")
    page = open_admin(add_url, lang=lang)
    assert page.locator("html").get_attribute("dir") == direction

    page.locator("#id_name").fill("مُحَمَّد عَلِيّ")
    page.locator('input[name="_save"]').click()
    page.wait_for_load_state("load")

    error = page.locator(".form-row.field-name .errorlist li")
    error.wait_for()
    assert error.text_content() == message
    assert page.locator(".errornote").count() == 1
    assert page.url.endswith(add_url)
    assert page.locator("#id_name").input_value() == "مُحَمَّد عَلِيّ"
    assert not page.js_errors
    snapshot(page, f"duplicate-{lang}")

    with live_server_app.lock:
        assert list(Publisher.objects.values_list("name", flat=True)) == ["محمد علي"]
