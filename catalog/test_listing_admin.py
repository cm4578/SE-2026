from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from backoffice.models import AdminLog
from orders.models import Order
from orders.services import ListingUnavailable, place_order
from orders.tests import PICKUP, create_listing, create_user

from .admin import ListingAdmin
from .models import Listing


class ListingAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin@example.test")
        cls.seller = create_user("seller@example.test", nickname="小林的書櫃")
        cls.buyer = create_user("buyer@example.test")
        cls.listing = create_listing(cls.seller)
        cls.list_url = reverse("admin:catalog_listing_changelist")
        cls.url = reverse("admin:catalog_listing_change", args=[cls.listing.pk])

    def setUp(self):
        self.client.force_login(self.admin)
        self.remove = {"operation": "remove", "reason": "書況不符"}
        self.lift = {"operation": "lift"}
        self.manage = reverse("catalog:listing_manage", args=[self.listing.pk])
        self.relist = reverse("catalog:listing_relist", args=[self.listing.pk])

    def test_only_admin_can_view_and_change_restrictions(self):
        staff = create_user("staff@example.test", is_staff=True)
        for operation in (self.remove, self.lift):
            if operation == self.lift:
                self.client.post(self.url, self.remove)
            for user in (None, self.seller, staff):
                with self.subTest(user=user, operation=operation):
                    client = Client()
                    if user:
                        client.force_login(user)
                    login = reverse("admin:login")
                    for url in (self.list_url, self.url):
                        self.assertRedirects(client.get(url), f"{login}?next={url}")
                    self.assertRedirects(
                        client.post(self.url, operation), f"{login}?next={self.url}"
                    )
                    self.listing.refresh_from_db()
                    self.assertEqual(
                        self.listing.admin_restricted, operation == self.lift
                    )
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_lift_does_not_override_pending_deletion(self):
        seller = Client()
        seller.force_login(self.seller)
        seller.post(reverse("accounts:request_deletion"))
        self.client.post(self.url, self.remove)
        self.client.post(self.url, self.lift)
        self.assert_log("解除下架限制", "限制中", "已解除")
        self.assertNotContains(seller.get(self.manage), self.relist)
        self.assertContains(seller.post(self.relist, follow=True), "目前無法重新上架。")
        self.listing.refresh_from_db()
        self.assertFalse(self.listing.admin_restricted)
        self.assertEqual(self.listing.status, "已下架")

    def test_lift_rolls_back_when_native_log_fails(self):
        self.client.post(self.url, self.remove)
        with (
            patch.object(LogEntry.objects, "log_actions", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.client.post(self.url, self.lift)
        self.listing.refresh_from_db()
        self.assertTrue(self.listing.admin_restricted)
        self.assertEqual(AdminLog.objects.get().action, "下架刊登")
        self.assertEqual(LogEntry.objects.count(), 1)

    def test_repeated_removal_cannot_change_reason(self):
        self.client.post(self.url, self.remove)
        self.client.post(self.url, self.remove | {"reason": "另一個原因"})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.admin_removal_reason, "書況不符")
        self.assertEqual(AdminLog.objects.count(), 1)
        self.assertEqual(LogEntry.objects.count(), 1)

    def test_every_removal_reason_stays_in_history(self):
        seller = Client()
        seller.force_login(self.seller)
        self.client.post(self.url, self.remove)
        self.client.post(self.url, self.lift)
        seller.post(self.relist)
        self.client.post(self.url, self.remove | {"reason": "照片不符"})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.admin_removal_reason, "照片不符")
        self.assertContains(seller.get(self.manage), "下架原因：照片不符")
        history = self.client.get(
            reverse("admin:catalog_listing_history", args=[self.listing.pk])
        )
        for message in ("下架刊登：書況不符", "解除下架限制", "下架刊登：照片不符"):
            self.assertContains(history, message)

    def test_non_sale_status_preserves_listing_and_order(self):
        for status, order_status in (
            ("交易中", Order.Status.PENDING_SHIPMENT),
            ("已售出", Order.Status.COMPLETED),
            ("已下架", Order.Status.CANCELLED),
        ):
            with self.subTest(status=status):
                listing = create_listing(self.seller, status=status)
                order = Order.objects.create(
                    listing=listing,
                    buyer=self.buyer,
                    price=listing.price,
                    status=order_status,
                    **PICKUP,
                )
                url = reverse("admin:catalog_listing_change", args=[listing.pk])
                page = self.client.post(url, self.remove, follow=True)
                self.assertContains(page, "只有上架中的刊登可以下架。")
                self.assertNotContains(page, 'value="remove"')
                self.assertNotContains(page, 'value="lift"')
                listing.refresh_from_db()
                self.assertEqual(listing.status, status)
                self.assertFalse(listing.admin_restricted)
                self.assertEqual(listing.admin_removal_reason, "")
                order.refresh_from_db()
                self.assertEqual(order.status, order_status)
                self.assertEqual(order.listing_id, listing.pk)
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def assert_removal_loses_race(self, compete, expected_status):
        get_object = ListingAdmin.get_object

        def read_then_compete(admin, request, object_id):
            listing = get_object(admin, request, object_id)
            self.assertEqual(listing.status, "上架中")
            compete()
            return listing

        with patch.object(ListingAdmin, "get_object", read_then_compete):
            response = self.client.post(self.url, self.remove)
        self.assertRedirects(response, self.url)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, expected_status)
        self.assertFalse(self.listing.admin_restricted)
        self.assertEqual(self.listing.admin_removal_reason, "")
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_order_during_removal_keeps_reservation(self):
        def buy():
            self.order = place_order(self.listing, self.buyer, PICKUP)

        self.assert_removal_loses_race(buy, "交易中")
        order = self.listing.orders.get()
        self.assertEqual(order.pk, self.order.pk)
        self.assertEqual(order.buyer, self.buyer)
        self.assertEqual(order.status, Order.Status.PENDING_SHIPMENT)

    def test_seller_unlists_during_removal_can_still_relist(self):
        seller = Client()
        seller.force_login(self.seller)
        unlist = reverse("catalog:listing_unlist", args=[self.listing.pk])
        self.assert_removal_loses_race(lambda: seller.post(unlist), "已下架")
        self.assertContains(seller.post(self.relist, follow=True), "已重新上架")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

    def test_removal_blocks_stale_purchase_and_relisting(self):
        self.client.post(self.url, self.remove)
        with self.assertRaises(ListingUnavailable):
            place_order(self.listing, self.buyer, PICKUP)
        self.assertFalse(Order.objects.exists())
        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.manage), self.relist)
        self.client.post(self.relist)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "已下架")
        self.assertTrue(self.listing.admin_restricted)

    def test_removal_rolls_back_when_log_fails(self):
        with (
            patch("catalog.admin.record_admin_action", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.client.post(self.url, self.remove)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")
        self.assertFalse(self.listing.admin_restricted)
        self.assertEqual(self.listing.admin_removal_reason, "")
        self.assertFalse(LogEntry.objects.exists())

    def test_lift_only_unlocks_relisting_and_logs_once(self):
        self.client.post(self.url, self.remove)
        page = self.client.get(self.url)
        self.assertNotContains(page, 'value="remove"')
        self.assertContains(page, 'value="lift"')
        self.assertRedirects(self.client.post(self.url, self.lift), self.url)
        self.assertNotContains(self.client.get(self.url), 'value="lift"')
        self.client.post(self.url, self.lift)
        self.assert_log("解除下架限制", "限制中", "已解除")
        self.assertEqual(LogEntry.objects.count(), 2)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "已下架")
        self.assertFalse(self.listing.admin_restricted)
        self.assertEqual(self.listing.admin_removal_reason, "書況不符")
        self.client.force_login(self.seller)
        page = self.client.get(self.manage)
        self.assertContains(page, self.relist)
        self.assertNotContains(page, "書況不符")
        self.assertContains(self.client.post(self.relist, follow=True), "已重新上架")
        self.assertContains(self.client.get("/"), self.listing.book.title)

    def test_remove_requires_nonblank_reason(self):
        for data in ({}, {"reason": ""}, {"reason": " \t　\n"}):
            with self.subTest(data=data):
                page = self.client.post(
                    self.url, {"operation": "remove"} | data, follow=True
                )
                self.assertContains(page, "請填寫下架原因。")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")
        self.assertFalse(self.listing.admin_restricted)
        self.assertFalse(AdminLog.objects.exists())

    def test_admin_cannot_add_edit_or_delete_listings(self):
        add = reverse("admin:catalog_listing_add")
        delete = reverse("admin:catalog_listing_delete", args=[self.listing.pk])
        listing = self.client.get(self.list_url)
        self.assertNotContains(listing, add)
        self.assertNotContains(listing, "delete_selected")
        page = self.client.get(self.url)
        self.assertNotContains(page, 'name="_save')
        self.assertNotContains(page, delete)
        for url in (add, self.url, delete):
            with self.subTest(url=url):
                response = self.client.post(url, {"post": "yes", "price": "100"})
                self.assertEqual(response.status_code, 403)
        self.client.post(
            self.list_url,
            {
                "action": "delete_selected",
                "_selected_action": self.listing.pk,
                "post": "yes",
            },
        )
        self.assertEqual(Listing.objects.get().price, self.listing.price)
        self.assertFalse(AdminLog.objects.exists())

    def test_remove_listing_restricts_and_logs_only_requested_changes(self):
        page = self.client.get(self.url)
        self.assertContains(page, "下架原因")
        self.assertContains(page, "賣家會看到這段原因。")
        self.assertContains(page, 'value="remove"')
        self.assertNotContains(page, 'value="lift"')
        response = self.client.post(
            self.url,
            {"operation": "remove", "reason": "  書況不符  ", "price": "100"},
        )
        self.assertRedirects(response, self.url)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, 350)
        self.assertEqual(self.listing.status, "已下架")
        self.assertTrue(self.listing.admin_restricted)
        self.assertEqual(self.listing.admin_removal_reason, "書況不符")
        self.assertContains(self.client.get(self.url), "書況不符")
        self.assert_log("下架刊登", "上架中", "已下架")
        self.assertEqual(
            LogEntry.objects.get().get_change_message(), "下架刊登：書況不符"
        )

    def assert_log(self, action, before, after):
        log = AdminLog.objects.get(action=action)
        self.assertEqual(log.actor_id, self.admin.pk)
        self.assertEqual(log.target_type, "刊登")
        self.assertEqual(log.target_id, self.listing.pk)
        self.assertEqual(log.result, "成功")
        self.assertEqual((log.before_state, log.after_state), (before, after))
        self.assertTrue(
            LogEntry.objects.filter(object_id=str(self.listing.pk)).exists()
        )

    def test_admin_can_view_book_seller_and_status(self):
        book = self.listing.book
        book.author = "林小華"
        book.publisher = "範例出版社"
        book.edition = "初版"
        book.isbn = "9780306406157"
        book.cover = "covers/book.jpg"
        book.save()
        self.assertContains(self.client.get(reverse("admin:index")), self.list_url)
        listings = self.client.get(self.list_url)
        self.assertContains(listings, self.url)
        detail = self.client.get(self.url)
        for page in (listings, detail):
            for value in (book.title, self.seller.nickname, "上架中"):
                self.assertContains(page, value)
        for value in (
            book.author,
            book.publisher,
            book.edition,
            book.isbn,
            book.category.name,
            book.cover.url,
        ):
            self.assertContains(detail, value)
