from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from catalog.models import Listing
from orders.models import Order
from orders.services import ListingUnavailable, OrderRejected, place_order
from orders.tests import PICKUP, create_listing, create_user

from .models import User


class SuspensionTests(TestCase):
    def setUp(self):
        self.seller = create_user("seller@example.test")
        self.buyer = create_user("buyer@example.test")
        self.listing = create_listing(self.seller)
        self.detail = reverse("catalog:listing_detail", args=[self.listing.pk])

    def test_suspended_seller_hidden_and_cannot_accept_stale_order(self):
        User.objects.filter(pk=self.seller.pk).update(is_suspended=True)
        title = self.listing.book.title
        for query in ("", title[:2]):
            self.assertNotContains(
                self.client.get(reverse("catalog:home"), {"q": query}), title
            )
        self.assertNotContains(self.client.get(self.detail), title)
        filtered = Listing.objects.filter(
            Listing.PUBLIC, book__category=self.listing.book.category, price__lte=350
        )
        self.assertFalse(filtered.exists())
        with self.assertRaises(ListingUnavailable):
            place_order(self.listing, self.buyer, PICKUP)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

    def test_suspended_buyer_cannot_order_even_with_stale_session(self):
        self.client.force_login(self.buyer)
        checkout = reverse("orders:create", args=[self.listing.pk])
        self.assertTemplateUsed(self.client.get(checkout), "orders/checkout.html")
        data = {**PICKUP, "revision": str(self.listing.revision)}
        User.objects.filter(pk=self.buyer.pk).update(is_suspended=True)
        with self.assertRaises(OrderRejected):
            place_order(self.listing, self.buyer, PICKUP)
        self.assertRedirects(self.client.get(checkout), self.detail)
        with patch("orders.views.place_order", wraps=place_order) as submit:
            page = self.client.post(checkout, data, follow=True)
            submit.assert_not_called()
        self.assertRedirects(page, self.detail)
        self.assertNotContains(page, checkout)
        self.assertNotContains(page, "驗證 Email 後才能下單")
        self.assertFalse(Order.objects.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

    def test_suspended_seller_cannot_lookup_isbn(self):
        self.client.force_login(self.seller)
        User.objects.filter(pk=self.seller.pk).update(is_suspended=True)
        response = self.client.get(
            reverse("catalog:isbn_match"), {"isbn": "080442957X"}
        )
        self.assertEqual(response.status_code, 403)

    def test_cancel_keeps_suspended_seller_listing_hidden(self):
        order = place_order(self.listing, self.buyer, PICKUP)
        User.objects.filter(pk=self.seller.pk).update(is_suspended=True)
        self.client.force_login(self.buyer)
        self.client.post(
            reverse("orders:cancel", args=[order.pk]), {"reason": "買錯版本"}
        )
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")
        self.assertNotContains(self.client.get(reverse("catalog:home")), self.detail)
        self.assertNotContains(self.client.get(self.detail), self.listing.book.title)
        with self.assertRaises(ListingUnavailable):
            place_order(self.listing, self.buyer, PICKUP)

    def test_suspended_buyer_can_cancel_existing_order(self):
        order = place_order(self.listing, self.buyer, PICKUP)
        self.client.force_login(self.buyer)
        User.objects.filter(pk=self.buyer.pk).update(is_suspended=True)
        self.client.post(
            reverse("orders:cancel", args=[order.pk]), {"reason": "買錯版本"}
        )
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.cancelled_by, "買家")

    def test_suspended_seller_can_ship_existing_order(self):
        order = place_order(self.listing, self.buyer, PICKUP)
        User.objects.filter(pk=self.seller.pk).update(is_suspended=True)
        self.client.force_login(self.seller)
        self.client.post(reverse("orders:ship", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPING)
