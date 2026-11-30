from django.conf import settings
from django.test import SimpleTestCase


class SettingsTests(SimpleTestCase):
    def test_language_and_time_zone(self):
        self.assertEqual(settings.LANGUAGE_CODE, "zh-hant")
        self.assertEqual(settings.TIME_ZONE, "Asia/Taipei")
        self.assertTrue(settings.USE_TZ)
