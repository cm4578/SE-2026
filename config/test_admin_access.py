from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.tests import REGISTER_DATA

User = get_user_model()

ADMIN_INDEX = reverse("admin:index")
ADMIN_LOGIN = reverse("admin:login")


def create_admin(email="admin@example.com"):
    return User.objects.create_superuser(email=email, password="s3cret-pass")


def create_member(email="reader@example.com", **extra_fields):
    return User.objects.create_user(
        email=email, password="s3cret-pass", nickname="小林的書櫃", **extra_fields
    )


class AdminRoleTests(TestCase):
    """MVP 只有一種管理員角色（Q24），角色由帳號模組判斷。"""

    def test_member_is_not_admin(self):
        self.assertFalse(create_member().is_admin())

    def test_superuser_is_admin(self):
        self.assertTrue(create_admin().is_admin())

    def test_staff_without_superuser_is_not_admin(self):
        """只勾 is_staff 的帳號只有部分權限，等於第二種角色，所以不算管理員。"""
        self.assertFalse(create_member(is_staff=True).is_admin())

    def test_superuser_without_staff_is_not_admin(self):
        self.assertFalse(create_member(is_superuser=True).is_admin())

    def test_registration_creates_member_account(self):
        """驗收條件 3：一般註冊建立的是一般使用者帳號。"""
        self.client.post(reverse("accounts:register"), REGISTER_DATA)
        self.assertFalse(User.objects.get().is_admin())


class AdminAccessTests(TestCase):
    def assert_denied(self, url):
        response = self.client.get(url)
        self.assertRedirects(response, f"{ADMIN_LOGIN}?next={url}")

    def test_admin_can_open_backoffice(self):
        """驗收條件 1：管理員可以開啟後台。"""
        self.client.force_login(create_admin())
        self.assertEqual(self.client.get(ADMIN_INDEX).status_code, 200)

    def test_admin_can_open_user_management(self):
        self.client.force_login(create_admin())
        url = reverse("admin:accounts_user_changelist")
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_anonymous_is_denied(self):
        """驗收條件 2：未登入不能開啟後台。"""
        self.assert_denied(ADMIN_INDEX)

    def test_member_is_denied(self):
        """驗收條件 2：一般使用者不能開啟後台。"""
        self.client.force_login(create_member())
        self.assert_denied(ADMIN_INDEX)
        self.assert_denied(reverse("admin:accounts_user_changelist"))

    def test_staff_without_superuser_is_denied(self):
        self.client.force_login(create_member(is_staff=True))
        self.assert_denied(ADMIN_INDEX)

    def test_member_cannot_perform_admin_operation(self):
        """驗收條件 2：一般使用者直接送出管理操作，平台不會執行。"""
        member = create_member(is_staff=True)
        target = create_member(email="target@example.com")
        self.client.force_login(member)
        url = reverse("admin:accounts_user_change", args=[target.pk])

        response = self.client.post(
            url,
            {
                "nickname": "被改掉的暱稱",
                "is_active": "",
                "date_joined_0": "2026-12-01",
                "date_joined_1": "12:00:00",
            },
        )

        self.assertRedirects(response, f"{ADMIN_LOGIN}?next={url}")
        target.refresh_from_db()
        self.assertEqual(target.nickname, "小林的書櫃")
        self.assertTrue(target.is_active)

    def log_in_through_admin(self, user):
        return self.client.post(
            ADMIN_LOGIN,
            {"username": user.email, "password": "s3cret-pass", "next": ADMIN_INDEX},
            follow=True,
        )

    def test_staff_without_superuser_cannot_log_in_through_admin_login(self):
        """後台登入表單也用 is_admin() 判斷，不建立登入狀態並顯示錯誤。"""
        response = self.log_in_through_admin(create_member(is_staff=True))

        self.assertEqual(response.request["PATH_INFO"], ADMIN_LOGIN)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(response.context["form"].errors)

    def test_inactive_admin_cannot_log_in_through_admin_login(self):
        admin = create_admin()
        User.objects.filter(pk=admin.pk).update(is_active=False)

        response = self.log_in_through_admin(admin)

        self.assertEqual(response.request["PATH_INFO"], ADMIN_LOGIN)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_can_log_in_through_admin_login(self):
        response = self.log_in_through_admin(create_admin())

        self.assertEqual(response.request["PATH_INFO"], ADMIN_INDEX)
        self.assertEqual(response.status_code, 200)
