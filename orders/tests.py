import re
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import RecipientInfo
from catalog.models import SHIPPING, Book, Category, Listing

from .forms import OrderForm
from .models import Order, Shipment
from .services import ListingUnavailable, OrderRejected, place_order

User = get_user_model()

PICKUP = {
    "shipping": "pickup",
    "recipient_name": "  王小哲  ",
    "phone": "0912345678",
    "pickup_store": "台科大門市",
    "address": "台北市大安區範例路 12 號",
    "payment": "bank",
}
DELIVERY = {**PICKUP, "shipping": "delivery"}


def create_user(email, **extra_fields):
    extra_fields.setdefault("nickname", email.split("@")[0])
    extra_fields.setdefault("email_verified", True)
    return User.objects.create_user(email, **extra_fields)


def create_listing(seller, **extra_fields):
    book = Book.objects.create(title="資料結構導論", category=Category.objects.first())
    fields = {
        "condition": "3",
        "price": 350,
        "shipping": ["pickup", "delivery"],
        "payment": ["bank", "electronic"],
        **extra_fields,
    }
    listing = Listing.objects.create(
        book=book, seller=seller, publish_id=uuid4(), **fields
    )
    listing.photos.create(position=1, image="photos/first.jpg")
    return listing


class OrderTestData(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = create_user("seller@example.test", nickname="小林的書櫃")
        cls.buyer = create_user("buyer@example.test", nickname="阿哲")
        cls.listing = create_listing(cls.seller)

    def order_data(self, data=PICKUP):
        form = OrderForm(data, listing=self.listing)
        self.assertTrue(form.is_valid(), form.errors)
        return form.cleaned_data


class BuyerEligibilityTests(TestCase):
    def test_can_buy_requires_verified_email(self):
        """下單要先驗證 Email（Q54），判斷集中在帳號模組。"""
        user = create_user("reader@example.test", email_verified=True)
        self.assertTrue(user.can_buy())
        user.email_verified = False
        self.assertFalse(user.can_buy())


class ListingOptionTests(OrderTestData):
    def test_options_follow_seller_settings(self):
        listing = create_listing(self.seller, shipping=["delivery"], payment=["bank"])
        self.assertEqual(listing.shipping_options(), [("delivery", "宅配")])
        self.assertEqual(listing.payment_options(), [("bank", "銀行轉帳")])

    def test_reserve_only_once(self):
        self.assertTrue(self.listing.reserve())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "交易中")
        self.assertFalse(self.listing.reserve())


