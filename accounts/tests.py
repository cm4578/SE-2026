import importlib
import re
from datetime import timedelta
from io import StringIO

from asgiref.sync import async_to_sync
from django.apps import apps
from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import include, path, reverse
from django.utils import timezone

from catalog import urls as catalog_urls

from . import urls as accounts_urls
from .forms import RegistrationForm
from .models import EmailVerification, VerificationResult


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

    def test_can_sell_requires_verified_email(self):
        user = create_user(email_verified=True)
        self.assertTrue(user.can_sell())
        user.email_verified = False
        self.assertFalse(user.can_sell())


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

    def test_email_can_be_filled_in_when_adding_user(self):
        response = self.client.get("/admin/accounts/user/add/")
        self.assertContains(response, 'name="email"')

    def test_email_of_existing_user_cannot_be_changed(self):
        """變更 Email 留到後續（PO 決定 Q4），已經建立的帳號在後台只能查看 Email。"""
        user = get_user_model().objects.create_user(email="reader@example.com")
        url = f"/admin/accounts/user/{user.pk}/change/"
        self.assertNotContains(self.client.get(url), 'name="email"')
        response = self.client.post(
            url,
            {
                "email": "other@example.com",
                "nickname": "新暱稱",
                "is_active": "on",
                "date_joined_0": "2026-12-01",
                "date_joined_1": "12:00:00",
            },
        )
        self.assertRedirects(response, "/admin/accounts/user/")
        user.refresh_from_db()
        # 其他欄位照常儲存，只有 Email 不變。
        self.assertEqual(user.nickname, "新暱稱")
        self.assertEqual(user.email, "reader@example.com")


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
    extra_fields.setdefault("nickname", "小林的書櫃")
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

    def test_aget_by_natural_key_ignores_case(self):
        """非同步登入（aauthenticate）查帳號時，Email 也不分大小寫。"""
        user = create_user(email="alice@example.com")
        aget_by_natural_key = async_to_sync(User.objects.aget_by_natural_key)
        self.assertEqual(aget_by_natural_key("ALICE@example.com"), user)

    def test_database_rejects_emails_differing_only_in_case(self):
        """沒經過 UserManager 直接寫入時，資料庫也擋下只差大小寫的 Email。"""
        User.objects.create(email="Alice@Example.com", nickname="甲")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(email="alice@example.com", nickname="乙")

    def test_migration_lowercases_existing_emails(self):
        user = create_user(email="mixed@example.com")
        User.objects.filter(pk=user.pk).update(email="Mixed@Example.COM")
        migration = importlib.import_module("accounts.migrations.0002_lowercase_emails")
        migration.lowercase_emails(apps, None)
        user.refresh_from_db()
        self.assertEqual(user.email, "mixed@example.com")


REGISTER_DATA = {
    "email": "Reader@Example.com",
    "password": "turtle-lamp-1984",
    "password_confirm": "turtle-lamp-1984",
    "nickname": "  小林的書櫃  ",
}


def extract_token(message) -> str:
    match = re.search(r"/accounts/email/verify/([^/\s]+)/", message.body)
    return match.group(1)


