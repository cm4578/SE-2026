from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.db import connection
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from catalog.models import Listing

from . import services
from .models import Order, Shipment
from .tests import PICKUP, OrderTestData, create_listing


@override_settings(SHIPPING_DEADLINE_HOURS=72)
class ShippingDeadlineTests(OrderTestData):
    def setUp(self):
        self.order = services.place_order(self.listing, self.buyer, self.order_data())
        self.deadline = self.order.placed_at + timedelta(hours=72)
        self.detail = reverse("orders:detail", args=[self.order.pk])

    def test_detail_expires_at_exact_deadline(self):
        self.client.force_login(self.seller)
        before = self.deadline - timedelta(microseconds=1)
        with patch("django.utils.timezone.now", return_value=before):
            self.assertContains(self.client.get(self.detail), "標記出貨")
        with patch("django.utils.timezone.now", return_value=self.deadline):
            response = self.client.get(self.detail)
        self.assertContains(response, ">已取消</span>")
        self.assertNotContains(response, "標記出貨")
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.cancelled_by, Order.CancellationSource.SYSTEM)
        self.assertEqual(self.order.cancelled_at, self.deadline)
        self.assertEqual(self.order.cancellation_reason, "")
        self.assertEqual(self.listing.status, "上架中")

    def test_both_parties_see_system_cancellation_after_late_visit(self):
        for user in (self.buyer, self.seller):
            self.client.force_login(user)
            with patch(
                "django.utils.timezone.now",
                return_value=self.deadline + timedelta(hours=5),
            ):
                page = self.client.get(reverse("orders:list"), {"status": "已取消"})
                self.assertContains(page, self.detail)
                self.assertContains(page, ">已取消</span>", count=2)
                detail = self.client.get(self.detail)
            self.assertContains(detail, "下單滿 72 小時仍未出貨，系統自動取消")
            self.assertContains(detail, "取消時間")
            self.assertContains(
                detail, timezone.localtime(self.deadline).strftime("%Y/%m/%d %H:%M")
            )
            self.assertNotContains(detail, "取消原因")
            self.assertNotContains(detail, "取消方")
            self.assertNotContains(detail, "data-toast")
        self.assertEqual(mail.outbox, [])

    def assert_expires_during_write(self, action, *args):
        before = self.deadline - timedelta(microseconds=1)
        savepoint = connection.savepoint

        # TestCase 已在交易中，寫入交易建立儲存點時讓時鐘跨過期限。
        def cross_deadline():
            clock.return_value = self.deadline + timedelta(seconds=1)
            return savepoint()

        with (
            patch("django.utils.timezone.now", return_value=before) as clock,
            patch.object(connection, "savepoint", side_effect=cross_deadline),
            self.assertRaises(services.OrderNotPendingShipment),
        ):
            action(self.order, *args)
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertEqual(self.order.cancelled_by, Order.CancellationSource.SYSTEM)
        self.assertEqual(self.order.cancelled_at, self.deadline)
        self.assertEqual(self.order.cancellation_reason, "")
        self.assertEqual(self.listing.status, "上架中")
        self.assertFalse(Shipment.objects.exists())

    def test_ship_crosses_deadline_before_update(self):
        self.assert_expires_during_write(services.ship_order, self.seller)

    def test_manual_cancel_crosses_deadline_before_update(self):
        self.assert_expires_during_write(services.cancel_order, self.buyer, "買錯版本")

    def test_late_ship_cannot_beat_expiry(self):
        with patch("django.utils.timezone.now", return_value=self.deadline):
            with self.assertRaises(services.OrderNotPendingShipment):
                services.ship_order(self.order, self.seller)
        self.order.refresh_from_db()
        self.assertEqual(self.order.cancelled_by, Order.CancellationSource.SYSTEM)
        self.assertFalse(Shipment.objects.exists())

    def test_late_manual_cancel_cannot_replace_expiry(self):
        with patch("django.utils.timezone.now", return_value=self.deadline):
            for user in (self.buyer, self.seller):
                with self.assertRaises(services.OrderNotPendingShipment):
                    services.cancel_order(self.order, user, "買錯版本")
        self.order.refresh_from_db()
        self.assertEqual(self.order.cancelled_by, Order.CancellationSource.SYSTEM)
        self.assertEqual(self.order.cancellation_reason, "")

    def test_shipped_before_deadline_stays_in_transit(self):
        with patch(
            "django.utils.timezone.now",
            return_value=self.deadline - timedelta(seconds=1),
        ):
            shipment = services.ship_order(self.order, self.seller)
        services.sync_shipping_deadlines(Order.objects.all(), now=self.deadline)
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.SHIPPING)
        self.assertEqual(self.order.shipment, shipment)
        self.assertIsNone(self.order.cancelled_at)
        self.assertEqual(self.listing.status, "交易中")

    @override_settings(SHIPPING_DEADLINE_HOURS=0.25)
    def test_demo_deadline_does_not_release_reordered_listing(self):
        due = self.order.placed_at + timedelta(minutes=15)
        with patch("django.utils.timezone.now", return_value=due):
            new_order = services.place_order(
                self.listing, self.buyer, self.order_data()
            )
            services.sync_shipping_deadlines(Order.objects.all())
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.cancelled_at, due)
        self.assertEqual(self.listing.status, "交易中")
        self.assertNotEqual(new_order.pk, self.order.pk)

    def test_expired_order_no_longer_blocks_account_deletion(self):
        with patch("django.utils.timezone.now", return_value=self.deadline):
            self.assertFalse(services.has_open_orders(self.seller))
            self.assertFalse(services.has_open_orders(self.buyer))

    def test_checkout_post_can_purchase_expired_listing(self):
        self.client.force_login(self.buyer)
        with patch("django.utils.timezone.now", return_value=self.deadline):
            response = self.client.post(
                reverse("orders:create", args=[self.listing.pk]), PICKUP
            )
        new_order = Order.objects.get(status=Order.Status.PENDING_SHIPMENT)
        self.assertNotEqual(new_order.pk, self.order.pk)
        self.assertRedirects(response, reverse("orders:detail", args=[new_order.pk]))

    def first_visit(self, name, *, user=None, single=True):
        if user:
            self.client.force_login(user)
        url = reverse(name, args=[self.listing.pk] if single else [])
        with patch("django.utils.timezone.now", return_value=self.deadline):
            return self.client.get(url)

    def test_home_includes_newly_available_listing(self):
        page = self.first_visit("catalog:home", single=False)
        self.assertEqual(page.context["listings"], [self.listing])

    def test_public_detail_is_available_again(self):
        page = self.first_visit("catalog:listing_detail")
        self.assertContains(page, self.listing.book.title)

    def test_my_listings_shows_released_status(self):
        page = self.first_visit("catalog:my_listings", user=self.seller, single=False)
        self.assertEqual(page.context["listings"].get().status, "上架中")

    def test_manage_shows_released_status(self):
        page = self.first_visit("catalog:listing_manage", user=self.seller)
        self.assertEqual(page.context["listing"].status, "上架中")

    def test_admin_detail_syncs_only_requested_listing(self):
        other = self.another_order()
        admin = User.objects.create_superuser("admin@example.test")
        self.first_visit("admin:catalog_listing_change", user=admin)
        other.refresh_from_db()
        self.assertEqual(other.status, Order.Status.PENDING_SHIPMENT)
        self.assertEqual(other.listing.status, "交易中")

    def test_admin_list_syncs_all_listings(self):
        other = self.another_order()
        admin = User.objects.create_superuser("admin@example.test")
        page = self.first_visit(
            "admin:catalog_listing_changelist", user=admin, single=False
        )
        listings = page.context["cl"].result_list
        self.assertCountEqual(
            [item.pk for item in listings], [self.listing.pk, other.listing_id]
        )
        self.assertTrue(all(item.status == "上架中" for item in listings))

    def test_checkout_get_shows_released_listing(self):
        page = self.first_visit("orders:create", user=self.buyer)
        self.assertTemplateUsed(page, "orders/checkout.html")
        self.assertEqual(page.context["listing"].status, "上架中")

    def test_checkout_post_syncs_once(self):
        self.client.force_login(self.buyer)
        with (
            patch("django.utils.timezone.now", return_value=self.deadline),
            patch(
                "orders.views.sync_shipping_deadlines",
                wraps=services.sync_shipping_deadlines,
            ) as sync,
            patch("orders.services.sync_shipping_deadlines", sync),
        ):
            response = self.client.post(
                reverse("orders:create", args=[self.listing.pk]), PICKUP
            )
        self.assertEqual(response.status_code, 302)
        sync.assert_called_once()

    def test_admin_can_see_released_listing(self):
        admin = User.objects.create_superuser("admin@example.test")
        page = self.first_visit("admin:catalog_listing_change", user=admin)
        self.assertEqual(page.context["original"].status, "上架中")

    def another_order(self):
        with patch("django.utils.timezone.now", return_value=self.order.placed_at):
            return services.place_order(create_listing(self.seller), self.buyer, PICKUP)

    def test_bad_listing_rolls_back_only_its_order_on_home(self):
        other = self.another_order()
        self.listing.status = "已下架"
        self.listing.save(update_fields=["status"])
        with self.assertLogs("orders.services", level="ERROR") as log:
            page = self.first_visit("catalog:home", single=False)
        self.assertEqual(page.status_code, 200)
        self.assertIn(f"訂單 {self.order.pk}", log.output[0])
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
        self.assertIsNone(self.order.cancelled_at)
        self.assertEqual(self.order.cancelled_by, "")
        self.assertEqual(self.listing.status, "已下架")
        other.refresh_from_db()
        self.assertEqual(other.cancelled_by, Order.CancellationSource.SYSTEM)
        self.assertEqual(other.listing.status, "上架中")
        self.assertEqual(page.context["listings"], [other.listing])

    def test_stale_expiry_candidate_cannot_release_new_order(self):
        stale = Order.objects.get(pk=self.order.pk)
        services.cancel_order(self.order, self.buyer, "買錯版本")
        replacement = services.place_order(self.listing, self.buyer, self.order_data())

        services._cancel(stale, Order.CancellationSource.SYSTEM, "")

        self.order.refresh_from_db()
        replacement.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.cancelled_by, Order.CancellationSource.BUYER)
        self.assertEqual(self.order.cancellation_reason, "買錯版本")
        self.assertEqual(replacement.status, Order.Status.PENDING_SHIPMENT)
        self.assertIsNone(replacement.cancelled_at)
        self.assertEqual(self.listing.status, "交易中")

    def test_deletion_request_alone_blocks_released_listing(self):
        self.seller.deletion_request_id = uuid4()
        self.seller.save()
        self.first_visit("catalog:home", single=False)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")
        self.assertFalse(Listing.objects.filter(Listing.PUBLIC).exists())
        self.assertFalse(self.listing.reserve())

    def test_deletion_request_and_admin_restriction_still_block_purchase(self):
        request_id = uuid4()
        self.seller.deletion_request_id = request_id
        self.seller.save()
        self.listing.admin_restricted = True
        self.listing.admin_removal_reason = "內容不符"
        self.listing.save()
        self.first_visit("catalog:home", single=False)
        self.listing.refresh_from_db()
        self.seller.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")
        self.assertEqual(self.seller.deletion_request_id, request_id)
        self.assertTrue(self.listing.admin_restricted)
        self.assertEqual(self.listing.admin_removal_reason, "內容不符")
        self.assertFalse(Listing.objects.filter(Listing.PUBLIC).exists())
        self.assertFalse(self.listing.reserve())
        self.seller.deletion_request_id = None
        self.seller.save()
        self.assertFalse(Listing.objects.filter(Listing.PUBLIC).exists())
        self.assertFalse(self.listing.reserve())