class OrderFormTests(OrderTestData):
    def form(self, **changes):
        return OrderForm({**PICKUP, **changes}, listing=self.listing)

    def test_phone_must_be_ten_digits_starting_with_09(self):
        """驗收條件 9：手機 09 開頭共 10 碼，含連字號或空白不自動去掉（Q94）。"""
        for phone in ("0912-345-678", "0912 345 678", "0812345678", "091234567"):
            with self.subTest(phone=phone):
                form = self.form(phone=phone)
                self.assertFalse(form.is_valid())
                self.assertEqual(
                    form.errors["phone"], ["手機號碼要是 09 開頭的 10 碼數字"]
                )

    def test_name_is_required_after_trimming(self):
        form = self.form(recipient_name="   ")
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["recipient_name"], ["請填寫收件人姓名"])

    def test_name_and_address_length(self):
        self.assertFalse(self.form(recipient_name="名" * 51).is_valid())
        self.assertTrue(self.form(recipient_name="名" * 50).is_valid())
        delivery = {**DELIVERY, "address": "址" * 201}
        self.assertFalse(OrderForm(delivery, listing=self.listing).is_valid())

    def test_pickup_requires_store_and_drops_address(self):
        """超商取貨要填門市，地址非必填，也不保存（只收集這筆交易需要的欄位）。"""
        form = self.form(pickup_store=" ")
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["pickup_store"], ["請填寫取貨門市"])
        self.assertEqual(self.order_data()["address"], "")

    def test_delivery_requires_address_and_drops_store(self):
        form = OrderForm({**DELIVERY, "address": ""}, listing=self.listing)
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["address"], ["請填寫收件地址"])
        self.assertEqual(self.order_data(DELIVERY)["pickup_store"], "")

    def test_only_seller_options_are_accepted(self):
        """驗收條件 1、5：物流與付款只能從賣家為這筆刊登設定的方式選。"""
        listing = create_listing(self.seller, shipping=["pickup"], payment=["bank"])
        form = OrderForm(
            {**DELIVERY, "payment": "electronic"},
            listing=listing,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("shipping", form.errors)
        self.assertIn("payment", form.errors)

    def test_single_option_is_preselected(self):
        listing = create_listing(self.seller, shipping=["pickup"], payment=["bank"])
        form = OrderForm(listing=listing)
        self.assertEqual(form["shipping"].value(), "pickup")
        self.assertEqual(form["payment"].value(), "bank")
        self.assertIsNone(OrderForm(listing=self.listing)["shipping"].value())


class PlaceOrderTests(OrderTestData):
    def test_public_query_hides_pending_seller_in_search_and_filters(self):
        book = self.listing.book
        matches = Listing.objects.filter(
            Listing.PUBLIC,
            book__title__icontains=book.title,
            book__category=book.category,
            price__lte=self.listing.price,
        )
        self.assertTrue(matches.exists())
        self.client.force_login(self.seller)
        self.client.post(reverse("accounts:request_deletion"))
        self.assertFalse(matches.exists())
        self.seller.refresh_from_db()
        self.client.post(
            reverse(
                "accounts:withdraw_deletion", args=[self.seller.deletion_request_id]
            )
        )
        self.assertTrue(matches.exists())

    def test_withdrawal_preserves_non_public_statuses(self):
        statuses = ["交易中", "已售出", "已下架"]
        listings = [create_listing(self.seller, status=s) for s in statuses]
        self.client.force_login(self.seller)
        self.client.post(reverse("accounts:request_deletion"))
        self.seller.refresh_from_db()
        self.client.post(
            reverse(
                "accounts:withdraw_deletion", args=[self.seller.deletion_request_id]
            )
        )
        self.assertEqual(list(Listing.objects.filter(Listing.PUBLIC)), [self.listing])
        for listing, status in zip(listings, statuses, strict=True):
            listing.refresh_from_db()
            self.assertEqual(listing.status, status)

    def test_hidden_listing_cannot_be_ordered_until_withdrawal(self):
        self.client.force_login(self.seller)
        self.client.post(reverse("accounts:request_deletion"))
        self.seller.refresh_from_db()
        self.client.force_login(self.buyer)
        home = reverse("catalog:home")
        detail = reverse("catalog:listing_detail", args=[self.listing.pk])
        checkout = reverse("orders:create", args=[self.listing.pk])
        for url in (home, detail, checkout):
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), self.listing.book.title)
        self.assertNotContains(self.client.post(checkout, {}), self.listing.book.title)
        self.client.post(checkout, PICKUP)
        self.assertFalse(Order.objects.exists())
        with self.assertRaises(ListingUnavailable):
            place_order(self.listing, self.buyer, self.order_data())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

        self.client.force_login(self.seller)
        self.client.post(
            reverse(
                "accounts:withdraw_deletion", args=[self.seller.deletion_request_id]
            )
        )
        self.client.force_login(self.buyer)
        for url in (home, detail, checkout):
            self.assertContains(self.client.get(url), self.listing.book.title)
        self.client.post(checkout, PICKUP)
        self.assertEqual(Order.objects.get().listing, self.listing)

    def test_pending_buyer_cannot_submit_stale_checkout(self):
        self.client.force_login(self.buyer)
        url = reverse("orders:create", args=[self.listing.pk])
        self.assertTemplateUsed(self.client.get(url), "orders/checkout.html")
        self.client.post(reverse("accounts:request_deletion"))
        with self.assertRaises(OrderRejected):
            place_order(self.listing, self.buyer, self.order_data())
        self.assertContains(
            self.client.post(url, PICKUP, follow=True), "申請刪除帳號期間不能下單"
        )
        self.assertFalse(Order.objects.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

    def test_order_keeps_snapshot_and_reserves_listing(self):
        """驗收條件 3、6：成立「待出貨」訂單，保存本次資料，刊登變成「交易中」。"""
        order = place_order(self.listing, self.buyer, self.order_data())

        self.assertEqual(order.status, Order.Status.PENDING_SHIPMENT)
        self.assertEqual(order.price, 350)
        self.assertEqual(order.shipping, "pickup")
        self.assertEqual(order.payment, "bank")
        self.assertEqual(order.recipient_name, "王小哲")
        self.assertEqual(order.phone, "0912345678")
        self.assertEqual(order.pickup_store, "台科大門市")
        self.assertEqual(order.address, "")
        self.assertIsNotNone(order.placed_at)
        self.assertEqual(order.seller, self.seller)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "交易中")

    def test_price_change_after_order_does_not_change_order(self):
        order = place_order(self.listing, self.buyer, self.order_data())
        Listing.objects.filter(pk=self.listing.pk).update(price=999)
        order.refresh_from_db()
        self.assertEqual(order.price, 350)

    def test_second_order_on_same_listing_fails(self):
        """驗收條件 4：同一筆刊登最多成立一筆訂單。"""
        other = create_user("other@example.test")
        place_order(self.listing, self.buyer, self.order_data())
        with self.assertRaises(ListingUnavailable):
            place_order(self.listing, other, self.order_data())
        self.assertEqual(Order.objects.count(), 1)

    def test_listing_not_on_sale_cannot_be_ordered(self):
        for status in ("交易中", "已售出", "已下架"):
            with self.subTest(status=status):
                listing = create_listing(self.seller, status=status)
                with self.assertRaises(ListingUnavailable):
                    place_order(listing, self.buyer, self.order_data())
                self.assertFalse(Order.objects.filter(listing=listing).exists())

    def test_seller_cannot_order_own_listing(self):
        """驗收條件 7：下單帳號與刊登賣家相同時拒絕。"""
        with self.assertRaises(OrderRejected):
            place_order(self.listing, self.seller, self.order_data())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

    def test_unverified_buyer_cannot_order(self):
        unverified = create_user("unverified@example.test", email_verified=False)
        with self.assertRaises(OrderRejected):
            place_order(self.listing, unverified, self.order_data())
        self.assertFalse(Order.objects.exists())

    def test_database_allows_one_active_order_per_listing(self):
        place_order(self.listing, self.buyer, self.order_data())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.create(
                listing=self.listing,
                buyer=create_user("other@example.test"),
                price=350,
                shipping="pickup",
                payment="bank",
                recipient_name="王小哲",
                phone="0912345678",
                pickup_store="台科大門市",
            )