class RegistrationTests(TestCase):
    url = reverse("accounts:register")

    def test_register_page_renders(self):
        response = self.client.get(self.url)
        self.assertTemplateUsed(response, "accounts/register.html")
        self.assertContains(response, "確認密碼")
        self.assertContains(response, 'aria-label="顯示密碼"', count=2)
        self.assertContains(response, "1–20 個字")
        self.assertNotContains(response, "可以和別人重複")

    def test_register_page_lists_password_rules(self):
        response = self.client.get(self.url)
        self.assertContains(response, "密碼要符合以下規則：")
        for rule in RegistrationForm.PASSWORD_RULES:
            self.assertContains(response, f"<li>{rule}</li>", html=True)

    def test_password_rules_match_settings(self):
        """畫面列出的密碼規則對應 Django 內建的密碼驗證，設定改了規則也要跟著改。"""
        validators = [
            "UserAttributeSimilarityValidator",
            "MinimumLengthValidator",
            "CommonPasswordValidator",
            "NumericPasswordValidator",
        ]
        self.assertEqual(
            settings.AUTH_PASSWORD_VALIDATORS,
            [
                {"NAME": f"django.contrib.auth.password_validation.{name}"}
                for name in validators
            ],
        )

    def test_register_creates_unverified_user_and_sends_link(self):
        """驗收條件 1：建立一般使用者帳號，Email 標記為未驗證，並寄送驗證連結。"""
        response = self.client.post(self.url, REGISTER_DATA)

        self.assertRedirects(response, reverse("accounts:verification_sent"))
        user = User.objects.get()
        self.assertEqual(user.email, "reader@example.com")
        self.assertEqual(user.nickname, "小林的書櫃")
        self.assertFalse(user.email_verified)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["reader@example.com"])
        token = extract_token(mail.outbox[0])
        verify_url = reverse("accounts:verify_email", args=[token])
        self.assertIn(f"http://testserver{verify_url}", mail.outbox[0].body)

    def test_console_output_shows_readable_link(self):
        """終端機印出的信件要看得到連結，才能照 PO 決定 Q69 驗收。"""
        self.client.post(self.url, REGISTER_DATA)
        message = mail.outbox[0]
        printed = message.message().as_bytes().decode()
        self.assertIn("Content-Transfer-Encoding: 8bit", printed)
        verify_url = reverse("accounts:verify_email", args=[extract_token(message)])
        self.assertIn(verify_url, printed)

    def test_register_logs_user_in(self):
        """註冊後自動登入（PO 決定 Q75）。"""
        self.client.post(self.url, REGISTER_DATA)
        response = self.client.get(reverse("accounts:verification_sent"))
        self.assertEqual(response.wsgi_request.user, User.objects.get())

    def test_password_is_hashed(self):
        """驗收條件 4：密碼以雜湊值保存。"""
        self.client.post(self.url, REGISTER_DATA)
        user = User.objects.get()
        self.assertNotEqual(user.password, REGISTER_DATA["password"])
        identify_hasher(user.password)
        self.assertTrue(user.check_password(REGISTER_DATA["password"]))

    def test_missing_fields_are_rejected(self):
        """驗收條件 2：缺少 Email、密碼或暱稱時拒絕建立帳號。"""
        response = self.client.post(
            self.url, {"email": "", "password": "", "nickname": "   "}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "請填寫 Email")
        self.assertContains(response, "請填寫密碼")
        self.assertContains(response, "請填寫確認密碼")
        self.assertContains(response, "請填寫暱稱")
        self.assertFalse(User.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_nickname_must_be_1_to_20_characters(self):
        """驗收條件 2：暱稱去除頭尾空白後須為 1–20 個字元（#13 的規則）。"""
        cases = [("書", True), ("書" * 20, True), (" " + "書" * 20 + " ", True)]
        cases.append(("書" * 21, False))
        for index, (nickname, accepted) in enumerate(cases):
            with self.subTest(nickname=nickname):
                data = {**REGISTER_DATA, "email": f"reader{index}@example.com"}
                self.client.post(self.url, {**data, "nickname": nickname})
                exists = User.objects.filter(email=data["email"]).exists()
                self.assertEqual(exists, accepted)

    def test_invalid_email_is_rejected(self):
        self.client.post(self.url, {**REGISTER_DATA, "email": "not-an-email"})
        self.assertFalse(User.objects.exists())

    def test_password_errors_explain_the_rule(self):
        """密碼沒有通過 Django 內建驗證時，說明是哪條規則、要怎麼改。"""
        cases = {
            "tur-1": "密碼太短，請輸入至少 8 個字元",
            "20261201": "密碼不能全是數字，請加入英文字母或符號",
            "password": "這個密碼太常見，請換一個不容易被猜到的密碼",
            "reader@example": "密碼和你的 Email 太像，請換一個密碼",
        }
        for password, message in cases.items():
            with self.subTest(password=password):
                data = {**REGISTER_DATA, "password": password}
                data["password_confirm"] = password
                response = self.client.post(self.url, data)
                self.assertIn(message, response.context["form"].errors["password"])
                self.assertFalse(User.objects.exists())

    def test_password_confirm_must_match(self):
        data = {**REGISTER_DATA, "password_confirm": "turtle-lamp-1985"}
        response = self.client.post(self.url, data)
        self.assertEqual(
            response.context["form"].errors["password_confirm"],
            ["兩次輸入的密碼不一樣，請再輸入一次"],
        )
        self.assertFalse(User.objects.exists())

    def test_registered_email_is_rejected_even_if_unverified(self):
        """驗收條件 5：同一個 Email 不能再註冊，原帳號未驗證也一樣；不分大小寫。"""
        create_user(email="reader@example.com")
        for email in ["reader@example.com", "READER@example.com"]:
            with self.subTest(email=email):
                response = self.client.post(self.url, {**REGISTER_DATA, "email": email})
                self.assertContains(response, "這個 Email 已經註冊過")
                self.assertEqual(User.objects.count(), 1)

    def test_save_handles_email_taken_after_validation(self):
        form = RegistrationForm(REGISTER_DATA)
        self.assertTrue(form.is_valid())
        create_user(email="reader@example.com")
        self.assertIsNone(form.save())
        self.assertEqual(form.errors["email"], ["這個 Email 已經註冊過"])


class VerifyEmailTests(TestCase):
    def setUp(self):
        self.user = create_user()
        self.token = EmailVerification.objects.issue(self.user)

    def verify(self, token=None):
        url = reverse("accounts:verify_email", args=[token or self.token])
        return self.client.get(url)

    def age_link(self, hours, minutes=0):
        EmailVerification.objects.filter(user=self.user).update(
            sent_at=timezone.now() - timedelta(hours=hours, minutes=minutes)
        )

    def test_valid_link_verifies_email(self):
        """驗收條件 3：24 小時內有效且未使用的連結，Email 標記為已驗證。"""
        response = self.verify()
        self.assertContains(response, "Email 驗證完成")
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_verified)

    def test_link_can_only_be_used_once(self):
        """驗收條件 3：連結只能成功使用一次。"""
        self.verify()
        response = self.verify()
        self.assertEqual(response.context["result"], VerificationResult.USED)
        self.assertContains(response, "這個驗證連結已經使用過，你的 Email 已完成驗證。")
        self.assertNotContains(response, "重寄驗證信")

    def test_head_request_does_not_use_link(self):
        """信箱或連結預覽服務先用 HEAD 檢查網址時，不會用掉連結。"""
        url = reverse("accounts:verify_email", args=[self.token])
        self.assertEqual(self.client.head(url).status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_verified)
        self.assertEqual(self.verify().context["result"], VerificationResult.VERIFIED)

    def test_only_get_and_head_are_allowed(self):
        url = reverse("accounts:verify_email", args=[self.token])
        self.assertEqual(self.client.post(url).status_code, 405)
        self.assertEqual(self.verify().context["result"], VerificationResult.VERIFIED)

    def test_link_expires_24_hours_after_sending(self):
        """驗收條件 3：逾期的連結不能完成驗證。"""
        self.age_link(hours=24)
        response = self.verify()
        self.assertContains(response, "這個驗證連結已超過 24 小時，已經失效。")
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_verified)

    def test_link_is_valid_just_before_24_hours(self):
        self.age_link(hours=23, minutes=59)
        self.assertEqual(self.verify().context["result"], VerificationResult.VERIFIED)

    def test_replaced_link_cannot_verify(self):
        """驗收條件 3、7：重寄後舊連結立即失效，新連結可以完成驗證。"""
        new_token = EmailVerification.objects.issue(self.user)
        response = self.verify()
        self.assertContains(
            response,
            "你已重新寄出驗證信，這個舊連結已失效，請使用最新一封信裡的連結。",
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_verified)
        self.assertEqual(
            self.verify(new_token).context["result"], VerificationResult.VERIFIED
        )

    def test_unknown_link(self):
        response = self.verify("not-a-real-token")
        self.assertContains(response, "找不到這個驗證連結，請確認網址是否完整。")

    def test_failed_link_offers_resend_when_logged_in(self):
        """逾期、被取代與無效時附重寄入口，已登入直接重寄（PO 決定 Q74）。"""
        self.client.force_login(self.user)
        self.age_link(hours=25)
        resend_url = reverse("accounts:resend_verification")
        for token in [self.token, "not-a-real-token"]:
            with self.subTest(token=token):
                response = self.verify(token)
                self.assertTrue(response.context["offers_resend"])
                self.assertContains(response, f'action="{resend_url}"')

    def test_failed_link_has_no_resend_form_when_logged_out(self):
        self.age_link(hours=25)
        response = self.verify()
        self.assertTrue(response.context["offers_resend"])
        self.assertNotContains(response, reverse("accounts:resend_verification"))

    def test_verified_user_opening_stale_link(self):
        """已完成驗證的人打開失效連結時，不提供重寄（PO 決定 Q74）。"""
        new_token = EmailVerification.objects.issue(self.user)
        self.verify(new_token)
        self.client.force_login(self.user)
        for token in [self.token, "not-a-real-token"]:
            with self.subTest(token=token):
                response = self.verify(token)
                self.assertContains(
                    response, "你的 Email 已經完成驗證，不需要再使用這個連結。"
                )
                self.assertFalse(response.context["offers_resend"])


