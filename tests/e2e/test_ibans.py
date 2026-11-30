"""Submit a synthetic Arabic-Indic IBAN with spaces through the Arabic admin."""

import pytest

from tests.iban_samples import synthetic_iban
from tests.testapp.models import Payee

pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.e2e


def test_save_arabic_indic_iban_with_spaces_in_admin_change_form(open_admin, live_server_app):
    payee = Payee.objects.create(name="شركة النور")
    expected = synthetic_iban("SA")
    spaced = " ".join(expected[i : i + 4] for i in range(0, len(expected), 4))
    arabic_indic_spaced = spaced.lower().translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))

    page = open_admin(f"/admin/testapp/payee/{payee.pk}/change/", lang="ar")

    field = page.locator("#id_iban")
    assert page.locator("html").get_attribute("dir") == "rtl"
    assert field.get_attribute("dir") == "ltr"
    assert field.get_attribute("autocomplete") == "off"
    assert field.get_attribute("maxlength") is None

    field.fill(arabic_indic_spaced)
    page.locator('input[name="_save"]').click()
    page.wait_for_url("**/admin/testapp/payee/")

    with live_server_app.lock:
        payee.refresh_from_db()
    assert payee.iban == expected
    assert not page.js_errors