class CheckoutViewTests(OrderTestData):
    def setUp(self):
        self.url = reverse("orders:create", args=[self.listing.pk])

    def test_guest_must_log_in_first(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")

    def test_seller_and_unverified_go_back_to_listing(self):
        """直接開下單頁時比照刊登詳細頁（Q73），送出也不會成立訂單。"""
        detail = reverse("catalog:listing_detail", args=[self.listing.pk])
        unverified = create_user("unverified@example.test", email_verified=False)
        for user in (self.seller, unverified):
            with self.subTest(user=user.email):
                self.client.force_login(user)
                self.assertRedirects(self.client.get(self.url), detail)
                self.assertRedirects(self.client.post(self.url, PICKUP), detail)
        self.assertFalse(Order.objects.exists())

    def test_checkout_page_shows_listing_and_seller_options(self):
        self.client.force_login(self.buyer)
        response = self.client.get(self.url)
        for text in (
            "資料結構導論",
            "狀況良好",
            "賣家：小林的書櫃",
            "350",
            "超商取貨",
            "宅配",
            "銀行轉帳",
            "電子支付轉帳",
            "在個人檔案存好收件資訊，下次下單會自動帶入。",
            "確認下單",
        ):
            self.assertContains(response, text)
        self.assertContains(response, 'maxlength="12"')

    def test_checkout_book_title_is_plain_text(self):
        """設計稿 08：下單頁的書名不是連結，手機版照片較窄。"""
        self.client.force_login(self.buyer)
        response = self.client.get(self.url)
        self.assertInHTML(
            '<p class="font-serif text-base font-semibold text-heading lg:text-lg">'
            "資料結構導論</p>",
            response.content.decode(),
        )
        self.assertContains(response, "aspect-[3/4] w-16 shrink-0")

    def test_valid_order_goes_to_order_detail_with_notice(self):
        """Q93：下單成功後導向這筆訂單的詳情頁，並顯示「已下單」。"""
        self.client.force_login(self.buyer)
        response = self.client.post(self.url, PICKUP, follow=True)

        order = Order.objects.get()
        self.assertRedirects(response, reverse("orders:detail", args=[order.pk]))
        self.assertEqual(order.buyer, self.buyer)
        self.assertContains(response, "已下單")
        self.assertContains(response, "已下單，等賣家出貨。")

    def test_invalid_order_shows_error_summary(self):
        self.client.force_login(self.buyer)
        data = {**DELIVERY, "phone": "0912-345-678", "address": ""}
        response = self.client.post(self.url, data)

        self.assertContains(response, "有 2 個地方需要修正：")
        self.assertContains(response, "手機號碼要是 09 開頭的 10 碼數字")
        self.assertContains(response, "請填寫收件地址")
        self.assertFalse(Order.objects.exists())

    def test_submitting_twice_goes_to_existing_order(self):
        """連按兩次「確認下單」時，第二次直接看到已經成立的訂單。"""
        self.client.force_login(self.buyer)
        self.client.post(self.url, PICKUP)
        order = Order.objects.get()

        response = self.client.post(self.url, PICKUP)

        self.assertRedirects(response, reverse("orders:detail", args=[order.pk]))
        self.assertEqual(Order.objects.count(), 1)

    def test_listing_taken_before_submit(self):
        """驗收條件 4：送出時刊登已無法購買，訂單不成立。"""
        Listing.objects.filter(pk=self.listing.pk).update(status="交易中")
        self.client.force_login(self.buyer)

        response = self.client.post(self.url, PICKUP)

        self.assertContains(response, "這筆刊登目前無法購買，訂單沒有成立。")
        self.assertContains(response, "回首頁")
        self.assertFalse(Order.objects.exists())

    def test_listing_not_on_sale_cannot_open_checkout(self):
        Listing.objects.filter(pk=self.listing.pk).update(status="已售出")
        self.client.force_login(self.buyer)
        response = self.client.get(self.url)
        self.assertTemplateUsed(response, "catalog/unavailable.html")


class CheckoutPrefillTests(OrderTestData):
    """#21 驗收條件 2：帶入個人檔案的收件資訊（Q15、F1）。"""

    PREFILLED = "已帶入個人檔案的收件資訊。這裡的修改只用在這筆訂單，不會改到個人檔案。"
    BLANK = "在個人檔案存好收件資訊，下次下單會自動帶入。"
    SAVED = {
        "recipient_name": "王小哲",
        "phone": "0912345678",
        "pickup_store": "台科大門市",
        "address": "台北市大安區範例路 12 號 3 樓",
    }

    def setUp(self):
        self.url = reverse("orders:create", args=[self.listing.pk])
        self.client.force_login(self.buyer)

    def test_saved_recipient_info_is_filled_in(self):
        RecipientInfo.objects.create(user=self.buyer, **self.SAVED)

        response = self.client.get(self.url)

        html = response.content.decode()
        self.assertContains(response, self.PREFILLED)
        self.assertNotContains(response, self.BLANK)
        for name, value in self.SAVED.items():
            with self.subTest(name=name):
                self.assertRegex(html, rf'name="{name}" value="{re.escape(value)}"')

    def test_only_saved_fields_are_filled_in(self):
        RecipientInfo.objects.create(user=self.buyer, phone="0912345678")

        response = self.client.get(self.url)

        html = response.content.decode()
        self.assertContains(response, self.PREFILLED)
        self.assertRegex(html, r'name="phone" value="0912345678"')
        self.assertRegex(html, r'name="recipient_name" value=""')

    def test_nothing_saved_shows_hint_to_profile(self):
        for saved in (None, {"recipient_name": "", "phone": ""}):
            with self.subTest(saved=saved):
                RecipientInfo.objects.filter(user=self.buyer).delete()
                if saved is not None:
                    RecipientInfo.objects.create(user=self.buyer, **saved)

                response = self.client.get(self.url)

                self.assertContains(response, self.BLANK)
                self.assertNotContains(response, self.PREFILLED)

    def test_other_users_info_is_not_filled_in(self):
        RecipientInfo.objects.create(user=self.seller, **self.SAVED)

        response = self.client.get(self.url)

        self.assertContains(response, self.BLANK)
        self.assertNotContains(response, "王小哲")

    def test_changes_at_checkout_do_not_change_profile(self):
        RecipientInfo.objects.create(user=self.buyer, **self.SAVED)

        self.client.post(self.url, {**PICKUP, "recipient_name": "這次的收件人"})

        order = Order.objects.get()
        self.assertEqual(order.recipient_name, "這次的收件人")
        info = RecipientInfo.objects.get(user=self.buyer)
        self.assertEqual(info.recipient_name, "王小哲")

    def test_profile_changes_after_order_do_not_change_order(self):
        RecipientInfo.objects.create(user=self.buyer, **self.SAVED)
        self.client.post(self.url, {**DELIVERY, "address": "下單時的地址"})

        RecipientInfo.objects.filter(user=self.buyer).update(address="新地址")

        self.assertEqual(Order.objects.get().address, "下單時的地址")


class OrderDetailViewTests(OrderTestData):
    def setUp(self):
        self.order = place_order(self.listing, self.buyer, self.order_data())
        self.url = reverse("orders:detail", args=[self.order.pk])

    def test_buyer_sees_order(self):
        self.client.force_login(self.buyer)
        response = self.client.get(self.url)
        for text in (
            "訂單詳情",
            "資料結構導論",
            "賣家：小林的書櫃",
            "待出貨",
            "已下單，等賣家出貨。",
            "銀行轉帳",
            "超商取貨",
            "王小哲",
            "0912345678",
            "台科大門市",
        ):
            self.assertContains(response, text)
        placed_at = timezone.localtime(self.order.placed_at)
        self.assertContains(response, placed_at.strftime("%Y/%m/%d %H:%M"))
        self.assertNotContains(response, "收件地址")

    def test_seller_sees_order_and_buyer(self):
        self.client.force_login(self.seller)
        response = self.client.get(self.url)
        self.assertContains(response, "買家：阿哲")
        self.assertContains(response, "王小哲")

    def test_book_title_links_to_listing(self):
        """設計稿 10：買賣雙方的書名都連到刊登詳細頁，手機版照片和桌面一樣寬。"""
        listing_url = reverse("catalog:listing_detail", args=[self.listing.pk])
        link = (
            f'<a href="{listing_url}" class="font-serif text-lg font-semibold '
            "text-heading underline-offset-4 hover:underline "
            "focus-visible:outline-2 focus-visible:outline-offset-2 "
            'focus-visible:outline-brand">資料結構導論</a>'
        )
        for user in (self.buyer, self.seller):
            with self.subTest(user=user.email):
                self.client.force_login(user)
                response = self.client.get(self.url)
                self.assertInHTML(link, response.content.decode())
                self.assertContains(response, "aspect-[3/4] w-20 shrink-0")
                self.assertNotContains(response, "w-16")

    def test_other_users_cannot_see_order(self):
        self.client.force_login(create_user("other@example.test"))
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_guest_must_log_in(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")

    def test_notice_belongs_to_its_order(self):
        self.client.force_login(self.buyer)
        self.client.post(
            reverse("orders:create", args=[create_listing(self.seller).pk]), PICKUP
        )
        self.assertNotContains(self.client.get(self.url), "data-toast")

    def test_notice_uses_shared_toast_script(self):
        """提示與 toast JS 使用共用的版本（PR #74 審查）。"""
        self.client.force_login(self.buyer)
        response = self.client.post(
            reverse("orders:create", args=[create_listing(self.seller).pk]),
            PICKUP,
            follow=True,
        )

        self.assertContains(response, "data-toast")
        self.assertContains(response, "js/toast.js")
        self.assertNotContains(response, "orders/toast.js")
        self.assertNotContains(
            self.client.get(response.request["PATH_INFO"]), "data-toast"
        )


class ListingDetailOrderLinkTests(OrderTestData):
    def test_verified_buyer_gets_link_to_checkout(self):
        self.client.force_login(self.buyer)
        response = self.client.get(
            reverse("catalog:listing_detail", args=[self.listing.pk])
        )
        checkout = re.escape(reverse("orders:create", args=[self.listing.pk]))
        self.assertRegex(
            response.content.decode(), rf'<a href="{checkout}"[^>]*>下單</a>'
        )


class ShipmentModelTests(OrderTestData):
    def test_shipment_keeps_its_own_shipping_method(self):
        """規格書核心資料：物流要存物流方式，選項和訂單一致。"""
        order = place_order(self.listing, self.buyer, self.order_data(DELIVERY))
        shipment = Shipment(
            order=order,
            shipping="delivery",
            tracking_number="SIM20261210001",
            shipped_at=timezone.now(),
        )
        shipment.full_clean()
        self.assertEqual(shipment.get_shipping_display(), "宅配")
        self.assertEqual(Shipment._meta.get_field("shipping").choices, SHIPPING)

        shipment.shipping = "airmail"
        with self.assertRaises(ValidationError):
            shipment.full_clean()
