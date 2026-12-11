import pytest
from django.contrib.admin.models import LogEntry
from django.urls import reverse

from tests.testapp.models import Thing

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize(
    ("language", "confirm_label"),
    [("en", "Confirm text fixes"), ("ar", "تأكيد تصحيح النصوص")],
)
def test_review_and_confirm_text_fix(
    open_admin, live_server_app, settings, language, confirm_label
):
    settings.ROOT_URLCONF = "tests.textfix_urls"
    with live_server_app.lock:
        row = Thing.objects.create(name="کتــاب  الحكمة\u200b")

    url = reverse("textfix:testapp_thing_changelist")
    page = open_admin(url, lang=language)
    page.locator(f'input[name="_selected_action"][value="{row.pk}"]').check()
    page.locator('select[name="action"]').select_option("review_text_issues")
    page.locator('button[name="index"]').click()

    table = page.locator(".textfix-table")
    assert table.is_visible()
    assert table.get_by_role("cell", name="کتــاب الحكمة[U+200B]", exact=True).is_visible()
    assert table.get_by_text("كتاب الحكمة", exact=True).is_visible()
    assert table.get_by_text("letter_variant, tatweel, whitespace, zero_width").is_visible()
    assert table.get_by_role("link").get_attribute("href") == reverse(
        "textfix:testapp_thing_change", args=[row.pk]
    )
    with live_server_app.lock:
        row.refresh_from_db()
        assert row.name == "کتــاب  الحكمة\u200b"
        assert not LogEntry.objects.exists()

    page.get_by_role("button", name=confirm_label).click()
    page.wait_for_load_state("load")
    assert page.locator(".messagelist .success").is_visible()
    assert page.get_by_role("link", name="كتاب الحكمة", exact=True).is_visible()
    assert not page.js_errors
    with live_server_app.lock:
        row.refresh_from_db()
        assert row.name == "كتاب الحكمة"
        assert LogEntry.objects.get().object_id == str(row.pk)