class VerificationSentPageTests(TestCase):
    url = reverse("accounts:verification_sent")

    def test_shows_email_and_resend_button(self):
        self.client.force_login(create_user())
        response = self.client.get(self.url)
        self.assertContains(response, "請到信箱完成驗證")
        self.assertContains(response, "reader@example.com")
        self.assertContains(
            response, f'action="{reverse("accounts:resend_verification")}"'
        )

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(
            response,
            f"{settings.LOGIN_URL}?next={self.url}",
            fetch_redirect_response=False,
        )

    def test_verified_user_goes_home(self):
        self.client.force_login(create_user(email_verified=True))
        self.assertRedirects(self.client.get(self.url), reverse("catalog:home"))


class ResendVerificationTests(TestCase):
    url = reverse("accounts:resend_verification")

    def setUp(self):
        self.user = create_user()
        self.old_token = EmailVerification.objects.issue(self.user)
        self.client.force_login(self.user)

    def test_resend_sends_new_link_and_invalidates_old(self):
        """驗收條件 7：寄出新連結，舊連結立即失效。"""
        before = timezone.now()
        response = self.client.post(self.url)

        self.assertRedirects(response, reverse("accounts:verification_sent"))
        self.assertEqual(len(mail.outbox), 1)
        new_token = extract_token(mail.outbox[0])
        self.assertNotEqual(new_token, self.old_token)
        old = self.user.email_verifications.get(replaced_at__isnull=False)
        new = self.user.email_verifications.get(replaced_at__isnull=True)
        # 新連結自寄出起重新計時 24 小時。
        self.assertGreaterEqual(new.sent_at, before)
        self.assertGreaterEqual(old.replaced_at, before)
        verify = reverse("accounts:verify_email", args=[self.old_token])
        response = self.client.get(verify)
        self.assertEqual(response.context["result"], VerificationResult.REPLACED)
        verify = reverse("accounts:verify_email", args=[new_token])
        response = self.client.get(verify)
        self.assertEqual(response.context["result"], VerificationResult.VERIFIED)

    def test_resend_shows_confirmation(self):
        response = self.client.post(self.url, follow=True)
        self.assertContains(
            response, "已重新寄出驗證信。先前的連結已失效，新連結 24 小時內有效。"
        )

    def test_resend_has_no_limit(self):
        """重寄不限次數與間隔（PO 決定 Q78）。"""
        for _ in range(3):
            self.client.post(self.url)
        self.assertEqual(len(mail.outbox), 3)
        pending = self.user.email_verifications.filter(replaced_at__isnull=True)
        self.assertEqual(pending.count(), 1)

    def test_resend_requires_post(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_logged_out_user_is_sent_to_login(self):
        self.client.logout()
        response = self.client.post(self.url)
        sent_url = reverse("accounts:verification_sent")
        self.assertRedirects(
            response,
            f"{settings.LOGIN_URL}?next={sent_url}",
            fetch_redirect_response=False,
        )
        self.assertEqual(mail.outbox, [])

    def test_verified_user_cannot_resend(self):
        User.objects.filter(pk=self.user.pk).update(email_verified=True)
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse("catalog:home"))
        self.assertEqual(mail.outbox, [])


