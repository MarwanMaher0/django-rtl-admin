"""Arabic-aware uniqueness: key, validator, constraint, admin mixin and rtl_admin.E010."""

from __future__ import annotations

import importlib
import sys
from io import StringIO

import django
import pytest
from django import forms
from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.checks import Error
from django.core.checks.registry import registry
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.management import call_command
from django.db import DEFAULT_DB_ALIAS, IntegrityError, connection, models, transaction
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ProjectState
from django.db.models import F, Q, TextField, UniqueConstraint
from django.test import override_settings
from django.test.utils import isolate_apps
from django.urls import reverse
from django.utils.translation import override

import django_rtl_admin
from django_rtl_admin import (
    ArabicUniqueAdminMixin,
    ArabicUniqueConstraint,
    ArabicUniqueValidator,
    arabic_unique_key,
    normalize_arabic,
    strip_isolates,
    uniqueness,
)
from django_rtl_admin.checks import check_arabic_unique
from django_rtl_admin.uniqueness import (
    RACE_MESSAGE,
    SQL_NORMALIZED_CHARS,
    UNIQUE_MESSAGE,
    _ArabicUniqueKey,
    check_arabic_unique_model,
    check_arabic_unique_models,
)
from tests.testapp.models import Imprint, Member, Publisher, Tenant

FSI, PDI = "\u2068", "\u2069"
User = get_user_model()


@pytest.fixture(autouse=True)
def _english():
    """Start every test in English and restore the previous language afterwards.

    Validation messages are lazy and render in whatever language is active when
    they are read, which an earlier test or request may have changed. Tests that
    check a translation read the message inside their own ``override()`` block.
    """
    with override("en"):
        yield


# (rule, stored spelling, a spelling that differs only by that rule), all real names.
RULE_PAIRS = [
    ("tashkeel", "محمد", "مُحَمَّد"),
    ("tanween and sukun", "خالد", "خَالِدٌ"),
    ("shadda", "علي", "عليّ"),
    ("superscript alef", "عبدالرحمن", "عبدالرحمٰن"),
    ("tatweel", "محمود", "محـــمود"),
    ("alef with hamza above", "احمد", "أحمد"),
    ("alef with hamza below", "ابراهيم", "إبراهيم"),
    ("alef with madda", "امال", "آمال"),
    ("alef wasla", "عبدالله", "عبدٱلله"),
    ("decomposed hamza", "أسماء", "ا\u0654سماء"),
    ("hamza on waw", "مومن", "مؤمن"),
    ("hamza on ya", "عايشة", "عائشة"),
    ("ta marbuta", "فاطمه", "فاطمة"),
    ("alef maqsura", "مصطفي", "مصطفى"),
    ("Arabic-Indic digits", "مدرسة النور 12", "مدرسة النور ١٢"),
    ("Persian digits", "مدرسة النور 12", "مدرسة النور ۱۲"),
    ("right-to-left mark", "سارة", "\u200fسارة"),
    ("left-to-right mark", "ليلى", "ليلى\u200e"),
    ("Arabic letter mark", "نور", "نو\u061cر"),
    ("isolates", "يوسف", f"{FSI}يوسف{PDI}"),
    ("override and pop", "زينب", "\u202eزينب\u202c"),
]

# Spellings the key must keep apart.
DISTINCT_PAIRS = [
    ("Arabic and Persian kaf", "كريم", "کريم"),
    ("Arabic and Persian ya", "ياسر", "یاسر"),
    ("standalone hamza", "هناء", "هنا"),
    ("ta marbuta and alef", "سارة", "سارا"),
    ("different letters", "مريم", "مريام"),
    ("Latin case", "Ahmed", "ahmed"),
]


def _sql_fold(value: str) -> str:
    """The key the database index computes on this backend."""
    chars = SQL_NORMALIZED_CHARS["postgresql" if connection.vendor == "postgresql" else "sqlite"]
    return "".join(uniqueness._RULES[char] if char in chars else char for char in value)


# -- public API and the key ---------------------------------------------------------


def test_public_exports():
    for name in (
        "ArabicUniqueAdminMixin",
        "ArabicUniqueConstraint",
        "ArabicUniqueValidator",
        "arabic_unique_key",
    ):
        assert name in django_rtl_admin.__all__
        assert getattr(django_rtl_admin, name) is getattr(uniqueness, name)


@pytest.mark.parametrize(("rule", "stored", "variant"), RULE_PAIRS, ids=[p[0] for p in RULE_PAIRS])
def test_each_rule_gives_both_spellings_the_same_key(rule, stored, variant):
    assert stored != variant
    assert arabic_unique_key(variant) == arabic_unique_key(stored)


