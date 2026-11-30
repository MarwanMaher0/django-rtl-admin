"""Submit a synthetic Egyptian national ID through the Arabic admin."""

import pytest

from tests.testapp.models import Applicant

pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.e2e


def test_save_arabic_indic_egyptian_id(open_admin, live_server_app):
    from tests.national_id_samples import egyptian_id

    applicant = Applicant.objects.create(name="Test applicant")
    expected = egyptian_id()
    arabic_indic = expected.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    page = open_admin(f"/admin/testapp/applicant/{applicant.pk}/change/", lang="ar")

    field = page.locator("#id_national_id")
    assert page.locator("html").get_attribute("dir") == "rtl"
    assert field.get_attribute("dir") == "ltr"
    assert field.get_attribute("inputmode") == "numeric"
    field.fill(arabic_indic)
    page.locator('input[name="_save"]').click()
    page.wait_for_url("**/admin/testapp/applicant/")

    with live_server_app.lock:
        applicant.refresh_from_db()
    assert applicant.national_id == expected
    assert not page.js_errors
