from unittest.mock import patch

from django.core import mail
from django.db import DatabaseError
from django.urls import reverse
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


class CancelViewTests(OrderTestData):
    def setUp(self):
        self.order = place_order(self.listing, self.buyer, self.order_data())
        self.detail_url = reverse("orders:detail", args=[self.order.pk])
        self.cancel_url = reverse("orders:cancel", args=[self.order.pk])

    def test_only_parties_can_post_cancellation(self):
        data = {"reason": "取消交易"}
        login = reverse("accounts:login")
        self.assertRedirects(
            self.client.post(self.cancel_url, data),
            f"{login}?next={self.detail_url}",
            fetch_redirect_response=False,
        )
        self.client.force_login(create_user("other@example.test"))
        self.assertEqual(self.client.post(self.cancel_url, data).status_code, 404)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(self.cancel_url).status_code, 405)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)

        response = self.client.post(
            self.cancel_url, {**data, "cancelled_by": "系統"}, follow=True
        )
        self.assertRedirects(response, self.detail_url)
        self.order.refresh_from_db()
        self.assertEqual(self.order.cancelled_by, "買家")
        self.assertEqual(mail.outbox, [])

    def test_missing_or_blank_reason_shows_error(self):
        for user in (self.buyer, self.seller):
            self.client.force_login(user)
            for data in ({}, {"reason": ""}, {"reason": " 　\t\n"}):
                with self.subTest(user=user, data=data):
                    response = self.client.post(self.cancel_url, data, follow=True)
                    self.assertContains(response, "請填寫取消原因")
                    self.assertNotContains(response, "data-toast")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)

    def test_reason_is_limited_to_200_characters(self):
        self.client.force_login(self.buyer)

        response = self.client.post(self.cancel_url, {"reason": "長" * 201})

        self.assertContains(response, 'aria-invalid="true"')
        self.assertNotContains(response, "data-toast")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)

        self.client.post(self.cancel_url, {"reason": "長" * 200})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertEqual(self.order.cancellation_reason, "長" * 200)

    def test_repeat_cancel_by_same_party_shows_success(self):
        self.client.force_login(self.buyer)
        self.client.post(self.cancel_url, {"reason": "買錯版本"})

        response = self.client.post(
            self.cancel_url, {"reason": "買錯版本"}, follow=True
        )

        self.assertContains(response, "data-toast")
        self.assertNotContains(response, "無法取消訂單")
        self.client.force_login(self.seller)
        response = self.client.post(
            self.cancel_url, {"reason": "書本破損"}, follow=True
        )
        self.assertContains(response, "這筆訂單已經不是「待出貨」，無法取消訂單。")
        self.assertNotContains(response, "data-toast")
        self.order.refresh_from_db()
        self.assertEqual(self.order.cancelled_by, "買家")
        self.assertEqual(self.order.cancellation_reason, "買錯版本")

    def test_stale_blank_cancel_redirects_with_status_error(self):
        shipment = services.ship_order(self.order, self.seller)
        data = {"reason": "　 "}
        self.client.force_login(create_user("other@example.test"))
        self.assertEqual(self.client.post(self.cancel_url, data).status_code, 404)
        self.client.force_login(self.buyer)

        response = self.client.post(self.cancel_url, data, follow=True)

        self.assertRedirects(response, self.detail_url)
        self.assertContains(response, "這筆訂單已經不是「待出貨」，無法取消訂單。")
        self.assertContains(response, shipment.tracking_number)
        self.assertNotContains(response, "請填寫取消原因")
        self.assertNotContains(response, self.cancel_url)
        self.assertNotContains(response, "data-toast")

    def test_stale_cancel_shows_current_shipment(self):
        shipment = services.ship_order(self.order, self.seller)
        self.client.force_login(self.buyer)

        response = self.client.post(
            self.cancel_url, {"reason": "買錯版本"}, follow=True
        )

        self.assertContains(response, "這筆訂單已經不是「待出貨」，無法取消訂單。")
        self.assertContains(response, shipment.tracking_number)
        self.assertNotContains(response, self.cancel_url)
        self.assertNotContains(response, "data-toast")

    def test_cancel_database_error_rolls_back_and_shows_alert(self):
        self.client.force_login(self.buyer)

        def fail_release(**kwargs):
            self.order.refresh_from_db()
            self.assertEqual(self.order.status, Order.Status.CANCELLED)
            self.assertEqual(self.order.cancelled_by, "買家")
            self.assertEqual(self.order.cancellation_reason, "買錯版本")
            self.assertIsNotNone(self.order.cancelled_at)
            raise DatabaseError

        with (
            patch("orders.services.Listing.objects.filter") as listings,
            self.assertLogs("orders.views", level="ERROR"),
        ):
            listings.return_value.update.side_effect = fail_release
            response = self.client.post(self.cancel_url, {"reason": "買錯版本"})

        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, "取消訂單失敗，請稍後再試。")
        self.assertNotContains(detail, "data-toast")
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
        self.assertEqual(self.order.cancelled_by, "")
        self.assertEqual(self.order.cancellation_reason, "")
        self.assertIsNone(self.order.cancelled_at)
        self.assertEqual(self.listing.status, "交易中")

    def test_release_failure_shows_error_without_success_toast(self):
        self.listing.status = "已下架"
        self.listing.save(update_fields=["status"])
        self.client.force_login(self.seller)

        with self.assertLogs("orders.views", level="ERROR"):
            response = self.client.post(
                self.cancel_url, {"reason": "書本破損"}, follow=True
            )

        self.assertContains(response, "取消訂單失敗")
        self.assertNotContains(response, "data-toast")

    def test_both_parties_see_cancel_form_only_while_pending(self):
        for user in (self.buyer, self.seller):
            self.client.force_login(user)
            with self.subTest(user=user):
                response = self.client.get(self.detail_url)
                self.assertContains(response, f'action="{self.cancel_url}"')
                self.assertContains(response, "取消原因")
                self.assertContains(response, 'name="reason"')
                self.assertContains(response, "確認取消訂單")
                self.assertContains(response, 'maxlength="200"')
                self.assertContains(response, "取消後不能復原，刊登會回到「上架中」。")

        services.ship_order(self.order, self.seller)
        for user in (self.buyer, self.seller):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(self.detail_url), self.cancel_url)

    def test_both_parties_see_cancelled_order_and_details(self):
        self.client.force_login(self.seller)
        reason = "書本破損 <補充>"
        response = self.client.post(self.cancel_url, {"reason": reason}, follow=True)
        self.assertRedirects(response, self.detail_url)
        self.assertContains(response, "已取消訂單")
        self.order.refresh_from_db()
        cancelled_at = timezone.localtime(self.order.cancelled_at)
        for user in (self.buyer, self.seller):
            with self.subTest(user=user):
                self.client.force_login(user)
                orders = self.client.get(reverse("orders:list"), {"status": "已取消"})
                self.assertContains(orders, self.detail_url)
                self.assertContains(orders, ">已取消</span>")
                self.assertNotContains(orders, "書本破損")
                detail = self.client.get(self.detail_url)
                self.assertContains(detail, "取消方")
                self.assertContains(
                    detail, '<dd class="text-body">賣家</dd>', html=True
                )
                self.assertContains(detail, "書本破損 &lt;補充&gt;")
                self.assertContains(detail, "取消時間")
                self.assertContains(detail, cancelled_at.strftime("%Y/%m/%d %H:%M"))
                self.assertNotContains(detail, self.cancel_url)
                self.assertNotContains(detail, "標記出貨")
                self.assertNotContains(detail, "data-toast")
        self.assertEqual(mail.outbox, [])
