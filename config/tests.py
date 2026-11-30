from django.conf import settings
from django.test import SimpleTestCase

from . import settings as project_settings


class SettingsTests(SimpleTestCase):
    def test_language_and_time_zone(self):
        self.assertEqual(settings.LANGUAGE_CODE, "zh-hant")
        self.assertEqual(settings.TIME_ZONE, "Asia/Taipei")
        self.assertTrue(settings.USE_TZ)

    def test_media_settings(self):
        self.assertEqual(project_settings.MEDIA_URL, "media/")
        self.assertEqual(settings.MEDIA_URL, "/media/")
        self.assertEqual(settings.MEDIA_ROOT, settings.BASE_DIR / "media")

    def test_project_templates_dir(self):
        self.assertIn(settings.BASE_DIR / "templates", settings.TEMPLATES[0]["DIRS"])

    def test_apps_installed(self):
        self.assertIn("accounts", settings.INSTALLED_APPS)
        self.assertIn("catalog", settings.INSTALLED_APPS)
