"""Phonetic matching, bounded scans, and the admin duplicate report."""

from itertools import combinations, product
from time import process_time

import pytest
from django.apps import apps
from django.contrib import admin
from django.contrib.admin import AdminSite, ModelAdmin
from django.contrib.auth.models import Permission
from django.core.checks import run_checks
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from django_rtl_admin import DuplicateFinderAdminMixin, find_duplicates, name_key, name_similarity
from django_rtl_admin.checks import check_duplicate_fields
from django_rtl_admin.romanize import romanize_arabic

from .duplicate_urls import site
from .testapp.models import Contact, Thing


@pytest.fixture
def report_url(settings):
    settings.ROOT_URLCONF = "tests.duplicate_urls"
    return reverse("duplicate_admin:testapp_contact_changelist")


@pytest.mark.parametrize(
    ("variants", "key"),
    [
        (("مُحَـمَّد", "محمد", "محممد", "Mohamed", "Mohammed", "Muhammad", "Muḥammad"), "mhmd"),
        (("مَحْمُود", "محمود", "Mahmoud", "Mahmud"), "mhmud"),
        (("أحمد", "إحمد", "آحمد", "ٱحمد", "احمد", "ا\u0654حمد", "Ahmed"), "ahmd"),
        (("مؤمن", "مومن", "مءمن", "Mu’min"), "mn"),
        (("عائشة", "عايشة", "Aïsha", "ʿĀʾišah"), "ash"),
        (("فاطمة", "فاطمه", "Fatimah", "Fatima"), "ftm"),
        (("مصطفى", "مصطفي", "مصطفی", "Moustafa"), "mstf"),
        (("ليلى", "ليلي", "Layla", "Leila"), "lil"),
        (("علي", "على", "عَلِيّ", "Ali", "Aly"), "al"),
        (("يوسف", "Yusuf", "Youssef", "Yousef"), "ysf"),
        (("حسين", "حُسَيْن", "Hussein", "Hossein"), "hsin"),
        (("الحسن", "حسن", "Al-Hassan", "Alhassan", "El Hassan"), "hsn"),
        (("مركز النور", "مركز نور", "Markaz Al-Nour", "Markaz an-Nour"), "mrkznr"),
        (("سعيد بن زيد", "سعيد ابن زيد", "سعيد زيد", "Saeed ibn Zaid", "Saeed ben Zaid"), "sidzid"),
        (("سارة بنت زيد", "سارة زيد", "Sara bint Zaid"), "srzid"),
        (("أبو زيد", "زيد", "Abou Zaid"), "zid"),
        (
            (
                "عبد الرحمن",
                "عبدالرحمن",
                "Abd al-Rahman",
                "Abdulrahman",
                "Abd ar-Rahman",
                "Abdurrahman",
                "Abd ul-Rahman",
                "Abdel Rahman",
            ),
            "abdrhmn",
        ),
        (("عبد الله", "عبدالله", "عبد ﷲ", "Abd Allah", "Abdullah"), "abdal"),
        (("ﺧﺎﻟﺪ", "خالد", "Khālid", "Ḫālid"), "khld"),
        (("الشرق", "شرق", "Ash-Sharq", "Shsharq"), "shrq"),
    ],
)
def test_name_key_normalizes_real_names(variants, key):
    for value in variants:
        assert name_key(value) == key, value
        assert name_key(romanize_arabic(value, scheme="simple")) == key, value
    for left, right in combinations(variants, 2):
        assert name_similarity(left, right) == 1.0


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (("Mohamed", "Muhammad", "Mohammed", "محمد", "مُحَمَّد"), ("Mahmoud", "محمود", "مَحْمُود")),
        (("Ahmed", "أحمد", "أَحْمَد"), ("Hamed", "حامد", "حَامِد")),
        (("Said", "سعيد", "سَعِيد"), ("Saad", "سعد", "سَعْد")),
    ],
)
def test_distinct_names_score_below_default_threshold_across_scripts(left, right):
    for a, b in product(left, right):
        assert name_similarity(a, b) < 0.85, (a, b)


@pytest.mark.parametrize("value", [None, "", "  ـ.  ", "ابن", "ae"])
def test_empty_keys_are_not_matches(value):
    assert name_key(value) == ""
    assert name_similarity(value, value) == 0.0
    assert name_similarity("Ahmed", value) == name_similarity(value, "Ahmed") == 0.0


