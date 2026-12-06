---
title: Arabic CSV import | django-rtl-admin
description: Import Arabic CSV files into Django admin with explicit column aliases, automatic encoding and delimiter detection, and a preview before saving.
---

# Arabic CSV import { #csv-import }

Use `CsvImportAdminMixin` to upload a CSV file from a model's changelist, review
row errors, and confirm the creation of new records. The mixin is opt-in per
`ModelAdmin`; it does not update existing records.

## Enable import for a model { #enable-import }

Put `CsvImportAdminMixin` before `admin.ModelAdmin`. For example, suppose
`Book` has required `title` and `quantity` fields and an optional
`catalogue_code` field:

```python
from django.contrib import admin

from django_rtl_admin.imports import CsvImportAdminMixin

from .models import Book


@admin.register(Book)
class BookAdmin(CsvImportAdminMixin, admin.ModelAdmin):
    csv_import_fields = {
        "title": ("العنوان", "Title"),
        "quantity": ("الكمية", "Quantity"),
        "catalogue_code": "رمز الفهرس",
    }
```

Before enabling import, check your configuration:

- Use editable model field names other than the primary key as the keys in
  `csv_import_fields`. Run `python manage.py check`; system check
  [`rtl_admin.E008`](system-checks.md#csv-import-field-check) reports unknown
  fields or fields that are not editable or are primary keys.
- For each field, give a sequence of accepted CSV headers, or a single string
  for one alias. Include the model field name or its display label as an alias
  if you want to accept it; neither is inferred. Use distinct aliases for
  different fields.

The importer compares headers and aliases using the package's
[Arabic normalization rules](api.md#normalized-arabic-search) and Unicode
`casefold()`. For instance, `العُنْوان` matches `العنوان`, and `TITLE` matches
`Title`. This matching does not depend on the active admin language.

## Prepare and upload the CSV { #prepare-csv }

Put the headers in the first row. This file uses the Arabic comma (`،`) as a
separator. The quoted title contains a literal Arabic comma, and both digit
styles in the quantity column are accepted:

```csv
العُنْوان،الكمية
"مقدمة، الطبعة الثانية"،١٢
أبواب المدينة،۳
```

For binary input, a UTF-8 byte-order mark (BOM) selects UTF-8 with BOM.
Without one, decoding tries strict UTF-8 first, then Windows-1256. The importer
looks for comma (`,`), semicolon (`;`), tab, or Arabic comma (`،`). It defaults
to comma for a single column and breaks detection ties in the order listed.
Quoted delimiters and line breaks inside cells are preserved. Unicode bidi
controls and surrounding whitespace are removed from headers and values.
There is no encoding or delimiter selector in the admin; if detection is
ambiguous, re-export with an unambiguous delimiter or read the file in Python
with [explicit overrides](api.md#csv-import).

Unknown headers, multiple headers for the same field, and missing required
headers block the entire import. Whether a column is required depends on the
CSV `ModelForm` field's `required` setting. The mixin uses the model's standard
form fields and honors custom validation from `ModelAdmin.form`. Read-only
fields, file inputs, multiple selections, and widgets that need multiple cells
(such as split date and time inputs) cannot be mapped. A foreign-key cell takes
the related object's ID by default.

If you omit an optional column, Django's normal `ModelForm` rules for omitted
values and defaults apply. A blank cell in a column that is present is not the
same as omitting the column. Before
validation, the admin converts Arabic-Indic (`٠١٢٣٤٥٦٧٨٩`) and Eastern
Arabic-Indic (`۰۱۲۳۴۵۶۷۸۹`, also known as Persian) digits to ASCII in **all**
mapped values, including text fields such as `catalogue_code`.
The [standalone reader](api.md#csv-import) keeps the original digit shapes.

## Preview and confirm { #preview-and-confirm }

1. From the model's changelist, choose **Import CSV** and upload the file.
   The admin checks the model's add permission throughout the import.
2. Review the preview and any row errors. The preview writes no model records.
   Wrong-width rows and rows that fail validation are skipped. If the file
   cannot be parsed, for example because of broken CSV quoting, correct it
   and upload it again.
3. Confirm to save only the rows that passed the preview and pass validation
   again at confirmation. Each successful creation is recorded in Django admin
   history in the same transaction. If the database rejects a write, the
   transaction rolls back both the new records and their history entries.

If you need to correct a file, edit it and upload it again before confirming.

## Upload and confirmation limits, and custom templates { #limits-cache-templates }

Override these class attributes on the `ModelAdmin` to change the upload limits:

| Attribute | Default |
| --- | --- |
| `csv_import_max_rows` | `1000` data rows |
| `csv_import_max_bytes` | `1_048_576` bytes (1 MiB) |

The preview page carries the eligible rows in a signed, compressed payload
that the browser sends back in the confirmation POST. The payload is
**not encrypted**: signing detects tampering but does not hide the row data.
The importer uses no server-side cache for preview data. It stores a separate
signing salt for each preview in the Django session and consumes that salt on
confirmation. A new upload replaces the previous preview for the same model.
The payload expires after 15 minutes; upload the file again if it expires.
Django sessions must still be usable across workers in a multi-worker deployment.

The confirmation payload can have a different size than the uploaded CSV.
If confirmation requests are rejected for size, check Django's
`DATA_UPLOAD_MAX_MEMORY_SIZE` and the request-body limit on any reverse proxy
in front of Django.

The mixin supplies its own default changelist template. If you set a custom
`change_list_template`, it must extend
`django_rtl_admin/csv_import/change_list.html`. If you override the
`object-tools-items` block, keep `{{ block.super }}` to preserve the import link.
