from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Order, Shipment
from .services import NotOrderSeller, OrderNotPendingShipment, ship_order
from .tests import create_listing, create_user

SHIP_FAILED = "這筆訂單已經不是「待出貨」，無法標記出貨。"


class ShipTestData(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = create_user("seller@example.test", nickname="小林的書櫃")
        cls.buyer = create_user("buyer@example.test", nickname="阿哲")
        cls.listing = create_listing(cls.seller, status="交易中")

    def setUp(self):
        self.order = Order.objects.create(
            listing=self.listing,
            buyer=self.buyer,
            price=350,
            shipping="delivery",
            payment="bank",
            recipient_name="王小哲",
            phone="0912345678",
            address="台北市大安區範例路 12 號",
        )


class ShipOrderTests(ShipTestData):
    def test_pending_order_becomes_shipping_with_shipment(self):
        before = timezone.now()

        shipment = ship_order(self.order, self.seller)

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.SHIPPING)
        self.assertEqual(shipment.order, self.order)
        self.assertEqual(shipment.status, Shipment.Status.SHIPPED)
        self.assertGreaterEqual(shipment.shipped_at, before)
        self.assertLessEqual(shipment.shipped_at, timezone.now())
        shipped_on = timezone.localtime(shipment.shipped_at).strftime("%Y%m%d")
        self.assertEqual(
            shipment.tracking_number, f"SIM{shipped_on}{self.order.pk:03d}"
        )
        self.assertEqual(self.order.shipping, "delivery")
        self.assertEqual(shipment.shipping, "delivery")

    def test_cannot_ship_twice(self):
        ship_order(self.order, self.seller)

        with self.assertRaises(OrderNotPendingShipment):
            ship_order(self.order, self.seller)

        self.assertEqual(Shipment.objects.count(), 1)

    def test_stale_order_object_cannot_ship_again(self):
        stale = Order.objects.get(pk=self.order.pk)
        ship_order(self.order, self.seller)

        with self.assertRaises(OrderNotPendingShipment):
            ship_order(stale, self.seller)

        self.assertEqual(Shipment.objects.count(), 1)

    def test_other_statuses_are_rejected(self):
        for status in Order.Status:
            if status == Order.Status.PENDING_SHIPMENT:
                continue
            with self.subTest(status=status):
                Order.objects.filter(pk=self.order.pk).update(status=status)
                self.order.refresh_from_db()

                with self.assertRaises(OrderNotPendingShipment):
                    ship_order(self.order, self.seller)

                self.order.refresh_from_db()
                self.assertEqual(self.order.status, status)
                self.assertFalse(Shipment.objects.exists())

    def test_only_the_seller_can_ship(self):
        for user in (self.buyer, create_user("other@example.test")):
            with self.subTest(user=user.email):
                with self.assertRaises(NotOrderSeller):
                    ship_order(self.order, user)

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
        self.assertFalse(Shipment.objects.exists())


class ShipViewTests(ShipTestData):
    def setUp(self):
        super().setUp()
        self.detail_url = reverse("orders:detail", args=[self.order.pk])
        self.ship_url = reverse("orders:ship", args=[self.order.pk])

    def test_seller_sees_ship_button_and_confirmation(self):
        self.client.force_login(self.seller)

        response = self.client.get(self.detail_url)

        self.assertContains(response, f'action="{self.ship_url}"')
        self.assertContains(
            response, "標記後訂單變成「運送中」，系統會自動產生託運單號。"
        )
        self.assertContains(
            response,
            "確定已經寄出《資料結構導論》了嗎？標記後訂單會變成「運送中」並產生託運單號，不能復原。",
        )
        self.assertContains(response, "返回")
        self.assertContains(response, 'data-modal-toggle="ship-modal"')
        self.assertNotContains(response, "orders/ship.js")
        # 打開對話框時把焦點移到「返回」（PO 在 PR #72 決定）。
        self.assertContains(response, "orders/ship-modal.js")
        self.assertContains(response, "data-ship-modal-focus")

    def test_buyer_has_no_ship_button(self):
        self.client.force_login(self.buyer)

        response = self.client.get(self.detail_url)

        self.assertNotContains(response, self.ship_url)
        self.assertNotContains(response, 'id="ship-modal"')
        self.assertNotContains(response, "orders/ship-modal.js")

    def test_seller_marks_shipped(self):
        self.client.force_login(self.seller)

        response = self.client.post(self.ship_url, follow=True)

        self.assertRedirects(response, self.detail_url)
        shipment = Shipment.objects.get()
        self.assertContains(response, "data-toast")
        self.assertContains(
            response,
            '<p class="text-base font-medium text-heading">已標記出貨</p>',
            html=True,
        )
        self.assertContains(response, "已標記出貨，書正在寄送。")
        self.assertContains(response, "物流狀態")
        self.assertContains(response, shipment.tracking_number)
        shipped_at = timezone.localtime(shipment.shipped_at).strftime("%Y/%m/%d %H:%M")
        self.assertContains(response, shipped_at)
        self.assertNotContains(response, f'action="{self.ship_url}"')

    def test_buyer_sees_shipment(self):
        ship_order(self.order, self.seller)
        self.client.force_login(self.buyer)

        response = self.client.get(self.detail_url)

        self.assertContains(response, "運送中")
        self.assertContains(response, Shipment.objects.get().tracking_number)

    def test_pending_order_has_no_shipment_section(self):
        self.client.force_login(self.seller)

        response = self.client.get(self.detail_url)

        self.assertNotContains(response, "物流狀態")

    def test_shipping_again_shows_alert(self):
        ship_order(self.order, self.seller)
        self.client.force_login(self.seller)

        response = self.client.post(self.ship_url, follow=True)

        self.assertRedirects(response, self.detail_url)
        self.assertContains(response, SHIP_FAILED)
        self.assertNotContains(response, "data-toast")
        self.assertEqual(Shipment.objects.count(), 1)

    def test_ship_database_error_shows_alert(self):
        self.client.force_login(self.seller)

        with (
            patch("orders.views.ship_order", side_effect=DatabaseError),
            self.assertLogs("orders.views", level="ERROR"),
        ):
            response = self.client.post(self.ship_url, follow=True)

        self.assertRedirects(response, self.detail_url)
        self.assertContains(response, "標記出貨失敗，請稍後再試。")
        self.assertNotContains(response, "data-toast")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
        self.assertFalse(Shipment.objects.exists())

    def test_alert_is_shown_once(self):
        ship_order(self.order, self.seller)
        self.client.force_login(self.seller)
        self.client.post(self.ship_url)

        self.client.get(self.detail_url)
        response = self.client.get(self.detail_url)

        self.assertNotContains(response, SHIP_FAILED)

    def test_buyer_and_others_get_404(self):
        for user in (self.buyer, create_user("other@example.test")):
            with self.subTest(user=user.email):
                self.client.force_login(user)

                response = self.client.post(self.ship_url)

                self.assertEqual(response.status_code, 404)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)

    def test_guest_goes_to_login(self):
        response = self.client.post(self.ship_url)

        login = reverse("accounts:login")
        self.assertRedirects(
            response, f"{login}?next={self.detail_url}", fetch_redirect_response=False
        )
        self.assertFalse(Shipment.objects.exists())

    def test_get_is_not_allowed(self):
        self.client.force_login(self.seller)

        response = self.client.get(self.ship_url)

        self.assertEqual(response.status_code, 405)