@pytest.mark.parametrize(("rule", "a", "b"), DISTINCT_PAIRS, ids=[p[0] for p in DISTINCT_PAIRS])
def test_other_differences_keep_distinct_keys(rule, a, b):
    assert arabic_unique_key(a) != arabic_unique_key(b)


def test_key_is_the_documented_composition_of_public_helpers():
    for _rule, stored, variant in RULE_PAIRS:
        for value in (stored, variant):
            assert arabic_unique_key(value) == normalize_arabic(strip_isolates(value))
            assert arabic_unique_key(arabic_unique_key(value)) == arabic_unique_key(value)
    assert arabic_unique_key("مُحَمَّد") == "محمد"
    assert arabic_unique_key("\u200fآمنة ١٢") == "امنه 12"
    assert arabic_unique_key(None) == ""
    assert arabic_unique_key("") == ""


def test_sql_rules_are_derived_from_the_python_key():
    changed = {chr(cp) for cp in range(0x10000) if arabic_unique_key(chr(cp)) != chr(cp)}
    assert set(uniqueness._RULES) == changed
    assert all(len(target) <= 1 for target in uniqueness._RULES.values())
    assert SQL_NORMALIZED_CHARS["postgresql"] == frozenset(changed)
    assert SQL_NORMALIZED_CHARS["sqlite"] < SQL_NORMALIZED_CHARS["postgresql"]
    # Few enough nested REPLACE() calls for the SQLite parser before 3.46.
    assert len(SQL_NORMALIZED_CHARS["sqlite"]) <= 24
    assert len(uniqueness._TRANSLATE_FROM) == len(uniqueness._RULES)


@pytest.mark.django_db
def test_database_expression_matches_the_documented_rules():
    everything = "".join(uniqueness._RULES)
    samples = [everything, *(variant for _rule, _stored, variant in RULE_PAIRS), "", "ABC abc"]
    for sample in samples:
        Tenant.objects.create(name=sample)
    rows = Tenant.objects.annotate(
        key=_ArabicUniqueKey(F("name"), output_field=TextField())
    ).values_list("name", "key")
    for name, key in rows:
        assert key == _sql_fold(name), name
    if connection.vendor == "postgresql":
        assert all(key == arabic_unique_key(name) for name, key in rows)


# -- the database constraint ---------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(("rule", "stored", "variant"), RULE_PAIRS, ids=[p[0] for p in RULE_PAIRS])
def test_database_rejects_what_its_index_folds(rule, stored, variant):
    Publisher.objects.create(name=stored)
    if _sql_fold(variant) == _sql_fold(stored):
        with pytest.raises(IntegrityError), transaction.atomic():
            Publisher.objects.create(name=variant)
    else:
        # Folded only in Python on this backend: the validator catches these.
        assert connection.vendor != "postgresql"
        Publisher.objects.create(name=variant)


@pytest.mark.django_db
def test_postgresql_index_folds_every_rule():
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL only; set --ds=tests.settings_postgresql")
    for index, (_rule, stored, variant) in enumerate(RULE_PAIRS):
        tenant = Tenant.objects.create(name=str(index))
        Member.objects.create(tenant=tenant, name=stored)
        with pytest.raises(IntegrityError), transaction.atomic():
            Member.objects.create(tenant=tenant, name=variant)


@pytest.mark.django_db
def test_database_constraint_is_scoped_and_partial():
    first, second = Tenant.objects.create(name="أ"), Tenant.objects.create(name="ب")
    Member.objects.create(tenant=first, name="محمد")
    Member.objects.create(tenant=second, name="مُحَمَّد")
    with pytest.raises(IntegrityError), transaction.atomic():
        Member.objects.create(tenant=first, name="مُحَمَّد")

    Imprint.objects.create(name="دار الشروق", is_active=False)
    Imprint.objects.create(name="دار الشُّروق", is_active=False)
    Imprint.objects.create(name="دار الشروق")
    with pytest.raises(IntegrityError), transaction.atomic():
        Imprint.objects.create(name="دار الشُّروق")


@pytest.mark.django_db
def test_null_values_never_collide():
    @isolate_apps("tests.testapp")
    def build():
        class Nullable(models.Model):  # noqa: DJ008 -- local check fixture
            name = models.CharField(max_length=20, null=True)  # noqa: DJ001

            class Meta:
                app_label = "testapp"
                constraints = [ArabicUniqueConstraint("name", name="nullable_name_ar")]

        return Nullable

    model = build()
    constraint = model._meta.constraints[0]
    constraint.validate(model, model(name=None))
    assert constraint.conflicting_value(model, model(name=None)) is None


