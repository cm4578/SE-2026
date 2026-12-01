import importlib
from io import StringIO

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase


class UserModelTests(TestCase):
    def test_auth_user_model_is_accounts_user(self):
        self.assertEqual(settings.AUTH_USER_MODEL, "accounts.User")

    def test_email_is_username_field_and_username_removed(self):
        User = get_user_model()
        self.assertEqual(User.USERNAME_FIELD, "email")
        self.assertEqual(User.REQUIRED_FIELDS, [])
        field_names = {field.name for field in User._meta.get_fields()}
        self.assertNotIn("username", field_names)

    def test_email_is_unique(self):
        User = get_user_model()
        self.assertTrue(User._meta.get_field("email").unique)


class UserManagerTests(TestCase):
    def test_create_user_with_email(self):
        user = get_user_model().objects.create_user(
            email="reader@example.com", password="s3cret-pass"
        )
        self.assertEqual(user.email, "reader@example.com")
        self.assertTrue(user.check_password("s3cret-pass"))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_user_without_email_raises(self):
        with self.assertRaises(ValueError):
            get_user_model().objects.create_user(email="", password="s3cret-pass")

    def test_create_superuser_sets_flags(self):
        admin = get_user_model().objects.create_superuser(
            email="admin@example.com", password="s3cret-pass"
        )
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)

    def test_create_superuser_rejects_is_staff_false(self):
        with self.assertRaises(ValueError):
            get_user_model().objects.create_superuser(
                email="admin@example.com", password="s3cret-pass", is_staff=False
            )

    def test_create_superuser_rejects_is_superuser_false(self):
        with self.assertRaises(ValueError):
            get_user_model().objects.create_superuser(
                email="admin@example.com", password="s3cret-pass", is_superuser=False
            )


class UserAdminTests(TestCase):
    def setUp(self):
        admin = get_user_model().objects.create_superuser(
            email="admin@example.com", password="s3cret-pass"
        )
        self.client.force_login(admin)

    def test_admin_add_user_page_renders(self):
        response = self.client.get("/admin/accounts/user/add/")
        self.assertEqual(response.status_code, 200)

    def test_admin_change_user_page_renders(self):
        user = get_user_model().objects.create_user(email="reader@example.com")
        response = self.client.get(f"/admin/accounts/user/{user.pk}/change/")
        self.assertEqual(response.status_code, 200)


class CreateSuperuserCommandTests(TestCase):
    def test_createsuperuser_with_email(self):
        call_command(
            "createsuperuser",
            email="admin@example.com",
            interactive=False,
            stdout=StringIO(),
        )
        admin = get_user_model().objects.get(email="admin@example.com")
        self.assertTrue(admin.is_superuser)


User = get_user_model()


def create_user(email="reader@example.com", **extra_fields):
    return User.objects.create_user(
        email=email, password="turtle-lamp-1984", **extra_fields
    )


class EmailCaseInsensitiveTests(TestCase):
    """Email 比對不分大小寫（PO 決定 Q70）。"""

    def test_create_user_stores_lowercase_email(self):
        user = create_user(email="Alice@Example.COM")
        self.assertEqual(user.email, "alice@example.com")

    def test_get_by_natural_key_ignores_case(self):
        user = create_user(email="alice@example.com")
        self.assertEqual(User.objects.get_by_natural_key("ALICE@example.com"), user)

    def test_migration_lowercases_existing_emails(self):
        user = create_user(email="mixed@example.com")
        User.objects.filter(pk=user.pk).update(email="Mixed@Example.COM")
        migration = importlib.import_module("accounts.migrations.0002_lowercase_emails")
        migration.lowercase_emails(apps, None)
        user.refresh_from_db()
        self.assertEqual(user.email, "mixed@example.com")