urlpatterns = [
    path(
        "accounts/",
        include(
            (
                [
                    *accounts_urls.urlpatterns,
                ],
                "accounts",
            )
        ),
    ),
    path(
        "",
        include(
            (
                [
                    *catalog_urls.urlpatterns,
                ],
                "catalog",
            )
        ),
    ),
]


@override_settings(ROOT_URLCONF="accounts.tests")
class LinksToOtherStoriesTests(TestCase):
    def test_register_page_links_to_login(self):
        response = self.client.get(reverse("accounts:register"))
        self.assertContains(response, "已經有帳號？")
        self.assertContains(response, f'href="{reverse("accounts:login")}"')

    def test_logged_out_user_can_log_in_to_resend(self):
        """未登入時先登入，登入後回到這頁再重寄（PO 決定 Q74）。"""
        verify_url = reverse("accounts:verify_email", args=["not-a-real-token"])
        response = self.client.get(verify_url)
        self.assertContains(response, "登入後重寄")
        self.assertContains(
            response, f'href="{reverse("accounts:login")}?next={verify_url}"'
        )

    def test_success_page_links_to_publish(self):
        token = EmailVerification.objects.issue(create_user())
        response = self.client.get(reverse("accounts:verify_email", args=[token]))
        self.assertContains(response, f'href="{reverse("catalog:listing_create")}"')


