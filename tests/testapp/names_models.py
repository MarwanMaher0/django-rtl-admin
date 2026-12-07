"""Model carrying an ``ArabicNameField`` for the personal-name tests.

This module is imported by the name tests at collection time, so
``run_syncdb`` creates its table before the first test runs.  It stays out of
``models.py`` so the new field does not touch the shared fixtures.
"""

from django.db import models

from django_rtl_admin import ArabicNameField


class Resident(models.Model):
    full_name = ArabicNameField(max_length=200)
    city = models.CharField(max_length=100, blank=True)

    class Meta:
        app_label = "testapp"
        ordering = ("full_name",)

    def __str__(self):
        return self.full_name
