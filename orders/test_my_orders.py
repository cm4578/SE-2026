import re
from datetime import timedelta
from urllib.parse import urlencode

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Order
from .tests import create_listing, create_user

MY_ORDERS = reverse("orders:list")
ENDED = "訂單已結束，收件資訊不再顯示。"


class MyOrdersTestData(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = create_user("me@example.test", nickname="阿哲")
        cls.other = create_user("other@example.test", nickname="小林的書櫃")
        cls.stranger = create_user("stranger@example.test", nickname="路人")
        cls.start = timezone.now() - timedelta(days=10)

    def create_order(self, title, minutes, seller, buyer, **extra):
        listing = create_listing(seller, status="交易中")
        listing.book.title = title
        listing.book.save()
        order = Order.objects.create(
            listing=listing,
            buyer=buyer,
            price=extra.pop("price", 350),
            shipping="pickup",
            payment="bank",
            recipient_name="王小哲",
            phone="0912345678",
            pickup_store="台科大門市",
            **extra,
        )
        placed_at = self.start + timedelta(minutes=minutes)
        Order.objects.filter(pk=order.pk).update(placed_at=placed_at)
        return order

    def titles(self, response):
        return [order.listing.book.title for order in response.context["orders"]]


class MyOrdersListTests(MyOrdersTestData):
    def test_lists_my_orders_as_buyer_and_seller_newest_first(self):
        self.create_order("我買的", 1, seller=self.other, buyer=self.me)
        self.create_order("我賣的", 2, seller=self.me, buyer=self.other)
        self.create_order("別人的", 3, seller=self.other, buyer=self.stranger)
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS)

        self.assertEqual(self.titles(response), ["我賣的", "我買的"])
        self.assertContains(response, "我的訂單")
        self.assertContains(response, "你是賣家・")
        self.assertContains(response, "你是買家・")
        self.assertNotContains(response, "別人的")

    def test_row_shows_price_time_status_and_link(self):
        order = self.create_order(
            "資料結構導論", 1, seller=self.other, buyer=self.me, price=12345
        )
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS)

        placed_at = timezone.localtime(self.start + timedelta(minutes=1))
        self.assertContains(response, placed_at.strftime("%Y/%m/%d %H:%M"))
        self.assertContains(response, "12345")
        self.assertNotContains(response, "12,345")
        self.assertContains(response, "待出貨")
        self.assertContains(response, reverse("orders:detail", args=[order.pk]))

    def test_filter_by_status(self):
        self.create_order("待出貨的", 1, seller=self.other, buyer=self.me)
        self.create_order(
            "已取消的", 2, seller=self.me, buyer=self.other, status="已取消"
        )
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS, {"status": "已取消"})

        self.assertEqual(self.titles(response), ["已取消的"])
        current = f'href="?{urlencode({"status": "已取消"})}"'
        self.assertRegex(
            response.content.decode(), rf'{re.escape(current)}[^>]*aria-current="page"'
        )

    def test_filter_tabs_in_order(self):
        self.create_order("一筆", 1, seller=self.other, buyer=self.me)
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS)

        content = response.content.decode()
        tabs = [
            "全部",
            "待出貨",
            "運送中",
            "待確認收貨",
            "爭議處理中",
            "訂單完成",
            "已取消",
        ]
        positions = [content.index(f">{tab}</a>") for tab in tabs]
        self.assertEqual(positions, sorted(positions))
        self.assertRegex(content, r'href="\?"[^>]*aria-current="page"[^>]*>全部</a>')

    def test_unknown_status_shows_all(self):
        self.create_order("一筆", 1, seller=self.other, buyer=self.me)
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS, {"status": "亂寫"})

        self.assertEqual(self.titles(response), ["一筆"])

    def test_ten_at_a_time_and_more_keeps_filter(self):
        for minute in range(1, 23):
            self.create_order(
                f"第{minute:02d}筆", minute, seller=self.other, buyer=self.me
            )
        self.create_order(
            "已取消", 99, seller=self.other, buyer=self.me, status="已取消"
        )
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS, {"status": "待出貨"})

        expected = [f"第{minute:02d}筆" for minute in range(22, 0, -1)]
        self.assertEqual(self.titles(response), expected[:10])
        more = re.search(
            r'<a href="([^"]+)"[^>]*>\s*看更多訂單', response.content.decode()
        )
        response = self.client.get(MY_ORDERS + more.group(1).replace("&amp;", "&"))
        self.assertEqual(self.titles(response), expected[:20])

        response = self.client.get(MY_ORDERS, {"status": "待出貨", "page": 3})

        self.assertEqual(self.titles(response), expected)
        self.assertNotContains(response, "看更多訂單")

    def test_no_more_button_with_ten_or_fewer(self):
        for minute in range(1, 11):
            self.create_order(f"第{minute}筆", minute, seller=self.other, buyer=self.me)
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS, {"page": "abc"})

        self.assertEqual(len(self.titles(response)), 10)
        self.assertNotContains(response, "看更多訂單")

    def test_empty_state(self):
        self.create_order("別人的", 1, seller=self.other, buyer=self.stranger)
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS)

        self.assertContains(response, "目前還沒有訂單")
        self.assertNotContains(response, "沒有這個狀態的訂單")
        self.assertContains(response, f'href="{reverse("catalog:home")}"')
        self.assertContains(response, "看最新刊登")

    def test_empty_filter_state(self):
        self.create_order("待出貨的", 1, seller=self.other, buyer=self.me)
        self.client.force_login(self.me)

        response = self.client.get(MY_ORDERS, {"status": "已取消"})

        self.assertContains(response, "沒有這個狀態的訂單")
        self.assertNotContains(response, "目前還沒有訂單")
        self.assertContains(response, f'href="{reverse("catalog:home")}"')
        self.assertContains(response, "看最新刊登")

    def test_queries_do_not_grow_with_orders(self):
        for minute in range(1, 11):
            self.create_order(f"第{minute}筆", minute, seller=self.other, buyer=self.me)
        self.client.force_login(self.me)
        self.client.get(MY_ORDERS)

        # 篩選與分頁前要同步整份清單的物流，才不會漏掉剛轉成「待確認收貨」的訂單。
        with self.assertNumQueries(6):
            self.client.get(MY_ORDERS)

    def test_guest_goes_to_login(self):
        response = self.client.get(MY_ORDERS)

        login = reverse("accounts:login")
        self.assertRedirects(
            response, f"{login}?next={MY_ORDERS}", fetch_redirect_response=False
        )


