from django.utils import timezone

from . import services
from .models import Order, Shipment
from .services import place_order
from .tests import OrderTestData, create_user


class CancellationRecordTests(OrderTestData):
    def test_new_order_has_no_cancellation_record(self):
        order = place_order(self.listing, self.buyer, self.order_data())

        self.assertEqual(order.cancelled_by, "")
        self.assertEqual(order.cancellation_reason, "")
        self.assertIsNone(order.cancelled_at)


class CancelOrderTests(OrderTestData):
    def setUp(self):
        self.order = place_order(self.listing, self.buyer, self.order_data())

    def test_buyer_cancels_and_listing_can_be_ordered_again(self):
        before = timezone.now()

        services.cancel_order(self.order, self.buyer, "  買錯版本了　")

        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertEqual(self.order.cancelled_by, "買家")
        self.assertEqual(self.order.cancellation_reason, "買錯版本了")
        self.assertGreaterEqual(self.order.cancelled_at, before)
        self.assertLessEqual(self.order.cancelled_at, timezone.now())
        self.assertEqual(self.listing.status, "上架中")
        new_order = place_order(self.listing, self.buyer, self.order_data())
        self.assertNotEqual(new_order.pk, self.order.pk)

    def test_blank_reason_keeps_order_and_listing_unchanged(self):
        for user in (self.buyer, self.seller):
            with self.subTest(user=user):
                with self.assertRaises(services.MissingCancellationReason):
                    services.cancel_order(self.order, user, " \n\t　")

        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
        self.assertIsNone(self.order.cancelled_at)
        self.assertEqual(self.listing.status, "交易中")

    def test_failed_release_rolls_back_cancellation(self):
        self.listing.status = "已下架"
        self.listing.save(update_fields=["status"])

        with self.assertRaises(services.CancellationFailed):
            services.cancel_order(self.order, self.seller, "書本破損")

        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
        self.assertEqual(self.order.cancelled_by, "")
        self.assertEqual(self.order.cancellation_reason, "")
        self.assertIsNone(self.order.cancelled_at)
        self.assertEqual(self.listing.status, "已下架")

    def test_seller_cancel_blocks_stale_ship_and_repeat_cancel(self):
        stale = Order.objects.get(pk=self.order.pk)
        services.cancel_order(self.order, self.seller, "書本破損")
        self.order.refresh_from_db()
        cancelled_at = self.order.cancelled_at

        with self.assertRaises(services.OrderNotPendingShipment):
            services.ship_order(stale, self.seller)
        with self.assertRaises(services.OrderNotPendingShipment):
            services.cancel_order(stale, self.buyer, "已買到書")

        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertEqual(self.order.cancelled_by, "賣家")
        self.assertEqual(self.order.cancellation_reason, "書本破損")
        self.assertEqual(self.order.cancelled_at, cancelled_at)
        self.assertEqual(self.listing.status, "上架中")
        self.assertFalse(Shipment.objects.exists())

    def test_shipment_blocks_stale_cancel(self):
        stale = Order.objects.get(pk=self.order.pk)
        shipment = services.ship_order(self.order, self.seller)

        with self.assertRaises(services.OrderNotPendingShipment):
            services.cancel_order(stale, self.buyer, "買錯版本")

        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.SHIPPING)
        self.assertEqual(self.order.shipment, shipment)
        self.assertIsNone(self.order.cancelled_at)
        self.assertEqual(self.listing.status, "交易中")

    def test_other_statuses_reject_both_parties(self):
        for status in Order.Status:
            if status == Order.Status.PENDING_SHIPMENT:
                continue
            Order.objects.filter(pk=self.order.pk).update(status=status)
            for user in (self.buyer, self.seller):
                with self.subTest(status=status, user=user):
                    with self.assertRaises(services.OrderNotPendingShipment):
                        services.cancel_order(self.order, user, "取消交易")
                    self.order.refresh_from_db()
                    self.assertEqual(self.order.status, status)
                    self.assertIsNone(self.order.cancelled_at)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "交易中")

    def test_relisting_preserves_purchase_restrictions(self):
        services.cancel_order(self.order, self.buyer, "買錯版本")
        self.listing.refresh_from_db()
        unverified = create_user("reader@example.test", email_verified=False)
        for user in (self.seller, unverified):
            with self.subTest(user=user):
                with self.assertRaises(services.OrderRejected):
                    place_order(self.listing, user, self.order_data())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")