def test_constraint_deconstructs_to_its_own_arguments():
    constraint = ArabicUniqueConstraint(
        "name",
        scope=["tenant"],
        condition=Q(is_active=True),
        name="member_name_ar",
        violation_error_message="taken",
    )
    path, args, kwargs = constraint.deconstruct()
    assert path == "django_rtl_admin.uniqueness.ArabicUniqueConstraint"
    assert args == ("name",)
    assert kwargs == {
        "name": "member_name_ar",
        "scope": ("tenant",),
        "condition": Q(is_active=True),
        "violation_error_message": "taken",
    }
    clone = constraint.clone()
    assert clone == constraint
    assert clone is not constraint
    assert ArabicUniqueConstraint("name", name="x") != ArabicUniqueConstraint("title", name="x")
    assert ArabicUniqueConstraint("name", name="x") != ArabicUniqueConstraint(
        "name", scope=("tenant",), name="x"
    )
    assert ArabicUniqueConstraint("name", name="x") != UniqueConstraint(
        _ArabicUniqueKey(F("name"), output_field=TextField()), name="x"
    )
    assert ArabicUniqueConstraint("name", name="x") != "x"
    assert repr(constraint) == (
        "<ArabicUniqueConstraint: field_name='name' name='member_name_ar' "
        "scope=('tenant',) condition=(AND: ('is_active', True))>"
    )


def test_constraint_rejects_bad_arguments():
    with pytest.raises(TypeError, match="one text field"):
        ArabicUniqueConstraint(["name"], name="x")
    with pytest.raises(TypeError, match="not a string"):
        ArabicUniqueConstraint("name", scope="tenant", name="x")


# -- model validation ----------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(("rule", "stored", "variant"), RULE_PAIRS, ids=[p[0] for p in RULE_PAIRS])
def test_validator_rejects_each_rule_and_names_the_stored_value(rule, stored, variant):
    Publisher.objects.create(name=stored)
    with override("en"):
        with pytest.raises(ValidationError) as exc:
            Publisher(name=variant).full_clean()
        assert exc.value.message_dict == {
            "name": [f"Publisher with this name already exists: “{FSI}{stored}{PDI}”."]
        }
    assert exc.value.error_dict["name"][0].code == "arabic_unique"


@pytest.mark.django_db
def test_validator_error_in_arabic():
    Publisher.objects.create(name="محمد")
    with override("ar"):
        with pytest.raises(ValidationError) as exc:
            Publisher(name="مُحَمَّد").full_clean()
        assert exc.value.message_dict == {
            "name": [f"Publisher بهذا name موجود مسبقًا: «{FSI}محمد{PDI}»."]
        }


@pytest.mark.django_db
def test_editing_the_same_row_is_allowed():
    publisher = Publisher.objects.create(name="محمد")
    other = Publisher.objects.create(name="أحمد")
    publisher.name = "مُحَمَّد"
    publisher.full_clean()
    publisher.save()
    publisher.city = "القاهرة"
    publisher.full_clean()

    other.name = "محمّد"
    with override("en"):
        with pytest.raises(ValidationError) as exc:
            other.full_clean()
        assert exc.value.messages == [f"Publisher with this name already exists: “{FSI}مُحَمَّد{PDI}”."]


@pytest.mark.django_db
def test_scoped_validator_compares_only_within_the_tenant():
    first, second = Tenant.objects.create(name="أ"), Tenant.objects.create(name="ب")
    Member.objects.create(tenant=first, name="عائشة")
    Member(tenant=second, name="عايشه").full_clean()
    with pytest.raises(ValidationError) as exc:
        Member(tenant=first, name="عايشه").full_clean()
    assert list(exc.value.message_dict) == ["name"]
    member = Member.objects.get()
    member.name = "عَائِشَة"
    member.full_clean()


@pytest.mark.django_db
def test_constraint_alone_validates_with_the_full_key_on_the_field():
    Imprint.objects.create(name="مكتبة ١٢")
    with override("en"):
        with pytest.raises(ValidationError) as exc:
            Imprint(name="مكتبة 12").full_clean()
        assert exc.value.message_dict == {
            "name": [f"Imprint with this name already exists: “{FSI}مكتبة ١٢{PDI}”."]
        }
    # Inactive rows and inactive instances fall outside the partial constraint.
    Imprint(name="مكتبة 12", is_active=False).full_clean()
    Imprint.objects.update(is_active=False)
    Imprint(name="مكتبة 12").full_clean()


