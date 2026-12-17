"""#38 查看平均星等與公開評價的邊界測試。"""

from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Order, Review
from .tests import create_listing, create_user


class RatingEdgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = create_user("seller@example.test", nickname="小林的書櫃")
        cls.buyer = create_user("buyer@example.test", nickname="阿哲")
        cls.listing = create_listing(cls.seller)
        cls.url = reverse("reviews:user", args=[cls.seller.pk])

    def receive(self, *stars, comment=""):
        """賣家從不同的已完成訂單，各收到一則買家的評價。"""
        for value in stars:
            order = Order.objects.create(
                listing=create_listing(self.seller, status="已售出"),
                buyer=self.buyer,
                price=350,
                shipping="delivery",
                payment="bank",
                recipient_name="王小哲",
                phone="0912345678",
                address="台北市大安區範例路 12 號",
                status=Order.Status.COMPLETED,
                completed_at=timezone.now(),
            )
            Review.objects.create(
                order=order,
                reviewer=self.buyer,
                reviewee=self.seller,
                stars=value,
                comment=comment,
            )

    def test_rounding_avoids_float_error(self):
        """81 / 20 = 4.05。用浮點數算是 4.0499…，會捨成 4.0。"""
        self.receive(5, *[4] * 19)
        self.assertContains(self.client.get(self.url), "平均 4.1 顆星（20 則評價）")

    def test_count_next_to_average(self):
        """PO 決定：平均星等旁邊顯示評價筆數。"""
        self.receive(5)
        listing_url = reverse("catalog:listing_detail", args=[self.listing.pk])
        for url in (listing_url, self.url):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "平均 5.0 顆星（1 則評價）")
        self.receive(4)
        self.assertContains(self.client.get(self.url), "平均 4.5 顆星（2 則評價）")

    def test_reviewer_nickname_shown(self):
        """PO 決定：每筆評價顯示評價者的暱稱。"""
        self.receive(3, comment="準時出貨")
        page = self.client.get(self.url)
        self.assertContains(page, "評價者：阿哲")
        self.assertContains(page, "準時出貨")

    def test_newest_first_and_load_more(self):
        """由新到舊（同 Q60、Q102），一次 10 筆，用「看更多評價」載入（同 Q95）。"""
        for number in range(1, 12):
            self.receive(4, comment=f"第 {number} 則留言")
        page = self.client.get(self.url)
        self.assertNotContains(page, "第 1 則留言")
        content = page.content.decode()
        self.assertLess(content.index("第 11 則留言"), content.index("第 2 則留言"))
        self.assertContains(page, 'href="?page=2#review-11"')
        self.assertContains(page, "看更多評價")

        page = self.client.get(self.url, {"page": 2})
        self.assertContains(page, "第 1 則留言")
        self.assertNotContains(page, "看更多評價")
        for value in ("abc", "0", "99"):
            with self.subTest(page=value):
                self.assertEqual(
                    self.client.get(self.url, {"page": value}).status_code, 200
                )

    def test_no_reviews_has_no_list_or_load_more(self):
        page = self.client.get(self.url)
        self.assertContains(page, "尚無評價")
        self.assertNotContains(page, "評價者：")
        self.assertNotContains(page, "看更多評價")

    def test_missing_user_and_get_only(self):
        missing = reverse("reviews:user", args=[99999])
        self.assertEqual(self.client.get(missing).status_code, 404)
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_page_shows_no_email(self):
        """公開頁只顯示暱稱。帳號的 __str__ 是 Email，樣板不能直接印出帳號。"""
        self.receive(4)
        page = self.client.get(self.url)
        for email in (self.seller.email, self.buyer.email):
            self.assertNotContains(page, email)

    def test_suspended_or_leaving_user_page_still_opens(self):
        """停權與申請刪除帳號只限制交易與評價（Q45、Q125），不隱藏收到的評價。"""
        self.receive(2, comment="回覆很慢")
        for field, value in (("is_suspended", True), ("deletion_request_id", uuid4())):
            with self.subTest(field=field):
                setattr(self.seller, field, value)
                self.seller.save(update_fields=[field])
                page = self.client.get(self.url)
                self.assertContains(page, "平均 2.0 顆星（1 則評價）")
                self.assertContains(page, "回覆很慢")

    def test_own_listing_page_shows_rating(self):
        """賣家管理自己的刊登時，賣家資訊和公開的刊登詳細頁一樣。"""
        self.receive(3)
        self.client.force_login(self.seller)
        url = reverse("catalog:listing_manage", args=[self.listing.pk])
        page = self.client.get(url)
        self.assertContains(page, f'href="{self.url}"')
        self.assertContains(page, "平均 3.0 顆星（1 則評價）")

    def test_checkout_seller_is_plain_text(self):
        """下單頁的賣家暱稱不加連結，入口只有刊登詳細頁與訂單頁（Q33）。"""
        self.client.force_login(self.buyer)
        page = self.client.get(reverse("orders:create", args=[self.listing.pk]))
        self.assertContains(page, "賣家：小林的書櫃")
        self.assertNotContains(page, self.url)