def test_similarity_is_symmetric_and_ranks_a_fixed_list():
    query = "مُحَمَّد عَبْد الرَّحْمَن"
    candidates = ["Mohamed Abdulrahman", "Muhammad Abdulrahim", "Muhammad", "Layla"]
    scores = [name_similarity(query, candidate) for candidate in candidates]
    assert scores == sorted(scores, reverse=True)
    assert len(set(scores)) == len(scores)
    assert scores[0] == 1.0
    assert scores[-1] == 0.0
    assert scores == [name_similarity(candidate, query) for candidate in candidates]


@pytest.mark.django_db
def test_threshold_is_inclusive_and_components_can_link_through_an_alias():
    a = Thing.objects.create(name="محمد عبد الرحمن")
    b = Thing.objects.create(name="Mohamed Abdulrahman", name_ar="Khaled Mansour")
    c = Thing.objects.create(name="Khaled Mansouri", name_ar="Khaled Mansour Haddad")
    d = Thing.objects.create(name="محمد عبد الرحيم")
    Thing.objects.create(name="  ", name_ar="ابن")
    rows = Thing.objects.order_by("pk")
    fields = ("name", "name_ar")
    score = name_similarity(a.name, d.name)
    assert 0 < score < 1
    (group,) = find_duplicates(rows, fields, threshold=score)
    assert [match.obj for match in group.matches] == [a, b, c, d]
    assert [match.score for match in group.matches] == [1, 1, 1, score]
    (group,) = find_duplicates(rows, fields, threshold=1.0)
    assert [match.obj for match in group.matches] == [a, b, c]


@pytest.mark.django_db
def test_blocking_keeps_equal_keys_even_across_fields_and_short_keys():
    a = Thing.objects.create(name="ميا", name_ar="Mia")
    b = Thing.objects.create(name="Other", name_ar="Mia")
    Thing.objects.create(name="Olga")  # Different prefix: not compared even at threshold zero.
    assert name_key(a.name) == name_key(b.name_ar) == "m"
    (group,) = find_duplicates(Thing.objects.order_by(), ("name", "name_ar"), threshold=0)
    assert [match.obj for match in group.matches] == [a, b]
    assert [match.score for match in group.matches] == [1.0, 1.0]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("digraph", "single"),
    [
        ("Khaled", "Kaled"),
        ("Khalid", "Kalid"),
        ("Sharif", "Sarif"),
        ("Thabit", "Tabit"),
        ("Dhafir", "Dafir"),
        ("Ghalib", "Galib"),
    ],
)
def test_leading_digraph_spellings_match_at_the_default_threshold(digraph, single):
    # Compare the longer spelling second to exercise lookup in both spellings' common block.
    first = Contact.objects.create(name=single)
    second = Contact.objects.create(name=digraph)
    rows = Contact.objects.order_by("pk")
    score = name_similarity(digraph, single)
    assert 0.85 <= score < 1.0
    (group,) = find_duplicates(rows, ("name",))
    assert [(match.obj, match.score) for match in group.matches] == [
        (first, score),
        (second, score),
    ]


@pytest.mark.parametrize(
    ("digraph", "single"),
    [
        ("Khaled", "Kaled"),
        ("Ashraf", "Asraf"),
        ("Mokhtar", "Moktar"),
        ("Thamer", "Tamer"),
        ("Sherif", "Serif"),
        ("Dhiab", "Diab"),
        ("Ghada", "Gada"),
        ("Fadhl", "Fadl"),
        ("خالد", "Kaled"),
        ("ثامر", "Tamer"),
        ("غادة", "Gada"),
    ],
)
def test_digraph_spellings_score_at_least_the_default_threshold(digraph, single):
    assert name_similarity(digraph, single) >= 0.85
    assert name_similarity(single, digraph) == name_similarity(digraph, single)


@pytest.mark.parametrize(
    ("arabic", "latin"),
    [
        ("كريم", "Karim"),
        ("وليد", "Walid"),
        ("سمير", "Samir"),
        ("نبيل", "Nabil"),
        ("منير", "Munir"),
        ("مريم", "Maryam"),
    ],
)
def test_medial_ya_matches_the_latin_spelling_at_the_default_threshold(arabic, latin):
    assert name_similarity(arabic, latin) >= 0.85
    assert name_similarity(latin, arabic) == name_similarity(arabic, latin)


