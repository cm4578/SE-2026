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
