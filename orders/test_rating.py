"""#38 查看平均星等與公開評價的規格測試。"""

from html.parser import HTMLParser

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import services
from .models import Order
from .tests import create_listing, create_user

# 沒有結束標籤的元素，不放進開啟中的元素清單。
VOID_ELEMENTS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}


class PageLinks(HTMLParser):
    """列出頁面上的連結：網址、文字，以及有沒有放在隱藏的區塊裡。"""

    def __init__(self, response):
        super().__init__()
        self.links = []
        self.open_elements = []
        self.feed(response.content.decode())

    def handle_starttag(self, tag, attrs):
        if tag in VOID_ELEMENTS:
            return
        attrs = dict(attrs)
        self.open_elements.append((tag, (attrs.get("class") or "").split()))
        if tag == "a":
            classes = {name for _, names in self.open_elements for name in names}
            self.links.append(
                {
                    "href": attrs.get("href"),
                    "text": "",
                    # hidden：手機版看不到；lg:hidden：桌面版看不到。
                    "hidden": bool(classes & {"hidden", "lg:hidden"}),
                }
            )

    def handle_endtag(self, tag):
        for index in range(len(self.open_elements) - 1, -1, -1):
            if self.open_elements[index][0] == tag:
                del self.open_elements[index:]
                return

    def handle_data(self, data):
        if any(tag == "a" for tag, _ in self.open_elements):
            self.links[-1]["text"] += data


def delete_account(user):
    """管理員刪除帳號後，帳號停用，名稱顯示「已刪除的使用者」（Q5、Q106）。"""
    user.is_deleted = True
    user.is_active = False
    user.save(update_fields=["is_deleted", "is_active"])


class RatingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = create_user("seller@example.test", nickname="小林的書櫃")
        cls.buyer = create_user("buyer@example.test", nickname="阿哲")
        cls.listing = create_listing(cls.seller)
        cls.listing_url = reverse("catalog:listing_detail", args=[cls.listing.pk])

    def public_url(self, user):
        return reverse("reviews:user", args=[user.pk])

    def completed_order(self, buyer, seller):
        """建立一筆剛完成、還在評價期限內的訂單。"""
        return Order.objects.create(
            listing=create_listing(seller, status="已售出"),
            buyer=buyer,
            price=350,
            shipping="delivery",
            payment="bank",
            recipient_name="王小哲",
            phone="0912345678",
            address="台北市大安區範例路 12 號",
            status=Order.Status.COMPLETED,
            completed_at=timezone.now(),
        )

    def review(self, order, reviewer, stars, comment=""):
        """依 #37 的規則送出評價，並確認有送出成功。"""
        self.assertTrue(
            services.submit_review(order, reviewer, stars=stars, comment=comment)
        )

    def links_to(self, response, url):
        return [link for link in PageLinks(response).links if link["href"] == url]

    def assert_link(self, response, url, name):
        """頁面上有連到 url 的連結，連結文字有 name。"""
        texts = [
            " ".join(link["text"].split()) for link in self.links_to(response, url)
        ]
        self.assertTrue(
            any(name in text for text in texts),
            f"找不到連到 {url}、文字有「{name}」的連結：{texts}",
        )

    def test_average_counts_every_review_received(self):
        """驗收條件 1：收到的評價全部納入平均，四捨五入到小數點後一位。"""
        for stars in (5, 4, 4, 4):
            order = self.completed_order(self.buyer, self.seller)
            self.review(order, self.buyer, stars)
        # 賣家給買家的 1 顆星只算進買家的平均，不算進賣家的。
        self.review(self.completed_order(self.buyer, self.seller), self.seller, 1)

        # (5 + 4 + 4 + 4) / 4 = 4.25，四捨五入是 4.3，不是 4.2。
        self.assertContains(self.client.get(self.public_url(self.seller)), "4.3")
        # 平均剛好是整數時，也顯示到小數點後一位。
        self.assertContains(self.client.get(self.public_url(self.buyer)), "1.0")

    def test_reviews_involving_deleted_accounts_count(self):
        """驗收條件 1：帳號刪除後保留及新增的評價，依相同規則計入平均。"""
        reader = create_user("reader@example.test", nickname="小美")
        self.review(self.completed_order(reader, self.seller), reader, 2)
        delete_account(reader)
        order = self.completed_order(self.buyer, self.seller)
        delete_account(self.seller)
        # Q50：賣家刪除帳號後，買家仍可在期限內評價。
        self.review(order, self.buyer, 5)

        # 小美刪除帳號前給的 2 顆星保留，賣家刪除帳號後收到的 5 顆星也算進去。
        self.assertContains(self.client.get(self.public_url(self.seller)), "3.5")

    def test_listing_shows_seller_average_and_link(self):
        """驗收條件 2：訪客在刊登詳細頁看到賣家的平均星等，暱稱連到公開評價頁。"""
        for stars in (5, 4):
            order = self.completed_order(self.buyer, self.seller)
            self.review(order, self.buyer, stars)

        page = self.client.get(self.listing_url)
        self.assertContains(page, "4.5")
        self.assert_link(page, self.public_url(self.seller), self.seller.nickname)

    def test_public_page_shows_each_review(self):
        """驗收條件 2：公開評價頁顯示平均星等，以及每筆的星等與已填寫的留言。"""
        order = self.completed_order(self.buyer, self.seller)
        self.review(order, self.buyer, 4, "包裝仔細")
        self.review(self.completed_order(self.buyer, self.seller), self.buyer, 1)

        page = self.client.get(self.public_url(self.seller))
        for text in ("2.5", "4 顆星", "1 顆星", "包裝仔細"):
            self.assertContains(page, text)

    def test_order_detail_links_counterparty(self):
        """驗收條件 3：買家與賣家在訂單詳情點對方的暱稱，開啟對方的公開評價頁。"""
        order = self.completed_order(self.buyer, self.seller)
        detail = reverse("orders:detail", args=[order.pk])
        for user, other in ((self.buyer, self.seller), (self.seller, self.buyer)):
            with self.subTest(user=user.nickname):
                self.client.force_login(user)
                url = self.public_url(other)
                self.assert_link(self.client.get(detail), url, other.nickname)
                self.assertContains(self.client.get(url), other.nickname)

    def test_no_reviews_yet(self):
        """驗收條件 4：還沒收到評價時，刊登詳細頁與公開評價頁都顯示「尚無評價」。"""
        # 賣家評過買家，但自己還沒收到評價。
        self.review(self.completed_order(self.buyer, self.seller), self.seller, 5)

        for url in (self.listing_url, self.public_url(self.seller)):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "尚無評價")
        self.assertNotContains(self.client.get(self.public_url(self.buyer)), "尚無評價")

    def test_deleted_reviewee(self):
        """驗收條件 5：被評價者刪除帳號，保留星等與留言，名稱顯示「已刪除的使用者」。"""
        order = self.completed_order(self.buyer, self.seller)
        self.review(order, self.buyer, 4, "包裝仔細")
        delete_account(self.seller)

        self.client.force_login(self.buyer)
        detail = self.client.get(reverse("orders:detail", args=[order.pk]))
        self.assert_link(detail, self.public_url(self.seller), "已刪除的使用者")
        page = self.client.get(self.public_url(self.seller))
        for text in ("已刪除的使用者", "4 顆星", "包裝仔細"):
            self.assertContains(page, text)
        self.assertNotContains(page, self.seller.nickname)

    def test_deleted_reviewer(self):
        """驗收條件 5：評價者刪除帳號，保留星等與留言，名稱顯示「已刪除的使用者」。"""
        order = self.completed_order(self.buyer, self.seller)
        self.review(order, self.buyer, 4, "包裝仔細")
        delete_account(self.buyer)

        page = self.client.get(self.public_url(self.seller))
        for text in ("已刪除的使用者", "4 顆星", "包裝仔細"):
            self.assertContains(page, text)
        self.assertNotContains(page, self.buyer.nickname)

    def test_links_on_mobile_and_desktop(self):
        """驗收條件 6：暱稱連結在手機版與桌面版都看得到，公開評價頁依螢幕寬度調整。"""
        order = self.completed_order(self.buyer, self.seller)
        detail = reverse("orders:detail", args=[order.pk])
        for viewer, url, other in (
            (None, self.listing_url, self.seller),
            (self.buyer, detail, self.seller),
            (self.seller, detail, self.buyer),
        ):
            with self.subTest(url=url, viewer=viewer and viewer.nickname):
                self.client.logout()
                if viewer:
                    self.client.force_login(viewer)
                links = self.links_to(self.client.get(url), self.public_url(other))
                self.assertTrue(any(not link["hidden"] for link in links))

        page = self.client.get(self.public_url(self.seller))
        self.assertContains(page, '<meta name="viewport"')
