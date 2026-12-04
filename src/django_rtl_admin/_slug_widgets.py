"""Admin-only media for previews of the opt-in ArabicSlugField."""

from django.contrib.admin.widgets import AdminTextInputWidget

_PREPOPULATE_SCRIPT = "admin/js/prepopulate.js"
_ARABIC_SLUG_SCRIPT = "django_rtl_admin/js/arabic-slug.js"


class _AdminSlugInput(AdminTextInputWidget):
    class Media:
        js = (_PREPOPULATE_SCRIPT, _ARABIC_SLUG_SCRIPT)