@pytest.mark.django_db
def test_constraint_validate_honours_exclude_and_custom_messages():
    Imprint.objects.create(name="الهلال")
    constraint = Imprint._meta.constraints[0]
    constraint.validate(Imprint, Imprint(name="الهِلال"), exclude={"name"})
    constraint.validate(Imprint, Imprint(name="الهِلال"), exclude={"is_active"})

    custom = ArabicUniqueConstraint(
        "name", name="imprint_custom", violation_error_message="“%(name)s” is taken."
    )
    with pytest.raises(ValidationError) as exc:
        custom.validate(Imprint, Imprint(name="الهِلال"), using=DEFAULT_DB_ALIAS)
    assert exc.value.message_dict == {"name": ["“imprint_custom” is taken."]}


@pytest.mark.django_db
def test_scoped_constraint_skips_null_scope_and_excluded_scope():
    tenant = Tenant.objects.create(name="أ")
    Member.objects.create(tenant=tenant, name="سلمى")
    constraint = Member._meta.constraints[0]
    constraint.validate(Member, Member(name="سلمي"))
    constraint.validate(Member, Member(tenant=tenant, name="سلمي"), exclude={"tenant"})
    with pytest.raises(ValidationError):
        constraint.validate(Member, Member(tenant=tenant, name="سلمي"))


@isolate_apps("tests.testapp")
def test_abstract_inheritance_binds_the_concrete_field():
    class Base(models.Model):
        name = models.CharField(max_length=20, validators=[ArabicUniqueValidator()])

        class Meta:
            abstract = True
            app_label = "testapp"

    class Child(Base):  # noqa: DJ008 -- local check fixture
        class Meta:
            app_label = "testapp"

    field = Child._meta.get_field("name")
    assert field.__dict__["clean"].field is field
    uniqueness._expose_instance_to_validators(Child)
    assert field.__dict__["clean"].field is field


# -- form validation -----------------------------------------------------------------


class PublisherForm(forms.ModelForm):
    class Meta:
        model = Publisher
        fields = ("name", "city")


class RenameForm(forms.Form):
    name = forms.CharField()

    def __init__(self, *args, queryset=None, instance=None, condition=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].validators.append(
            ArabicUniqueValidator(
                "name",
                queryset=Publisher.objects.all() if queryset is None else queryset,
                instance=instance,
                condition=condition,
            )
        )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", f"Publisher with this name already exists: “{FSI}إبراهيم{PDI}”."),
        ("ar", f"Publisher بهذا name موجود مسبقًا: «{FSI}إبراهيم{PDI}»."),
    ],
)
def test_model_form_error_in_both_languages(language, expected):
    Publisher.objects.create(name="إبراهيم")
    form = PublisherForm(data={"name": "ابراهيم", "city": ""})
    with override(language):
        assert not form.is_valid()
        assert form.errors == {"name": [expected]}

    existing = Publisher.objects.get()
    assert PublisherForm(data={"name": "إبْرَاهِيم", "city": "جدة"}, instance=existing).is_valid()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", f"Publisher with this name already exists: “{FSI}يحيى{PDI}”."),
        ("ar", f"Publisher بهذا name موجود مسبقًا: «{FSI}يحيى{PDI}»."),
    ],
)
def test_plain_form_field_error_in_both_languages(language, expected):
    Publisher.objects.create(name="يحيى")
    form = RenameForm(data={"name": "يحيي"})
    with override(language):
        assert not form.is_valid()
        assert form.errors == {"name": [expected]}


@pytest.mark.django_db
def test_form_validator_excludes_the_instance_and_applies_filters():
    first, second = Tenant.objects.create(name="أ"), Tenant.objects.create(name="ب")
    member = Member.objects.create(tenant=first, name="مريم")
    publisher = Publisher.objects.create(name="مريم")

    assert RenameForm(data={"name": "مَرْيَم"}, instance=publisher).is_valid()
    assert not RenameForm(data={"name": "مَرْيَم"}).is_valid()

    in_first = Member.objects.filter(tenant=first)
    in_second = Member.objects.filter(tenant=second)
    assert not RenameForm(data={"name": "مَرْيَم"}, queryset=in_first).is_valid()
    assert RenameForm(data={"name": "مَرْيَم"}, queryset=in_second).is_valid()
    assert RenameForm(data={"name": "مَرْيَم"}, queryset=in_first, instance=member).is_valid()
    assert RenameForm(
        data={"name": "مَرْيَم"}, queryset=Member.objects.all(), condition={"tenant": second}
    ).is_valid()
    assert not RenameForm(
        data={"name": "مَرْيَم"}, queryset=Member.objects.all(), condition=Q(tenant=first)
    ).is_valid()


