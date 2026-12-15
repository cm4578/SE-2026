from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError
from django.test import Client, override_settings
from django.urls import reverse

from accounts.models import User
from backoffice.models import AdminLog

from . import services
from .models import Order, Shipment
from .test_ship import ShipTestData


@override_settings(
    SHIPMENT_TRANSIT_HOURS=24,
    SHIPMENT_PICKUP_HOURS=48,
    RECEIPT_CONFIRMATION_HOURS=72,
)
class ShipmentAdminTests(ShipTestData):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("admin@example.test")
        self.client.force_login(self.admin)
        self.shipment = services.ship_order(self.order, self.seller)
        self.list_url = reverse("admin:orders_shipment_changelist")
        self.detail_url = reverse(
            "admin:orders_shipment_change", args=[self.shipment.pk]
        )

    def test_shipment_pages_are_read_only(self):
        index = self.client.get(reverse("admin:index"))
        self.assertContains(index, self.list_url)
        self.assertContains(index, "模擬物流")
        listing = self.client.get(self.list_url)
        self.assertContains(listing, self.detail_url)
        self.assertNotContains(listing, 'name="_selected_action"')
        detail = self.client.get(self.detail_url)
        for page in (listing, detail):
            self.assertContains(page, self.shipment.tracking_number)
            self.assertContains(page, "運送中")
            self.assertContains(page, "已出貨")
            self.assertNotContains(page, self.order.phone)
        self.assertNotContains(detail, "Order")
        self.assertNotContains(detail, 'name="_save"')
        for url in (
            reverse("admin:orders_shipment_add"),
            self.detail_url,
            reverse("admin:orders_shipment_delete", args=[self.shipment.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.post(url, {"status": "已取貨", "post": "yes"})
                self.assertEqual(response.status_code, 403)
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, "已出貨")

    def test_list_and_detail_show_shipment_number_when_order_number_differs(self):
        shipment_id = self.order.pk + 1
        Shipment.objects.filter(pk=self.shipment.pk).update(id=shipment_id)
        detail_url = reverse("admin:orders_shipment_change", args=[shipment_id])

        with self.subTest(page="清單"):
            listing = self.client.get(self.list_url)
            self.assertContains(listing, "物流編號")
            self.assertContains(
                listing, f'<a href="{detail_url}">{shipment_id}</a>', html=True
            )

        with self.subTest(page="詳情"):
            detail = self.client.get(detail_url)
            self.assertContains(detail, "物流編號")
            self.assertContains(
                detail, f'<div class="readonly">{shipment_id}</div>', html=True
            )

    def test_list_syncs_due_shipments_without_logging(self):
        due = self.shipment.shipped_at + timedelta(hours=48)
        with patch("django.utils.timezone.now", return_value=due):
            listing = self.client.get(self.list_url)

        self.assertContains(listing, "已取貨")
        self.assertContains(listing, "待確認收貨")
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.picked_up_at, due)
        self.assertFalse(AdminLog.objects.exists())

    def assert_page_completes_overdue_receipt(self, url):
        deadline = self.shipment.shipped_at + timedelta(hours=48 + 72)
        with patch("django.utils.timezone.now", return_value=deadline):
            self.assertContains(self.client.get(url), "訂單完成")
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.completed_at, deadline)
        self.assertEqual(self.listing.status, "已售出")

    def test_list_completes_overdue_receipt(self):
        self.assert_page_completes_overdue_receipt(self.list_url)

    def test_detail_completes_overdue_receipt(self):
        self.assert_page_completes_overdue_receipt(self.detail_url)

    def test_detail_syncs_due_step_before_showing_next_button(self):
        due = self.shipment.shipped_at + timedelta(hours=24)
        with patch("django.utils.timezone.now", return_value=due):
            detail = self.client.get(self.detail_url)

        self.assertContains(detail, 'name="expected_status" value="配送中"')
        self.assertContains(detail, "推進至已取貨")
        self.assertNotContains(detail, "推進至配送中")
        self.assertFalse(AdminLog.objects.exists())

        with patch("django.utils.timezone.now", return_value=due + timedelta(hours=24)):
            detail = self.client.get(self.detail_url)

        self.assertContains(detail, "已取貨")
        self.assertContains(detail, "待確認收貨")
        self.assertNotContains(detail, self.advance_url)
        self.assertFalse(AdminLog.objects.exists())

    @property
    def advance_url(self):
        return reverse("admin:orders_shipment_advance", args=[self.shipment.pk])

    def advance(self, status):
        response = self.client.post(
            self.advance_url, {"expected_status": status}, follow=True
        )
        self.assertRedirects(response, self.detail_url)
        self.shipment.refresh_from_db()
        self.order.refresh_from_db()
        return response

    def test_admin_advances_one_step_and_logs_each_change(self):
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, f'formaction="{self.advance_url}"')
        self.assertContains(detail, 'name="expected_status" value="已出貨"')
        self.assertContains(detail, "推進至配送中")

        response = self.advance("已出貨")
        self.assertContains(response, "物流已推進至「配送中」。")
        self.assertContains(response, "推進至已取貨")
        self.assertContains(response, 'name="expected_status" value="配送中"')
        self.assertEqual(self.shipment.status, "配送中")
        self.assertIsNone(self.shipment.picked_up_at)
        self.assertEqual(self.order.status, "運送中")
        self.assertEqual(AdminLog.objects.count(), 1)

        pickup = self.shipment.shipped_at + timedelta(hours=6)
        with patch("django.utils.timezone.now", return_value=pickup):
            response = self.advance("配送中")
        self.assertContains(response, "物流已推進至「已取貨」。")
        self.assertNotContains(response, self.advance_url)
        self.assertEqual(self.shipment.status, "已取貨")
        self.assertEqual(self.shipment.picked_up_at, pickup)
        self.assertEqual(self.order.status, "待確認收貨")
        self.assertEqual(
            services.receipt_deadline(self.shipment), pickup + timedelta(hours=72)
        )
        logs = AdminLog.objects.order_by("pk")
        self.assertEqual(
            list(logs.values_list("before_state", "after_state")),
            [("已出貨", "配送中"), ("配送中", "已取貨")],
        )
        for log in logs:
            self.assertEqual(log.actor_id, self.admin.pk)
            self.assertEqual(log.action, "推進物流")
            self.assertEqual(log.target_type, "物流")
            self.assertEqual(log.target_id, self.shipment.pk)
            self.assertEqual(log.result, "成功")

    def test_stale_post_after_automatic_transit_cannot_pick_up(self):
        self.client.get(self.detail_url)
        due = self.shipment.shipped_at + timedelta(hours=24)
        with patch("django.utils.timezone.now", return_value=due):
            services.sync_shipments(Order.objects.filter(pk=self.order.pk))
            response = self.advance("已出貨")
        self.assertEqual(self.shipment.status, "配送中")
        self.assertIsNone(self.shipment.picked_up_at)
        self.assertEqual(self.order.status, "運送中")
        self.assertFalse(AdminLog.objects.exists())
        self.assertContains(response, "無法推進物流")

    def test_automatic_transit_between_post_read_and_update_wins(self):
        due = self.shipment.shipped_at + timedelta(hours=24)

        def sync_before_update(shipment):
            self.assertEqual(shipment.status, "已出貨")
            services.sync_shipments(Order.objects.filter(pk=self.order.pk))
            self.assertEqual(Shipment.objects.get(pk=shipment.pk).status, "配送中")
            return services.advance_shipment(shipment)

        with (
            patch("django.utils.timezone.now", return_value=due),
            patch(
                "orders.admin.advance_shipment", side_effect=sync_before_update
            ) as advance,
        ):
            response = self.advance("已出貨")

        advance.assert_called_once()
        self.assertContains(response, "無法推進物流")
        self.assertEqual(self.shipment.status, "配送中")
        self.assertIsNone(self.shipment.picked_up_at)
        self.assertEqual(self.order.status, "運送中")
        self.assertFalse(AdminLog.objects.exists())

    def test_non_shipping_orders_cannot_advance(self):
        for status in Order.Status:
            if status == Order.Status.SHIPPING:
                continue
            for step in ("已出貨", "配送中"):
                with self.subTest(order=status, shipment=step):
                    Order.objects.filter(pk=self.order.pk).update(status=status)
                    Shipment.objects.filter(pk=self.shipment.pk).update(status=step)
                    response = self.advance(step)
                    self.assertEqual(self.order.status, status)
                    self.assertEqual(self.shipment.status, step)
                    self.assertIsNone(self.shipment.picked_up_at)
                    self.assertFalse(AdminLog.objects.exists())
                    self.assertContains(response, "無法推進物流")
                    self.assertNotContains(response, self.advance_url)

    def test_log_failure_rolls_back_pickup_and_order(self):
        self.advance("已出貨")
        with (
            patch("orders.admin.record_admin_action", side_effect=DatabaseError),
            self.assertLogs("orders.admin", level="ERROR"),
        ):
            response = self.advance("配送中")
        self.assertContains(response, "推進物流失敗，請稍後再試。")
        self.assertEqual(self.shipment.status, "配送中")
        self.assertIsNone(self.shipment.picked_up_at)
        self.assertEqual(self.order.status, "運送中")
        self.assertEqual(AdminLog.objects.get().after_state, "配送中")

    def test_repeated_post_cannot_skip_a_step_or_change_pickup(self):
        self.advance("已出貨")
        response = self.advance("已出貨")
        self.assertContains(response, "無法推進物流")
        self.assertEqual(self.shipment.status, "配送中")
        self.assertEqual(AdminLog.objects.count(), 1)

        self.advance("配送中")
        pickup = self.shipment.picked_up_at
        for status in ("配送中", "已取貨"):
            with self.subTest(status=status):
                response = self.advance(status)
                self.assertContains(response, "無法推進物流")
                self.assertNotContains(response, self.advance_url)
                self.assertEqual(self.shipment.status, "已取貨")
                self.assertEqual(self.shipment.picked_up_at, pickup)
                self.assertEqual(self.order.status, "待確認收貨")
                self.assertEqual(AdminLog.objects.count(), 2)

    def test_automatic_steps_due_at_post_are_not_logged(self):
        for hours, before, after in (
            (24, "已出貨", "配送中"),
            (48, "配送中", "已取貨"),
        ):
            with self.subTest(hours=hours):
                due = self.shipment.shipped_at + timedelta(hours=hours)
                with patch("django.utils.timezone.now", return_value=due):
                    response = self.advance(before)
                self.assertContains(response, "無法推進物流")
                self.assertEqual(self.shipment.status, after)
                self.assertFalse(AdminLog.objects.exists())
        self.assertEqual(self.shipment.picked_up_at, due)
        self.assertEqual(self.order.status, "待確認收貨")

    def test_non_admin_cannot_view_or_advance(self):
        staff = User.objects.create_user("staff@example.test", is_staff=True)
        for user in (None, self.buyer, staff):
            self.client.logout()
            if user:
                self.client.force_login(user)
            with self.subTest(user=user):
                for url in (self.list_url, self.detail_url):
                    self.assertRedirects(
                        self.client.get(url), f"{reverse('admin:login')}?next={url}"
                    )
                response = self.client.post(
                    self.advance_url, {"expected_status": "已出貨"}
                )
                self.assertRedirects(
                    response, f"{reverse('admin:login')}?next={self.advance_url}"
                )
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, "已出貨")
        self.assertFalse(AdminLog.objects.exists())

    def test_advance_requires_csrf_token_from_detail(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        detail = client.get(self.detail_url)
        token = str(detail.context["csrf_token"])
        self.assertContains(detail, f'name="csrfmiddlewaretoken" value="{token}"')
        data = {"expected_status": "已出貨"}

        self.assertEqual(client.post(self.advance_url, data).status_code, 403)
        self.shipment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.shipment.status, "已出貨")
        self.assertIsNone(self.shipment.picked_up_at)
        self.assertEqual(self.order.status, "運送中")
        self.assertFalse(AdminLog.objects.exists())

        response = client.post(self.advance_url, {**data, "csrfmiddlewaretoken": token})
        self.assertRedirects(response, self.detail_url)
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, "配送中")
        self.assertEqual(AdminLog.objects.get().after_state, "配送中")

    def test_advance_requires_post_and_current_status(self):
        self.assertEqual(self.client.get(self.advance_url).status_code, 405)
        for status in ("", "配送中", "已取貨"):
            with self.subTest(status=status):
                self.assertContains(self.advance(status), "無法推進物流")
                self.assertEqual(self.shipment.status, "已出貨")
                self.assertFalse(AdminLog.objects.exists())