class NavigationTests(MyOrdersTestData):
    def test_nav_links_to_my_orders(self):
        self.client.force_login(self.me)

        response = self.client.get(reverse("catalog:home"))

        self.assertContains(response, f'href="{MY_ORDERS}"', count=2)
        self.assertNotContains(response, 'aria-current="page">我的訂單')

    def test_nav_marks_my_orders_on_list_and_detail(self):
        order = self.create_order("一筆", 1, seller=self.other, buyer=self.me)
        self.client.force_login(self.me)

        for url in (MY_ORDERS, reverse("orders:detail", args=[order.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRegex(
                    response.content.decode(),
                    rf'href="{MY_ORDERS}"[^>]*aria-current="page"[^>]*>我的訂單',
                )

    def test_guest_nav_has_no_my_orders(self):
        response = self.client.get(reverse("catalog:home"))

        self.assertNotContains(response, f'href="{MY_ORDERS}"')


class OrderDetailRecipientTests(MyOrdersTestData):
    def test_detail_links_back_to_my_orders(self):
        order = self.create_order("一筆", 1, seller=self.other, buyer=self.me)
        self.client.force_login(self.me)

        response = self.client.get(reverse("orders:detail", args=[order.pk]))

        self.assertRegex(
            response.content.decode(), rf'<a href="{MY_ORDERS}"[^>]*>回我的訂單</a>'
        )

    def test_seller_sees_recipient_while_order_is_open(self):
        for status in ("待出貨", "運送中", "待確認收貨", "爭議處理中"):
            with self.subTest(status=status):
                order = self.create_order(
                    "一筆", 1, seller=self.me, buyer=self.other, status=status
                )
                self.client.force_login(self.me)

                response = self.client.get(reverse("orders:detail", args=[order.pk]))

                self.assertContains(response, "台科大門市")
                self.assertNotContains(response, ENDED)

    def test_seller_cannot_see_recipient_after_order_ends(self):
        for status in ("訂單完成", "已取消"):
            with self.subTest(status=status):
                order = self.create_order(
                    "一筆", 1, seller=self.me, buyer=self.other, status=status
                )
                self.client.force_login(self.me)

                response = self.client.get(reverse("orders:detail", args=[order.pk]))

                self.assertContains(response, ENDED)
                for value in ("王小哲", "0912345678", "台科大門市"):
                    self.assertNotContains(response, value)

    def test_buyer_always_sees_recipient(self):
        for status in ("訂單完成", "已取消"):
            with self.subTest(status=status):
                order = self.create_order(
                    "一筆", 1, seller=self.other, buyer=self.me, status=status
                )
                self.client.force_login(self.me)

                response = self.client.get(reverse("orders:detail", args=[order.pk]))

                self.assertContains(response, "台科大門市")
                self.assertNotContains(response, ENDED)

    def test_detail_shows_payment_even_if_listing_is_off_sale(self):
        order = self.create_order("一筆", 1, seller=self.other, buyer=self.me)
        order.listing.status = "已下架"
        order.listing.save()
        self.client.force_login(self.me)

        response = self.client.get(reverse("orders:detail", args=[order.pk]))

        self.assertContains(response, "銀行轉帳")
        self.assertContains(response, "一筆")

    def test_status_badge_colors(self):
        cases = {
            "待出貨": "bg-brand-softer text-fg-brand",
            "爭議處理中": "bg-danger-soft text-fg-danger-strong",
            "訂單完成": "bg-neutral-tertiary text-heading",
            "已取消": "bg-neutral-tertiary text-body-subtle",
        }
        self.client.force_login(self.me)
        for status, classes in cases.items():
            with self.subTest(status=status):
                order = self.create_order(
                    "一筆", 1, seller=self.other, buyer=self.me, status=status
                )

                response = self.client.get(reverse("orders:detail", args=[order.pk]))

                self.assertRegex(
                    response.content.decode(), rf"{classes}[^>]*>{status}</span>"
                )