@pytest.mark.django_db
def test_validator_configuration_errors_and_no_op():
    Publisher.objects.create(name="هدى")
    # Neither a queryset nor a model instance: nothing to compare against.
    ArabicUniqueValidator()("هدي")
    with pytest.raises(ImproperlyConfigured, match="field_name"):
        ArabicUniqueValidator(queryset=Publisher.objects.all())("هدي")
    with pytest.raises(ImproperlyConfigured, match="instance"):
        ArabicUniqueValidator("name", queryset=Member.objects.all(), scope=("tenant",))("هدي")
    with pytest.raises(TypeError, match="not a string"):
        ArabicUniqueValidator(scope="tenant")
    custom = ArabicUniqueValidator(
        "name", queryset=Publisher.objects.all(), message="%(value)s ≈ %(conflict)s", code="dup"
    )
    with pytest.raises(ValidationError) as exc:
        custom("هدي")
    assert exc.value.code == "dup"
    assert exc.value.messages == [f"هدي ≈ {FSI}هدى{PDI}"]


def test_validator_equality_and_deconstruction():
    assert ArabicUniqueValidator(scope=("tenant",)) == ArabicUniqueValidator(scope=["tenant"])
    assert ArabicUniqueValidator() != ArabicUniqueValidator(scope=("tenant",))
    assert ArabicUniqueValidator() != object()
    assert hash(ArabicUniqueValidator()) == hash(ArabicUniqueValidator())
    path, args, kwargs = ArabicUniqueValidator(scope=("tenant",)).deconstruct()
    assert path == "django_rtl_admin.uniqueness.ArabicUniqueValidator"
    assert (args, kwargs) == ((), {"scope": ("tenant",)})


# -- migrations ----------------------------------------------------------------------


# Transactional: SQLite's schema editor, used by sqlmigrate, refuses to run in a transaction.
@pytest.mark.django_db(transaction=True)
def test_migrations_are_stable_on_a_second_makemigrations(tmp_path, monkeypatch):
    package = "rtl_unique_migrations"
    (tmp_path / package).mkdir()
    (tmp_path / package / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        with override_settings(MIGRATION_MODULES={"testapp": package}):
            call_command("makemigrations", "testapp", verbosity=0, stdout=StringIO())
            files = sorted(p for p in (tmp_path / package).glob("0*.py"))
            assert len(files) == 1
            source = files[0].read_text(encoding="utf-8")
            assert "django_rtl_admin.uniqueness.ArabicUniqueConstraint(" in source
            assert "scope=('tenant',)" in source
            assert "name='testapp_publisher_name_arabic_unique'" in source
            assert "django_rtl_admin.uniqueness.ArabicUniqueValidator()" in source
            assert "ArabicUniqueValidator(scope=('tenant',))" in source
            assert "_ArabicUniqueKey" not in source

            importlib.invalidate_caches()
            for language in ("en", "ar"):
                with override(language):
                    call_command("makemigrations", "testapp", "--check", "--dry-run", verbosity=0)
            loader = MigrationLoader(None, ignore_no_migrations=True)
            changes = MigrationAutodetector(
                loader.project_state(), ProjectState.from_apps(apps)
            ).changes(graph=loader.graph)
            assert changes == {}

            sql = StringIO()
            call_command("sqlmigrate", "testapp", files[0].stem, stdout=sql)
            function = "TRANSLATE(" if connection.vendor == "postgresql" else "REPLACE("
            assert "testapp_publisher_name_arabic_unique" in sql.getvalue()
            assert function in sql.getvalue()
    finally:
        for name in [m for m in sys.modules if m == package or m.startswith(f"{package}.")]:
            sys.modules.pop(name, None)


# -- system check --------------------------------------------------------------------


def test_check_is_registered_and_the_test_project_is_clean():
    assert check_arabic_unique in registry.get_checks()
    assert check_arabic_unique([apps.get_app_config("testapp")]) == []
    assert [issue for issue in check_arabic_unique_models() if issue.id == "rtl_admin.E010"] == []


def test_check_reports_non_text_fields():
    with isolate_apps("tests.testapp") as isolated:
        _check_reports_non_text_fields(isolated)


def _check_reports_non_text_fields(isolated):
    class Shelf(models.Model):  # noqa: DJ008 -- local check fixture
        label = models.SlugField()
        code = models.IntegerField(validators=[ArabicUniqueValidator()])
        owner = models.ForeignKey(
            Tenant, on_delete=models.CASCADE, validators=[ArabicUniqueValidator()]
        )
        note = models.TextField(validators=[ArabicUniqueValidator()])

        class Meta:
            app_label = "testapp"
            constraints = [
                ArabicUniqueConstraint("label", name="shelf_label_ar"),
                ArabicUniqueConstraint("code", name="shelf_code_ar"),
                ArabicUniqueConstraint("missing", name="shelf_missing_ar"),
            ]

    issues = check_arabic_unique_model(Shelf)
    assert issues == [
        Error(
            "ArabicUniqueConstraint 'shelf_code_ar' targets testapp.Shelf.code, "
            "which is not a text field.",
            hint="Point the constraint at a CharField or TextField, or a subclass.",
            obj=Shelf,
            id="rtl_admin.E010",
        ),
        Error(
            "ArabicUniqueValidator is attached to testapp.Shelf.code, which is not a text field.",
            hint="Attach it to a CharField or TextField, or a subclass, or remove it.",
            obj=Shelf._meta.get_field("code"),
            id="rtl_admin.E010",
        ),
        Error(
            "ArabicUniqueValidator is attached to testapp.Shelf.owner, which is not a text field.",
            hint="Attach it to a CharField or TextField, or a subclass, or remove it.",
            obj=Shelf._meta.get_field("owner"),
            id="rtl_admin.E010",
        ),
    ]
    assert check_arabic_unique([isolated.get_app_config("testapp")]) == issues


# -- the admin -----------------------------------------------------------------------

pytestmark_admin = pytest.mark.urls("tests.testapp.uniqueness_urls")


@pytest.fixture
def staff_client(client, db):
    client.force_login(User.objects.create_superuser("admin", "admin@example.com", "pw"))
    return client


def _post(client, url, data, language="en"):
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
    return client.post(url, data)


@pytestmark_admin
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", f"Publisher with this name already exists: “{FSI}محمد علي{PDI}”."),
        ("ar", f"Publisher بهذا name موجود مسبقًا: «{FSI}محمد علي{PDI}»."),
    ],
)
def test_admin_add_shows_the_error_on_the_field(staff_client, language, expected):
    Publisher.objects.create(name="محمد علي")
    response = _post(
        staff_client,
        reverse("uniqueness_admin:testapp_publisher_add"),
        {"name": "مُحَمَّد عَلِيّ", "city": ""},
        language,
    )
    assert response.status_code == 200
    form = response.context["adminform"].form
    with override(language):
        assert form.errors == {"name": [expected]}
    assert expected in response.content.decode()
    assert Publisher.objects.count() == 1


