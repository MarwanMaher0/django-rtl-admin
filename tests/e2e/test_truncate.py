"""Where the ellipsis of a truncated changelist cell is drawn, in a real browser."""

from __future__ import annotations

import pytest
from django.contrib import admin

from django_rtl_admin import truncated_display
from django_rtl_admin.bidi import FSI, PDI
from tests.testapp.models import Chapter

pytest.importorskip("playwright.sync_api")

pytestmark = pytest.mark.e2e

CHANGELIST = "/admin/testapp/chapter/"

# Bounding boxes of the ellipsis and of the letters around it.  Each character
# is measured on its own through a Range, so the result is where the browser's
# bidi algorithm actually put it, not where it sits in the string.
GLYPH_BOXES = """
el => {
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node = walker.nextNode();
  while (node && !node.data.includes("\\u2026")) node = walker.nextNode();
  const box = (start) => {
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, start + 1);
    const r = range.getBoundingClientRect();
    return {left: r.left, right: r.right, width: r.width};
  };
  const index = node.data.indexOf("\\u2026");
  const letters = [];
  for (let i = 0; i < node.data.length; i++) {
    if (i === index || /[\\u2066-\\u2069\\s]/.test(node.data[i])) continue;
    const r = box(i);
    if (r.width > 0) letters.push(r);
  }
  return {
    text: node.data,
    ellipsis: box(index),
    left: Math.min(...letters.map(r => r.left)),
    right: Math.max(...letters.map(r => r.right)),
  };
}
"""


def test_truncated_arabic_title_keeps_its_ellipsis_on_the_left(
    open_admin, e2e_data, monkeypatch, snapshot
):
    monkeypatch.setattr(
        admin.site._registry[Chapter], "list_display", (truncated_display("title", 14), "number")
    )
    titles = {
        # Arabic with harakat: the cut must not strand a mark.
        10: ("مُقَدِّمَةُ الْكِتَابِ وَفُصُولُهُ الْأُولَى", "مُقَدِّمَةُ الْكِتَابِ …"),
        # The cut lands inside a Latin run in an Arabic title.
        11: ("دليل Django REST Framework للمبتدئين", "دليل Django R…"),
        # An English title in the same RTL changelist.
        12: ("A Very Long English Chapter Title", "A Very Long E…"),
    }
    for number, (title, _expected) in titles.items():
        Chapter.objects.create(book=e2e_data["book"], number=number, title=title)

    # The Arabic page is right-to-left; the English one shows the same cells
    # in a left-to-right page, where an unisolated ellipsis would jump right.
    for lang, direction in (("ar", "rtl"), ("en", "ltr")):
        page = open_admin(CHANGELIST, lang=lang)
        assert page.locator("html").get_attribute("dir") == direction
        rows = page.locator("#result_list tbody tr")
        boxes = {}
        for number, (_title, expected) in titles.items():
            row = rows.filter(has=page.locator(".field-number", has_text=str(number)))
            boxes[number] = row.locator(".field-title").evaluate(GLYPH_BOXES)
            assert boxes[number]["text"] == FSI + expected + PDI
            assert boxes[number]["ellipsis"]["width"] > 0

        for number in (10, 11):
            # Left of every letter, the Latin ones included: the end of an
            # Arabic line.
            assert boxes[number]["ellipsis"]["right"] <= boxes[number]["left"] + 0.5, (lang, number)
        # English text ends on the right, even in the RTL changelist.
        assert boxes[12]["ellipsis"]["left"] >= boxes[12]["right"] - 0.5, lang
        if lang == "ar":
            snapshot(page, "truncated-titles")
        assert not page.js_errors
