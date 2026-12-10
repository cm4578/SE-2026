from django.test import TestCase
from django.urls import reverse

from .forms import PHONE_ERROR
from .models import RecipientInfo, User

PROFILE = reverse("accounts:profile")
VALID = {
    "nickname": "阿哲",
    "recipient_name": "王小哲",
    "phone": "0912345678",
    "pickup_store": "台科大門市",
    "address": "台北市大安區範例路 12 號 3 樓",
}


class ProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            "buyer@example.test", nickname="原本的暱稱", email_verified=True
        )

    def setUp(self):
        self.client.force_login(self.user)

    def post(self, **changes):
        return self.client.post(PROFILE, {**VALID, **changes})

    def recipient(self):
        return RecipientInfo.objects.filter(user=self.user).first()

    def test_login_required(self):
        self.client.logout()

        response = self.client.get(PROFILE)

        self.assertRedirects(response, f"{reverse('accounts:login')}?next={PROFILE}")

    def test_shows_email_read_only_and_empty_recipient_info(self):
        response = self.client.get(PROFILE)

        html = response.content.decode()
        self.assertContains(response, "<h1", count=1)
        self.assertInHTML(
            '<h2 id="account-title" class="text-xl font-bold text-heading">帳號</h2>',
            html,
        )
        self.assertRegex(
            html, r'<input id="email"[^>]*value="buyer@example.test"[^>]*readonly'
        )
        self.assertContains(response, "Email 目前不能修改")
        self.assertContains(response, 'value="原本的暱稱"')
        self.assertContains(response, "1–20 個字")
        self.assertContains(
            response, "選填。下單時會帶入所選物流方式需要的欄位，也可以在下單時改。"
        )
        for name in ("recipient_name", "phone", "pickup_store", "address"):
            with self.subTest(name=name):
                self.assertRegex(html, rf'name="{name}" value=""')
        self.assertContains(response, "儲存個人檔案")

    def test_shows_saved_recipient_info(self):
        fields = {key: value for key, value in VALID.items() if key != "nickname"}
        RecipientInfo.objects.create(user=self.user, **fields)

        response = self.client.get(PROFILE)

        for value in (
            "王小哲",
            "0912345678",
            "台科大門市",
            "台北市大安區範例路 12 號 3 樓",
        ):
            with self.subTest(value=value):
                self.assertContains(response, f'value="{value}"')

    def test_save_stays_on_page_with_toast_once(self):
        response = self.post(nickname="  新暱稱  ")

        self.assertRedirects(response, PROFILE, fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, "新暱稱")
        info = self.recipient()
        self.assertEqual(
            (info.recipient_name, info.phone, info.pickup_store, info.address),
            ("王小哲", "0912345678", "台科大門市", "台北市大安區範例路 12 號 3 樓"),
        )
        response = self.client.get(PROFILE)
        self.assertContains(response, "已儲存個人檔案", count=1)
        self.assertContains(response, "js/toast.js")
        response = self.client.get(PROFILE)
        self.assertNotContains(response, "已儲存個人檔案")

    def test_save_again_updates_same_record(self):
        self.post()
        self.post(address="新地址")

        self.assertEqual(RecipientInfo.objects.filter(user=self.user).count(), 1)
        self.assertEqual(self.recipient().address, "新地址")

    def test_recipient_info_is_optional(self):
        response = self.post(recipient_name="", phone="", pickup_store="", address="")

        self.assertRedirects(response, PROFILE)
        info = self.recipient()
        self.assertEqual(
            (info.recipient_name, info.phone, info.pickup_store, info.address),
            ("", "", "", ""),
        )

    def test_blank_name_and_address_count_as_empty(self):
        self.post(recipient_name="   ", address="  ", pickup_store="  ")

        info = self.recipient()
        self.assertEqual(
            (info.recipient_name, info.address, info.pickup_store), ("", "", "")
        )

    def test_name_and_address_are_trimmed_free_text(self):
        self.post(recipient_name="  Anne-Marie 王  ", address="  台北市 大安區  ")

        info = self.recipient()
        self.assertEqual(info.recipient_name, "Anne-Marie 王")
        self.assertEqual(info.address, "台北市 大安區")

    def test_nickname_rules(self):
        for nickname, error in (
            ("", "請填寫暱稱"),
            ("   ", "請填寫暱稱"),
            ("字" * 21, None),
        ):
            with self.subTest(nickname=nickname):
                response = self.post(nickname=nickname)

                self.assertEqual(response.status_code, 200)
                self.assertIn("nickname", response.context["form"].errors)
                if error:
                    self.assertContains(response, error)
        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, "原本的暱稱")
        self.assertIsNone(self.recipient())

    def test_nickname_twenty_characters_and_duplicate_allowed(self):
        User.objects.create_user("other@example.test", nickname="字" * 20)

        response = self.post(nickname="字" * 20)

        self.assertRedirects(response, PROFILE)

    def test_phone_must_be_ten_digits_starting_with_09(self):
        for phone in (
            "0912-345-678",
            "0912 345 678",
            "0812345678",
            "091234567",
            "09123456789",
            " 0912345678",
        ):
            with self.subTest(phone=phone):
                response = self.post(phone=phone)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.context["form"].errors["phone"], [PHONE_ERROR]
                )
                self.assertContains(response, PHONE_ERROR)
                self.assertContains(response, f'value="{phone}"')
        self.assertIsNone(self.recipient())

    def test_length_limits(self):
        for field, limit in (
            ("recipient_name", 50),
            ("pickup_store", 50),
            ("address", 200),
        ):
            with self.subTest(field=field):
                response = self.post(**{field: "字" * (limit + 1)})
                self.assertIn(field, response.context["form"].errors)

                response = self.post(**{field: "字" * limit})
                self.assertRedirects(response, PROFILE)

    def test_invalid_form_saves_nothing(self):
        self.post(nickname="新暱稱", phone="12345")

        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, "原本的暱稱")
        self.assertIsNone(self.recipient())

    def test_email_cannot_be_changed(self):
        self.post(email="changed@example.test")

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "buyer@example.test")

    def test_field_errors_follow_design(self):
        response = self.post(nickname="", phone="0912-345-678")

        html = response.content.decode()
        for name in ("nickname", "phone"):
            with self.subTest(name=name):
                self.assertRegex(
                    html,
                    rf'id="{name}"[^>]*aria-invalid="true"[^>]*'
                    rf'aria-describedby="{name}-error {name}-hint"',
                )
        # 錯誤摘要（PO 在 PR #74 決定），每項連到對應的欄位。
        self.assertContains(response, "有 2 個地方需要修正，請確認下列欄位後再儲存。")
        self.assertRegex(html, r'<a href="#nickname"[^>]*>請填寫暱稱</a>')
        self.assertRegex(html, rf'<a href="#phone"[^>]*>{PHONE_ERROR}</a>')

    def test_no_error_summary_without_errors(self):
        response = self.client.get(PROFILE)

        self.assertNotContains(response, "個地方需要修正")


class UnverifiedProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("new@example.test", nickname="新來的")

    def setUp(self):
        self.client.force_login(self.user)

    def test_shows_notice_and_account_without_form(self):
        response = self.client.get(PROFILE)

        self.assertContains(response, "驗證 Email 後才能編輯個人檔案。")
        self.assertContains(response, reverse("accounts:resend_verification"))
        html = response.content.decode()
        self.assertRegex(html, r">\s*new@example.test\s*</dd>")
        self.assertRegex(html, r">\s*新來的\s*</dd>")
        self.assertNotContains(response, "儲存個人檔案")
        # 不顯示導覽列下的「Email 尚未驗證」提示列（Q97）。
        self.assertNotContains(response, "你的 Email 尚未驗證")

    def test_post_does_not_save(self):
        response = self.client.post(PROFILE, VALID)

        self.assertContains(response, "驗證 Email 後才能編輯個人檔案。")
        self.user.refresh_from_db()
        self.assertEqual(self.user.nickname, "新來的")
        self.assertFalse(RecipientInfo.objects.exists())

    def test_long_email_wraps_on_mobile(self):
        """長 Email 不能撐開手機版的版面（PR #74 審查）。"""
        html = self.client.get(PROFILE).content.decode()

        self.assertIn("grid-cols-[96px_minmax(0,1fr)]", html)
        self.assertRegex(
            html, r'<dd class="[^"]*wrap-anywhere[^"]*">\s*new@example.test\s*</dd>'
        )


class ProfileNavTests(TestCase):
    def test_nickname_menu_links_to_profile(self):
        user = User.objects.create_user("buyer@example.test", nickname="小林的書櫃")
        self.client.force_login(user)

        html = self.client.get(reverse("catalog:home")).content.decode()

        self.assertRegex(
            html, r'<button id="user-menu-button"[^>]*data-dropdown-toggle="user-menu"'
        )
        self.assertIn('title="小林的書櫃">小林的書櫃</span>', html)
        # 桌面版的暱稱選單與手機版的選單各一個「個人檔案」。
        self.assertEqual(html.count(f'href="{PROFILE}"'), 2)
        self.assertEqual(html.count(">個人檔案</a>"), 2)