@pytestmark_admin
def test_admin_change_of_the_same_row_saves(staff_client):
    publisher = Publisher.objects.create(name="محمد علي")
    url = reverse("uniqueness_admin:testapp_publisher_change", args=[publisher.pk])
    response = _post(staff_client, url, {"name": "مُحَمَّد عَلِيّ", "city": "الرياض"})
    assert response.status_code == 302
    publisher.refresh_from_db()
    assert publisher.name == "مُحَمَّد عَلِيّ"


@pytestmark_admin
def test_admin_scoped_errors_stay_within_the_tenant(staff_client):
    first, second = Tenant.objects.create(name="أ"), Tenant.objects.create(name="ب")
    Member.objects.create(tenant=first, name="هالة")
    url = reverse("uniqueness_admin:testapp_member_add")
    response = _post(staff_client, url, {"tenant": first.pk, "name": "هاله"})
    assert response.status_code == 200
    assert list(response.context["adminform"].form.errors) == ["name"]
    response = _post(staff_client, url, {"tenant": second.pk, "name": "هاله"})
    assert response.status_code == 302


def _competing_save(monkeypatch, *, validate_on_retry=True):
    """Skip the first validation, as if the other row committed just after it."""
    original = ArabicUniqueConstraint.validate
    calls = []

    def validate(self, model, instance, exclude=None, using=DEFAULT_DB_ALIAS):
        calls.append(instance)
        if len(calls) > 1 and validate_on_retry:
            original(self, model, instance, exclude=exclude, using=using)

    monkeypatch.setattr(ArabicUniqueConstraint, "validate", validate)
    return calls


@pytestmark_admin
@pytest.mark.parametrize("validate_on_retry", [True, False])
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", f"Imprint with this name already exists: “{FSI}دار الساقي{PDI}”."),
        ("ar", f"Imprint بهذا name موجود مسبقًا: «{FSI}دار الساقي{PDI}»."),
    ],
)
def test_integrity_error_on_a_race_becomes_a_form_error(
    staff_client, monkeypatch, language, expected, validate_on_retry
):
    Imprint.objects.create(name="دار الساقي")
    calls = _competing_save(monkeypatch, validate_on_retry=validate_on_retry)
    response = _post(
        staff_client,
        reverse("uniqueness_admin:testapp_imprint_add"),
        {"name": "دار السّاقي", "is_active": "on"},
        language,
    )
    assert len(calls) == 2
    assert response.status_code == 200
    with override(language):
        assert response.context["adminform"].form.errors == {"name": [expected]}
    assert list(Imprint.objects.values_list("name", flat=True)) == ["دار الساقي"]