class EmailBannerTests(TestCase):
    """驗收條件 6：Email 尚未驗證時，提示驗證後才能發布刊登。"""

    text = "你的 Email 尚未驗證，驗證後才能發布刊登。"

    def test_unverified_user_sees_banner_with_resend_button(self):
        self.client.force_login(create_user())
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, self.text)
        self.assertContains(
            response, f'action="{reverse("accounts:resend_verification")}"'
        )

    def test_verified_user_and_guest_do_not_see_banner(self):
        self.assertNotContains(self.client.get(reverse("catalog:home")), self.text)
        self.client.force_login(create_user(email_verified=True))
        self.assertNotContains(self.client.get(reverse("catalog:home")), self.text)

    def test_verification_pages_hide_banner(self):
        """驗證信已寄出與驗證結果頁不顯示提示列（PO 決定 Q75）。"""
        self.client.force_login(create_user())
        verify_url = reverse("accounts:verify_email", args=["not-a-real-token"])
        for url in [reverse("accounts:verification_sent"), verify_url]:
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), self.text)


class NavigationTests(TestCase):
    url = reverse("catalog:home")

    def test_guest_sees_register_link(self):
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{reverse("accounts:register")}"')

    def test_logged_in_user_sees_nickname(self):
        """登入後導覽列顯示暱稱（PO 決定 Q75）。"""
        self.client.force_login(create_user())
        response = self.client.get(self.url)
        self.assertContains(response, "已登入：")
        self.assertContains(response, 'title="小林的書櫃"')
        self.assertNotContains(response, f'href="{reverse("accounts:register")}"')

    def test_verified_seller_sees_publish_links(self):
        """桌面與手機導覽都提供發布刊登入口。"""
        self.client.force_login(create_user(email_verified=True))
        response = self.client.get(self.url)
        self.assertContains(response, reverse("catalog:listing_create"), count=2)


