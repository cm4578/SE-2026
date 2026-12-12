import os
from datetime import datetime, timedelta
from runpy import run_path
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config import settings as project_settings

from . import services
from .models import Shipment
from .test_ship import ShipTestData

MONDAY = timezone.make_aware(datetime(2026, 12, 7, 15))
TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = MONDAY + timedelta(days=2)
SECOND = timedelta(seconds=1)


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


@override_settings(
    SHIPMENT_TRANSIT_HOURS=24,
    SHIPMENT_PICKUP_HOURS=48,
    RECEIPT_CONFIRMATION_HOURS=72,
)
class ShipmentTests(ShipTestData):
    def setUp(self):
        super().setUp()
        self.detail_url = reverse("orders:detail", args=[self.order.pk])
        with patch("django.utils.timezone.now", return_value=MONDAY):
            self.shipment = services.ship_order(self.order, self.seller)
            self.client.force_login(self.buyer)

    def test_stale_manual_request_cannot_skip_a_step(self):
        with patch("django.utils.timezone.now", return_value=MONDAY + SECOND):
            self.assertTrue(services.advance_shipment(self.shipment))
            self.assertFalse(services.advance_shipment(self.shipment))
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, Shipment.Status.IN_TRANSIT)
        self.assertIsNone(self.shipment.picked_up_at)
