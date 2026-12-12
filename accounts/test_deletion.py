from django.test import TestCase
from django.urls import reverse

from orders.models import Order
from orders.tests import PICKUP, create_listing, create_user


class DeletionRequestTests(TestCase):
    def test_profile_explains_order_access_and_trade_restrictions(self):
        self.client.force_login(create_user("reader@example.test"))
        profile = reverse("accounts:profile")
        before = self.client.get(profile)
        self.client.post(reverse("accounts:request_deletion"))
        for page in (before, self.client.get(profile)):
            self.assertContains(page, "申請期間仍可處理既有訂單與爭議")
            self.assertContains(page, "也可以編輯或下架自己的刊登")
            self.assertContains(page, "不能下單、發布新刊登或重新上架")

    def test_request_needs_expanding_before_confirm(self):
        self.client.force_login(create_user("reader@example.test"))
        profile = reverse("accounts:profile")
        before = self.client.get(profile)
        self.assertContains(before, "<summary", count=1)
        self.assertContains(before, "確認申請刪除帳號")
        self.assertNotContains(before, "撤回刪除申請")

        self.client.post(reverse("accounts:request_deletion"))

        after = self.client.get(profile)
        self.assertNotContains(after, "<summary")
        self.assertNotContains(after, "確認申請刪除帳號")
        self.assertContains(after, "撤回刪除申請")

    def test_seller_can_request_deletion_during_dispute(self):
        seller = create_user("seller@example.test")
        listing = create_listing(seller, status="交易中")
        order = Order.objects.create(
            listing=listing,
            buyer=create_user("buyer@example.test"),
            price=listing.price,
            status=Order.Status.DISPUTED,
            **PICKUP,
        )
        self.client.force_login(seller)
        response = self.client.post(reverse("accounts:request_deletion"), follow=True)
        self.assertContains(response, "等待管理員處理")
        self.assertContains(
            self.client.get(reverse("orders:detail", args=[order.pk])), "爭議處理中"
        )

    def test_request_with_open_order_and_unverified_email(self):
        seller = create_user("seller@example.test")
        buyer = create_user("buyer@example.test", email_verified=False)
        listing = create_listing(seller, status="交易中")
        Order.objects.create(
            listing=listing, buyer=buyer, price=listing.price, **PICKUP
        )
        self.client.force_login(buyer)
        profile = reverse("accounts:profile")
        self.assertContains(self.client.get(profile), "申請刪除帳號")

        response = self.client.post(
            reverse("accounts:request_deletion"), {"user": seller.pk}, follow=True
        )

        self.assertContains(response, "已送出刪除帳號申請")
        self.assertContains(self.client.get(profile), "等待管理員處理")
        self.client.force_login(seller)
        self.assertNotContains(self.client.get(profile), "等待管理員處理")

    def test_withdraw_only_current_request(self):
        user = create_user("reader@example.test")
        self.client.force_login(user)
        submit = reverse("accounts:request_deletion")
        self.client.post(submit)
        user.refresh_from_db()
        withdraw = reverse(
            "accounts:withdraw_deletion", args=[user.deletion_request_id]
        )
        self.assertContains(self.client.get(reverse("accounts:profile")), withdraw)
        self.client.post(submit)
        response = self.client.post(withdraw, follow=True)
        self.assertContains(response, "已撤回刪除帳號申請")
        self.assertContains(response, submit)

        self.client.post(submit)
        response = self.client.post(withdraw, follow=True)
        self.assertContains(response, "等待管理員處理")
        self.assertNotContains(response, "已撤回刪除帳號申請")

    def test_only_owner_can_withdraw_and_both_actions_require_login_and_post(self):
        user = create_user("owner@example.test")
        self.client.force_login(user)
        submit = reverse("accounts:request_deletion")
        self.client.post(submit)
        user.refresh_from_db()
        withdraw = reverse(
            "accounts:withdraw_deletion", args=[user.deletion_request_id]
        )
        self.client.force_login(create_user("other@example.test"))
        self.client.post(withdraw)
        for url in (submit, withdraw):
            self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        for url in (submit, withdraw):
            self.assertRedirects(
                self.client.post(url), f"{reverse('accounts:login')}?next={url}"
            )
        user.refresh_from_db()
        self.assertIsNotNone(user.deletion_request_id)

    def test_request_blocks_new_trades_but_allows_login_and_shipping(self):
        seller = create_user("seller@example.test", password="test-password")
        buyer = create_user("buyer@example.test")
        listing = create_listing(seller, status="交易中")
        order = Order.objects.create(
            listing=listing, buyer=buyer, price=listing.price, **PICKUP
        )
        self.client.force_login(seller)
        self.client.post(reverse("accounts:request_deletion"))
        self.client.logout()
        self.assertTrue(self.client.login(email=seller.email, password="test-password"))
        self.client.post(reverse("orders:ship", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPING)
        seller.refresh_from_db()
        self.assertFalse(seller.can_sell())
        self.assertFalse(seller.can_buy())

        self.client.post(
            reverse("accounts:withdraw_deletion", args=[seller.deletion_request_id])
        )
        seller.refresh_from_db()
        self.assertTrue(seller.can_sell())
        self.assertTrue(seller.can_buy())