@pytestmark_admin
def test_without_the_mixin_the_race_is_a_server_error(staff_client, monkeypatch):
    Imprint.objects.create(name="دار الساقي")
    _competing_save(monkeypatch)
    with pytest.raises(IntegrityError):
        _post(
            staff_client,
            reverse("uniqueness_plain_admin:testapp_imprint_add"),
            {"name": "دار السّاقي", "is_active": "on"},
        )


@pytestmark_admin
def test_a_second_race_on_the_retry_redirects_with_a_message(staff_client, monkeypatch):
    Imprint.objects.create(name="دار الساقي")
    _competing_save(monkeypatch, validate_on_retry=False)
    monkeypatch.setattr(uniqueness, "_with_race_error", lambda form, race: form)
    url = reverse("uniqueness_admin:testapp_imprint_add")
    response = _post(staff_client, url, {"name": "دار السّاقي", "is_active": "on"})
    assert response.status_code == 302
    assert response["Location"] == url
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        f"Imprint with this name already exists: “{FSI}دار الساقي{PDI}”."
    ]


@pytestmark_admin
def test_list_editable_race_redirects_with_a_message(staff_client, monkeypatch):
    first = Imprint.objects.create(name="سارة")
    second = Imprint.objects.create(name="ليلى")
    _competing_save(monkeypatch, validate_on_retry=False)
    url = reverse("uniqueness_admin:testapp_imprint_changelist")
    data = {
        "form-TOTAL_FORMS": "2",
        "form-INITIAL_FORMS": "2",
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "1000",
        "form-0-id": str(second.pk),
        "form-0-name": "ساره",
        "form-1-id": str(first.pk),
        "form-1-name": "سارة",
        "_save": "Save",
    }
    response = _post(staff_client, url, data, "ar")
    assert response.status_code == 302
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        f"Imprint بهذا name موجود مسبقًا: «{FSI}سارة{PDI}»."
    ]
    second.refresh_from_db()
    assert second.name == "ليلى"


@pytestmark_admin
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        (
            "en",
            "Another member with an equivalent name was saved at the same time. "
            "Choose a different value.",
        ),
        ("ar", "حُفظ في اللحظة نفسها member آخر له name مكافئ. اختر قيمة مختلفة."),
    ],
)
def test_duplicate_inline_rows_become_a_form_error(staff_client, language, expected):
    url = reverse("uniqueness_admin:testapp_tenant_add")
    data = {
        "name": "شركة النور",
        "member_set-TOTAL_FORMS": "2",
        "member_set-INITIAL_FORMS": "0",
        "member_set-MIN_NUM_FORMS": "0",
        "member_set-MAX_NUM_FORMS": "1000",
        "member_set-0-name": "خديجة",
        "member_set-1-name": "خَدِيجَة",
    }
    response = _post(staff_client, url, data, language)
    assert response.status_code == 200
    with override(language):
        assert response.context["adminform"].form.non_field_errors() == [expected]
    assert not Tenant.objects.exists()
    assert not Member.objects.exists()


@pytestmark_admin
def test_unrelated_integrity_errors_are_not_swallowed(staff_client, monkeypatch):
    def fail(self, request, obj, form, change):
        raise IntegrityError("NOT NULL constraint failed: testapp_publisher.city")

    monkeypatch.setattr(admin.ModelAdmin, "save_model", fail)
    with pytest.raises(IntegrityError, match="NOT NULL"):
        _post(
            staff_client,
            reverse("uniqueness_admin:testapp_publisher_add"),
            {"name": "منى", "city": ""},
        )

    def fail_formset(self, request, form, formset, change):
        raise IntegrityError("FOREIGN KEY constraint failed")

    monkeypatch.undo()
    monkeypatch.setattr(admin.ModelAdmin, "save_formset", fail_formset)
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        _post(
            staff_client,
            reverse("uniqueness_admin:testapp_tenant_add"),
            {
                "name": "شركة",
                "member_set-TOTAL_FORMS": "0",
                "member_set-INITIAL_FORMS": "0",
                "member_set-MIN_NUM_FORMS": "0",
                "member_set-MAX_NUM_FORMS": "1000",
            },
        )


