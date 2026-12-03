from io import BytesIO
from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from catalog.models import Book, Category, Listing


def photo(fmt="PNG", size=None):
    stream = BytesIO()
    Image.new("RGB", (4, 3)).save(stream, fmt)
    data = stream.getvalue()
    return SimpleUploadedFile("private.png", data.ljust(size or len(data), b" "))


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
class PublishTests(TestCase):
    def setUp(self):
        self.url = reverse("catalog:listing_create")
        self.user = get_user_model().objects.create_user(
            "seller@example.test", email_verified=True
        )
        self.client.force_login(self.user)

    def publish(self, **changes):
        data = dict(
            publish_id=str(uuid4()),
            title="書名",
            category=Category.objects.first().pk,
            condition="5",
            price="50",
            shipping=["pickup"],
            payment=["bank"],
            photos=[photo()],
        )
        return self.client.post(self.url, data | changes)

    def test_guest_needs_login(self):
        self.client.logout()
        self.assertRedirects(
            self.client.get(self.url), reverse("accounts:login") + "?next=" + self.url
        )

    def test_unverified_cannot_publish(self):
        self.user.email_verified = False
        self.user.save()
        for response in [self.client.get(self.url), self.publish()]:
            self.assertContains(response, "驗證 Email 後才能發布刊登")
            self.assertNotContains(response, 'name="title"')
        self.assertFalse(Listing.objects.exists())

    def test_publish_one_copy(self):
        response = self.publish()
        listing = Listing.objects.get()
        self.assertRedirects(
            response, reverse("catalog:listing_detail", args=[listing.pk])
        )
        self.assertEqual(
            (listing.seller, listing.status, listing.condition),
            (self.user, "上架中", "5"),
        )
        self.assertEqual(listing.book.title, "書名")
        self.assertNotIn("private", listing.photos.get().image.name)

    def test_required_fields_and_choices(self):
        for key in ("title", "category", "condition", "shipping", "payment", "photos"):
            with self.subTest(key=key):
                self.assertIn(key, self.publish(**{key: []}).context["form"].errors)
        for key in ("category", "condition", "shipping", "payment"):
            self.assertIn(key, self.publish(**{key: "999"}).context["form"].errors)
        self.assertFalse(Listing.objects.exists())

    def test_photo_boundaries_and_contents(self):
        limit = 5 * 1024 * 1024
        files = [
            photo("JPEG", limit - 1),
            photo("WEBP", limit),
            photo(),
            photo(),
            photo(),
        ]
        self.assertEqual(self.publish(photos=files).status_code, 302)
        self.assertEqual(Listing.objects.get().photos.count(), 5)
        self.assertIn(
            "photos",
            self.publish(photos=[photo() for _ in range(6)]).context["form"].errors,
        )
        for bad in (
            photo(size=limit + 1),
            photo("GIF"),
            SimpleUploadedFile("fake.jpg", b"bad"),
        ):
            self.assertContains(self.publish(photos=[photo(), bad]), "第 2 張")

    def test_current_categories(self):
        self.assertEqual(
            list(Category.objects.order_by("pk").values_list("name", flat=True)),
            (
                "教科書與參考書 考試與語言學習 文學與小說 漫畫與輕小說 "
                "童書 商管與科技 人文與生活 其他"
            ).split(),
        )
        category = Category.objects.first()
        category.name = "新名稱"
        category.save()
        self.assertContains(self.client.get(self.url), "新名稱")

    def test_exact_isbn_across_sellers(self):
        self.publish(isbn="0-8044 2957-X")
        other = get_user_model().objects.create_user(
            "other@example.test", email_verified=True
        )
        self.client.force_login(other)
        self.publish(isbn="080442957X", title="不同輸入")
        self.publish(isbn="9780804429573")
        book = Book.objects.get(isbn="080442957X")
        self.assertEqual(book.title, "書名")
        self.assertEqual(
            set(book.listing_set.values_list("seller_id", flat=True)),
            {other.pk, self.user.pk},
        )
        self.assertEqual(Book.objects.count(), 2)
        for value in ["123", "0X0442957X", "0804429571", "9780804429574"]:
            self.assertIn("isbn", self.publish(isbn=value).context["form"].errors)

    def test_no_isbn_keeps_same_title(self):
        self.publish()
        self.publish()
        self.assertEqual(Book.objects.count(), 2)

    def test_payment_shipping_combinations(self):
        for shipping in [["pickup"], ["delivery"], ["pickup", "delivery"]]:
            for payment in [["bank"], ["electronic"], ["bank", "electronic"]]:
                self.assertEqual(
                    self.publish(payment=payment, shipping=shipping).status_code, 302
                )
                listing = Listing.objects.latest("pk")
                self.assertEqual(
                    (listing.payment, listing.shipping), (payment, shipping)
                )

    def test_price_boundaries(self):
        maximum = 9223372036854775807
        for price in ["", "49", "50.1", "50.0", "５０", " 50", "+50"]:
            with self.subTest(price=price):
                self.assertIn("price", self.publish(price=price).context["form"].errors)
        for price in [str(maximum + 1), "9" * 5000]:
            with self.subTest(digits=len(price)):
                response = self.publish(price=price)
                self.assertIn("售價過高", response.context["form"].errors["price"][0])
        self.assertFalse(Listing.objects.exists())
        for price, expected in [("50", 50), ("000050", 50), (str(maximum), maximum)]:
            with self.subTest(price=price):
                self.assertEqual(self.publish(price=price).status_code, 302)
                stored = Listing.objects.latest("pk").price
                self.assertIs(type(stored), int)
                self.assertEqual(stored, expected)

    def test_cover_and_manual_fields(self):
        for key, limit in [
            ("title", 100),
            ("author", 100),
            ("publisher", 50),
            ("edition", 20),
            ("notes", 200),
        ]:
            self.assertIn(
                key, self.publish(**{key: "字" * (limit + 1)}).context["form"].errors
            )
        self.assertIn("cover", self.publish(cover=photo("GIF")).context["form"].errors)
        self.publish(
            cover=photo("JPEG"),
            author="作者",
            publisher="出版社",
            edition="初版",
            notes="輕微泛黃",
        )
        listing = Listing.objects.get()
        self.assertEqual(listing.notes, "輕微泛黃")
        self.assertEqual(
            (listing.book.author, listing.book.publisher, listing.book.edition),
            ("作者", "出版社", "初版"),
        )
        self.assertTrue(listing.book.cover.name.endswith(".jpg"))
        self.assertNotIn("private", listing.book.cover.name)

    def test_public_confirmation_and_csrf(self):
        from django.test import Client

        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.user)
        self.assertEqual(protected.post(self.url, {}).status_code, 403)
        response = self.publish()
        self.assertContains(self.client.get(response.url), "已發布刊登")
        other = get_user_model().objects.create_user(
            "reader@example.test", email_verified=True
        )
        self.client.force_login(other)
        self.assertContains(self.client.get(response.url), "書名")

    def test_isbn_hint_uses_existing_title(self):
        self.publish(isbn="080442957X")
        url = reverse("catalog:isbn_match")
        self.assertEqual(
            self.client.get(url, {"isbn": "0-8044-2957-X"}).json()["title"], "書名"
        )
        self.assertIsNone(self.client.get(url, {"isbn": "invalid"}).json()["title"])

    def test_other_sellers_detail_preserves_publish_and_retry_notices(self):
        other = get_user_model().objects.create_user(
            "other@example.test", email_verified=True
        )
        self.client.force_login(other)
        other_url = self.publish().url
        self.client.get(other_url)
        self.client.force_login(self.user)
        token = str(uuid4())
        for notice in ("已發布刊登", "這份表單已經發布過"):
            with self.subTest(notice=notice):
                own_url = self.publish(publish_id=token).url
                self.assertNotContains(self.client.get(other_url), notice)
                self.assertContains(self.client.get(own_url), notice, count=1)
                self.assertNotContains(self.client.get(own_url), notice)

    def test_own_detail_preserves_other_listing_and_form_messages(self):
        first = self.publish().url
        second = self.publish().url
        expired = self.client.post(self.url, {})
        self.assertContains(self.client.get(second), "已發布刊登", count=1)
        self.assertContains(self.client.get(first), "已發布刊登", count=1)
        self.assertNotContains(self.client.get(first), "已發布刊登")
        form = self.client.get(expired.url)
        self.assertContains(form, "表單已失效")
        (message,) = form.context["messages"]
        self.assertEqual(message.level_tag, "error")
        self.assertEqual(message.extra_tags, "expired-publish-form")
        self.assertNotContains(self.client.get(expired.url), "表單已失效")

    def test_retry_returns_original_listing(self):
        token = str(uuid4())
        first = self.publish(publish_id=token)
        self.assertEqual(self.publish(publish_id=token).url, first.url)
        repeated = self.client.post(
            self.url, {"publish_id": token}, HTTP_ACCEPT="application/json"
        )
        self.assertEqual(repeated.json(), {"url": first.url, "published": True})
        confirmation = self.client.get(first.url)
        self.assertContains(confirmation, "這份表單已經發布過")
        self.assertNotContains(confirmation, "已發布刊登")
        self.assertEqual((Listing.objects.count(), Book.objects.count()), (1, 1))
        self.assertEqual(Listing.objects.get().photos.count(), 1)

    def test_new_forms_can_publish_separate_copies(self):
        tokens = []
        for _ in range(2):
            page = self.client.get(self.url)
            self.assertContains(page, 'type="hidden" name="publish_id"')
            token = str(UUID(str(page.context["form"]["publish_id"].value())))
            self.assertContains(self.publish(price="49", publish_id=token), token)
            self.assertEqual(self.publish(publish_id=token).status_code, 302)
            tokens.append(token)
        self.assertNotEqual(*tokens)
        self.assertEqual(Listing.objects.count(), 2)

    def test_publish_id_is_scoped_to_seller(self):
        token = str(uuid4())
        first = self.publish(publish_id=token)
        other = get_user_model().objects.create_user(
            "other@example.test", email_verified=True
        )
        self.client.force_login(other)
        second = self.publish(publish_id=token)
        self.assertNotEqual(first.url, second.url)
        self.assertContains(self.client.get(first.url), "書名")
        self.assertEqual(self.publish(publish_id=token).url, second.url)

    def test_trade_choices_use_option_order_without_duplicates(self):
        self.publish(
            shipping=["delivery", "pickup", "delivery"],
            payment=["electronic", "bank", "bank"],
        )
        listing = Listing.objects.get()
        self.assertEqual(listing.shipping, ["pickup", "delivery"])
        self.assertEqual(listing.payment, ["bank", "electronic"])

    def test_error_summary_has_chinese_labels(self):
        response = self.publish(title="", price="49")
        self.assertContains(response, "書名：請填寫書名")
        self.assertContains(response, "售價：售價最低 50 元")

    def test_conditions_pair_name_and_description(self):
        response = self.client.get(self.url)
        from django.utils.html import strip_tags

        text = " ".join(strip_tags(response.content.decode()).split())
        self.assertIn("幾乎全新 翻閱過但看不出明顯使用痕跡", text)

    def test_partial_write_cleanup_continues_after_delete_error(self):
        saved = []
        attempted = []
        write = default_storage.save
        delete = default_storage.delete

        def fail_write(name, content, **kwargs):
            saved.append(write(name, content, **kwargs))
            if len(saved) == 3:
                raise OSError("寫入失敗")
            return saved[-1]

        def fail_first_delete(name):
            attempted.append(name)
            if len(attempted) == 1:
                raise OSError("刪除失敗")
            delete(name)

        with (
            self.assertLogs("catalog.views", level="ERROR"),
            patch.object(default_storage, "save", side_effect=fail_write),
            patch.object(default_storage, "delete", side_effect=fail_first_delete),
        ):
            with self.assertRaisesMessage(OSError, "寫入失敗"):
                self.publish(cover=photo(), photos=[photo(), photo()])
        self.assertCountEqual(saved, attempted)
        self.assertFalse(Listing.objects.exists())
        self.assertFalse(Book.objects.exists())

    def test_used_form_with_another_title_shows_previous_listing(self):
        token = str(uuid4())
        first = self.publish(publish_id=token, title="甲書")
        self.assertContains(self.client.get(first.url), "已發布刊登")
        second = self.publish(publish_id=token, title="乙書")
        self.assertEqual(second.url, first.url)
        page = self.client.get(second.url)
        self.assertContains(page, "甲書")
        self.assertContains(page, "這份表單已經發布過")
        self.assertContains(page, "發布另一本")
        self.assertNotContains(page, "已發布刊登")
        self.assertEqual(Listing.objects.count(), 1)
        self.assertFalse(Book.objects.filter(title="乙書").exists())

    def test_publish_form_is_not_cached(self):
        self.assertIn(
            "no-store", self.client.get(self.url).headers.get("Cache-Control", "")
        )

    def test_invalid_publish_id_opens_fresh_form(self):
        for token in ("", "無效"):
            for ajax in (False, True):
                with self.subTest(token=token, ajax=ajax):
                    response = self.client.post(
                        self.url,
                        {"publish_id": token},
                        HTTP_ACCEPT="application/json" if ajax else "text/html",
                    )
                    if ajax:
                        self.assertIs(response.json()["published"], False)
                    target = response.json()["url"] if ajax else response.url
                    self.assertEqual(target, self.url)
                    page = self.client.get(target)
                    self.assertContains(page, "表單已失效")
                    self.assertNotContains(page, "發布識別碼")
                    self.assertTrue(
                        UUID(str(page.context["form"]["publish_id"].value()))
                    )
        self.assertFalse(Listing.objects.exists())