@override_settings(ROOT_URLCONF="accounts.tests")
class NavigationLinksToOtherStoriesTests(TestCase):
    def test_guest_sees_login_link(self):
        """登入後回到登入前的頁面（PO 決定 Q75）。"""
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, f'href="{reverse("accounts:login")}?next=/"')

    def test_logged_in_user_sees_publish_and_logout(self):
        self.client.force_login(create_user(email_verified=True))
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, f'href="{reverse("catalog:listing_create")}"')
        self.assertContains(response, f'action="{reverse("accounts:logout")}"')


LOGIN_DATA = {"email": "reader@example.com", "password": "turtle-lamp-1984"}


class LoginTests(TestCase):
    """#12 登入。"""

    url = reverse("accounts:login")

    def setUp(self):
        self.user = create_user()

    def login(self, **data):
        return self.client.post(self.url, {**LOGIN_DATA, **data})

    def assert_logged_in_as(self, user):
        self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))

    def assert_not_logged_in(self):
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_login_page_renders(self):
        response = self.client.get(self.url)
        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'autocomplete="current-password"')
        self.assertContains(response, 'aria-label="顯示密碼"', count=1)
        self.assertContains(response, "還沒有帳號？")
        self.assertContains(response, f'href="{reverse("accounts:register")}"')
        # 設計稿 07 登入的欄位旁沒有「必填」。
        self.assertNotContains(response, "必填")

    def test_verified_user_can_log_in(self):
        """驗收條件 1：提交正確的登入憑證，以該帳號的身分登入。"""
        user = create_user(email="seller@example.com", email_verified=True)
        response = self.login(email="seller@example.com")
        self.assertRedirects(response, reverse("catalog:home"))
        self.assert_logged_in_as(user)

    def test_unverified_user_can_log_in(self):
        """驗收條件 1：Email 尚未驗證的帳號也能登入（PO 決定 Q54）。"""
        response = self.login()
        self.assertRedirects(response, reverse("catalog:home"))
        self.assert_logged_in_as(self.user)

    def test_email_is_case_insensitive(self):
        """登入時 Email 不分大小寫（PO 決定 Q70），頭尾的空白也會去掉。"""
        self.login(email="  READER@Example.com ")
        self.assert_logged_in_as(self.user)

    def test_wrong_credentials_are_rejected(self):
        """驗收條件 2：錯誤的登入憑證不能登入。"""
        cases = [
            {"password": "turtle-lamp-1985"},
            {"email": "nobody@example.com"},
            {"email": "not-an-email"},
        ]
        for data in cases:
            with self.subTest(**data):
                response = self.login(**data)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Email 或密碼不正確")
                self.assert_not_logged_in()

    def test_error_keeps_email_but_not_password(self):
        response = self.login(password="turtle-lamp-1985")
        self.assertContains(response, 'value="reader@example.com"')
        self.assertNotContains(response, "turtle-lamp-1985")

    def test_missing_fields_are_rejected(self):
        response = self.client.post(self.url, {"email": "", "password": ""})
        self.assertContains(response, "請填寫 Email")
        self.assertContains(response, "請填寫密碼")
        self.assertNotContains(response, "Email 或密碼不正確")
        self.assert_not_logged_in()

    def test_login_replaces_session_id(self):
        """登入後換一個新的 session id，並刪掉舊的 session。

        別人事先塞給使用者的 session id，在使用者登入後就不能用（session fixation）。
        """
        old_key = self.client.session.session_key
        self.login()
        session = self.client.session
        self.assertNotEqual(session.session_key, old_key)
        self.assertFalse(session.exists(old_key))
        self.assert_logged_in_as(self.user)

    def test_returns_to_previous_page(self):
        """登入後回到登入前的頁面（PO 決定 Q75）。"""
        next_url = reverse("accounts:verification_sent")
        response = self.login(next=next_url)
        self.assertRedirects(response, next_url)

    def test_previous_page_is_kept_in_form(self):
        next_url = reverse("accounts:verify_email", args=["not-a-real-token"])
        response = self.client.get(self.url, {"next": next_url})
        self.assertContains(
            response, f'<input type="hidden" name="next" value="{next_url}">', html=True
        )

    def test_goes_home_when_previous_page_is_unsafe(self):
        response = self.login(next="https://evil.example.com/")
        self.assertRedirects(response, reverse("catalog:home"))

    def test_https_page_goes_home_when_previous_page_is_http(self):
        """在 HTTPS 頁面登入時，next 是同站的 http:// 網址就回首頁，不會改走 HTTP。"""
        sent_path = reverse("accounts:verification_sent")
        response = self.client.post(
            self.url,
            {**LOGIN_DATA, "next": f"http://testserver{sent_path}"},
            secure=True,
        )
        self.assertRedirects(response, reverse("catalog:home"))
        # 同站的 https:// 網址照常採用，可見擋下的原因是 http://，不是網址本身。
        self.client.logout()
        response = self.client.post(
            self.url,
            {**LOGIN_DATA, "next": f"https://testserver{sent_path}"},
            secure=True,
        )
        self.assertRedirects(response, f"https://testserver{sent_path}")

    def test_logged_in_user_is_redirected(self):
        """已經登入的人打開登入頁時直接轉走（PO 決定 Q80）。

        轉到登入前的頁面，沒有就回首頁。
        """
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(self.url), reverse("catalog:home"))
        next_url = reverse("accounts:verification_sent")
        response = self.client.get(self.url, {"next": next_url})
        self.assertRedirects(response, next_url)

    def test_next_to_login_page_goes_home(self):
        """next 是登入頁本身時改回首頁，已登入的人不會一直轉回登入頁。"""
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"next": self.url})
        self.assertRedirects(response, reverse("catalog:home"))

    def test_logged_in_user_goes_home_when_previous_page_is_unsafe(self):
        """已經登入的人打開登入頁時，next 指向外站就回首頁，不會被轉到外站。"""
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"next": "https://evil.example.com/"})
        self.assertRedirects(response, reverse("catalog:home"))

    def test_logged_in_user_sees_nickname(self):
        """登入後導覽列顯示暱稱（PO 決定 Q75）。"""
        response = self.client.post(self.url, LOGIN_DATA, follow=True)
        self.assertContains(response, 'title="小林的書櫃"')
        self.assertContains(response, f'action="{reverse("accounts:logout")}"')


