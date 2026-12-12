from unittest.mock import DEFAULT, patch
from uuid import uuid4

from django.contrib.admin.models import DELETION, LogEntry
from django.test import Client, TestCase
from django.urls import reverse

from accounts.admin import UserAdmin
from accounts.models import EmailVerification, RecipientInfo, User, VerificationResult
from orders.models import Order
from orders.tests import PICKUP, create_listing, create_user

from .models import AdminLog
from .services import record_admin_action


class AdminLogPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin@example.com")
        cls.log = record_admin_action(
            actor=cls.admin,
            action=AdminLog.Action.ADVANCE_SHIPMENT,
            target_type="物流",
            target_id=482,
            result="成功",
            before_state="已出貨",
            after_state="配送中",
        )

    def setUp(self):
        self.client.force_login(self.admin)
        self.list_url = reverse("admin:backoffice_adminlog_changelist")
        self.detail_url = reverse(
            "admin:backoffice_adminlog_change", args=[self.log.pk]
        )

    def test_admin_can_read_log_list_and_detail(self):
        self.assertContains(self.client.get(reverse("admin:index")), self.list_url)
        listing = self.client.get(self.list_url)
        self.assertContains(listing, self.detail_url)
        detail = self.client.get(self.detail_url)
        for page in (listing, detail):
            for value in (
                "操作時間",
                self.admin.email,
                "推進物流",
                "物流",
                "482",
                "成功",
                "已出貨",
                "配送中",
            ):
                self.assertContains(page, value)

    def test_log_pages_have_no_write_controls(self):
        listing = self.client.get(self.list_url)
        self.assertNotContains(listing, reverse("admin:backoffice_adminlog_add"))
        self.assertNotContains(listing, 'name="_selected_action"')
        self.assertNotContains(listing, "delete_selected")
        detail = self.client.get(self.detail_url)
        self.assertNotContains(detail, 'name="_save')
        self.assertNotContains(detail, 'name="_continue"')
        self.assertNotContains(detail, 'name="result"')
        self.assertNotContains(detail, 'class="deletelink"')

    def test_admin_cannot_write_logs_by_direct_post(self):
        add_url = reverse("admin:backoffice_adminlog_add")
        delete_url = reverse("admin:backoffice_adminlog_delete", args=[self.log.pk])
        for url in (add_url, self.detail_url, delete_url):
            with self.subTest(url=url):
                response = self.client.post(url, {"result": "改寫", "post": "yes"})
                self.assertEqual(response.status_code, 403)
        self.assertEqual(AdminLog.objects.get().result, "成功")

    def test_admin_cannot_bulk_delete_logs(self):
        self.client.post(
            self.list_url,
            {
                "action": "delete_selected",
                "_selected_action": self.log.pk,
                "post": "yes",
            },
        )
        self.assertTrue(AdminLog.objects.filter(pk=self.log.pk).exists())

    def test_non_admin_cannot_read_log_pages(self):
        member = User.objects.create_user("reader@example.com")
        staff = User.objects.create_user("staff@example.com", is_staff=True)
        for user in (None, member, staff):
            self.client.logout()
            if user:
                self.client.force_login(user)
            for url in (self.list_url, self.detail_url):
                with self.subTest(user=user, url=url):
                    self.assertRedirects(
                        self.client.get(url), f"{reverse('admin:login')}?next={url}"
                    )

    def test_other_admin_can_read_log_after_actor_deletion(self):
        other = User.objects.create_superuser("other@example.com")
        self.client.force_login(other)
        self.admin.delete()

        self.assertContains(self.client.get(self.detail_url), "admin@example.com")


def change_data(nickname):
    return {
        "nickname": nickname,
        "is_active": "on",
        "email_verified": "on",
        "date_joined_0": "2026-12-01",
        "date_joined_1": "12:00:00",
    }


class ConcurrentUserChangeTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin@example.test"))
        self.member = create_user("member@example.test", deletion_request_id=uuid4())
        self.change_url = reverse("admin:accounts_user_change", args=[self.member.pk])
        self.password_url = reverse(
            "admin:auth_user_password_change", args=[self.member.pk]
        )
        self.password_data = {
            "password1": "new-test-pass",
            "password2": "new-test-pass",
        }

    def delete_by_other_admin(self):
        other = Client()
        other.force_login(User.objects.create_superuser("other@example.test"))
        other.post(
            reverse("admin:accounts_user_delete", args=[self.member.pk]),
            {
                "post": "yes",
                f"request_{self.member.pk}": str(self.member.deletion_request_id),
            },
        )
        self.assertTrue(User.objects.get(pk=self.member.pk).is_deleted)

    def post_stale(self, url, data):
        # 保留刪除或撤回前讀到的物件，模擬另一筆操作在表單儲存前已提交。
        with patch.object(UserAdmin, "get_object", return_value=self.member):
            return self.client.post(url, data, follow=True)

    def test_stale_change_cannot_restore_deleted_user(self):
        self.delete_by_other_admin()
        data = change_data("改過的暱稱")
        del data["is_active"]
        response = self.post_stale(self.change_url, data)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_deleted)
        self.assertIsNone(self.member.deletion_request_id)
        self.assertEqual(self.member.nickname, "member")
        self.assertContains(response, "帳號已刪除，無法儲存變更")
        self.assertEqual(AdminLog.objects.count(), 1)
        self.assertEqual(LogEntry.objects.count(), 1)

    def test_change_preserves_concurrent_withdrawal_and_deactivation(self):
        User.objects.filter(pk=self.member.pk).update(
            deletion_request_id=None, is_active=False
        )
        self.post_stale(self.change_url, change_data("新暱稱"))
        self.member.refresh_from_db()
        self.assertEqual(self.member.nickname, "新暱稱")
        self.assertIsNone(self.member.deletion_request_id)
        self.assertFalse(self.member.is_active)

    def test_stale_password_change_cannot_restore_deleted_user(self):
        self.delete_by_other_admin()
        password = User.objects.get(pk=self.member.pk).password
        response = self.post_stale(self.password_url, self.password_data)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_deleted)
        self.assertFalse(self.member.is_active)
        self.assertEqual(self.member.password, password)
        self.assertContains(response, "帳號已刪除，無法儲存變更")
        self.assertEqual(LogEntry.objects.count(), 1)
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_password_change_preserves_new_request_and_nickname(self):
        request_id = uuid4()
        User.objects.filter(pk=self.member.pk).update(
            deletion_request_id=request_id, nickname="新暱稱"
        )
        self.post_stale(self.password_url, self.password_data)
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password(self.password_data["password1"]))
        self.assertEqual(self.member.deletion_request_id, request_id)
        self.assertEqual(self.member.nickname, "新暱稱")


class UserDeletionLogTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@example.com")
        self.client.force_login(self.admin)
        self.member = create_user("member@example.com", deletion_request_id=uuid4())
        self.url = reverse("admin:accounts_user_delete", args=[self.member.pk])

    def confirm(self, *users):
        return {
            "post": "yes",
            **{f"request_{user.pk}": str(user.deletion_request_id) for user in users},
        }

    def test_deletion_requires_current_request(self):
        old = self.confirm(self.member)
        for request_id in (None, uuid4()):
            User.objects.filter(pk=self.member.pk).update(
                deletion_request_id=request_id
            )
            self.client.post(self.url, old)
            self.member.refresh_from_db()
            self.assertFalse(self.member.is_deleted)
            self.assertEqual(self.member.deletion_request_id, request_id)
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_deleted_account_cannot_login_withdraw_or_be_reactivated(self):
        self.member.set_password("test-password")
        self.member.save()
        member_client = Client()
        member_client.force_login(self.member)
        withdraw = reverse(
            "accounts:withdraw_deletion", args=[self.member.deletion_request_id]
        )
        confirm = self.confirm(self.member)
        self.client.post(self.url, confirm)
        self.assertRedirects(
            member_client.post(withdraw), f"{reverse('accounts:login')}?next={withdraw}"
        )
        self.assertFalse(
            member_client.login(email=self.member.email, password="test-password")
        )
        change = reverse("admin:accounts_user_change", args=[self.member.pk])
        response = self.client.post(change, change_data("不應寫入的暱稱"))
        self.assertRedirects(response, reverse("admin:index"))
        self.assertRedirects(self.client.get(change), reverse("admin:index"))
        listing = self.client.get(reverse("admin:accounts_user_changelist"))
        self.assertNotContains(listing, self.member.email)
        self.client.post(self.url, confirm)
        self.member.refresh_from_db()
        self.assertEqual(self.member.nickname, "member")
        self.assertTrue(self.member.is_deleted)
        self.assertFalse(self.member.is_active)
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_deletion_invalidates_password_and_other_session(self):
        self.member.set_password("test-password")
        self.member.save(update_fields=["password"])
        old_hash = self.member.get_session_auth_hash()
        device = Client()
        device.force_login(self.member)
        profile = reverse("accounts:profile")
        self.assertEqual(device.get(profile).status_code, 200)
        self.client.post(self.url, self.confirm(self.member))
        self.assertRedirects(
            device.get(profile), f"{reverse('accounts:login')}?next={profile}"
        )
        self.member.refresh_from_db()
        self.assertFalse(self.member.has_usable_password())
        self.assertNotEqual(self.member.get_session_auth_hash(), old_hash)

    def test_deletion_revokes_unused_verification_link(self):
        self.member.email_verified = False
        self.member.save(update_fields=["email_verified"])
        token = EmailVerification.objects.issue(self.member)
        self.client.post(self.url, self.confirm(self.member))
        response = Client().get(reverse("accounts:verify_email", args=[token]))
        self.assertEqual(response.context["result"], VerificationResult.INVALID)
        link = self.member.email_verifications.get()
        self.assertIsNotNone(link.replaced_at)
        self.assertIsNone(link.used_at)
        self.member.refresh_from_db()
        self.assertFalse(self.member.email_verified)

    def test_unrevoked_link_cannot_verify_deleted_user(self):
        token = EmailVerification.objects.issue(self.member)
        User.objects.filter(pk=self.member.pk).update(
            is_deleted=True,
            is_active=False,
            email_verified=False,
            deletion_request_id=None,
        )
        self.assertEqual(
            EmailVerification.objects.verify(token), VerificationResult.INVALID
        )
        self.assertIsNone(self.member.email_verifications.get().used_at)
        self.member.refresh_from_db()
        self.assertFalse(self.member.email_verified)

    def test_same_email_registers_as_new_account_after_deletion(self):
        RecipientInfo.objects.create(user=self.member, recipient_name="王小明")
        listing = create_listing(create_user("seller@example.test"), status="已售出")
        order = Order.objects.create(
            listing=listing,
            buyer=self.member,
            price=listing.price,
            status=Order.Status.COMPLETED,
            **PICKUP,
        )
        email = self.member.email
        self.client.post(self.url, self.confirm(self.member))
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_deleted)
        self.assertEqual(self.member.deleted_email, email)
        self.assertEqual(self.member.nickname, "member")

        visitor = Client()
        visitor.post(
            reverse("accounts:register"),
            {
                "email": email.upper(),
                "password": "new-test-pass",
                "password_confirm": "new-test-pass",
                "nickname": "新帳號",
            },
        )
        new = User.objects.get(email=email)
        self.assertNotEqual(new.pk, self.member.pk)
        self.assertEqual(new.nickname, "新帳號")
        self.assertFalse(new.email_verified)
        self.assertFalse(RecipientInfo.objects.filter(user=new).exists())
        detail = reverse("orders:detail", args=[order.pk])
        self.assertEqual(visitor.get(detail).status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.buyer, self.member)
        self.assertTrue(Client().login(email=email, password="new-test-pass"))

    def test_bulk_deletion_with_withdrawn_request_keeps_every_account(self):
        other = create_user("other@example.test", deletion_request_id=uuid4())
        listing = create_listing(self.member)
        data = {
            "action": "delete_selected",
            "_selected_action": [self.member.pk, other.pk],
            **self.confirm(self.member, other),
        }
        User.objects.filter(pk=other.pk).update(deletion_request_id=None)
        self.client.post(reverse("admin:accounts_user_changelist"), data)
        self.assertFalse(User.objects.filter(is_deleted=True).exists())
        listing.refresh_from_db()
        self.assertEqual(listing.status, "上架中")
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_bulk_deletion_rejects_shrunken_selection(self):
        other = create_user("other@example.test", deletion_request_id=uuid4())
        listing = create_listing(self.member)
        url = reverse("admin:accounts_user_changelist")
        selection = {
            "action": "delete_selected",
            "_selected_action": [self.member.pk, other.pk],
        }
        page = self.client.post(url, selection)
        for user in (self.member, other):
            self.assertContains(page, f'name="request_{user.pk}"')
        second = Client()
        second.force_login(User.objects.create_superuser("second@example.test"))
        second.post(
            reverse("admin:accounts_user_delete", args=[other.pk]), self.confirm(other)
        )
        other_id = other.pk
        self.assertTrue(User.objects.get(pk=other_id).is_deleted)
        response = self.client.post(
            url, selection | self.confirm(self.member, other), follow=True
        )
        self.member.refresh_from_db()
        listing.refresh_from_db()
        self.assertFalse(self.member.is_deleted)
        self.assertIsNotNone(self.member.deletion_request_id)
        self.assertEqual(listing.status, "上架中")
        self.assertContains(response, "未刪除帳號")
        self.assertNotContains(response, "已刪除帳號。")
        self.assertEqual(AdminLog.objects.get().target_id, other_id)
        self.assertEqual(LogEntry.objects.get().object_id, str(other_id))

    def test_open_orders_block_buyer_and_seller_deletion(self):
        other = create_user("other@example.test", deletion_request_id=uuid4())
        listing = create_listing(self.member, status="交易中")
        order = Order.objects.create(
            listing=listing, buyer=other, price=listing.price, **PICKUP
        )
        for status in (
            Order.Status.PENDING_SHIPMENT,
            Order.Status.SHIPPING,
            Order.Status.AWAITING_RECEIPT,
            Order.Status.DISPUTED,
        ):
            Order.objects.filter(pk=order.pk).update(status=status)
            for user in (self.member, other):
                with self.subTest(status=status, user=user.pk):
                    url = reverse("admin:accounts_user_delete", args=[user.pk])
                    response = self.client.post(url, self.confirm(user), follow=True)
                    self.assertContains(response, "仍有進行中的訂單或爭議")
                    user.refresh_from_db()
                    self.assertFalse(user.is_deleted)
                    self.assertIsNotNone(user.deletion_request_id)
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_confirmed_user_deletion_records_original_id(self):
        page = self.client.get(self.url)
        self.assertNotContains(page, "刪除多個物件")
        self.assertContains(page, str(self.member.deletion_request_id))
        self.assertFalse(AdminLog.objects.exists())

        response = self.client.post(self.url, self.confirm(self.member))

        self.assertRedirects(response, reverse("admin:accounts_user_changelist"))
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_deleted)
        self.assertFalse(self.member.is_active)
        self.assertIsNone(self.member.deletion_request_id)
        log = AdminLog.objects.get()
        self.assertEqual(log.actor_account, self.admin.email)
        self.assertEqual(log.action, "刪除帳號")
        self.assertEqual(log.target_type, "使用者")
        self.assertEqual(log.target_id, self.member.pk)
        self.assertEqual(log.result, "成功")
        self.assertEqual((log.before_state, log.after_state), ("啟用", "已刪除"))
        self.assert_deletion_entries(self.member)

    def assert_deletion_entries(self, *users):
        self.assertCountEqual(
            LogEntry.objects.values_list("user_id", "object_id", "action_flag"),
            [(self.admin.pk, str(user.pk), DELETION) for user in users],
        )

    def test_admin_sees_open_order_before_confirming_deletion(self):
        listing = create_listing(self.member, status="交易中")
        Order.objects.create(
            listing=listing,
            buyer=create_user("reader@example.test"),
            price=listing.price,
            status=Order.Status.DISPUTED,
            **PICKUP,
        )
        page = self.client.get(self.url)
        self.assertContains(page, "仍有進行中的訂單或爭議")
        self.assertNotContains(page, "確認刪除帳號")
        self.assertFalse(AdminLog.objects.exists())

    def test_deletion_keeps_order_parties_and_only_delists_on_sale(self):
        other = create_user("other@example.test")
        sold = create_listing(self.member, status="已售出")
        cancelled = create_listing(other, status="已下架")
        active = create_listing(self.member)
        hidden = create_listing(self.member, status="已下架")
        orders = [
            Order.objects.create(
                listing=listing,
                buyer=buyer,
                status=status,
                price=listing.price,
                **PICKUP,
            )
            for listing, buyer, status in (
                (sold, other, Order.Status.COMPLETED),
                (cancelled, self.member, Order.Status.CANCELLED),
            )
        ]
        self.client.post(self.url, self.confirm(self.member))
        self.client.force_login(other)
        for order in orders:
            order.refresh_from_db()
            self.assertIn(self.member, (order.seller, order.buyer))
            page = self.client.get(reverse("orders:detail", args=[order.pk]))
            self.assertContains(page, "已刪除的使用者")
            self.assertNotContains(page, self.member.nickname)
        for listing, status in (
            (sold, "已售出"),
            (active, "已下架"),
            (hidden, "已下架"),
        ):
            listing.refresh_from_db()
            self.assertEqual(listing.status, status)
        self.assertNotContains(
            self.client.get(reverse("catalog:home")), sold.book.title
        )
        self.client.post(reverse("orders:create", args=[active.pk]), PICKUP)
        self.assertEqual(Order.objects.count(), 2)

    def test_bulk_deletion_records_each_deleted_user(self):
        other = create_user(
            "other@example.com", is_active=False, deletion_request_id=uuid4()
        )
        url = reverse("admin:accounts_user_changelist")
        data = {
            "action": "delete_selected",
            "_selected_action": [self.member.pk, other.pk],
        }
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(AdminLog.objects.exists())

        response = self.client.post(url, data | self.confirm(self.member, other))

        self.assertRedirects(response, url)
        self.assertEqual(User.objects.get(is_deleted=False), self.admin)
        self.assert_deletion_entries(self.member, other)
        logs = AdminLog.objects.filter(
            actor_id=self.admin.pk, action=AdminLog.Action.DELETE_USER
        )
        self.assertCountEqual(
            logs.values_list("target_id", "before_state", "after_state"),
            [(self.member.pk, "啟用", "已刪除"), (other.pk, "停用", "已刪除")],
        )

    def test_native_log_failure_rolls_back_deletion_and_both_logs(self):
        self.member.set_password("test-password")
        self.member.save(update_fields=["password"])
        EmailVerification.objects.issue(self.member)
        listing = create_listing(self.member)
        before = (self.member.password, self.member.deletion_request_id)
        write = LogEntry.objects.log_actions

        def fail_after_write(**kwargs):
            write(**kwargs)
            self.assert_deletion_entries(self.member)
            self.assertEqual(AdminLog.objects.get().target_id, self.member.pk)
            raise RuntimeError("原生紀錄寫入失敗")

        with patch.object(
            LogEntry.objects, "log_actions", side_effect=fail_after_write
        ):
            with self.assertRaisesRegex(RuntimeError, "原生紀錄寫入失敗"):
                self.client.post(self.url, self.confirm(self.member))

        listing.refresh_from_db()
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_deleted)
        self.assertTrue(self.member.is_active)
        self.assertEqual(
            (self.member.password, self.member.deletion_request_id), before
        )
        self.assertIsNone(self.member.email_verifications.get().replaced_at)
        self.assertEqual(listing.status, "上架中")
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_bulk_deletion_rolls_back_users_and_both_logs_on_second_failure(self):
        other = create_user("other@example.com", deletion_request_id=uuid4())
        targets = [self.member.pk, other.pk]
        data = {
            "action": "delete_selected",
            "_selected_action": targets,
            **self.confirm(self.member, other),
        }
        # 第一筆照常寫入，讓第二筆失敗，確認整批都會回滾。
        with patch(
            "accounts.admin.record_admin_action",
            wraps=record_admin_action,
            side_effect=[DEFAULT, RuntimeError("第二筆紀錄寫入失敗")],
        ):
            with self.assertRaisesRegex(RuntimeError, "第二筆紀錄寫入失敗"):
                self.client.post(reverse("admin:accounts_user_changelist"), data)

        self.assertEqual(
            User.objects.filter(pk__in=targets, is_deleted=False).count(), 2
        )
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())


