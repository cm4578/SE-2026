from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Book, Category, Listing


class ManageListingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.seller = users.create_user("seller@example.test", email_verified=True)
        cls.other = users.create_user("other@example.test", email_verified=True)
        cls.listing = cls.create_listing("資料結構")

    @classmethod
    def create_listing(cls, title, status="上架中", seller=None):
        listing = Listing.objects.create(
            publish_id=uuid4(),
            seller=seller or cls.seller,
            book=Book.objects.create(title=title, category=Category.objects.first()),
            condition="3",
            price=350,
            shipping=["pickup"],
            payment=["bank"],
            status=status,
        )
        listing.photos.create(position=1, image=f"photos/{listing.pk}.png")
        return listing

    def setUp(self):
        self.client.force_login(self.seller)

    def test_my_listings_only_shows_own_four_states(self):
        for status in ("交易中", "已售出", "已下架"):
            self.create_listing(f"書籍{status}", status)
        self.create_listing("別人的書", seller=self.other)
        url = reverse("catalog:my_listings")
        self.assertContains(self.client.get("/"), f'href="{url}"', count=2)
        page = self.client.get(url)
        for listing in Listing.objects.filter(seller=self.seller):
            self.assertContains(page, listing.book.title)
            self.assertContains(page, listing.status)
        self.assertNotContains(page, "別人的書")
        self.client.logout()
        self.assertRedirects(
            self.client.get(url), reverse("accounts:login") + "?next=" + url
        )

    def url(self, action):
        return reverse("catalog:listing_" + action, args=[self.listing.pk])

    def test_private_detail_does_not_expose_unlisted_book(self):
        Listing.objects.update(status="已下架")
        url = self.url("manage")
        self.assertContains(
            self.client.get(reverse("catalog:my_listings")), f'href="{url}"'
        )
        page = self.client.get(url)
        self.assertContains(page, "資料結構")
        self.assertContains(page, "已下架")
        self.assertNotContains(page, "下單")
        self.assertNotContains(self.client.get(self.url("detail")), "資料結構")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 404)
