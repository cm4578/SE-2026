import re
from datetime import timedelta
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.html import strip_tags

from accounts.models import User

from . import services
from .models import Order
from .tests import PICKUP, create_listing, create_user


@override_settings(
    SHIPPING_DEADLINE_HOURS=72,
    SHIPMENT_TRANSIT_HOURS=24,
    SHIPMENT_PICKUP_HOURS=48,
    RECEIPT_CONFIRMATION_HOURS=72,
)
class OrderAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin@example.test")
        cls.seller = create_user("seller@example.test", pk=213, nickname="小林")
        cls.buyer = create_user("buyer@example.test", pk=325, nickname="阿哲")
        cls.listing = create_listing(cls.seller, pk=437, status="交易中")
        cls.order = Order.objects.create(
            pk=549, listing=cls.listing, buyer=cls.buyer, price=350, **PICKUP
        )

    def setUp(self):
        self.client.force_login(self.admin)

    @property
    def list_url(self):
        return reverse("admin:orders_order_changelist")

    @property
    def detail_url(self):
        return reverse("admin:orders_order_change", args=[self.order.pk])

    def order_fields(self):
        return {
            "訂單編號": str(self.order.pk),
            "刊登": f"{self.listing.book.title}（編號 {self.listing.pk}）",
            "買家": f"{self.buyer.display_name}（編號 {self.buyer.pk}）",
            "賣家": f"{self.seller.display_name}（編號 {self.seller.pk}）",
            "訂單狀態": "待出貨",
        }

    def test_list_shows_order_and_links_first_column_to_detail(self):
        """驗收條件 1：清單首欄以訂單編號連到詳情，並列出刊登、買賣雙方與狀態。"""
        page = self.client.get(self.list_url)
        self.assertEqual(page.status_code, 200)
        table = page.content.decode().split('id="result_list"', 1)[-1]
        headers = re.findall(r"<th\b[^>]*>(.*?)</th>", table.split("</thead>")[0], re.S)
        row = table.split("<tbody>")[-1].split("</tr>")[0]
        cells = re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.S)
        labels = [strip_tags(header).strip() for header in headers]
        self.assertEqual(labels[0], "訂單編號")
        self.assertHTMLEqual(
            cells[0], f'<a href="{self.detail_url}">{self.order.pk}</a>'
        )
        for label, value in self.order_fields().items():
            with self.subTest(label=label):
                self.assertIn(label, labels)
                self.assertEqual(strip_tags(cells[labels.index(label)]).strip(), value)

    def test_detail_shows_order(self):
        """驗收條件 1：詳情顯示訂單編號、刊登、買家、賣家與目前狀態。"""
        page = self.client.get(self.detail_url)
        self.assertEqual(page.status_code, 200)
        text = " ".join(strip_tags(page.content.decode()).split())
        for label, value in self.order_fields().items():
            with self.subTest(label=label):
                self.assertRegex(text, rf"{label}\s*[:：]?\s*{re.escape(value)}(?!\d)")

    def test_non_admin_cannot_view_orders(self):
        """驗收條件 1：訪客、一般會員與只有職員權限的帳號都會被導向後台登入頁。"""
        urls = (self.list_url, self.detail_url)
        staff = create_user("staff@example.test", is_staff=True)
        for user in (None, self.buyer, staff):
            client = Client()
            if user:
                client.force_login(user)
            for url in urls:
                with self.subTest(user=user, url=url):
                    self.assertRedirects(
                        client.get(url), f"{reverse('admin:login')}?next={url}"
                    )

    def assert_synced(self, url, deadline, expected):
        with patch("django.utils.timezone.now", return_value=deadline):
            page = self.client.get(url)
        self.assertContains(page, expected)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, expected)

    def test_list_cancels_overdue_order(self):
        """驗收條件 1：開啟清單時，逾期未出貨的訂單已顯示為已取消。"""
        deadline = self.order.placed_at + timedelta(hours=72)
        self.assert_synced(self.list_url, deadline, "已取消")

    def test_detail_completes_overdue_receipt(self):
        """驗收條件 1：開啟詳情時，取貨滿 72 小時的訂單已顯示為訂單完成。"""
        shipment = services.ship_order(self.order, self.seller)
        deadline = shipment.shipped_at + timedelta(hours=48 + 72)
        self.assert_synced(self.detail_url, deadline, "訂單完成")

    def test_status_is_read_only(self):
        """驗收條件 2：詳情沒有可編輯的狀態欄，直接送出也無法修改狀態。"""
        page = self.client.get(self.detail_url)
        self.assertNotContains(page, 'name="status"')
        self.client.post(self.detail_url, {"status": "訂單完成", "_save": "儲存"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "待出貨")

    def test_admin_cannot_add_or_delete_orders(self):
        """驗收條件 2：管理員不能在後台新增或刪除訂單。"""
        add = reverse("admin:orders_order_add")
        delete = reverse("admin:orders_order_delete", args=[self.order.pk])
        page = self.client.get(self.list_url)
        self.assertNotContains(page, add)
        self.assertNotContains(page, "delete_selected")
        self.assertNotContains(self.client.get(self.detail_url), delete)
        self.assertEqual(self.client.post(add).status_code, 403)
        self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)
        self.assertEqual(
            list(Order.objects.values_list("pk", flat=True)), [self.order.pk]
        )

    def test_detail_links_to_own_shipment(self):
        """驗收條件 2：有物流時，訂單詳情連到該筆物流的後台詳情。"""
        shipment = services.ship_order(self.order, self.seller)
        url = reverse("admin:orders_shipment_change", args=[shipment.pk])
        self.assertContains(self.client.get(self.detail_url), f'href="{url}"')

    def test_no_shipment_link_before_shipping_or_after_cancellation(self):
        """驗收條件 2：待出貨及取消後沒有物流的訂單不顯示物流詳情連結。"""
        prefix = reverse("admin:orders_shipment_changelist")
        for status in ("待出貨", "已取消"):
            if status == "已取消":
                services.cancel_order(self.order, self.buyer, "不再需要")
            page = self.client.get(self.detail_url)
            self.assertContains(page, status)
            self.assertNotRegex(
                page.content.decode(), rf'href="{re.escape(prefix)}[^"]+/change/'
            )

    def test_pickup_updates_order_pages(self):
        """驗收條件 2：後台推進物流至已取貨，清單與詳情都顯示待確認收貨。"""
        shipment = services.ship_order(self.order, self.seller)
        advance = reverse("admin:orders_shipment_advance", args=[shipment.pk])
        for status in ("已出貨", "配送中"):
            self.client.post(advance, {"expected_status": status})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "待確認收貨")
        for url in (self.list_url, self.detail_url):
            self.assertContains(self.client.get(url), "待確認收貨")
