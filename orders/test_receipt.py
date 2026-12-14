from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from . import services
from .models import Order, Shipment
from .test_ship import ShipTestData
from .tests import PICKUP, create_listing


@override_settings(
    SHIPPING_DEADLINE_HOURS=72,
    SHIPMENT_TRANSIT_HOURS=24,
    SHIPMENT_PICKUP_HOURS=48,
    RECEIPT_CONFIRMATION_HOURS=72,
)
class ReceiptTests(ShipTestData):
    def setUp(self):
        super().setUp()
        self.pickup = timezone.now()
        self.deadline = self.pickup + timedelta(hours=72)
        shipped_at = self.pickup - timedelta(hours=48)
        Order.objects.filter(pk=self.order.pk).update(
            placed_at=shipped_at - timedelta(hours=1)
        )
        with patch("django.utils.timezone.now", return_value=shipped_at):
            services.ship_order(self.order, self.seller)
        self.detail = reverse("orders:detail", args=[self.order.pk])
        self.client.force_login(self.buyer)

    def assert_completed(self, at):
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.COMPLETED)
        self.assertEqual(self.order.completed_at, at)
        self.assertEqual(self.listing.status, "已售出")

    def test_guest_home_does_not_advance_other_orders(self):
        self.client.get(self.detail)
        shipping = services.place_order(create_listing(self.seller), self.buyer, PICKUP)
        services.ship_order(shipping, self.seller)
        self.client.logout()
        with patch("django.utils.timezone.now", return_value=self.deadline):
            response = self.client.get(reverse("catalog:home"))
        self.assertEqual(response.status_code, 200)
        for order, status in (
            (shipping, Order.Status.SHIPPING),
            (self.order, Order.Status.AWAITING_RECEIPT),
        ):
            with self.subTest(status=status):
                order.refresh_from_db()
                self.assertEqual(order.status, status)
                self.assertIsNone(order.completed_at)
                self.assertEqual(order.listing.status, "交易中")

    def test_my_listings_catches_up_unseen_shipment(self):
        self.client.force_login(self.seller)
        with patch(
            "django.utils.timezone.now", return_value=self.deadline + timedelta(days=5)
        ):
            page = self.client.get(reverse("catalog:my_listings"))
        self.assert_completed(self.deadline)
        self.assertEqual(self.order.shipment.status, Shipment.Status.PICKED_UP)
        self.assertEqual(self.order.shipment.picked_up_at, self.pickup)
        self.assertEqual(page.context["listings"].get().status, "已售出")
        self.assertContains(page, "已售出")

    def test_overdue_receipt_no_longer_blocks_deletion(self):
        with patch("django.utils.timezone.now", return_value=self.deadline):
            self.assertFalse(services.has_open_orders(self.buyer))
            self.assertFalse(services.has_open_orders(self.seller))
        self.assert_completed(self.deadline)

    def test_dispute_still_blocks_deletion(self):
        self.client.get(self.detail)
        Order.objects.filter(pk=self.order.pk).update(status=Order.Status.DISPUTED)
        with patch("django.utils.timezone.now", return_value=self.deadline):
            self.assertTrue(services.has_open_orders(self.seller))
            self.assertTrue(services.has_open_orders(self.buyer))

    def test_sync_orders_uses_supplied_time(self):
        pending = services.place_order(create_listing(self.seller), self.buyer, PICKUP)
        Order.objects.filter(pk=pending.pk).update(placed_at=self.pickup)
        services.sync_orders(Order.objects.all(), now=self.deadline)
        pending.refresh_from_db()
        self.assertEqual(pending.cancelled_at, self.deadline)
        self.assert_completed(self.deadline)

    def test_late_list_completes_before_filtering(self):
        self.client.force_login(self.seller)
        with patch(
            "django.utils.timezone.now", return_value=self.deadline + timedelta(days=1)
        ):
            response = self.client.get(reverse("orders:list"), {"status": "訂單完成"})
        self.assert_completed(self.deadline)
        self.assertEqual(response.context["orders"], [self.order])

    @override_settings(RECEIPT_CONFIRMATION_HOURS=0.25)
    def test_detail_completes_at_exact_demo_deadline(self):
        deadline = self.pickup + timedelta(minutes=15)
        with patch(
            "django.utils.timezone.now",
            return_value=deadline - timedelta(microseconds=1),
        ):
            self.client.get(self.detail)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)
        with patch("django.utils.timezone.now", return_value=deadline):
            self.client.get(self.detail)
        self.assert_completed(deadline)

    def test_dispute_stops_auto_completion(self):
        self.client.get(self.detail)
        Order.objects.filter(pk=self.order.pk).update(status=Order.Status.DISPUTED)
        with patch("django.utils.timezone.now", return_value=self.deadline):
            self.client.get(self.detail)
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DISPUTED)
        self.assertIsNone(self.order.completed_at)
        self.assertEqual(self.listing.status, "交易中")

    def test_failed_auto_sale_keeps_list_available(self):
        other = services.place_order(create_listing(self.seller), self.buyer, PICKUP)
        services.ship_order(other, self.seller)
        self.listing.status = "已下架"
        self.listing.save(update_fields=["status"])
        with (
            patch(
                "django.utils.timezone.now",
                return_value=self.deadline + timedelta(days=3),
            ),
            self.assertLogs("orders.services", level="ERROR"),
        ):
            response = self.client.get(reverse("orders:list"))
        self.assertEqual(response.status_code, 200)
        other.refresh_from_db()
        self.assertEqual(other.status, Order.Status.COMPLETED)
        self.assertEqual(other.listing.status, "已售出")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)
        self.assertIsNone(self.order.completed_at)
