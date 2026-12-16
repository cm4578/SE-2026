"""#35 提出書況爭議的規格測試。"""

from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.test.html import parse_html
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from . import models
from .models import Order, Shipment
from .test_ship import ShipTestData
from .tests import create_user

REASON = "內頁有大片水漬"
LIMIT = 5 * 1024 * 1024


def photo(fmt="PNG", width=2, size=None):
    buffer = BytesIO()
    Image.new("RGB", (width, 2), "blue").save(buffer, format=fmt)
    data = buffer.getvalue()
    if size:
        data = data.ljust(size, b"\0")
    extension = "jpg" if fmt == "JPEG" else fmt.lower()
    return SimpleUploadedFile(
        f"page-{width}.{extension}", data, content_type=f"image/{fmt.lower()}"
    )


def elements(node):
    for child in node.children:
        if not isinstance(child, str):
            yield child
            yield from elements(child)


@override_settings(RECEIPT_CONFIRMATION_HOURS=72)
class DisputeTests(ShipTestData):
    def setUp(self):
        super().setUp()
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=root))
        self.pickup = timezone.now()
        self.deadline = self.pickup + timedelta(hours=72)
        self.order.status = Order.Status.AWAITING_RECEIPT
        self.order.save(update_fields=["status"])
        Shipment.objects.create(
            order=self.order,
            shipping=self.order.shipping,
            tracking_number="SIM35",
            shipped_at=self.order.placed_at,
            picked_up_at=self.pickup,
            status=Shipment.Status.PICKED_UP,
        )
        self.detail = reverse("orders:detail", args=[self.order.pk])
        self.client.force_login(self.buyer)

    def submit(self, photos=None, reason=REASON):
        return self.client.post(
            reverse("orders:dispute", args=[self.order.pk]),
            {"reason": reason, "photos": [photo()] if photos is None else photos},
        )

    def respond(self, text):
        return self.client.post(
            reverse("orders:dispute_response", args=[self.order.pk]),
            {"response": text},
        )

    def assert_unchanged(self, status=Order.Status.AWAITING_RECEIPT):
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, status)
        self.assertFalse(models.Dispute.objects.filter(order=self.order).exists())

    def assert_detail_redirect(self, response):
        # 不跟隨重新導向，避免詳情頁同步物流或自動完成訂單。
        self.assertRedirects(response, self.detail, fetch_redirect_response=False)

    def assert_case(self, widths):
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DISPUTED)
        case = models.Dispute.objects.get(order=self.order)
        self.assertEqual(case.reason, REASON)
        saved = []
        for item in models.DisputePhoto.objects.filter(dispute=case):
            with item.image.open("rb") as stream, Image.open(stream) as image:
                image.load()
                saved.append(image.width)
        self.assertCountEqual(saved, widths)
        return case

    def open_case(self):
        self.assert_detail_redirect(self.submit())
        return self.assert_case([2])

    def test_buyer_opens_case(self):
        """驗收條件 1：買家開案保存原因與照片，訂單轉為爭議處理中。"""
        self.open_case()

    def test_reason_required(self):
        """驗收條件 1：缺少原因時不能只附照片開案。"""
        self.assertEqual(self.submit(reason="").status_code, 200)
        self.assert_unchanged()

    def test_before_deadline(self):
        """驗收條件 2：取貨後滿 72 小時前一秒仍可開案（含條件 7）。"""
        with patch(
            "django.utils.timezone.now",
            return_value=self.deadline - timedelta(seconds=1),
        ):
            self.open_case()

    def test_at_and_after_deadline(self):
        """驗收條件 2：取貨剛滿 72 小時起拒絕，不會轉入爭議（含條件 7）。

        Q42 規定期限一到訂單自動完成，所以送出時可能已經是「訂單完成」。
        """
        for seconds in (0, 1):
            now = self.deadline + timedelta(seconds=seconds)
            with (
                self.subTest(seconds=seconds),
                patch("django.utils.timezone.now", return_value=now),
            ):
                self.assert_detail_redirect(self.submit())
                self.order.refresh_from_db()
                self.assertIn(
                    self.order.status,
                    (Order.Status.AWAITING_RECEIPT, Order.Status.COMPLETED),
                )
                self.assertFalse(
                    models.Dispute.objects.filter(order=self.order).exists()
                )

    def test_seller_response(self):
        """驗收條件 3：賣家在裁決前可提交一次文字回應。"""
        case = self.open_case()
        self.client.force_login(self.seller)
        self.assert_detail_redirect(self.respond("出貨時沒有水漬"))
        case.refresh_from_db()
        self.assertEqual(case.seller_response, "出貨時沒有水漬")

    def test_only_buyer_can_open(self):
        """驗收條件 4：賣家與交易雙方以外的人均不得開案。"""
        for user in (self.seller, create_user("other@example.test")):
            with self.subTest(user=user.pk):
                self.client.force_login(user)
                self.assertEqual(self.submit().status_code, 404)
                self.assert_unchanged()

    def test_five_valid_photos(self):
        """驗收條件 5：可保存五張合規照片，含三種格式與剛好 5 MB。"""
        files = [
            photo(size=LIMIT),
            photo("JPEG", 3),
            photo("WEBP", 4),
            photo(width=5),
            photo(width=6),
        ]
        self.assert_detail_redirect(self.submit(files))
        self.assert_case([2, 3, 4, 5, 6])

    def test_invalid_photos(self):
        """驗收條件 5：拒絕零張、六張、格式不符或單張超過 5 MB。"""
        for label, files in (
            ("零張", []),
            ("六張", [photo(width=i) for i in range(1, 7)]),
            ("格式", [photo("GIF"), photo()]),
            ("超過上限", [photo(size=LIMIT + 1), photo(width=3)]),
        ):
            with self.subTest(label=label):
                self.assertEqual(self.submit(files).status_code, 200)
                self.assert_unchanged()

    def test_buyer_cannot_resubmit(self):
        """驗收條件 6：買家再開案不得取代或追加原有證據。"""
        case = self.open_case()
        self.assert_detail_redirect(self.submit([photo(width=7)], reason="另有缺頁"))
        self.assertEqual(self.assert_case([2]), case)

    def test_seller_cannot_respond_twice(self):
        """驗收條件 6：賣家第二次回應遭拒，保留第一次回應（含條件 3）。"""
        case = self.open_case()
        self.client.force_login(self.seller)
        self.assert_detail_redirect(self.respond("出貨時沒有水漬"))
        self.assert_detail_redirect(self.respond("更改說明"))
        self.assertEqual(self.assert_case([2]), case)
        case.refresh_from_db()
        self.assertEqual(case.seller_response, "出貨時沒有水漬")

    def assert_form(self, route, fields):
        page = self.client.get(self.detail)
        self.assertEqual(page.status_code, 200)
        action = reverse(route, args=[self.order.pk])
        document = parse_html(page.content.decode())
        for form in elements(document):
            if form.name != "form":
                continue
            attrs = dict(form.attributes)
            if attrs.get("action") != action:
                continue
            self.assertEqual(attrs.get("method", "").lower(), "post")
            controls = {
                dict(node.attributes).get("name"): dict(node.attributes)
                for node in elements(form)
                if node.name in ("input", "textarea")
            }
            for field in fields:
                self.assertIn(field, controls)
            if "photos" in fields:
                self.assertEqual(attrs.get("enctype"), "multipart/form-data")
                self.assertEqual(controls["photos"].get("type"), "file")
                self.assertIn("multiple", controls["photos"])
            return
        self.fail(f"訂單詳情缺少送往 {action} 的表單")

    def test_buyer_form(self):
        """驗收條件 8：待確認收貨的買家可在詳情填原因並上傳照片。"""
        self.assert_form("orders:dispute", ["reason", "photos"])

    def test_seller_form(self):
        """驗收條件 8：開案後賣家可在詳情填寫文字回應。"""
        self.open_case()
        self.client.force_login(self.seller)
        self.assert_form("orders:dispute_response", ["response"])

    def test_other_statuses(self):
        """驗收條件 9：待確認收貨以外的狀態均不可轉入爭議（含條件 2）。"""
        for status in Order.Status:
            if status == Order.Status.AWAITING_RECEIPT:
                continue
            with self.subTest(status=status):
                self.order.status = status
                self.order.save(update_fields=["status"])
                self.assert_detail_redirect(self.submit())
                self.assert_unchanged(status)
