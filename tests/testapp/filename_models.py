"""An isolated upload model for filename admin form tests."""

from django.db import models


class Attachment(models.Model):
    title = models.CharField(max_length=100)
    document = models.FileField(upload_to="documents")
    other = models.FileField(upload_to="attachments", blank=True)

    class Meta:
        app_label = "testapp"

    def __str__(self):
        return self.title