class LogoutTests(TestCase):
    """#12 登出。"""

    url = reverse("accounts:logout")

    def setUp(self):
        create_user()
        self.client.post(reverse("accounts:login"), LOGIN_DATA)

    def test_logout_ends_login(self):
        """驗收條件 3：結束這次登入，後續操作依訪客權限處理。"""
        response = self.client.post(self.url)

        self.assertRedirects(response, reverse("catalog:home"))
        self.assertNotIn(SESSION_KEY, self.client.session)
        sent_url = reverse("accounts:verification_sent")
        self.assertRedirects(
            self.client.get(sent_url),
            f"{settings.LOGIN_URL}?next={sent_url}",
            fetch_redirect_response=False,
        )
        response = self.client.get(reverse("catalog:home"))
        self.assertNotContains(response, "已登入：")
        self.assertContains(response, f'href="{reverse("accounts:register")}"')

    def test_logout_goes_home_without_message(self):
        """登出後回首頁，不顯示提示（PO 決定 Q80）。"""
        response = self.client.post(self.url, follow=True)
        self.assertEqual(response.redirect_chain, [(reverse("catalog:home"), 302)])
        self.assertNotContains(response, "已登出")

    def test_logout_ignores_next(self):
        """登出後一律回首頁，表單或網址帶了 next 也一樣（PO 決定 Q80）。"""
        register_url = reverse("accounts:register")
        cases = {
            "表單": (self.url, {"next": register_url}),
            "網址": (f"{self.url}?next={register_url}", {}),
        }
        for where, (url, data) in cases.items():
            with self.subTest(where):
                self.client.force_login(User.objects.get())
                response = self.client.post(url, data)
                self.assertRedirects(response, reverse("catalog:home"))
                self.assertNotIn(SESSION_KEY, self.client.session)

    def test_logout_requires_post(self):
        """登出只接受 POST，避免別的網站用連結或圖片讓使用者登出。"""
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertIn(SESSION_KEY, self.client.session)

    def test_logout_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(User.objects.get())
        self.assertEqual(client.post(self.url).status_code, 403)
        self.assertIn(SESSION_KEY, client.session)


