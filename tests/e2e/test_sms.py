"""Type Arabic into the SMS widget and watch the counter switch to UCS-2."""

import pytest
from django.urls import reverse

pytest.importorskip("playwright.sync_api")
pytestmark = [pytest.mark.e2e, pytest.mark.urls("tests.testapp.sms_urls")]


def test_sms_counter_switches_to_ucs2(open_admin):
    add_url = reverse("sms_admin:testapp_smsmessage_add")
    page = open_admin(add_url, lang="ar")
    assert page.locator("html").get_attribute("dir") == "rtl"

    body = page.locator("#id_body")
    counter = page.locator('[data-sms-counter][data-sms-for="id_body"]')
    assert counter.count() == 1
    # Server-rendered initial count is readable before typing.
    assert "GSM-7" in counter.inner_text()

    body.fill("Hello")
    assert "GSM-7" in counter.inner_text()
    assert counter.get_attribute("data-encoding") == "gsm7"

    # Typing Arabic switches the encoding and shrinks the segment budget.
    body.fill("مرحبا بالعالم")
    page.wait_for_function(
        "document.querySelector('[data-sms-counter][data-sms-for=\"id_body\"]')"
        ".getAttribute('data-encoding') === 'ucs2'"
    )
    assert "UCS-2" in counter.inner_text()
    assert counter.get_attribute("data-segments") == "1"

    # 71 Arabic characters need two UCS-2 segments (70 + 67 boundaries).
    body.fill("م" * 71)
    page.wait_for_function(
        "document.querySelector('[data-sms-counter][data-sms-for=\"id_body\"]')"
        ".getAttribute('data-segments') === '2'"
    )
    assert "UCS-2" in counter.inner_text()
    assert "2" in counter.inner_text()
    assert not page.js_errors


def test_sms_counter_js_boundaries_extensions_and_astral(open_admin):
    """Drive the real counter script in the browser over every boundary.

    Each case fills the textarea (firing the script's ``input`` handler) and
    waits until the counter's data attributes match the values the Python
    ``sms_info`` implementation returns for the same text.
    """
    add_url = reverse("sms_admin:testapp_smsmessage_add")
    page = open_admin(add_url, lang="en")
    body = page.locator("#id_body")
    counter = page.locator('[data-sms-counter][data-sms-for="id_body"]')
    assert counter.count() == 1

    cases = [
        # (text, encoding, length, segments, remaining)
        ("", "gsm7", 0, 0, 160),
        ("Hello", "gsm7", 5, 1, 155),
        ("a" * 160, "gsm7", 160, 1, 0),  # GSM-7 single limit
        ("a" * 161, "gsm7", 161, 2, 145),
        ("a" * 306, "gsm7", 306, 2, 0),  # 2 x 153 concatenated limit
        ("a" * 307, "gsm7", 307, 3, 152),
        ("€", "gsm7", 2, 1, 158),  # extension character counts as 2
        ("{x}", "gsm7", 5, 1, 155),  # two extension characters plus ``x``
        ("€" * 80, "gsm7", 160, 1, 0),
        ("€" * 81, "gsm7", 162, 2, 144),
        ("مرحبا بالعالم", "ucs2", 13, 1, 57),  # Arabic forces UCS-2
        ("سلام دنیا", "ucs2", 9, 1, 61),  # Persian forces UCS-2
        ("it’s", "ucs2", 4, 1, 66),  # one curly quote forces UCS-2
        ("م" * 70, "ucs2", 70, 1, 0),  # UCS-2 single limit
        ("م" * 71, "ucs2", 71, 2, 63),
        ("م" * 134, "ucs2", 134, 2, 0),  # 2 x 67 concatenated limit
        ("م" * 135, "ucs2", 135, 3, 66),
        ("😀", "ucs2", 2, 1, 68),  # astral emoji counts as 2 UTF-16 units
        ("Hi 😀", "ucs2", 5, 1, 65),
        ("😀" * 35, "ucs2", 70, 1, 0),
        ("😀" * 36, "ucs2", 72, 2, 62),
    ]
    for text, encoding, length, segments, remaining in cases:
        body.fill(text)
        page.wait_for_function(
            """([encoding, length, segments, remaining]) => {
              const counter = document.querySelector(
                '[data-sms-counter][data-sms-for="id_body"]'
              );
              return counter &&
                counter.getAttribute('data-encoding') === encoding &&
                counter.getAttribute('data-length') === length &&
                counter.getAttribute('data-segments') === segments &&
                counter.getAttribute('data-remaining') === remaining;
            }""",
            arg=[encoding, str(length), str(segments), str(remaining)],
        )
        label = "GSM-7" if encoding == "gsm7" else "UCS-2"
        assert label in counter.inner_text(), repr(text)
        assert counter.get_attribute("data-encoding") == encoding, repr(text)
        assert counter.get_attribute("data-length") == str(length), repr(text)
        assert counter.get_attribute("data-segments") == str(segments), repr(text)
        assert counter.get_attribute("data-remaining") == str(remaining), repr(text)
    assert not page.js_errors
