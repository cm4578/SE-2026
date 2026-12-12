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
from .models import Order, Shipment
from .test_ship import ShipTestData
from .tests import PICKUP, create_listing, create_user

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

    def detail_at(self, now):
        with patch("django.utils.timezone.now", return_value=now):
            response = self.client.get(self.detail_url)
        self.order.refresh_from_db()
        self.shipment.refresh_from_db()
        return response

    def test_monday_shipment_arrives_wednesday(self):
        """週一 15 點出貨，週二 15 點配送，週三 15 點取貨（Q43）。"""
        for now, status in (
            (TUESDAY - SECOND, Shipment.Status.SHIPPED),
            (TUESDAY, Shipment.Status.IN_TRANSIT),
            (WEDNESDAY - SECOND, Shipment.Status.IN_TRANSIT),
            (WEDNESDAY, Shipment.Status.PICKED_UP),
        ):
            with self.subTest(now=now):
                response = self.detail_at(now)
                self.assertEqual(self.shipment.status, status)
                self.assertContains(response, status)
                self.assertContains(response, self.shipment.tracking_number)
                self.assertContains(response, "2026/12/07 15:00")
                if now < WEDNESDAY:
                    self.assertIsNone(self.shipment.picked_up_at)
                    self.assertEqual(self.order.status, Order.Status.SHIPPING)
                else:
                    self.assertEqual(self.shipment.picked_up_at, WEDNESDAY)
                    self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)
                self.assertContains(response, self.order.status)

    def test_late_list_view_applies_both_steps_before_filtering(self):
        late = WEDNESDAY + timedelta(days=4)
        with patch("django.utils.timezone.now", return_value=late):
            self.client.force_login(self.seller)
            response = self.client.get(reverse("orders:list"), {"status": "待確認收貨"})

        self.assertEqual(response.context["orders"], [self.order])
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, Shipment.Status.PICKED_UP)
        self.assertEqual(self.shipment.picked_up_at, WEDNESDAY)
        self.assertContains(response, ">待確認收貨</span>", count=2)

    def test_early_transit_still_takes_42_hours_to_pickup(self):
        monday_night = MONDAY + timedelta(hours=6)
        with patch("django.utils.timezone.now", return_value=monday_night):
            self.assertTrue(services.advance_shipment(self.shipment))

        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, Shipment.Status.IN_TRANSIT)
        for now in (TUESDAY, WEDNESDAY - SECOND):
            self.detail_at(now)
            self.assertEqual(self.shipment.status, Shipment.Status.IN_TRANSIT)
            self.assertIsNone(self.shipment.picked_up_at)
            self.assertEqual(self.order.status, Order.Status.SHIPPING)

        self.detail_at(WEDNESDAY)
        self.assertEqual(self.shipment.picked_up_at - monday_night, timedelta(hours=42))
        self.assertEqual(self.shipment.status, Shipment.Status.PICKED_UP)
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)

    def test_list_uses_each_shipment_time(self):
        for delay in (1, 2):
            with patch(
                "django.utils.timezone.now",
                return_value=MONDAY + timedelta(hours=delay),
            ):
                order = services.place_order(
                    create_listing(self.seller), self.buyer, PICKUP
                )
                services.ship_order(order, self.seller)

        now = WEDNESDAY + timedelta(hours=1)
        with patch("django.utils.timezone.now", return_value=now):
            response = self.client.get(reverse("orders:list"), {"status": "運送中"})

        self.assertEqual(response.context["orders"], [order])
        shipments = Shipment.objects.order_by("shipped_at")
        self.assertEqual(
            list(shipments.values_list("picked_up_at", flat=True)),
            [WEDNESDAY, now, None],
        )
        self.assertEqual(shipments.last().status, Shipment.Status.IN_TRANSIT)

    def test_receipt_deadline_uses_pickup_and_demo_settings(self):
        self.assertIsNone(services.receipt_deadline(self.shipment))
        with self.settings(SHIPMENT_TRANSIT_HOURS=0.5, SHIPMENT_PICKUP_HOURS=1):
            self.detail_at(MONDAY + timedelta(minutes=30))
            self.assertEqual(self.shipment.status, Shipment.Status.IN_TRANSIT)
            self.detail_at(TUESDAY)

        pickup = MONDAY + timedelta(hours=1)
        self.assertEqual(self.shipment.picked_up_at, pickup)
        self.assertEqual(
            services.receipt_deadline(self.shipment), pickup + timedelta(hours=72)
        )
        with self.settings(RECEIPT_CONFIRMATION_HOURS=0.25):
            self.assertEqual(
                services.receipt_deadline(self.shipment), pickup + timedelta(minutes=15)
            )

    def test_overdue_manual_request_keeps_scheduled_pickup(self):
        self.detail_at(TUESDAY)
        with patch("django.utils.timezone.now", return_value=WEDNESDAY + SECOND):
            self.assertFalse(services.advance_shipment(self.shipment))

        self.shipment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.shipment.picked_up_at, WEDNESDAY)
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)

    def test_manual_pickup_time_survives_later_updates(self):
        self.detail_at(TUESDAY)
        manual = TUESDAY + timedelta(minutes=45)
        with patch("django.utils.timezone.now", return_value=manual):
            self.assertTrue(services.advance_shipment(self.shipment))

        self.shipment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.shipment.status, Shipment.Status.PICKED_UP)
        self.assertEqual(self.shipment.picked_up_at, manual)
        self.assertEqual(
            services.receipt_deadline(self.shipment), manual + timedelta(hours=72)
        )
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)
        with patch("django.utils.timezone.now", return_value=WEDNESDAY):
            self.assertFalse(services.advance_shipment(self.shipment))
        self.detail_at(WEDNESDAY + timedelta(days=1))
        self.assertEqual(self.shipment.picked_up_at, manual)
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)

    def test_only_shipping_orders_can_advance(self):
        self.detail_at(TUESDAY)
        for status in Order.Status:
            if status == Order.Status.SHIPPING:
                continue
            with self.subTest(status=status):
                Order.objects.filter(pk=self.order.pk).update(status=status)
                with patch("django.utils.timezone.now", return_value=TUESDAY):
                    self.assertFalse(services.advance_shipment(self.shipment))
                self.detail_at(WEDNESDAY)
                self.assertEqual(self.order.status, status)
                self.assertEqual(self.shipment.status, Shipment.Status.IN_TRANSIT)
                self.assertIsNone(self.shipment.picked_up_at)

    def test_stale_manual_request_cannot_skip_a_step(self):
        with patch("django.utils.timezone.now", return_value=MONDAY + SECOND):
            self.assertTrue(services.advance_shipment(self.shipment))
            self.assertFalse(services.advance_shipment(self.shipment))
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, Shipment.Status.IN_TRANSIT)
        self.assertIsNone(self.shipment.picked_up_at)

    def test_stranger_cannot_see_or_update_shipment(self):
        with patch("django.utils.timezone.now", return_value=WEDNESDAY):
            self.client.force_login(create_user("stranger@example.test"))
            self.assertEqual(self.client.get(self.detail_url).status_code, 404)
            response = self.client.get(reverse("orders:list"))
        self.assertEqual(response.context["orders"], [])
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, Shipment.Status.SHIPPED)
