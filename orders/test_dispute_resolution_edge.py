from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from backoffice.models import AdminLog
from catalog.models import Listing

from .models import Dispute, Order, Review, Shipment
from .test_dispute_resolution import BUYER_WINS, SELLER_WINS, page_text
from .tests import DELIVERY, create_listing, create_user

REASON = "照片可見刊登時註明的磨損"
UNAVAILABLE = "這筆爭議已經裁決，或訂單已經不是「爭議處理中」，無法裁決。"


class DisputeResolutionEdgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin@example.test")
        cls.seller = create_user("seller@example.test", nickname="小林")
        cls.buyer = create_user("buyer@example.test", nickname="阿哲")
        cls.listing = create_listing(cls.seller, status="交易中")
        cls.order = Order.objects.create(
            listing=cls.listing,
            buyer=cls.buyer,
            price=350,
            status=Order.Status.DISPUTED,
            **DELIVERY,
        )
        now = timezone.now()
        Shipment.objects.create(
            order=cls.order,
            shipping=cls.order.shipping,
            tracking_number="EDGE36",
            shipped_at=now - timedelta(hours=48),
            picked_up_at=now - timedelta(hours=1),
            status=Shipment.Status.PICKED_UP,
        )
        cls.dispute = Dispute.objects.create(order=cls.order, reason="缺頁")

    def setUp(self):
        self.client.force_login(self.admin)
        self.case_url = reverse("admin:orders_dispute_change", args=[self.dispute.pk])
        self.resolve_url = reverse(
            "admin:orders_dispute_resolve", args=[self.dispute.pk]
        )
        self.detail_url = reverse("orders:detail", args=[self.order.pk])

    def rule(self, ruling=SELLER_WINS, reason=REASON, **kwargs):
        return self.client.post(
            self.resolve_url, {"ruling": ruling, "reason": reason}, **kwargs
        )

    def party_page(self, user):
        client = Client()
        client.force_login(user)
        return page_text(client.get(self.detail_url))

    def assert_disputed(self):
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.dispute.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DISPUTED)
        self.assertEqual(self.listing.status, "交易中")
        self.assertEqual(self.dispute.ruling, "")
        self.assertFalse(AdminLog.objects.exists())

    def test_reason_length_limit(self):
        self.assertContains(
            self.rule(reason="字" * 201, follow=True), "裁決理由最多 200 字。"
        )
        self.assert_disputed()
        self.rule(reason="字" * 200)
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.ruling_reason, "字" * 200)

    def test_reason_is_stripped(self):
        self.rule(reason=f"  {REASON}  ")
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.ruling_reason, REASON)

    def test_form_errors_are_shown(self):
        page = self.rule(ruling="", reason="", follow=True)
        self.assertContains(page, "請選擇裁決結果。")
        self.assertContains(page, "請填寫裁決理由。")

    def test_success_message(self):
        page = self.rule(BUYER_WINS, follow=True)
        self.assertContains(page, "已裁決買家有理，訂單改為「已取消」。")

    def test_second_ruling_shows_message(self):
        self.rule(SELLER_WINS)
        self.assertContains(self.rule(BUYER_WINS, follow=True), UNAVAILABLE)

    def test_resolve_requires_post(self):
        self.assertEqual(self.client.get(self.resolve_url).status_code, 405)
        self.assert_disputed()

    def test_seller_wins_completes_at_ruling_time_and_allows_reviews(self):
        before = timezone.now()
        self.rule(SELLER_WINS)
        self.order.refresh_from_db()
        self.dispute.refresh_from_db()
        self.assertEqual(self.order.completed_at, self.dispute.ruled_at)
        self.assertGreaterEqual(self.order.completed_at, before)
        self.client.force_login(self.buyer)
        self.client.post(reverse("orders:review", args=[self.order.pk]), {"stars": 5})
        self.assertTrue(Review.objects.filter(order=self.order).exists())

    def test_buyer_wins_cancels_at_ruling_time_without_restriction(self):
        self.rule(BUYER_WINS)
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.dispute.refresh_from_db()
        self.assertEqual(self.order.cancelled_at, self.dispute.ruled_at)
        self.assertEqual(self.order.cancelled_by, "")
        self.assertFalse(self.listing.admin_restricted)
        self.assertEqual(self.listing.admin_removal_reason, "")

    def test_listing_mismatch_rolls_back(self):
        Listing.objects.filter(pk=self.listing.pk).update(status="上架中")
        with self.assertLogs("orders.admin", "ERROR"):
            page = self.rule(follow=True)
        self.assertContains(page, "裁決失敗，請稍後再試。")
        self.order.refresh_from_db()
        self.dispute.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DISPUTED)
        self.assertEqual(self.dispute.ruling, "")
        self.assertFalse(AdminLog.objects.exists())

    def test_database_error_shows_message(self):
        with (
            patch("orders.admin.resolve_dispute", side_effect=DatabaseError),
            self.assertLogs("orders.admin", "ERROR"),
        ):
            page = self.rule(follow=True)
        self.assertContains(page, "裁決失敗，請稍後再試。")
        self.assert_disputed()

    def test_case_list_shows_ruling_state(self):
        changelist = reverse("admin:orders_dispute_changelist")
        self.assertContains(self.client.get(changelist), "待裁決")
        self.rule(BUYER_WINS)
        page = self.client.get(changelist)
        self.assertContains(page, BUYER_WINS)
        self.assertNotContains(page, "待裁決")

    def test_missing_seller_response(self):
        self.assertIn("賣家尚未回應。", page_text(self.client.get(self.case_url)))
        self.rule(SELLER_WINS)
        self.assertIn("賣家未在裁決前回應。", page_text(self.client.get(self.case_url)))
        for user in (self.buyer, self.seller):
            with self.subTest(user=user.nickname):
                text = self.party_page(user)
                self.assertIn("賣家未在裁決前回應。", text)
                self.assertNotIn("賣家尚未回應。", text)

    def test_status_card_while_disputed(self):
        self.assertIn("已提出書況爭議，等管理員裁決。", self.party_page(self.buyer))
        self.assertIn("買家提出書況爭議，等管理員裁決。", self.party_page(self.seller))

    def test_status_card_after_seller_wins(self):
        self.rule(SELLER_WINS)
        for user in (self.buyer, self.seller):
            with self.subTest(user=user.nickname):
                text = self.party_page(user)
                self.assertIn("書況爭議裁決賣家有理，交易已完成。", text)
                self.assertIn("裁決時間：", text)

    def test_status_card_after_buyer_wins(self):
        self.rule(BUYER_WINS)
        hint = "取回書後，可以在「我的刊登」重新上架。"
        buyer, seller = self.party_page(self.buyer), self.party_page(self.seller)
        for text in (buyer, seller):
            self.assertIn("書況爭議裁決買家有理，訂單已取消。", text)
            self.assertIn("取消時間：", text)
        self.assertIn(hint, seller)
        self.assertNotIn(hint, buyer)

    def test_order_without_dispute_has_no_case_link(self):
        listing = create_listing(self.seller, status="交易中")
        order = Order.objects.create(
            listing=listing, buyer=self.buyer, price=200, **DELIVERY
        )
        page = self.client.get(reverse("admin:orders_order_change", args=[order.pk]))
        prefix = reverse("admin:orders_dispute_changelist")
        self.assertNotRegex(page.content.decode(), rf'href="{prefix}\d+/change/"')
