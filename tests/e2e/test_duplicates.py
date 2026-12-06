"""Run the duplicate action through the real LTR and RTL changelists."""

import pytest

from tests.testapp.models import Contact

pytest.importorskip("playwright.sync_api")

pytestmark = pytest.mark.e2e
CHANGELIST = "/admin/testapp/contact/"


@pytest.mark.parametrize(
    ("lang", "direction", "action_label", "group_label"),
    [
        ("en", "ltr", "Find possible duplicates", "Duplicate group 1"),
        ("ar", "rtl", "البحث عن التكرارات المحتملة", "مجموعة التكرارات 1"),
    ],
)
def test_duplicate_action_links_to_both_spellings(
    settings, open_admin, lang, direction, action_label, group_label
):
    settings.ROOT_URLCONF = "tests.duplicate_urls"
    arabic = Contact.objects.create(name="عَبْد الرَّحْمَن")
    latin = Contact.objects.create(name="Abdulrahman")
    unselected = Contact.objects.create(name="Abd al-Rahman")
    page = open_admin(CHANGELIST, lang=lang, width=360)
    rows = page.locator("#result_list tbody tr")
    for contact in (arabic, latin):
        rows.filter(has_text=contact.name).locator("input.action-select").check()
    actions = page.locator("#changelist-form .actions")
    actions.locator("select[name=action]").select_option(label=action_label)
    actions.locator("button[type=submit]").first.click()

    assert page.locator("html").get_attribute("dir") == direction
    assert page.get_by_role("heading", name=action_label, exact=True).is_visible()
    group = page.get_by_role("table", name=group_label, exact=True)
    assert group.is_visible()
    results = page.locator("#content-main .results")
    assert page.locator("#content-main [style]").count() == 0
    assert results.evaluate("el => getComputedStyle(el).overflowX") == "auto"
    assert group.evaluate("el => getComputedStyle(el).direction") == direction
    assert group.evaluate("el => el.offsetWidth >= el.parentElement.clientWidth")
    for contact in (arabic, latin):
        link = group.get_by_role("link", name=contact.name, exact=True)
        assert link.get_attribute("href") == f"{CHANGELIST}{contact.pk}/change/"
    assert group.get_by_role("link", name=unselected.name).count() == 0
    scores = group.locator("tbody tr td:last-child").all_text_contents()
    assert [score.replace(",", ".") for score in scores] == ["1.00", "1.00"]
    assert not page.js_errors
