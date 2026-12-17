from datetime import timedelta
from html.parser import HTMLParser
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse

from . import models, services
from .test_ship import ShipTestData
from .tests import create_user


class ReviewFormParser(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.in_review = False
        self.fields = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.in_review = (
                attrs.get("action") == self.url
                and attrs.get("method", "").lower() == "post"
            )
        elif self.in_review and tag in ("input", "select", "textarea"):
            self.fields.add(attrs.get("name"))

    def handle_endtag(self, tag):
        if tag == "form":
            self.in_review = False


@override_settings(REVIEW_DEADLINE_DAYS=14)
class ReviewTests(ShipTestData):
    def setUp(self):
        super().setUp()
        self.detail = reverse("orders:detail", args=[self.order.pk])
        self.client.force_login(self.buyer)

    def complete_order(self, delay=timedelta()):
        shipment = services.ship_order(self.order, self.seller)
        services.advance_shipment(shipment)
        shipment.refresh_from_db()
        services.advance_shipment(shipment)
        self.order.refresh_from_db()
        completed_at = self.order.shipment.picked_up_at + delay
        with patch("django.utils.timezone.now", return_value=completed_at):
            self.assertTrue(services.confirm_receipt(self.order))

    def submit(self, stars=5, comment=""):
        return self.client.post(
            reverse("orders:review", args=[self.order.pk]),
            {"stars": stars, "comment": comment},
        )

    def assert_review(self, reviewer, reviewee, stars, comment):
        review = models.Review.objects.get(order=self.order, reviewer=reviewer)
        self.assertEqual(review.reviewee, reviewee)
        self.assertEqual(review.stars, stars)
        self.assertEqual(review.comment, comment)

    def assert_rejected(self):
        self.assertRedirects(self.submit(), self.detail)
        self.assertFalse(models.Review.objects.exists())

    def test_mutual_reviews(self):
        """驗收條件 1：同筆訂單雙方各評一次，保存星等及選填留言。"""
        self.complete_order()
        self.assertRedirects(self.submit(5, "包裝仔細"), self.detail)
        self.client.force_login(self.seller)
        self.assertRedirects(self.submit(1), self.detail)
        self.assert_review(self.buyer, self.seller, 5, "包裝仔細")
        self.assert_review(self.seller, self.buyer, 1, "")

    def test_invalid_stars(self):
        """驗收條件 1：星等必填，限 1 至 5 的整數。"""
        self.complete_order()
        for stars in ("", "0", "6", "2.5"):
            with self.subTest(stars=stars):
                self.assertEqual(self.submit(stars).status_code, 200)
                self.assertFalse(models.Review.objects.exists())

    def test_unfinished_order(self):
        """驗收條件 2：尚未完成的訂單不能評價。"""
        self.assert_rejected()

    def test_cancelled_order(self):
        """驗收條件 2：取消後不能評價。"""
        services.cancel_order(self.order, self.buyer, "不再需要")
        self.assert_rejected()

    def test_expired_order(self):
        """驗收條件 2：超過期限後不能評價。"""
        self.complete_order()
        with patch(
            "django.utils.timezone.now",
            return_value=self.order.completed_at + timedelta(days=15),
        ):
            self.client.force_login(self.buyer)
            self.assert_rejected()

    def test_non_party(self):
        """驗收條件 2：交易雙方以外的使用者不能評價。"""
        self.complete_order()
        self.client.force_login(create_user("other@example.test"))
        self.assertEqual(self.submit().status_code, 404)
        self.assertFalse(models.Review.objects.exists())

    def test_duplicate_review(self):
        """驗收條件 2：同一人重複送出不會新增第二筆評價。"""
        self.complete_order()
        self.assertRedirects(self.submit(), self.detail)
        self.assertRedirects(self.submit(), self.detail)
        self.assertEqual(models.Review.objects.count(), 1)

    def test_review_is_final(self):
        """驗收條件 3：改送不同星等與留言時保留原評價。"""
        self.complete_order()
        self.client.force_login(self.seller)
        self.assertRedirects(self.submit(3, "準時取貨"), self.detail)
        self.assertRedirects(self.submit(4, "更改留言"), self.detail)
        self.assert_review(self.seller, self.buyer, 3, "準時取貨")

    def check_deleted_party(self, reviewer, reviewee):
        self.complete_order()
        reviewee.is_deleted = True
        reviewee.is_active = False
        reviewee.save(update_fields=["is_deleted", "is_active"])
        self.client.force_login(reviewer)
        self.assertRedirects(self.submit(4), self.detail)
        self.assert_review(reviewer, reviewee, 4, "")
        page = self.client.get(self.detail)
        self.assertContains(page, "已刪除的使用者")
        self.assertNotContains(page, reviewee.nickname)

    def test_deleted_seller(self):
        """驗收條件 4：賣家刪除帳號後仍可被評價並顯示替代名稱。"""
        self.check_deleted_party(self.buyer, self.seller)

    def test_deleted_buyer(self):
        """驗收條件 4：買家刪除帳號後仍可被評價並顯示替代名稱。"""
        self.check_deleted_party(self.seller, self.buyer)

    def test_at_deadline(self):
        """驗收條件 5：完成剛滿 14 天時拒絕評價。"""
        self.complete_order()
        deadline = self.order.completed_at + timedelta(days=14)
        with patch("django.utils.timezone.now", return_value=deadline):
            self.client.force_login(self.buyer)
            self.assert_rejected()

    def test_before_deadline(self):
        """驗收條件 5：從完成時間起算，滿 14 天前一秒仍可評。"""
        self.complete_order(delay=timedelta(minutes=1))
        deadline = self.order.completed_at + timedelta(days=14)
        with patch(
            "django.utils.timezone.now", return_value=deadline - timedelta(seconds=1)
        ):
            self.client.force_login(self.buyer)
            self.assertRedirects(self.submit(), self.detail)
            self.assert_review(self.buyer, self.seller, 5, "")

    def test_review_form(self):
        """驗收條件 6：買賣雙方的訂單詳情都有星等及留言表單。"""
        self.complete_order()
        for user in (self.buyer, self.seller):
            with self.subTest(user=user.pk):
                self.client.force_login(user)
                page = self.client.get(self.detail)
                self.assertEqual(page.status_code, 200)
                form = ReviewFormParser(reverse("orders:review", args=[self.order.pk]))
                form.feed(page.content.decode())
                self.assertIn("stars", form.fields)
                self.assertIn("comment", form.fields)
