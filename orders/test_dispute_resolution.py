"""#36 在後台裁決爭議的規格測試。"""

from datetime import timedelta
from tempfile import TemporaryDirectory

from django.test import Client, TestCase, override_settings
from django.test.html import parse_html
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from accounts.models import User
from backoffice.models import AdminLog
from catalog.models import CONDITION_GRADES

from .models import Dispute, DisputePhoto, Order, Shipment
from .test_dispute import elements, photo
from .tests import PICKUP, create_listing, create_user

SELLER_WINS = "賣家有理"
BUYER_WINS = "買家有理"
RULING_REASON = "實拍照只看得到刊登時註明的書角磨損，沒有水漬"
NOTES = "書角輕微磨損"
BUYER_REASON = "內頁有大片水漬"
SELLER_RESPONSE = "出貨前檢查過，沒有水漬"


def page_text(response):
    return " ".join(strip_tags(response.content.decode()).split())


def form_controls(response):
    document = parse_html(response.content.decode())
    return [
        dict(node.attributes)
        for node in elements(document)
        if node.name in ("input", "textarea", "button")
    ]


class DisputeResolutionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin@example.test")
        cls.seller = create_user("seller@example.test", pk=213, nickname="小林")
        cls.buyer = create_user("buyer@example.test", pk=325, nickname="阿哲")
        cls.other = create_user("other@example.test", pk=871, nickname="路人")
        # 編號彼此錯開，誤用別的編號時測試會失敗。
        cls.listing = create_listing(cls.seller, pk=437, status="交易中", notes=NOTES)
        cls.order = Order.objects.create(
            pk=549,
            listing=cls.listing,
            buyer=cls.buyer,
            price=350,
            status=Order.Status.DISPUTED,
            **PICKUP,
        )
        now = timezone.now()
        Shipment.objects.create(
            order=cls.order,
            shipping=cls.order.shipping,
            tracking_number="SIM36",
            shipped_at=now - timedelta(hours=48),
            picked_up_at=now - timedelta(hours=1),
            status=Shipment.Status.PICKED_UP,
        )
        cls.dispute = Dispute.objects.create(
            pk=761,
            order=cls.order,
            reason=BUYER_REASON,
            seller_response=SELLER_RESPONSE,
            responded_at=now,
        )
        DisputePhoto.objects.create(dispute=cls.dispute, image="disputes/evidence.jpg")

    def setUp(self):
        self.client.force_login(self.admin)

    @property
    def case_url(self):
        return reverse("admin:orders_dispute_change", args=[self.dispute.pk])

    @property
    def resolve_url(self):
        return reverse("admin:orders_dispute_resolve", args=[self.dispute.pk])

    @property
    def order_detail_url(self):
        return reverse("orders:detail", args=[self.order.pk])

    def rule(self, ruling=SELLER_WINS, reason=RULING_REASON, client=None):
        return (client or self.client).post(
            self.resolve_url, {"ruling": ruling, "reason": reason}
        )

    def assert_unresolved(self, status=Order.Status.DISPUTED):
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, status)
        self.assertEqual(self.listing.status, "交易中")
        self.assertFalse(AdminLog.objects.exists())
        self.assertNotIn(RULING_REASON, page_text(self.client.get(self.case_url)))

    def assert_ruled(self, ruling, order_status, listing_status):
        self.order.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.order.status, order_status)
        self.assertEqual(self.listing.status, listing_status)
        log = AdminLog.objects.get()
        self.assertEqual(
            (
                log.action,
                log.actor_account,
                log.target_type,
                log.target_id,
                log.before_state,
                log.after_state,
            ),
            (
                AdminLog.Action.RESOLVE_DISPUTE,
                self.admin.email,
                "爭議",
                self.dispute.pk,
                Order.Status.DISPUTED,
                order_status,
            ),
        )
        text = page_text(self.client.get(self.case_url))
        self.assertIn(ruling, text)
        self.assertIn(RULING_REASON, text)

    def test_case_page_shows_evidence(self):
        """驗收條件 1：案件頁可對照原刊登照片與書況描述、買家原因與照片及賣家回應。"""
        page = self.client.get(self.case_url)
        self.assertEqual(page.status_code, 200)
        text = page_text(page)
        name, description = CONDITION_GRADES[self.listing.condition]
        for value in (name, description, NOTES, BUYER_REASON, SELLER_RESPONSE):
            with self.subTest(value=value):
                self.assertIn(value, text)
        images = (self.listing.photos.get().image, self.dispute.photos.get().image)
        for image in images:
            with self.subTest(image=image.name):
                self.assertContains(page, f'src="{image.url}"')

    def test_case_list_links_to_case(self):
        """驗收條件 1：後台的爭議清單列出案件，並連到案件頁。"""
        page = self.client.get(reverse("admin:orders_dispute_changelist"))
        self.assertContains(page, f'href="{self.case_url}"')

    def test_pending_case_has_ruling_form(self):
        """驗收條件 2、3：待裁決的案件頁可以選擇裁決結果、填寫理由後送出。"""
        page = self.client.get(self.case_url)
        self.assertContains(page, self.resolve_url)
        controls = form_controls(page)
        rulings = {c.get("value") for c in controls if c.get("name") == "ruling"}
        self.assertLessEqual({SELLER_WINS, BUYER_WINS}, rulings)
        self.assertIn("reason", {c.get("name") for c in controls})

    def test_seller_wins(self):
        """驗收條件 2：賣家有理時保存結果與理由、留下紀錄，訂單完成、刊登已售出。"""
        self.rule(SELLER_WINS)
        self.assert_ruled(SELLER_WINS, Order.Status.COMPLETED, "已售出")

    def test_buyer_wins(self):
        """驗收條件 3：買家有理時保存結果與理由、留下紀錄，訂單取消、刊登已下架。"""
        self.rule(BUYER_WINS)
        self.assert_ruled(BUYER_WINS, Order.Status.CANCELLED, "已下架")

    def relist(self):
        client = Client()
        client.force_login(self.seller)
        client.post(reverse("catalog:listing_relist", args=[self.listing.pk]))
        self.listing.refresh_from_db()

    def test_seller_can_relist_after_buyer_wins(self):
        """驗收條件 3：買家有理後，賣家可以依 #17 把刊登重新上架。"""
        self.rule(BUYER_WINS)
        self.relist()
        self.assertEqual(self.listing.status, "上架中")

    def test_relist_still_requires_seller_eligibility(self):
        """驗收條件 3：重新上架仍須符合其他資格，例如賣家停權時不能重新上架。"""
        self.rule(BUYER_WINS)
        User.objects.filter(pk=self.seller.pk).update(is_suspended=True)
        self.relist()
        self.assertEqual(self.listing.status, "已下架")

    def test_reason_required(self):
        """驗收條件 4：沒有填裁決理由（含只有空白）時拒絕裁決，訂單與刊登維持原狀。"""
        for ruling in (SELLER_WINS, BUYER_WINS):
            for reason in ("", "   "):
                with self.subTest(ruling=ruling, reason=reason):
                    self.rule(ruling, reason)
                    self.assert_unresolved()

    def assert_parties_see(self, ruling):
        self.rule(ruling)
        for user in (self.buyer, self.seller):
            with self.subTest(user=user.nickname):
                client = Client()
                client.force_login(user)
                text = page_text(client.get(self.order_detail_url))
                self.assertIn(ruling, text)
                self.assertIn(RULING_REASON, text)

    def test_parties_see_seller_wins(self):
        """驗收條件 5：賣家有理時，買賣雙方在訂單詳情看得到結果及理由。"""
        self.assert_parties_see(SELLER_WINS)

    def test_parties_see_buyer_wins(self):
        """驗收條件 5：買家有理時，買賣雙方在訂單詳情看得到結果及理由。"""
        self.assert_parties_see(BUYER_WINS)

    def test_others_cannot_see_ruling(self):
        """驗收條件 5：買賣雙方以外的使用者與訪客看不到這筆訂單的裁決。"""
        self.rule(SELLER_WINS)
        guest = Client().get(self.order_detail_url)
        self.assertEqual(guest.status_code, 302)
        self.assertNotIn(RULING_REASON, guest.content.decode())
        client = Client()
        client.force_login(self.other)
        page = client.get(self.order_detail_url)
        self.assertEqual(page.status_code, 404)
        self.assertNotContains(page, RULING_REASON, status_code=404)

    def test_non_admin_cannot_view_or_rule(self):
        """驗收條件 5：管理員以外的人進不了爭議後台，也不能送出裁決。"""
        changelist = reverse("admin:orders_dispute_changelist")
        staff = create_user("staff@example.test", is_staff=True)
        for user in (None, self.buyer, self.seller, staff):
            client = Client()
            if user:
                client.force_login(user)
            with self.subTest(user=user):
                for url in (changelist, self.case_url):
                    self.assertRedirects(
                        client.get(url), f"{reverse('admin:login')}?next={url}"
                    )
                self.rule(client=client)
                self.assert_unresolved()

    def test_cannot_rule_twice(self):
        """驗收條件 6：已裁決的案件不能再裁決，維持第一次的結果，也不再顯示裁決表單。"""
        self.rule(SELLER_WINS)
        self.rule(BUYER_WINS, "改判買家有理")
        self.assert_ruled(SELLER_WINS, Order.Status.COMPLETED, "已售出")
        page = self.client.get(self.case_url)
        self.assertNotContains(page, "改判買家有理")
        self.assertNotContains(page, self.resolve_url)

    def test_cannot_rule_outside_dispute(self):
        """驗收條件 6：訂單不是「爭議處理中」時不能裁決，訂單與刊登維持原狀。"""
        for status in Order.Status:
            if status == Order.Status.DISPUTED:
                continue
            with self.subTest(status=status):
                Order.objects.filter(pk=self.order.pk).update(status=status)
                self.rule(SELLER_WINS)
                self.assert_unresolved(status)

    def test_unknown_ruling_rejected(self):
        """驗收條件 6：裁決結果只能是賣家有理或買家有理，其他值不改變訂單。"""
        for ruling in ("", "雙方各負一半", Order.Status.COMPLETED):
            with self.subTest(ruling=ruling):
                self.rule(ruling)
                self.assert_unresolved()

    def assert_no_submission_after(self, ruling):
        self.dispute.seller_response = ""
        self.dispute.save(update_fields=["seller_response"])
        self.rule(ruling)
        seller = Client()
        seller.force_login(self.seller)
        seller.post(
            reverse("orders:dispute_response", args=[self.order.pk]),
            {"response": "裁決後才補的回應"},
        )
        buyer = Client()
        buyer.force_login(self.buyer)
        with TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root):
            buyer.post(
                reverse("orders:dispute", args=[self.order.pk]),
                {"reason": "裁決後再開案", "photos": [photo()]},
            )
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.seller_response, "")
        self.assertEqual(self.dispute.reason, BUYER_REASON)
        self.assertEqual(Dispute.objects.count(), 1)
        self.assertEqual(self.dispute.photos.count(), 1)

    def test_no_submission_after_seller_wins(self):
        """Q128 第 7 點（#35 驗收條件 6）：賣家有理後，買家不能開案、賣家不能回應。"""
        self.assert_no_submission_after(SELLER_WINS)

    def test_no_submission_after_buyer_wins(self):
        """Q128 第 7 點（#35 驗收條件 6）：買家有理後，買家不能開案、賣家不能回應。"""
        self.assert_no_submission_after(BUYER_WINS)

    def test_order_admin_links_to_case(self):
        """Q132（#31 驗收條件 2）：從訂單後台的訂單詳情可以前往這筆訂單的裁決。"""
        url = reverse("admin:orders_order_change", args=[self.order.pk])
        self.assertContains(self.client.get(url), f'href="{self.case_url}"')

    def assert_order_admin_shows(self, ruling, status):
        self.rule(ruling)
        for url in (
            reverse("admin:orders_order_changelist"),
            reverse("admin:orders_order_change", args=[self.order.pk]),
        ):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), status)

    def test_order_admin_shows_seller_wins(self):
        """Q132（#31 驗收條件 2）：賣家有理後，訂單後台的清單與詳情顯示訂單完成。"""
        self.assert_order_admin_shows(SELLER_WINS, Order.Status.COMPLETED)

    def test_order_admin_shows_buyer_wins(self):
        """Q132（#31 驗收條件 2）：買家有理後，訂單後台的清單與詳情顯示已取消。"""
        self.assert_order_admin_shows(BUYER_WINS, Order.Status.CANCELLED)
