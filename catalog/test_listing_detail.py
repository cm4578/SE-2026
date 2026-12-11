import re
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Book, Category, Listing


class ListingDetailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.seller = users.create_user(
            "seller@example.test", nickname="賣家的書櫃", email_verified=True
        )
        cls.buyer = users.create_user(
            "buyer@example.test", nickname="讀者", email_verified=True
        )
        cls.book = Book.objects.create(
            title="演算法筆記",
            category=Category.objects.first(),
            cover="covers/cover.jpg",
        )
        cls.listing = Listing.objects.create(
            book=cls.book,
            seller=cls.seller,
            publish_id=uuid4(),
            condition="3",
            price=12345,
            notes="幾頁有畫記",
            shipping=["pickup", "delivery"],
            payment=["bank"],
        )
        cls.photo = cls.listing.photos.create(position=1, image="photos/first.jpg")
        cls.url = reverse("catalog:listing_detail", args=[cls.listing.pk])

    def test_guest_detail_and_login_return(self):
        response = self.client.get(self.url)
        for value in (
            self.book.title,
            self.book.category.name,
            self.book.cover.url,
            "狀況良好",
            "幾頁有畫記",
            "12345",
            self.photo.image.url,
            self.seller.nickname,
            "超商取貨、宅配",
            "銀行轉帳",
        ):
            self.assertContains(response, value)
        self.assertContains(response, "未提供", count=4)
        self.assertNotContains(response, "12,345")
        self.assertNotContains(response, self.seller.email)
        login_url = reverse("accounts:login")
        destination = re.escape(f"{login_url}?next={self.url}")
        self.assertRegex(
            response.content.decode(), rf'<a href="{destination}"[^>]*>下單</a>'
        )
        self.buyer.set_password("test-password")
        self.buyer.save()
        login = self.client.post(
            login_url,
            {
                "email": self.buyer.email,
                "password": "test-password",
                "next": self.url,
            },
        )
        self.assertRedirects(login, self.url)

    def test_provided_book_fields(self):
        fields = {
            "author": "陳小文",
            "publisher": "校園出版社",
            "edition": "增訂第二版",
            "isbn": "9789861234564",
        }
        Book.objects.filter(pk=self.book.pk).update(**fields)
        response = self.client.get(self.url)
        for value in fields.values():
            self.assertContains(response, value)
        self.assertNotContains(response, "未提供")

    def test_order_entry_by_account(self):
        unverified = get_user_model().objects.create_user("unverified@example.test")
        self.client.force_login(self.buyer)
        checkout = re.escape(reverse("orders:create", args=[self.listing.pk]))
        self.assertRegex(
            self.client.get(self.url).content.decode(),
            rf'<a href="{checkout}"[^>]*>下單</a>',
        )
        for user, reason in (
            (self.seller, "這是你的刊登"),
            (unverified, "驗證 Email 後才能下單"),
        ):
            with self.subTest(user=user.pk):
                self.client.force_login(user)
                response = self.client.get(self.url)
                self.assertContains(response, self.book.title)
                self.assertContains(response, self.photo.image.url)
                button = r"<button\b([^>]*)>\s*下單\s*</button>"
                match = re.search(button, response.content.decode())
                self.assertIsNotNone(match)
                self.assertEqual("disabled" in match[1].split(), bool(reason))
                if reason:
                    self.assertContains(response, reason)

    def test_shared_book_keeps_each_listing_separate(self):
        second = Listing.objects.create(
            book=self.book,
            seller=self.buyer,
            publish_id=uuid4(),
            condition="1",
            price=98765,
            shipping=["delivery"],
            payment=["electronic"],
        )
        second.photos.create(position=1, image="photos/second.jpg")
        for shown, hidden in ((second, self.listing), (self.listing, second)):
            response = self.client.get(
                reverse("catalog:listing_detail", args=[shown.pk])
            )
            for listing, check in (
                (shown, self.assertContains),
                (hidden, self.assertNotContains),
            ):
                for value in (
                    listing.price,
                    listing.get_condition_display(),
                    listing.photos.get().image.url,
                ):
                    check(response, str(value))

    def test_unavailable_public_link(self):
        for status in ("交易中", "已售出", "已下架"):
            Listing.objects.filter(pk=self.listing.pk).update(status=status)
            for user in (None, self.buyer, self.seller):
                with self.subTest(status=status, user=user):
                    self.client.logout()
                    if user:
                        self.client.force_login(user)
                    response = self.client.get(self.url)
                    self.assertContains(response, "目前無法購買")
                    if user != self.seller:
                        self.assertNotContains(response, self.seller.nickname)
                    for private in (
                        self.book.title,
                        self.photo.image.url,
                        self.book.cover.url,
                        "12345",
                        self.listing.notes,
                        "下單",
                        "銀行轉帳",
                        self.seller.email,
                        "超商取貨",
                        "宅配",
                    ):
                        self.assertNotContains(response, private)

    def test_missing_listing(self):
        self.assertEqual(
            self.client.get(
                reverse("catalog:listing_detail", args=[99999])
            ).status_code,
            404,
        )