def test_integrity_errors_are_matched_by_constraint_name():
    name = "testapp_publisher_name_arabic_unique"
    for text in (
        f"UNIQUE constraint failed: index '{name}'",
        f'duplicate key value violates unique constraint "{name}"',
        f"Duplicate entry 'x' for key 'testapp_publisher.{name}'",
    ):
        assert uniqueness._constraint_for(IntegrityError(text), Publisher).name == name
    assert uniqueness._constraint_for(IntegrityError(f"index '{name}_2'"), Publisher) is None

    class Diag:
        constraint_name = name

    error = IntegrityError("duplicate key")
    error.__cause__ = type("Cause", (Exception,), {"diag": Diag()})()
    assert uniqueness._constraint_for(error, Publisher).name == name


def test_mixin_is_a_plain_class_for_model_admins():
    assert issubclass(ArabicUniqueAdminMixin, object)
    assert "%(conflict)s" in str(UNIQUE_MESSAGE)
    assert "%(field_label)s" in str(RACE_MESSAGE)


@pytest.mark.skipif(django.VERSION < (5, 0), reason="violation_error_code is Django 5.0+")
@pytest.mark.django_db
def test_violation_error_code_is_used_and_deconstructed():
    Imprint.objects.create(name="الشروق")
    constraint = ArabicUniqueConstraint("name", name="imprint_code", violation_error_code="taken")
    assert constraint.deconstruct()[2]["violation_error_code"] == "taken"
    assert repr(ArabicUniqueConstraint("name", name="x")) == (
        "<ArabicUniqueConstraint: field_name='name' name='x'>"
    )
    with pytest.raises(ValidationError) as exc:
        constraint.validate(Imprint, Imprint(name="الشُّروق"))
    assert exc.value.error_dict["name"][0].code == "taken"


@pytest.mark.skipif(django.VERSION >= (5, 0), reason="Django 4.2 has no violation_error_code")
def test_violation_error_code_needs_django_5():
    with pytest.raises(TypeError):
        ArabicUniqueConstraint("name", name="x", violation_error_code="taken")


@pytest.mark.django_db
def test_race_error_falls_back_to_the_generic_message():
    constraint = Publisher._meta.constraints[0]
    error = uniqueness._race_error(Publisher, constraint, Publisher(name="جديد"), DEFAULT_DB_ALIAS)
    with override("en"):
        assert error.messages == [
            "Another publisher with an equivalent name was saved at the same time. "
            "Choose a different value."
        ]


@pytest.mark.django_db
def test_race_form_keeps_existing_field_errors_and_falls_back_to_non_field():
    form_class = forms.modelform_factory(Imprint, fields=("name", "is_active"))
    race = uniqueness._ArabicUniqueRace("name", ValidationError("taken"))
    form = uniqueness._with_race_error(form_class, race)(data={"name": ""})
    assert form.__class__.__name__ == form_class.__name__
    assert not form.is_valid()
    assert form.errors["name"] == ["This field is required."]
    form = uniqueness._with_race_error(form_class, race)(data={"name": "نون"})
    assert form.errors == {"name": ["taken"]}
    elsewhere = uniqueness._ArabicUniqueRace("code", ValidationError("taken"))
    form = uniqueness._with_race_error(form_class, elsewhere)(data={"name": "نون"})
    assert form.errors == {"__all__": ["taken"]}


@pytest.mark.django_db
def test_queryset_validator_reads_the_field_and_instance_being_cleaned():
    publisher = Publisher.objects.create(name="رنا")
    field = Publisher._meta.get_field("name")
    validator = ArabicUniqueValidator(queryset=Publisher.objects.all())
    token = uniqueness._CLEANING.set((field, publisher))
    try:
        validator("رَنا")
        uniqueness._CLEANING.set((field, Publisher(name="رَنا")))
        with pytest.raises(ValidationError):
            validator("رَنا")
    finally:
        uniqueness._CLEANING.reset(token)


def test_only_arabic_unique_constraints_are_matched():
    with isolate_apps("tests.testapp"):

        class Label(models.Model):  # noqa: DJ008 -- local check fixture
            name = models.CharField(max_length=20)
            code = models.CharField(max_length=20)

            class Meta:
                app_label = "testapp"
                constraints = [
                    UniqueConstraint(fields=["code"], name="label_code"),
                    ArabicUniqueConstraint("name", name="label_name_ar"),
                ]

        assert uniqueness._constraint_for(IntegrityError("index 'label_code'"), Label) is None
        found = uniqueness._constraint_for(IntegrityError("index 'label_name_ar'"), Label)
        assert found is Label._meta.constraints[1]
