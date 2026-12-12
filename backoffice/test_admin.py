from unittest.mock import DEFAULT, patch

from django.contrib.admin.models import LogEntry
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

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


class UserDeletionLogTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@example.com")
        self.client.force_login(self.admin)
        self.member = User.objects.create_user("member@example.com")

    def test_confirmed_user_deletion_records_original_id(self):
        url = reverse("admin:accounts_user_delete", args=[self.member.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertFalse(AdminLog.objects.exists())

        response = self.client.post(url, {"post": "yes"})

        self.assertRedirects(response, reverse("admin:accounts_user_changelist"))
        self.assertFalse(User.objects.filter(pk=self.member.pk).exists())
        log = AdminLog.objects.get()
        self.assertEqual(log.actor_account, self.admin.email)
        self.assertEqual(log.action, "刪除帳號")
        self.assertEqual(log.target_type, "使用者")
        self.assertEqual(log.target_id, self.member.pk)
        self.assertEqual(log.result, "成功")
        self.assertEqual((log.before_state, log.after_state), ("啟用", "已刪除"))

    def test_bulk_deletion_records_each_deleted_user(self):
        other = User.objects.create_user("other@example.com", is_active=False)
        url = reverse("admin:accounts_user_changelist")
        data = {
            "action": "delete_selected",
            "_selected_action": [self.member.pk, other.pk],
        }
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(AdminLog.objects.exists())

        response = self.client.post(url, {**data, "post": "yes"})

        self.assertRedirects(response, url)
        self.assertEqual(User.objects.get(), self.admin)
        logs = AdminLog.objects.filter(
            actor_id=self.admin.pk, action=AdminLog.Action.DELETE_USER
        )
        self.assertCountEqual(
            logs.values_list("target_id", "before_state", "after_state"),
            [(self.member.pk, "啟用", "已刪除"), (other.pk, "停用", "已刪除")],
        )

    def test_bulk_deletion_rolls_back_users_and_both_logs_on_second_failure(self):
        other = User.objects.create_user("other@example.com")
        targets = [self.member.pk, other.pk]
        data = {"action": "delete_selected", "_selected_action": targets, "post": "yes"}
        # 第一筆照常寫入，讓第二筆失敗，確認整批都會回滾。
        with patch(
            "accounts.admin.record_admin_action",
            wraps=record_admin_action,
            side_effect=[DEFAULT, RuntimeError("第二筆紀錄寫入失敗")],
        ):
            with self.assertRaisesRegex(RuntimeError, "第二筆紀錄寫入失敗"):
                self.client.post(reverse("admin:accounts_user_changelist"), data)

        self.assertEqual(User.objects.filter(pk__in=targets).count(), 2)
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
