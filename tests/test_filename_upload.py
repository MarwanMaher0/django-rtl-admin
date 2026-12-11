"""Storage paths, field length budgets and public migration contracts."""

import datetime

import pytest
from django.db import models
from django.db.migrations.writer import MigrationWriter
from django.test.utils import isolate_apps
from django.utils import timezone
from django.utils.module_loading import import_string

import django_rtl_admin
from django_rtl_admin import filenames
from django_rtl_admin.filenames import SafeUploadTo


def test_public_filename_exports():
    names = {
        "FileNameInfo",
        "SafeFileNameAdminMixin",
        "SafeFileNameValidator",
        "SafeUploadTo",
        "display_filename",
        "inspect_filename",
        "safe_filename",
    }
    assert names <= set(django_rtl_admin.__all__)
    for name in names:
        assert getattr(django_rtl_admin, name) is getattr(filenames, name)


@pytest.mark.parametrize("prefix", ["", "التقارير/2026", "التقارير/2026/"])
def test_only_the_configured_directories_are_used(prefix):
    directory = prefix.rstrip("/") + "/" if prefix else ""
    assert SafeUploadTo(prefix)(None, "C:\\client/تقـرير?\u202e.pdf") == directory + "تقـرير_.pdf"
    assert SafeUploadTo(prefix)(None, "../CON.txt") == directory + "_CON.txt"


@pytest.mark.parametrize(
    "prefix",
    [
        "/",
        "/archive",
        "..",
        "a/../b",
        "./a",
        "a//b",
        "C:archive",
        r"a\b",
        "a\0",
        "a\u202e",
        "a\u200b",
        "a/CON.txt",
        "e\u0301",
        "a/" + "م" * 128,
    ],
)
def test_invalid_prefix_is_rejected_not_silently_rewritten(prefix):
    with pytest.raises(ValueError, match="safe relative directory"):
        SafeUploadTo(prefix)


@pytest.mark.parametrize("kwargs", [{"prefix": None}, {"date_path": "false"}])
def test_wrong_constructor_types(kwargs):
    with pytest.raises(TypeError):
        SafeUploadTo(**kwargs)


@pytest.mark.parametrize("use_tz", [False, True])
def test_date_path_uses_local_upload_date_not_constructor_date(settings, monkeypatch, use_tz):
    settings.USE_TZ = use_tz
    upload_to = SafeUploadTo("letters", date_path=True)
    instant = datetime.datetime(2026, 2, 28, 23, 30)
    if use_tz:
        instant = instant.replace(tzinfo=datetime.timezone.utc)
    monkeypatch.setattr(timezone, "now", lambda: instant)
    with timezone.override("Asia/Riyadh"):
        directory = "letters/2026/03/01/" if use_tz else "letters/2026/02/28/"
        assert (
            upload_to(None, "م" * 100 + ".pdf") == directory + "م" * (96 - len(directory)) + ".pdf"
        )


@isolate_apps("tests.testapp")
def test_filefield_supplies_its_own_length_budget():
    small = SafeUploadTo("reports")
    large = SafeUploadTo("reports")

    class Report(models.Model):
        thumbnail = models.FileField(upload_to=small, max_length=25)
        scan = models.FileField(upload_to=large, max_length=150)
        # If a callable is shared there is no way to tell which field called;
        # honor the tighter limit. An equal but distinct callable is independent.
        original = models.FileField(upload_to=small, max_length=180)

        class Meta:
            app_label = "testapp"

        def __str__(self):
            return self.scan.name or "Report"

    instance = Report()
    for name, size in (("thumbnail", 25), ("scan", 150), ("original", 25)):
        field = Report._meta.get_field(name)
        generated = field.generate_filename(instance, "a" * 200 + ".pdf")
        assert generated == "reports/" + "a" * (size - len("reports/.pdf")) + ".pdf"


@pytest.mark.parametrize("prefix", ["x" * 99, "x" * 95])
def test_no_space_for_a_filename_or_for_a_complete_suffix(prefix):
    with pytest.raises(ValueError):
        SafeUploadTo(prefix)(None, "a.pdf")


@pytest.mark.parametrize(
    ("upload_to", "arguments"),
    [
        (SafeUploadTo(), ""),
        (SafeUploadTo("", False), ""),
        (SafeUploadTo("reports/"), "prefix='reports'"),
        (SafeUploadTo("reports", True), "date_path=True, prefix='reports'"),
    ],
)
def test_migrations_use_the_public_path_and_only_nondefault_arguments(upload_to, arguments):
    path, args, kwargs = upload_to.deconstruct()
    assert path == "django_rtl_admin.filenames.SafeUploadTo"
    restored = import_string(path)(*args, **kwargs)
    assert restored == upload_to
    assert hash(restored) == hash(upload_to)
    field = models.FileField(upload_to=restored)
    expression, imports = MigrationWriter.serialize(field)
    assert "import django_rtl_admin.filenames" in imports
    assert f"upload_to={path}({arguments})" in expression
    assert "_filename_upload" not in expression
    assert MigrationWriter.serialize(restored) == MigrationWriter.serialize(upload_to)
