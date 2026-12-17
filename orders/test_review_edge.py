from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from . import models
from .test_ship import ShipTestData


class ReviewEdgeTests(ShipTestData):
    def setUp(self):
        super().setUp()
        self.order.status = models.Order.Status.COMPLETED
        self.order.completed_at = timezone.now()
        self.order.save(update_fields=["status", "completed_at"])
        self.client.force_login(self.buyer)
        self.url = reverse("orders:review", args=[self.order.pk])
        self.detail = reverse("orders:detail", args=[self.order.pk])

    def test_post_only_and_login_returns_to_detail(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.logout()
        response = self.client.post(self.url, {"stars": 5})
        self.assertIn(f"next={self.detail}", response.url)
        self.assertFalse(models.Review.objects.exists())

    def test_deletion_request_allows_review_until_account_is_deleted(self):
        self.buyer.deletion_request_id = uuid4()
        self.buyer.save(update_fields=["deletion_request_id"])
        self.assertRedirects(self.client.post(self.url, {"stars": 2}), self.detail)
        self.seller.is_deleted = True
        self.seller.save(update_fields=["is_deleted"])
        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.detail), self.url)
        self.assertRedirects(self.client.post(self.url, {"stars": 5}), self.detail)
        self.assertEqual(models.Review.objects.get().reviewer, self.buyer)

    def test_suspension_blocks_review_but_keeps_sent_one(self):
        """Q125：停權期間不能評價，停權前送出的評價照常顯示。"""
        self.assertRedirects(self.client.post(self.url, {"stars": 4}), self.detail)
        for user in (self.buyer, self.seller):
            user.is_suspended = True
            user.save(update_fields=["is_suspended"])
        self.assertContains(self.client.get(self.detail), "我送出的評價")
        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.detail), self.url)
        page = self.client.post(self.url, {"stars": 5}, follow=True)
        self.assertContains(page, "這筆訂單目前無法再送出評價。")
        self.assertEqual(models.Review.objects.get().reviewer, self.buyer)
        self.seller.is_suspended = False
        self.seller.save(update_fields=["is_suspended"])
        self.assertRedirects(self.client.post(self.url, {"stars": 5}), self.detail)
        self.assertEqual(models.Review.objects.count(), 2)

    def test_deadline_shows_minutes_without_seconds(self):
        deadline = timezone.localtime(
            self.order.completed_at + timedelta(days=settings.REVIEW_DEADLINE_DAYS)
        )
        page = self.client.get(self.detail)
        self.assertContains(page, f"請在 {deadline:%Y/%m/%d %H:%M} 前送出評價。")

    @override_settings(REVIEW_DEADLINE_DAYS=1)
    def test_shortened_deadline(self):
        self.order.completed_at -= timedelta(days=2)
        self.order.save(update_fields=["completed_at"])
        self.assertNotContains(self.client.get(self.detail), self.url)
        self.assertRedirects(self.client.post(self.url, {"stars": 5}), self.detail)
        self.assertFalse(models.Review.objects.exists())

    def test_invalid_stars_keep_comment_and_show_error(self):
        page = self.client.post(self.url, {"stars": "3.0", "comment": "包裝完整"})
        self.assertContains(page, "請選擇 1 到 5 顆星")
        self.assertContains(page, "包裝完整")
        self.assertContains(page, 'type="radio"', count=5)

    def test_comment_limit_and_own_review(self):
        comment = "好" * 200
        page = self.client.post(self.url, {"stars": 4, "comment": comment + "好"})
        self.assertContains(page, "留言最多 200 字")
        self.assertFalse(models.Review.objects.exists())
        page = self.client.post(
            self.url,
            {"stars": 4, "comment": comment, "reviewee": self.buyer.pk},
            follow=True,
        )
        self.assertEqual(models.Review.objects.get().reviewee, self.seller)
        self.assertContains(page, "4 顆星")
        self.assertContains(page, comment)
        self.assertNotContains(page, self.url)
        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.detail), comment)

    def test_database_constraints(self):
        data = {"order": self.order, "reviewer": self.buyer, "reviewee": self.seller}
        for stars in (0, 6):
            with (
                self.subTest(stars=stars),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                models.Review.objects.create(**data, stars=stars)
        models.Review.objects.create(**data, stars=3)
        with self.assertRaises(IntegrityError), transaction.atomic():
            models.Review.objects.create(**data, stars=5)