class UnverifiedUserTests(TestCase):
    """驗收條件 4：已登入但 Email 尚未驗證時，可查看刊登、完成驗證或重寄，仍可登出。

    發布刊登須先驗證由 #15 的發布刊登頁實作。
    """

    def setUp(self):
        self.user = create_user()
        self.client.post(reverse("accounts:login"), LOGIN_DATA)

    def test_can_view_home(self):
        response = self.client.get(reverse("catalog:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "你的 Email 尚未驗證，驗證後才能發布刊登。")

    def test_can_resend_and_verify(self):
        self.client.post(reverse("accounts:resend_verification"))
        token = extract_token(mail.outbox[0])
        response = self.client.get(reverse("accounts:verify_email", args=[token]))
        self.assertContains(response, "Email 驗證完成")
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_verified)

    def test_can_log_out(self):
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("catalog:home"))
        self.assertNotIn(SESSION_KEY, self.client.session)


class NavigationLoginLogoutTests(TestCase):
    url = reverse("catalog:home")

    def test_guest_sees_login_link(self):
        """登入後回到登入前的頁面（PO 決定 Q75），連結帶著目前的頁面。"""
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{reverse("accounts:login")}?next=/"')
        self.assertNotContains(response, f'action="{reverse("accounts:logout")}"')

    def test_logged_in_user_sees_logout_button(self):
        """桌面版導覽列和手機版選單都有登出，都用 POST 送出。"""
        self.client.force_login(create_user())
        response = self.client.get(self.url)
        logout_form = f'<form method="post" action="{reverse("accounts:logout")}">'
        self.assertContains(response, logout_form, count=2)
        self.assertNotContains(response, f'href="{reverse("accounts:login")}')


class AuthPageNavigationTests(TestCase):
    """註冊和登入頁的導覽列只放站名（設計稿 04、07）。

    不放「登入」「註冊」與漢堡選單，頁面下方已經有切換到登入或註冊的連結。
    """

    def test_register_page_shows_site_name_only(self):
        response = self.client.get(reverse("accounts:register"))
        self.assertContains(response, f'href="{reverse("catalog:home")}"')
        self.assertNotContains(response, "data-collapse-toggle")
        self.assertNotContains(response, 'id="navbar-menu"')
        # 只剩頁面下方「已經有帳號？登入」這個連結。
        self.assertContains(response, f'href="{reverse("accounts:login")}"', count=1)
        self.assertNotContains(response, f"{reverse('accounts:login')}?next=")

    def test_login_page_shows_site_name_only(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, f'href="{reverse("catalog:home")}"')
        self.assertNotContains(response, "data-collapse-toggle")
        self.assertNotContains(response, 'id="navbar-menu"')
        # 只剩頁面下方「還沒有帳號？註冊」這個連結。
        self.assertContains(response, f'href="{reverse("accounts:register")}"', count=1)

    def test_other_pages_keep_full_navigation(self):
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, "data-collapse-toggle")
        self.assertContains(response, f'href="{reverse("accounts:register")}"')
