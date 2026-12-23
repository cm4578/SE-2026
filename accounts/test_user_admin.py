from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase
from django.urls import reverse

from backoffice.models import AdminLog
from catalog.models import Listing
from orders.tests import PICKUP, create_listing, create_user

from .models import User


class UserAdminSearchTests(TestCase):
    def test_search_by_partial_nickname_or_email_and_blank(self):
        admin = User.objects.create_superuser("admin@example.test")
        self.client.force_login(admin)
        member = create_user("reader@example.test", nickname="小林的書櫃")
        url = reverse("admin:accounts_user_changelist")
        for query in ("林的", "ader@exa", "   "):
            page = self.client.get(url, {"q": query})
            self.assertContains(page, 'name="q"', count=1)
            self.assertContains(page, member.nickname)
            self.assertContains(page, member.email)
            self.assertContains(page, "一般使用者")
            self.assertEqual(page.context["cl"].result_count, 1 if query.strip() else 2)
        self.assertContains(page, "管理員")
        empty = self.client.get(url, {"q": "沒有這個人"})
        self.assertContains(empty, "找不到符合條件的使用者")
        self.assertContains(empty, 'value="沒有這個人"')


class SuspensionAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@example.test")
        self.member = create_user("reader@example.test")
        self.client.force_login(self.admin)
        self.url = reverse("admin:accounts_user_change", args=[self.member.pk])

        self.suspend = reverse("admin:accounts_user_suspend", args=[self.member.pk])
        self.unsuspend = reverse("admin:accounts_user_unsuspend", args=[self.member.pk])

    def test_change_page_suspension_tools(self):
        """驗收條件 2、3：詳情頁顯示目前狀態，操作連結位於表單外。"""
        for suspended, status, url, label in (
            (False, "正常", self.suspend, "停權"),
            (True, "停權中", self.unsuspend, "解除停權"),
        ):
            User.objects.filter(pk=self.member.pk).update(is_suspended=suspended)
            page = self.client.get(self.url)
            self.assertContains(page, "停權狀態")
            self.assertContains(
                page, f'<div class="readonly">{status}</div>', html=True
            )
            tools = (
                page.content.decode().split('class="object-tools"')[1].split("</ul>")[0]
            )
            self.assertIn(f'href="{url}"', tools)
            self.assertIn(f">{label}</a>", tools)
            self.assertIn("請先儲存變更", tools)
            self.assertNotContains(page, 'name="operation"')
            self.assertNotRegex(
                page.content.decode(),
                r'<(?:button|input)[^>]*type="submit"[^>]*停權|<button[^>]*>[^<]*停權',
            )

    def test_suspend_and_unsuspend_only_once_per_transition(self):
        for operation, action, before, after in (
            ("suspend", "停權", "正常", "停權"),
            ("unsuspend", "解除停權", "停權", "正常"),
        ):
            url = self.suspend if operation == "suspend" else self.unsuspend
            page = self.client.post(url, follow=True)
            self.assertRedirects(page, self.url)
            self.assertContains(page, f"已{action}。")
            self.assertRedirects(self.client.post(url), self.url)
            self.member.refresh_from_db()
            self.assertEqual(self.member.is_suspended, operation == "suspend")
            self.assertTrue(self.member.is_active)
            self.assertEqual(self.member.can_buy(), operation == "unsuspend")
            self.assertEqual(self.member.can_sell(), operation == "unsuspend")
            log = AdminLog.objects.get(action=action)
            self.assertEqual(
                (log.actor_id, log.target_id), (self.admin.pk, self.member.pk)
            )
            self.assertEqual((log.before_state, log.after_state), (before, after))

    def test_only_admin_can_search_and_suspend(self):
        for actor in (self.member, create_user("staff@example.test", is_staff=True)):
            self.client.force_login(actor)
            page = self.client.get(reverse("admin:accounts_user_changelist"))
            self.assertEqual(page.status_code, 302)
            self.assertNotIn(self.member.email.encode(), page.content)
            self.assertEqual(self.client.post(self.suspend).status_code, 302)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_suspended)
        self.assertFalse(AdminLog.objects.exists())

    def test_admin_target_rejected(self):
        other = User.objects.create_superuser("other@example.test")
        url = reverse("admin:accounts_user_change", args=[other.pk])
        suspend = reverse("admin:accounts_user_suspend", args=[other.pk])
        self.assertNotContains(self.client.get(url), suspend)
        self.assertEqual(self.client.get(suspend).status_code, 403)
        self.assertEqual(self.client.post(suspend).status_code, 403)
        other.refresh_from_db()
        self.assertFalse(other.is_suspended)
        self.assertFalse(AdminLog.objects.exists())

    def test_unsuspend_after_promotion_to_admin(self):
        self.client.post(self.suspend)
        User.objects.filter(pk=self.member.pk).update(is_staff=True, is_superuser=True)
        page = self.client.get(self.url)
        self.assertContains(page, f'href="{self.unsuspend}"')
        self.assertRedirects(self.client.post(self.unsuspend), self.url)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_admin())
        self.assertFalse(self.member.is_suspended)
        log = AdminLog.objects.get(action=AdminLog.Action.UNSUSPEND_USER)
        self.assertEqual((log.actor_id, log.target_id), (self.admin.pk, self.member.pk))
        self.assertEqual((log.before_state, log.after_state), ("停權", "正常"))

    def test_operation_get_does_not_change_state_or_log(self):
        for suspended, url, title, label, note in (
            (False, self.suspend, "停權使用者", "確認停權", "重新上架或評價"),
            (True, self.unsuspend, "解除停權", "確認解除停權", "重新上架與評價"),
        ):
            User.objects.filter(pk=self.member.pk).update(is_suspended=suspended)
            page = self.client.get(url)
            self.assertContains(page, title)
            self.assertContains(page, note)
            self.assertContains(page, self.member.nickname)
            self.assertContains(page, self.member.email)
            self.assertContains(page, f'value="{label}"')
            self.assertContains(page, f'href="{self.url}"')
            self.assertContains(page, 'name="csrfmiddlewaretoken"')
            self.member.refresh_from_db()
            self.assertEqual(self.member.is_suspended, suspended)
            self.assertFalse(AdminLog.objects.exists())

    def test_suspend_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        response = client.post(self.suspend)
        self.assertEqual(response.status_code, 403)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_suspended)
        self.assertFalse(AdminLog.objects.exists())

    def test_suspension_rolls_back_if_logging_fails(self):
        with (
            patch("accounts.admin.record_admin_action", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.client.post(self.suspend)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_suspended)

    def test_unsuspend_respects_other_restrictions(self):
        listing = create_listing(self.member)
        restricted = create_listing(self.member, admin_restricted=True)
        off_sale = create_listing(self.member, status="已下架")
        self.client.post(self.suspend)
        User.objects.filter(pk=self.member.pk).update(deletion_request_id=uuid4())
        self.client.post(self.unsuspend)
        self.member.refresh_from_db()
        self.assertFalse(self.member.can_buy())
        self.assertFalse(self.member.can_sell())
        self.assertFalse(Listing.objects.filter(Listing.PUBLIC).exists())
        reader = Client()
        reader.force_login(self.member)
        reader.post(
            reverse(
                "accounts:withdraw_deletion", args=[self.member.deletion_request_id]
            )
        )
        self.assertQuerySetEqual(Listing.objects.filter(Listing.PUBLIC), [listing])
        for item in (restricted, off_sale):
            self.assertNotContains(
                reader.get(reverse("catalog:home")),
                reverse("catalog:listing_detail", args=[item.pk]),
            )
        self.client.post(self.suspend)
        User.objects.filter(pk=self.member.pk).update(email_verified=False)
        self.client.post(self.unsuspend)
        self.member.refresh_from_db()
        self.assertFalse(self.member.can_buy())
        self.assertFalse(self.member.can_sell())

    def test_withdrawal_does_not_lift_suspension_or_allow_stale_deletion(self):
        reader = Client()
        reader.force_login(self.member)
        reader.post(reverse("accounts:request_deletion"))
        self.member.refresh_from_db()
        token = self.member.deletion_request_id
        self.client.post(self.suspend)
        reader.post(reverse("accounts:withdraw_deletion", args=[token]))
        delete = reverse("admin:accounts_user_delete", args=[self.member.pk])
        self.client.post(
            delete, {"post": "yes", f"request_{self.member.pk}": str(token)}
        )
        self.member.refresh_from_db()
        self.assertIsNone(self.member.deletion_request_id)
        self.assertFalse(self.member.is_deleted)
        self.assertFalse(self.member.can_sell())
        self.assertEqual(AdminLog.objects.get().action, "停權")

    def test_unsuspend_restores_public_listing_and_purchase(self):
        listing = create_listing(self.member)
        detail = reverse("catalog:listing_detail", args=[listing.pk])
        reader = Client()
        reader.force_login(create_user("buyer@example.test"))
        self.client.post(self.suspend)
        self.assertNotContains(reader.get(detail), listing.book.title)
        self.client.post(self.unsuspend)
        self.assertContains(reader.get(reverse("catalog:home")), detail)
        page = reader.get(detail)
        self.assertContains(page, listing.book.title)
        self.assertNotContains(page, self.member.email)
        reader.post(reverse("orders:create", args=[listing.pk]), PICKUP)
        self.assertEqual(listing.orders.count(), 1)
