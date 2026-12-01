"""Exercise both ways to opt a model DateField in to Hijri date entry."""

from datetime import date

import pytest
from django import forms
from django.contrib.admin.widgets import AdminDateWidget
from django.forms import modelform_factory
from django.urls import reverse

from django_rtl_admin import HijriDateField, HijriDateWidget, hijri_date_formfield

from .testapp.models import Book


def test_model_form_callback_preserves_model_metadata_and_forwards_kwargs():
    form_class = modelform_factory(
        Book,
        fields=("published_on", "title", "available_from"),
        formfield_callback=hijri_date_formfield,
        widgets={"title": forms.Textarea(attrs={"rows": 2})},
        help_texts={"published_on": "Use the Umm al-Qura calendar."},
    )
    fields = form_class().fields
    field = fields["published_on"]

    assert isinstance(field, HijriDateField)
    assert isinstance(field.widget, HijriDateWidget)
    assert not field.required  # Book.published_on has blank=True.
    assert field.label == "Published on"
    assert field.help_text == "Use the Umm al-Qura calendar."

    # DateTimeField inherits from models.DateField, but its time must not be lost.
    assert isinstance(fields["available_from"], forms.DateTimeField)
    assert isinstance(fields["title"], forms.CharField)
    assert fields["title"].max_length == 200
    assert isinstance(fields["title"].widget, forms.Textarea)
    assert fields["title"].widget.attrs["rows"] == 2


def test_explicit_date_widget_is_not_replaced():
    class CustomDateWidget(AdminDateWidget):
        pass

    # Only the exact stock widget class should be replaced, not a project's
    # explicitly configured subclass, even if it inherits from AdminDateWidget.
    widget = hijri_date_formfield(widget=CustomDateWidget).widget
    assert isinstance(widget, CustomDateWidget)


@pytest.mark.urls("tests.testapp.hijri_urls")
def test_modeladmin_datefield_override_on_change_form(admin_client):
    book = Book.objects.create(title="Book of dates", published_on=date(2024, 4, 10))
    url = reverse("hijri_admin:testapp_book_change", args=[book.pk])
    response = admin_client.get(url)
    assert response.status_code == 200
    field = response.context["adminform"].form.fields["published_on"]
    assert isinstance(field, HijriDateField)
    assert isinstance(field.widget, HijriDateWidget)
    assert not field.required

    # 1446 Ramadan has only 29 days. A failed admin POST must not update the row.
    invalid = admin_client.post(url, {"published_on": "1446/09/30", "_save": "Save"})
    assert invalid.status_code == 200
    errors = invalid.context["adminform"].form.errors.as_data()
    assert errors["published_on"][0].code == "invalid_day"
    book.refresh_from_db()
    assert book.published_on == date(2024, 4, 10)

    saved = admin_client.post(url, {"published_on": "1446/09/29", "_save": "Save"})
    assert saved.status_code == 302
    assert saved.url == reverse("hijri_admin:testapp_book_changelist")
    book.refresh_from_db()
    assert book.published_on == date(2025, 3, 29)