class UserActivationLogTests(TestCase):
    """後台切換帳號的啟用狀態（is_active）也要留紀錄（Q101）。"""

    def setUp(self):
        self.admin = User.objects.create_superuser("admin@example.com")
        self.client.force_login(self.admin)
        self.member = User.objects.create_user(
            "member@example.com", nickname="小林的書櫃"
        )

    def save_member(self, *, is_active):
        data = {
            "nickname": "小林的書櫃",
            "date_joined_0": "2026-12-01",
            "date_joined_1": "12:00:00",
        }
        if is_active:
            data["is_active"] = "on"
        url = reverse("admin:accounts_user_change", args=[self.member.pk])
        return self.client.post(url, data)

    def assert_activation_log(self, action, before_state, after_state):
        log = AdminLog.objects.get()
        self.assertEqual(log.actor_account, self.admin.email)
        self.assertEqual(log.action, action)
        self.assertEqual(log.target_type, "使用者")
        self.assertEqual(log.target_id, self.member.pk)
        self.assertEqual(log.result, "成功")
        self.assertEqual(
            (log.before_state, log.after_state), (before_state, after_state)
        )

    def test_deactivating_user_records_log(self):
        response = self.save_member(is_active=False)

        self.assertRedirects(response, reverse("admin:accounts_user_changelist"))
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_active)
        self.assert_activation_log("停用帳號", "啟用", "停用")

    def test_activating_user_records_log(self):
        User.objects.filter(pk=self.member.pk).update(is_active=False)

        response = self.save_member(is_active=True)

        self.assertRedirects(response, reverse("admin:accounts_user_changelist"))
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)
        self.assert_activation_log("啟用帳號", "停用", "啟用")

    def test_saving_without_activation_change_records_nothing(self):
        response = self.save_member(is_active=True)

        self.assertRedirects(response, reverse("admin:accounts_user_changelist"))
        self.assertFalse(AdminLog.objects.exists())

    def test_activation_change_rolls_back_when_log_fails(self):
        with patch(
            "accounts.admin.record_admin_action",
            side_effect=RuntimeError("紀錄寫入失敗"),
        ):
            with self.assertRaisesRegex(RuntimeError, "紀錄寫入失敗"):
                self.save_member(is_active=False)

        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())