@pytest.mark.django_db
def test_medial_ya_pairs_group_at_the_default_threshold():
    pairs = [("كريم", "Karim"), ("وليد", "Walid"), ("مريم", "Maryam")]
    for arabic, latin in pairs:
        Contact.objects.create(name=arabic)
        Contact.objects.create(name=latin)
    groups = find_duplicates(Contact.objects.order_by("pk"), ("name",))
    assert len(groups) == len(pairs)
    assert all(len(group.matches) == 2 for group in groups)


@pytest.mark.parametrize("other", ["Omar", "عمر", "Amr"])
def test_omar_and_amr_with_a_silent_waw_do_not_match(other):
    assert name_similarity("عمرو", other) < 0.85
    assert name_similarity("عمر", "عمرو") < 0.85
    assert name_similarity("Omar", "عمرو") < 0.85


@pytest.mark.parametrize("latin", ["Amro", "Amru", "Amrou", "Omro"])
def test_amr_with_a_silent_waw_matches_latin_spellings_of_it(latin):
    assert name_similarity("عمرو", latin) == 1.0


@pytest.mark.django_db
def test_repeated_keys_keep_exact_and_fuzzy_direct_scores():
    early = Contact.objects.create(name="Kaled")
    first = Contact.objects.create(name="Khalid")
    same_key = Contact.objects.create(name="خالد")
    late = Contact.objects.create(name="Khaled Z")
    (group,) = find_duplicates(Contact.objects.order_by("pk"), ("name",), threshold=0.75)
    assert [match.obj for match in group.matches] == [early, first, same_key, late]
    assert [match.score for match in group.matches] == [0.95, 1.0, 1.0, 0.8]


@pytest.mark.django_db
def test_scan_2000_rows_with_mixed_blocks_and_repeated_keys():
    # Half of the rows have similar-looking but distinct keys spread over 100
    # blocks; the other half share a key across multiple Arabic/Latin spellings.
    variants = ("محمد عبد الرحمن", "Mohamed Abdulrahman", "Muhammad Abd al-Rahman")
    Contact.objects.bulk_create(
        Contact(name=f"{first}a{second} Mansour {serial:02}")
        for first, second, serial in product("bdfgjkpqst", "blmnpqrstv", range(10))
    )
    repeated = Contact.objects.bulk_create(Contact(name=variants[i % 3]) for i in range(1000))
    Contact.objects.create(name=variants[0])  # Not scanned.

    # CPU time leaves room for coverage and avoids noise from concurrent CI jobs.
    start = process_time()
    groups = find_duplicates(Contact.objects.order_by("pk"), ("name",), limit=2000)
    elapsed = process_time() - start
    (group,) = [group for group in groups if group.matches[0].obj == repeated[0]]
    assert [match.obj for match in group.matches] == repeated
    assert all(match.score == 1.0 for match in group.matches)
    assert elapsed < 3, f"2000-row scan used {elapsed:.2f}s CPU time"


@pytest.mark.django_db
def test_scan_uses_sql_limit_and_handles_existing_slices():
    first = Contact.objects.create(name="Ahmed")
    second = Contact.objects.create(name="أحمد")
    Contact.objects.create(name="أحمد")
    rows = Contact.objects.order_by("pk")[:3]
    list(rows)  # Scanning also works if the caller has already evaluated the QuerySet.
    with CaptureQueriesContext(connection) as captured:
        (group,) = find_duplicates(rows, ("name",), limit=2)
    assert [match.obj for match in group.matches] == [first, second]
    assert len(captured) == 1
    assert "LIMIT 2" in captured[0]["sql"].upper()
    assert find_duplicates(rows, ("name",), limit=1) == []
    assert find_duplicates(rows, ("name",), limit=0) == []


@pytest.mark.django_db
def test_repeated_sql_rows_do_not_match_themselves():
    # Sales or contact joins may yield the same record more than once.
    from .testapp.models import Book, Review

    book = Book.objects.create(title="مركز النور", isbn="978-0-262-03561-3")
    Review.objects.bulk_create(Review(book=book, reviewer="Layla") for _ in range(2))
    joined = Book.objects.filter(review__reviewer="Layla")
    assert joined.count() == 2
    assert find_duplicates(joined, ("title",)) == []


@pytest.mark.parametrize("threshold", [-0.1, 1.1, float("nan")])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError, match="threshold"):
        find_duplicates(Contact.objects.all(), ("name",), threshold=threshold)


def test_negative_limit():
    with pytest.raises(ValueError, match="limit"):
        find_duplicates(Contact.objects.all(), ("name",), limit=-1)


