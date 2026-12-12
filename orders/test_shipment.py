import os
from runpy import run_path
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config import settings as project_settings


class DeadlineSettingsTests(SimpleTestCase):
    def load_settings(self, **env):
        with patch.dict(os.environ, env, clear=True):
            return run_path(project_settings.__file__)

    def test_default_deadline_settings(self):
        defaults = self.load_settings()
        self.assertEqual(defaults["SHIPPING_DEADLINE_HOURS"], 72)
        self.assertEqual(defaults["SHIPMENT_TRANSIT_HOURS"], 24)
        self.assertEqual(defaults["SHIPMENT_PICKUP_HOURS"], 48)
        self.assertEqual(defaults["RECEIPT_CONFIRMATION_HOURS"], 72)
        self.assertEqual(defaults["REVIEW_DEADLINE_DAYS"], 14)

    def test_invalid_deadline_names_environment_variable(self):
        for name, value in (
            ("SHIPPING_DEADLINE_HOURS", "0"),
            ("SHIPMENT_TRANSIT_HOURS", "nan"),
            ("SHIPMENT_PICKUP_HOURS", "inf"),
            ("RECEIPT_CONFIRMATION_HOURS", "-1"),
            ("REVIEW_DEADLINE_DAYS", "invalid"),
        ):
            with self.subTest(name=name, value=value):
                with self.assertRaisesRegex(ImproperlyConfigured, name):
                    self.load_settings(**{name: value})

    def test_pickup_must_be_later_than_transit(self):
        for pickup in ("0.5", "0.25"):
            with self.subTest(pickup=pickup):
                with self.assertRaises(ImproperlyConfigured) as error:
                    self.load_settings(
                        SHIPMENT_TRANSIT_HOURS="0.5", SHIPMENT_PICKUP_HOURS=pickup
                    )
                self.assertIn("SHIPMENT_TRANSIT_HOURS", str(error.exception))
                self.assertIn("SHIPMENT_PICKUP_HOURS", str(error.exception))
