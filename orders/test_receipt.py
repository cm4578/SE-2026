from datetime import timedelta
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from . import services
from .models import Order, Shipment
from .test_ship import ShipTestData
from .tests import PICKUP, create_listing, create_user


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
        self.url = reverse("orders:confirm_receipt", args=[self.order.pk])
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

    def test_buyer_confirms_once_before_deadline(self):
        self.client.get(self.detail)
        now = self.deadline - timedelta(seconds=1)
        with patch("django.utils.timezone.now", return_value=now):
            self.assertRedirects(self.client.post(self.url), self.detail)
        with patch("django.utils.timezone.now", return_value=self.deadline):
            self.client.post(self.url, follow=True)
        self.assert_completed(now)

    def test_manual_confirmation_and_retry_show_success_toast(self):
        self.client.get(self.detail)
        for attempt in (1, 2):
            with self.subTest(attempt=attempt):
                response = self.client.post(self.url, follow=True)
                self.assertContains(response, "data-toast")
                self.assertContains(response, "已確認收貨", count=1)
                self.assertNotContains(self.client.get(self.detail), "已確認收貨")

    def test_post_after_auto_completion_has_no_confirmation_notice(self):
        with patch("django.utils.timezone.now", return_value=self.deadline):
            self.client.get(self.detail)
            response = self.client.post(self.url, follow=True)
        self.assertContains(response, "交易已完成。")
        self.assertNotContains(response, "data-toast")
        self.assertNotContains(response, "確認收貨失敗")

    def test_post_catches_up_pickup_before_deadline(self):
        now = self.deadline - timedelta(seconds=1)
        with patch("django.utils.timezone.now", return_value=now):
            response = self.client.post(self.url)
        self.assertRedirects(response, self.detail, fetch_redirect_response=False)
        self.assert_completed(now)

    def test_post_catches_up_pickup_at_deadline(self):
        with patch("django.utils.timezone.now", return_value=self.deadline):
            response = self.client.post(self.url)
        self.assertRedirects(response, self.detail, fetch_redirect_response=False)
        self.assert_completed(self.deadline)
        self.assertEqual(list(get_messages(response.wsgi_request)), [])

    def test_late_post_uses_deadline(self):
        self.client.get(self.detail)
        with patch(
            "django.utils.timezone.now", return_value=self.deadline + timedelta(hours=1)
        ):
            self.client.post(self.url)
        self.assert_completed(self.deadline)

    def test_only_buyer_can_post(self):
        self.client.get(self.detail)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.logout()
        self.assertRedirects(
            self.client.post(self.url),
            f"{reverse('accounts:login')}?next={self.detail}",
            fetch_redirect_response=False,
        )
        for user in (self.seller, create_user("other@example.test")):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url).status_code, 404)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)

    def test_stale_confirmation_cannot_change_other_states(self):
        self.client.get(self.detail)
        self.order.refresh_from_db()
        for status in Order.Status:
            if status == Order.Status.AWAITING_RECEIPT:
                continue
            with self.subTest(status=status):
                Order.objects.filter(pk=self.order.pk).update(status=status)
                services.confirm_receipt(self.order)
                current = Order.objects.get(pk=self.order.pk)
                self.assertEqual(current.status, status)
                self.assertIsNone(current.completed_at)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "交易中")

    def assert_first_completion_wins(self, *, manual_first):
        self.client.get(self.detail)
        orders = Order.objects.filter(pk=self.order.pk)
        manual_at = self.deadline - timedelta(seconds=1)
        # 兩方都讀完待確認收貨的訂單後，才依指定順序執行實際寫入。
        with patch.object(services, "_complete_order") as complete:
            with patch("django.utils.timezone.now", return_value=manual_at):
                services.confirm_receipt(orders.select_related("shipment").get())
            with patch("django.utils.timezone.now", return_value=self.deadline):
                services.sync_orders(orders)
        manual, automatic = complete.call_args_list
        first, second = (manual, automatic) if manual_first else (automatic, manual)
        expected = manual_at if manual_first else self.deadline
        services._complete_order(*first.args)
        self.assert_completed(expected)
        with patch("orders.services.Listing.objects.filter") as listings:
            services._complete_order(*second.args)
            listings.assert_not_called()
        self.assert_completed(expected)

    def test_manual_completion_wins_race(self):
        self.assert_first_completion_wins(manual_first=True)

    def test_auto_completion_wins_race(self):
        self.assert_first_completion_wins(manual_first=False)

    def test_failed_sale_rolls_back_completion(self):
        self.client.get(self.detail)
        self.listing.status = "已下架"
        self.listing.save(update_fields=["status"])
        with self.assertLogs("orders.views", level="ERROR"):
            response = self.client.post(self.url, follow=True)
        self.assertContains(response, "確認收貨失敗")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)
        self.assertIsNone(self.order.completed_at)

    def test_buyer_expands_receipt_form_before_confirming(self):
        response = self.client.get(self.detail)
        self.assertContains(response, "已取貨。確認書況無誤後，按「確認收貨」。")
        self.assertRegex(
            response.content.decode(),
            r"(?s)<details(?![^>]*\bopen\b)[^>]*>\s*<summary[^>]*>\s*確認收貨"
            r'.*?</summary>\s*<form method="post"\s+action="'
            + self.url
            + r'"[^>]*>.*?<button type="submit"[^>]*>確認已收到書</button>'
            r"\s*<p[^>]*>確認後不能復原，交易完成，刊登會變成「已售出」。</p>"
            r"\s*</form>\s*</details>",
        )
        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.detail), self.url)

    def test_completion_time_only_on_detail_for_both_parties(self):
        with patch("django.utils.timezone.now", return_value=self.deadline):
            for user in (self.buyer, self.seller):
                self.client.force_login(user)
                detail = self.client.get(self.detail)
                self.assertNotContains(detail, self.url)
                stamp = timezone.localtime(self.deadline).strftime("%Y/%m/%d %H:%M")
                self.assertContains(detail, ">訂單完成</span>")
                self.assertContains(detail, "交易已完成。")
                self.assertContains(detail, f"完成時間：{stamp}")
                orders = self.client.get(reverse("orders:list"))
                self.assertContains(orders, ">訂單完成</span>", count=2)
                self.assertNotContains(orders, "完成時間")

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
