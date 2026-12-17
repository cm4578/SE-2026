from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.db import DatabaseError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from . import models
from .models import Order, Shipment
from .test_dispute import REASON, photo
from .test_ship import ShipTestData
from .tests import create_user


class DisputeEdgeTests(ShipTestData):
    def setUp(self):
        super().setUp()
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(MEDIA_ROOT=self.root))
        self.order.status = Order.Status.AWAITING_RECEIPT
        self.order.save()
        Shipment.objects.create(
            order=self.order,
            shipping=self.order.shipping,
            tracking_number="EDGE35",
            shipped_at=self.order.placed_at,
            picked_up_at=timezone.now(),
            status=Shipment.Status.PICKED_UP,
        )
        self.client.force_login(self.buyer)
        self.detail = reverse("orders:detail", args=[self.order.pk])
        self.open_url = reverse("orders:dispute", args=[self.order.pk])
        self.reply_url = reverse("orders:dispute_response", args=[self.order.pk])

    def submit(self, reason=REASON):
        return self.client.post(
            self.open_url, {"reason": reason, "photos": [photo(), photo()]}
        )

    def test_photo_insert_failure_rolls_back_files_and_order(self):
        with (
            patch.object(models.DisputePhoto, "save", side_effect=DatabaseError),
            self.assertLogs("orders.views", level="ERROR"),
        ):
            self.assertRedirects(self.submit(), self.detail)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.AWAITING_RECEIPT)
        self.assertFalse(models.Dispute.objects.exists())
        self.assertFalse(any(p.is_file() for p in self.root.rglob("*")))

    def test_only_seller_can_reply(self):
        self.submit()
        for user in (self.buyer, create_user("third@example.test")):
            self.client.force_login(user)
            self.assertEqual(
                self.client.post(self.reply_url, {"response": "回應"}).status_code, 404
            )
        self.assertEqual(self.order.dispute.seller_response, "")

    def test_text_limits_and_detail(self):
        for invalid in ("   ", "書" * 201):
            self.assertEqual(self.submit(invalid).status_code, 200)
        self.assertRedirects(self.submit("書" * 200), self.detail)
        self.client.force_login(self.seller)
        for invalid in ("   ", "頁" * 201):
            self.assertEqual(
                self.client.post(self.reply_url, {"response": invalid}).status_code, 200
            )
        self.assertRedirects(
            self.client.post(self.reply_url, {"response": "頁" * 200}), self.detail
        )
        for user in (self.buyer, self.seller):
            self.client.force_login(user)
            page = self.client.get(self.detail)
            self.assertContains(page, "書" * 200)
            self.assertContains(page, "頁" * 200)
            self.assertContains(page, self.order.dispute.photos.first().image.url)
            self.assertNotContains(page, self.reply_url)

    @override_settings(RECEIPT_CONFIRMATION_HOURS=1)
    def test_shortened_deadline(self):
        Shipment.objects.update(picked_up_at=timezone.now() - timedelta(hours=1))
        self.assertRedirects(self.submit(), self.detail)
        self.assertFalse(models.Dispute.objects.exists())

    def test_closed_order_blocks_response(self):
        self.submit()
        Order.objects.filter(pk=self.order.pk).update(status=Order.Status.COMPLETED)
        self.client.force_login(self.seller)
        self.assertRedirects(
            self.client.post(self.reply_url, {"response": "回應"}), self.detail
        )
        self.assertEqual(self.order.dispute.seller_response, "")

    def test_buyer_sees_receipt_deadline(self):
        """Q128 第 6 點：待確認收貨時，買家的狀態卡顯示收貨確認期限。"""
        deadline = timezone.localtime(
            self.order.shipment.picked_up_at
            + timedelta(hours=settings.RECEIPT_CONFIRMATION_HOURS)
        )
        hint = f"請在 {deadline:%Y/%m/%d %H:%M} 前確認收貨或提出書況爭議。"
        self.assertContains(self.client.get(self.detail), hint)
        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.detail), "前確認收貨或提出書況爭議")

    def test_photos_keep_upload_order(self):
        self.submit()
        photos = self.order.dispute.photos.all()
        self.assertTrue(photos.ordered)
        self.assertEqual([p.pk for p in photos], sorted(p.pk for p in photos))
