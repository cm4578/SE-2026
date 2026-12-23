import zlib
from io import BytesIO
from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageCms, PngImagePlugin

from catalog.forms import PublishForm, validate_image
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

    def test_suspended_seller_cannot_publish(self):
        self.user.is_suspended = True
        self.user.save()
        for response in (self.client.get(self.url), self.publish()):
            self.assertNotContains(response, 'name="title"')
            self.assertNotContains(response, "重寄驗證信")
        self.assertFalse(Listing.objects.exists())

    def test_unverified_cannot_publish(self):
        self.user.email_verified = False
        self.user.save()
        for response in [self.client.get(self.url), self.publish()]:
            self.assertContains(response, "驗證 Email 後才能發布刊登")
            self.assertNotContains(response, 'name="title"')
        self.assertFalse(Listing.objects.exists())

    def test_deletion_requested_while_validating_publish_form(self):
        validate = PublishForm.is_valid

        def request_then_validate(form):
            self.client.post(reverse("accounts:request_deletion"))
            return validate(form)

        with patch.object(PublishForm, "is_valid", request_then_validate):
            response = self.publish()
        self.assertFalse(Listing.objects.exists())
        self.assertFalse(Book.objects.exists())
        for page in (response, self.client.get(self.url), self.publish()):
            self.assertContains(page, "申請刪除帳號期間不能發布刊登")
            self.assertNotContains(page, 'name="title"')
        self.user.refresh_from_db()
        self.client.post(
            reverse("accounts:withdraw_deletion", args=[self.user.deletion_request_id])
        )
        self.assertEqual(self.publish().status_code, 302)
        self.assertEqual(Listing.objects.get().seller, self.user)

    def test_seller_eligibility_comes_from_accounts(self):
        # 帳號的 Email 已驗證，但帳號模組判斷不能賣書時，仍然不能發布。
        isbn_url = reverse("catalog:isbn_match")
        with patch.object(get_user_model(), "can_sell", return_value=False):
            for response in [self.client.get(self.url), self.publish()]:
                self.assertTemplateUsed(response, "catalog/unverified.html")
                self.assertNotContains(response, 'name="title"')
            response = self.client.get(isbn_url, {"isbn": "080442957X"})
            self.assertEqual(response.status_code, 403)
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

    def test_photo_metadata_is_removed(self):
        def tagged_photo(fmt):
            """帶 GPS、拍攝方向、XMP、註解與色彩描述檔的照片。"""
            exif = Image.Exif()
            exif[0x0112] = 6
            exif[0x8825] = {
                1: "N",
                2: (25.0, 1.0, 34.56),
                3: "E",
                4: (121.0, 32.0, 10.0),
            }
            icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
            options = {
                "exif": exif.tobytes(),
                "icc_profile": icc,
                "xmp": b"<x:xmpmeta/>",
            }
            if fmt == "JPEG":
                options["comment"] = "拍攝地點"
            elif fmt == "MPO":
                options = {"exif": exif.tobytes(), "save_all": True}
                options["append_images"] = [Image.new("RGB", (4, 3))]
            elif fmt == "PNG":
                options["pnginfo"] = PngImagePlugin.PngInfo()
                options["pnginfo"].add_text("Comment", "拍攝地點")
            stream = BytesIO()
            Image.new("RGB", (4, 3)).save(stream, fmt, **options)
            return SimpleUploadedFile("private.jpg", stream.getvalue())

        for fmt in ("JPEG", "MPO", "PNG", "WEBP"):
            with self.subTest(fmt=fmt):
                response = self.publish(cover=tagged_photo(fmt), photos=[photo()])
                self.assertEqual(response.status_code, 302)
                with Listing.objects.latest("pk").book.cover.open("rb") as file:
                    data = file.read()
                with Image.open(BytesIO(data)) as stored:
                    self.assertEqual(stored.format, "JPEG" if fmt == "MPO" else fmt)
                    self.assertEqual(getattr(stored, "n_frames", 1), 1)
                    # 只留拍攝方向，直拍照片才不會橫躺。
                    self.assertEqual(dict(stored.getexif()), {0x0112: 6})
                    self.assertFalse({"xmp", "comment", "Comment"} & set(stored.info))
                    if fmt != "MPO":
                        self.assertIn("icc_profile", stored.info)

    def test_jfif_thumbnail_is_removed(self):
        """移除 JFIF 內嵌縮圖，保留原本的密度與主圖。"""
        original = photo("JPEG").read()
        self.assertEqual(original[2:6], b"\xff\xe0\x00\x10")
        # 1×1 的 RGB 縮圖佔 3 位元組，APP0 長度隨之增加。
        tagged = (
            original[:4]
            + b"\x00\x13"
            + original[6:18]
            + b"\x01\x01\x10\x20\x30"
            + original[20:]
        )
        cleaned = validate_image(SimpleUploadedFile("thumbnail.jpg", tagged))
        self.assertEqual(cleaned.read(), original)

    def test_jpeg_padding_before_restart_marker(self):
        """RST 前有 FF 填充仍可發布，儲存後能完整解碼。"""
        stream = BytesIO()
        Image.new("RGB", (64, 32)).save(stream, "JPEG", restart_marker_blocks=1)
        original = stream.getvalue()
        offset = original.index(b"\xff\xd0")
        padded = original[:offset] + b"\xff" * 256 + original[offset:]
        cleaned = validate_image(SimpleUploadedFile("restart.jpg", padded))
        with Image.open(cleaned) as stored, Image.open(BytesIO(original)) as expected:
            stored.load()
            self.assertEqual(stored.tobytes(), expected.tobytes())

    def test_png_orientation_after_image_data(self):
        """IDAT 後的 EXIF 只保留拍攝方向，移到第一個 IDAT 前。"""
        exif = Image.Exif()
        exif[0x0112] = 6
        exif[0x0110] = "相機"
        stream = BytesIO()
        Image.new("RGB", (4, 3)).save(stream, "PNG", exif=exif)
        data = stream.getvalue()
        start = data.index(b"eXIf") - 4
        end = start + 12 + int.from_bytes(data[start : start + 4], "big")
        iend = data.index(b"IEND") - 4
        late = data[:start] + data[end:iend] + data[start:end] + data[iend:]
        cleaned = validate_image(SimpleUploadedFile("late.png", late)).read()
        self.assertLess(cleaned.index(b"eXIf"), cleaned.index(b"IDAT"))
        with Image.open(BytesIO(cleaned)) as stored:
            stored.load()
            self.assertEqual(dict(stored.getexif()), {0x0112: 6})

    def test_png_keeps_first_readable_orientation(self):
        """包含多個 eXIf 時，採用第一個有效方向；方向 1 代表正向。"""
        data = photo().read()
        iend = data.index(b"IEND") - 4
        for directions, expected in (((None, 1, 8), 1), ((None, 6, 8, None), 6)):
            with self.subTest(directions=directions):
                chunks = []
                for orientation in directions:
                    exif = Image.Exif()
                    if orientation is not None:
                        exif[0x0112] = orientation
                    body = b"eXIf" + exif.tobytes()[6:]
                    chunks.append(
                        (len(body) - 4).to_bytes(4, "big")
                        + body
                        + zlib.crc32(body).to_bytes(4, "big")
                    )
                tagged = data[:iend] + b"".join(chunks) + data[iend:]
                cleaned = validate_image(SimpleUploadedFile("multiple.png", tagged))
                with Image.open(cleaned) as stored:
                    stored.load()
                    self.assertEqual(stored.getexif().get(0x0112, 1), expected)

    def test_oversized_or_broken_images_are_rejected(self):
        small = photo().read()
        big = bytearray(small)
        big[16:24] = (5001).to_bytes(4, "big") + (5000).to_bytes(4, "big")
        big[29:33] = zlib.crc32(big[12:29]).to_bytes(4, "big")
        idat = small.index(b"IDAT") - 4
        no_idat = (
            small[:idat] + small[idat + 12 + int.from_bytes(small[idat : idat + 4]) :]
        )
        for data, message in [
            (bytes(big), "尺寸超過 2,500 萬像素"),
            (no_idat, "請更換為可讀取的 JPEG、PNG 或 WebP 圖片"),
        ]:
            with self.subTest(message=message):
                bad = SimpleUploadedFile("bad.png", data)
                response = self.publish(photos=[photo(), bad])
                self.assertContains(response, "第 2 張：" + message)
        self.assertFalse(Listing.objects.exists())

    def test_notes_count_line_breaks_once(self):
        # 瀏覽器顯示 200 字，送出時換行變成 CRLF，共 202 個字元。
        notes = "\r\n".join(["字" * 66] * 3)
        self.assertEqual(self.publish(notes=notes).status_code, 302)
        self.assertEqual(Listing.objects.get().notes, notes.replace("\r\n", "\n"))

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

    def test_publish_existing_isbn_without_book_fields(self):
        self.publish(isbn="080442957X", author="原作者", cover=photo())
        original = Book.objects.get()
        response = self.publish(isbn="0-8044 2957-X", title="", category="")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Listing.objects.latest("pk").book, original)
        self.assertEqual(original.listing_set.count(), 2)
        self.assertEqual(Book.objects.count(), 1)

    def test_publish_error_summary_follows_book_field_order(self):
        response = self.publish(title="", category="", isbn="123")
        html = response.content.decode()
        self.assertLess(
            html.index('href="#id_title"'), html.index('href="#id_category"')
        )
        self.assertLess(
            html.index('href="#id_category"'), html.index('href="#id_isbn"')
        )
        for label in ("書名", "分類"):
            self.assertContains(response, f"請填寫{label}")
            self.assertRegex(html, rf"{label}<span[^>]*>必填</span>")

        response = self.client.post(
            self.url,
            {"publish_id": str(uuid4()), "isbn": "123"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(
            list(response.json()["errors"])[:3], ["title", "category", "isbn"]
        )

    def test_unknown_isbn_requires_title_and_category(self):
        response = self.publish(isbn="080442957X", title="", category="")
        self.assertEqual(set(response.context["form"].errors), {"title", "category"})
        self.assertFalse(Book.objects.exists())
        self.assertFalse(Listing.objects.exists())

    def test_manual_book_fields_keep_html_required(self):
        page = self.client.get(self.url).content.decode()
        self.assertRegex(page, r'<input id="id_title"[^>]* required')
        self.assertRegex(page, r'<select id="id_category"[^>]* required')
        self.assertRegex(page, r'<option value=""[^>]*disabled')

    def test_isbn_match_rechecks_seller_without_caching(self):
        self.publish(isbn="080442957X")
        url = reverse("catalog:isbn_match")
        params = {"isbn": "080442957X"}
        first = self.client.get(url, params)
        self.assertEqual(first.json()["title"], "書名")
        with patch.object(get_user_model(), "can_sell", return_value=False):
            denied = self.client.get(url, params)
        self.assertEqual(denied.status_code, 403)
        for response in (first, denied):
            self.assertIn("no-cache", response.headers.get("Cache-Control", ""))

    def test_isbn_lookup_and_publish_share_raw_length_limit(self):
        self.publish(isbn="080442957X")
        url = reverse("catalog:isbn_match")
        limit = "0" + "-" * 10 + "80442957X"
        self.assertEqual(self.client.get(url, {"isbn": limit}).json()["title"], "書名")
        self.assertEqual(self.publish(isbn=limit).status_code, 302)
        for value in (limit + "-", " " + limit):
            with self.subTest(value=value):
                result = self.client.get(url, {"isbn": value}).json()
                self.assertIsNone(result["title"])
                form = self.publish(isbn=value).context["form"]
                self.assertEqual(result["error"], form.errors["isbn"][0])
        self.assertEqual(Listing.objects.count(), 2)

    def test_isbn_match_returns_saved_book_fields(self):
        self.publish(
            isbn="080442957X",
            author="作者",
            publisher="出版社",
            edition="初版",
            cover=photo(),
        )
        book = Book.objects.get()
        response = self.client.get(
            reverse("catalog:isbn_match"), {"isbn": "0-8044　2957-X"}
        )
        self.assertEqual(
            response.json(),
            {
                "title": "書名",
                "category": book.category_id,
                "author": "作者",
                "publisher": "出版社",
                "edition": "初版",
                "cover": book.cover.url,
            },
        )

    def test_invalid_isbn_shows_error_without_lookup_or_save(self):
        url = reverse("catalog:isbn_match")
        message = "ISBN 格式或檢查碼不正確，請修正或清空"
        for value in ("0X0442957X", "0804429571", "9780804429574", "０80442957X"):
            with self.subTest(isbn=value):
                with patch.object(Book.objects, "filter") as lookup:
                    response = self.client.get(url, {"isbn": value})
                lookup.assert_not_called()
                self.assertEqual(response.json(), {"title": None, "error": message})
                self.assertContains(self.publish(isbn=value), message)
        self.assertFalse(Book.objects.exists())
        self.assertFalse(Listing.objects.exists())
        self.assertEqual(self.client.get(url, {"isbn": ""}).json(), {"title": None})
        self.assertEqual(self.publish(isbn="").status_code, 302)
        self.assertIsNone(Book.objects.get().isbn)

    def test_isbn_miss_keeps_input_for_manual_publish_without_conversion(self):
        self.publish(isbn="080442957X")
        url = reverse("catalog:isbn_match")
        value = "978-0 8044-2957-3"
        self.assertEqual(self.client.get(url, {"isbn": value}).json(), {"title": None})
        form = self.publish(isbn=value, title="").context["form"]
        self.assertEqual(form["isbn"].value(), value)
        self.assertEqual(self.publish(isbn=value, title="十三碼版").status_code, 302)
        result = self.client.get(url, {"isbn": value}).json()
        self.assertEqual(result["title"], "十三碼版")
        self.assertIsNone(result["cover"])
        self.assertEqual(Listing.objects.latest("pk").book.isbn, "9780804429573")
        self.assertEqual(Book.objects.count(), 2)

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

    def test_error_summary_links_to_fields(self):
        content = self.publish(title="", price="49").content.decode()
        self.assertRegex(content, r'href="#id_title"[^>]*>請填寫書名<')
        self.assertRegex(content, r'href="#id_price"[^>]*>售價最低 50 元')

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
            self.assertLogs("catalog.images", level="ERROR"),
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
