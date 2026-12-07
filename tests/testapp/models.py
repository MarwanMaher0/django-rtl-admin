from django.db import models

from django_rtl_admin import (
    ArabicSlugField,
    ArabicUniqueConstraint,
    ArabicUniqueValidator,
    BilingualField,
    PlateField,
    SmsTextField,
    TaxIDValidator,
)


class Thing(models.Model):
    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True)
    reference = models.CharField(max_length=60, blank=True)
    note = models.TextField(blank=True)
    quantity = models.PositiveIntegerField(default=0)
    price = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    published_on = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        app_label = "testapp"
        ordering = ("name",)

    def __str__(self):
        return self.name

    @property
    def slug(self):
        return self.name.lower().replace(" ", "-")


# -- Models for the browser tests in tests/e2e --------------------------------
#
# Between them they put every stock-admin widget on screen: a filters sidebar,
# an actions bar and pagination on the changelist; fieldsets, a collapsible
# section, help text and validation errors on the change form; tabular and
# stacked inlines; date, time and split date/time widgets; and an autocomplete.


class Category(models.Model):
    name = models.CharField(max_length=100)
    is_featured = models.BooleanField(default=False)

    class Meta:
        app_label = "testapp"
        ordering = ("name",)
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Book(models.Model):
    STATUS_CHOICES = [("draft", "Draft"), ("published", "Published")]

    title = models.CharField(max_length=200, help_text="The title as printed on the cover.")
    isbn = models.CharField(
        "ISBN", max_length=20, help_text="ISBN-13, for example 978-3-16-148410-0."
    )
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="draft")
    published_on = models.DateField(null=True, blank=True)
    available_from = models.DateTimeField(null=True, blank=True)
    launch_time = models.TimeField(null=True, blank=True)
    price = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    archive_note = models.CharField(
        max_length=250,
        blank=True,
        help_text="Provenance note with archive path and date.",
    )
    summary = models.TextField(blank=True, help_text="Shown on the catalogue page.")

    class Meta:
        app_label = "testapp"
        ordering = ("title",)

    def __str__(self):
        return self.title


class Chapter(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE)
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=200)

    class Meta:
        app_label = "testapp"
        ordering = ("number",)

    def __str__(self):
        return self.title


class Review(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE)
    reviewer = models.CharField(max_length=200)
    body = models.TextField(help_text="Plain text; no markup.")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.reviewer


class Article(models.Model):
    title = models.CharField(max_length=100)
    subtitle = models.CharField(max_length=100, blank=True)
    slug = models.SlugField(max_length=20, unique=True)
    unicode_slug = models.SlugField(max_length=20, allow_unicode=True)
    stock_slug = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.title


class ArticleSection(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE)
    title = models.CharField(max_length=100)
    slug = models.SlugField(max_length=20, allow_unicode=True)

    def __str__(self):
        return self.title


class Contact(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=32)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.name


class Applicant(models.Model):
    name = models.CharField(max_length=100)
    national_id = models.CharField(max_length=14, blank=True)

    def __str__(self):
        return self.name


class Payee(models.Model):
    name = models.CharField(max_length=100)
    iban = models.CharField(max_length=34, blank=True)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.name


class Taxpayer(models.Model):
    tax_id = models.CharField("Tax ID", max_length=9, validators=[TaxIDValidator(country="EG")])

    def __str__(self):
        return self.tax_id


class SlugPreview(models.Model):
    title = models.CharField(max_length=200)
    unicode_slug = ArabicSlugField(populate_from="title", blank=True, max_length=40)
    latin_slug = ArabicSlugField(populate_from="title", mode="latin", blank=True, max_length=40)
    legacy_slug = models.SlugField(max_length=40, blank=True)

    def __str__(self):
        return self.title


class Vehicle(models.Model):
    label = models.CharField(max_length=100, blank=True)
    plate = PlateField(country="SA")
    egypt_plate = PlateField(country="EG", blank=True, null=True)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.plate


class BilingualCategory(models.Model):
    name = BilingualField(max_length=120, required="en")

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.name


class BilingualProduct(models.Model):
    title = BilingualField(
        "Title",
        max_length=200,
        required="ar",
        help_text="Product title in Arabic and English.",
    )
    description = BilingualField(field_class=models.TextField, required=None)
    sku = models.CharField(max_length=40, blank=True)
    category = models.ForeignKey(
        BilingualCategory, null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.title


# -- Arabic uniqueness (tests/test_uniqueness.py, tests/e2e/test_uniqueness.py) ----


class Publisher(models.Model):
    """Validator and database constraint together, unique across all rows."""

    name = models.CharField("name", max_length=100, validators=[ArabicUniqueValidator()])
    city = models.CharField(max_length=100, blank=True)

    class Meta:
        app_label = "testapp"
        constraints = [
            ArabicUniqueConstraint("name", name="testapp_publisher_name_arabic_unique"),
        ]

    def __str__(self):
        return self.name


class Imprint(models.Model):
    """Only the constraint, partial: unique among active imprints."""

    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        app_label = "testapp"
        constraints = [
            ArabicUniqueConstraint(
                "name",
                condition=models.Q(is_active=True),
                name="testapp_imprint_active_name_arabic_unique",
            ),
        ]

    def __str__(self):
        return self.name


class Tenant(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.name


class Member(models.Model):
    """Unique per tenant, by validator and constraint."""

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    name = models.CharField(max_length=100, validators=[ArabicUniqueValidator(scope=("tenant",))])

    class Meta:
        app_label = "testapp"
        constraints = [
            ArabicUniqueConstraint(
                "name", scope=("tenant",), name="testapp_member_tenant_name_arabic_unique"
            ),
        ]

    def __str__(self):
        return self.name


class SmsMessage(models.Model):
    name = models.CharField(max_length=100, blank=True)
    body = SmsTextField(max_segments=3, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.name or self.body[:20]
