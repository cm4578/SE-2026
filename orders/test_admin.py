from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse

from accounts.models import User
from backoffice.models import AdminLog

from . import services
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

    def test_list_syncs_due_shipments_without_logging(self):
        due = self.shipment.shipped_at + timedelta(hours=48)
        with patch("django.utils.timezone.now", return_value=due):
            listing = self.client.get(self.list_url)

        self.assertContains(listing, "已取貨")
        self.assertContains(listing, "待確認收貨")
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.picked_up_at, due)
        self.assertFalse(AdminLog.objects.exists())