def test_no_fields_or_disabled_actions_do_not_add_an_action():
    class NoFields(DuplicateFinderAdminMixin, ModelAdmin):
        pass

    class Disabled(DuplicateFinderAdminMixin, ModelAdmin):
        duplicate_fields = ("name",)
        actions = None

    class AlreadyListed(DuplicateFinderAdminMixin, ModelAdmin):
        duplicate_fields = ("name",)
        actions = ("find_possible_duplicates",)

    assert NoFields(Contact, admin.site).actions == ()
    assert Disabled(Contact, admin.site).actions is None
    assert AlreadyListed(Contact, admin.site).actions == ("find_possible_duplicates",)


@pytest.mark.django_db
def test_view_permission_alone_cannot_use_the_action(client, rf, django_user_model, report_url):
    staff = django_user_model.objects.create_user(username="viewer", is_staff=True)
    staff.user_permissions.add(Permission.objects.get(codename="view_contact"))
    client.force_login(staff)
    row = Contact.objects.create(name="Ahmed")
    response = client.get(report_url)
    assert response.status_code == 200
    assert "find_possible_duplicates" not in response.content.decode()
    response = client.post(
        report_url, {"action": "find_possible_duplicates", "index": 0, "_selected_action": row.pk}
    )
    assert not any(
        template.name == "django_rtl_admin/duplicate_report.html" for template in response.templates
    )
    request = rf.post(report_url)
    request.user = staff
    with pytest.raises(PermissionDenied):
        site._registry[Contact].find_possible_duplicates(request, Contact.objects.all())


@pytest.mark.django_db
def test_action_does_not_compare_rows_without_object_permission(
    admin_client, monkeypatch, report_url
):
    allowed = Contact.objects.create(name="Ahmed")
    denied = Contact.objects.create(name="أحمد")
    model_admin = site._registry[Contact]
    monkeypatch.setattr(
        model_admin, "has_change_permission", lambda request, obj=None: obj != denied
    )
    response = admin_client.post(
        report_url,
        {
            "action": "find_possible_duplicates",
            "index": 0,
            "_selected_action": [allowed.pk, denied.pk],
        },
    )
    assert response.status_code == 200
    assert response.context_data["count"] == 1
    assert response.context_data["groups"] == []
    assert "No possible duplicates were found." in response.content.decode()
    assert denied.name not in response.content.decode()


@pytest.mark.django_db
def test_admin_action_enforces_a_hard_row_cap(admin_client, monkeypatch, report_url):
    rows = Contact.objects.bulk_create(Contact(name=f"Abd {i}") for i in range(503))
    model_admin = site._registry[Contact]
    monkeypatch.setattr(model_admin, "duplicate_limit", 9999)
    with CaptureQueriesContext(connection) as captured:
        response = admin_client.post(
            report_url,
            {
                "action": "find_possible_duplicates",
                "index": 0,
                "select_across": 1,
                "_selected_action": rows[0].pk,
            },
        )
    assert response.status_code == 200
    assert response.context_data["count"] == response.context_data["limit"] == 500
    assert any("LIMIT 500" in query["sql"].upper() for query in captured.captured_queries)


def test_registered_system_check_rejects_non_text_and_unknown_fields():
    class BadAdmin(DuplicateFinderAdminMixin, ModelAdmin):
        duplicate_fields = ("quantity", "missing", "category__name", 10, "name", "note")

    bad_site = AdminSite("bad_duplicate_fields")
    bad_site.register(Thing, BadAdmin)
    errors = [error for error in run_checks() if error.id == "rtl_admin.E009"]
    assert len(errors) == 4
    assert all(error.obj is BadAdmin for error in errors)
    assert all(
        str(field) in error.msg
        for field, error in zip(BadAdmin.duplicate_fields, errors, strict=False)
    )
    assert not check_duplicate_fields([apps.get_app_config("auth")])


def test_registered_system_check_rejects_a_bare_string():
    class BadAdmin(ModelAdmin):
        duplicate_fields = "name"

    bad_site = AdminSite("bad_duplicate_sequence")
    bad_site.register(Thing, BadAdmin)
    errors = check_duplicate_fields(None)
    assert any(error.id == "rtl_admin.E009" and error.obj is BadAdmin for error in errors)


def test_check_without_admin_installed(monkeypatch):
    monkeypatch.setattr(apps, "is_installed", lambda name: False)
    assert check_duplicate_fields(None) == []
