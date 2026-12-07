"""Type a full Arabic name in the admin and read the parsed parts back."""

import pytest
from django.urls import reverse

# Imported at collection time so ``run_syncdb`` creates ``testapp_resident``
# before the first test, even when this module runs on its own.
from tests.testapp.names_models import Resident

pytest.importorskip("playwright.sync_api")

pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.names_urls")]

FULL_NAME = "محمد بن علي بن أحمد الشمري"


def test_typed_name_is_shown_in_parts_after_save(open_admin):
    page = open_admin(reverse("names_admin:testapp_resident_add"), lang="ar")
    assert page.locator("html").get_attribute("dir") == "rtl"

    # The parts are rendered on the server, so the empty add form shows none
    # and typing does not add any.
    assert page.locator(".rtl-admin-name-parts").count() == 0
    assert page.locator('link[href*="name-parts.css"]').count() == 1

    source = page.locator("#id_full_name")
    source.press_sequentially(FULL_NAME)
    assert source.input_value() == FULL_NAME
    assert page.locator(".rtl-admin-name-parts").count() == 0

    # Saving and continuing editing re-renders the form with the value, and
    # the parser's parts appear read-only underneath the input.
    page.locator('input[name="_continue"]').click()
    page.wait_for_load_state("load")

    assert page.locator("#id_full_name").input_value() == FULL_NAME
    parts = page.locator(".rtl-admin-name-parts")
    assert parts.count() == 1
    assert parts.get_attribute("dir") == "rtl"
    assert parts.get_attribute("id") == "id_full_name_parts"

    labels = parts.locator("dt")
    values = parts.locator("dd")
    assert [labels.nth(i).inner_text() for i in range(labels.count())] == [
        "الاسم الأول",
        "الأب",
        "الجد",
        "اسم العائلة",
    ]
    assert [values.nth(i).inner_text() for i in range(values.count())] == [
        "محمد",
        "علي",
        "أحمد",
        "الشمري",
    ]
    assert not page.js_errors


def test_short_column_is_shown_on_the_changelist(open_admin, live_server_app):
    page = open_admin(reverse("names_admin:testapp_resident_add"), lang="ar")
    page.locator("#id_full_name").fill(FULL_NAME)
    page.locator('input[name="_save"]').click()
    page.wait_for_url("**" + reverse("names_admin:testapp_resident_changelist") + "**")

    rows = page.locator("#result_list tbody tr")
    assert rows.count() >= 1
    row = rows.first
    assert row.locator(".field-full_name").inner_text() == FULL_NAME
    assert row.locator(".field-full_name_short").inner_text() == "محمد الشمري"
    assert page.locator("th.column-full_name_short").count() == 1
    assert not page.js_errors

    # The row came from the table run_syncdb created for this module.
    with live_server_app.lock:
        assert Resident.objects.filter(full_name=FULL_NAME).exists()
