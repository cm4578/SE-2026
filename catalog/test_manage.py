from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.files.storage import default_storage
from django.http import QueryDict
from django.test import TestCase, override_settings
from django.urls import reverse

from orders.models import Order
from orders.services import ListingUnavailable, place_order
from orders.tests import PICKUP

from .forms import EditListingForm
from .models import Book, Category, Listing
from .test_publish import photo
from .views import update_listing


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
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

    def cancelled_order(self):
        return Order.objects.create(
            listing=self.listing,
            buyer=self.other,
            status=Order.Status.CANCELLED,
            price=350,
            shipping="pickup",
            payment="bank",
        )

    def test_unlist_and_relist_preserve_orders_and_publication(self):
        order = self.cancelled_order()
        manage = self.url("manage")
        page = self.client.get(manage)
        self.assertNotContains(page, "刪除刊登")
        self.assertEqual(self.client.delete(manage).status_code, 405)
        for action, status, visible in (
            ("unlist", "已下架", False),
            ("relist", "上架中", True),
        ):
            url = self.url(action)
            self.assertContains(page, f'action="{url}"')
            self.assertEqual(self.client.get(url).status_code, 405)
            page = self.client.post(url, follow=True)
            self.assertContains(page, status)
            saved = Listing.objects.get(pk=self.listing.pk)
            self.assertEqual(saved.status, status)
            self.assertEqual(saved.published_at, self.listing.published_at)
            order.refresh_from_db()
            self.assertEqual(order.listing, saved)
            self.assertEqual(
                "資料結構" in self.client.get("/").content.decode(), visible
            )

    def test_restricted_listing_is_never_public_or_purchasable(self):
        # 即使刊登狀態是「上架中」，公開查詢和保留庫存仍須排除管理員限制（Q45）。
        Listing.objects.update(admin_restricted=True)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get("/"), self.listing.book.title)
        self.assertContains(self.client.get(self.url("detail")), "目前無法購買")
        checkout = reverse("orders:create", args=[self.listing.pk])
        self.assertContains(self.client.post(checkout, PICKUP), "目前無法購買")
        with self.assertRaises(ListingUnavailable):
            place_order(self.listing, self.other, PICKUP)
        self.assertFalse(Order.objects.exists())

    def test_restricted_seller_can_edit_but_not_relist(self):
        Listing.objects.update(
            status="已下架", admin_restricted=True, admin_removal_reason="書況不符"
        )
        manage, relist = self.url("manage"), self.url("relist")
        page = self.client.get(manage)
        self.assertContains(page, "管理員已下架這筆刊登，解除限制後才能重新上架。")
        self.assertContains(page, "下架原因：書況不符")
        self.assertNotContains(page, relist)
        self.assertRedirects(self.edit(admin_restricted=""), manage)
        self.assertContains(self.client.post(relist, follow=True), "目前無法重新上架。")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, 50)
        self.assertEqual(self.listing.status, "已下架")
        self.assertTrue(self.listing.admin_restricted)
        self.assertEqual(self.listing.admin_removal_reason, "書況不符")

    def test_relist_requires_can_sell(self):
        Listing.objects.update(status="已下架")
        with patch.object(get_user_model(), "can_sell", return_value=False):
            page = self.client.post(self.url("relist"), follow=True)
            self.listing.refresh_from_db()
            self.assertEqual(self.listing.status, "已下架")
            self.assertNotContains(page, self.url("relist"))
            self.assertContains(page, "目前無法重新上架")

    def assert_relist_rejected_after_check(self, **changes):
        Listing.objects.update(status="已下架")
        can_sell = get_user_model().can_sell

        def check_then_change(seller):
            eligible = can_sell(seller)
            get_user_model().objects.filter(pk=seller.pk).update(**changes)
            return eligible

        with patch.object(get_user_model(), "can_sell", check_then_change):
            response = self.client.post(self.url("relist"))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "已下架")
        notices = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertEqual(notices, ["目前無法重新上架。"])

    def test_suspended_during_relist(self):
        self.assert_relist_rejected_after_check(is_suspended=True)

    def test_deletion_requested_during_relist(self):
        self.assert_relist_rejected_after_check(deletion_request_id=uuid4())

    def test_admin_restriction_during_relist(self):
        Listing.objects.update(status="已下架")
        can_sell = get_user_model().can_sell

        def check_then_restrict(seller):
            eligible = can_sell(seller)
            Listing.objects.update(
                admin_restricted=True, admin_removal_reason="書況不符"
            )
            return eligible

        with patch.object(get_user_model(), "can_sell", check_then_restrict):
            self.client.post(self.url("relist"))
        self.listing.refresh_from_db()
        self.assertTrue(self.listing.admin_restricted)
        self.assertEqual(self.listing.status, "已下架")

    def test_seller_deleted_during_relist(self):
        self.assert_relist_rejected_after_check(is_deleted=True, is_active=False)

    def test_email_verification_lost_during_relist(self):
        self.assert_relist_rejected_after_check(email_verified=False)

    def test_relist_blocked_until_deletion_request_withdrawn(self):
        Listing.objects.update(status="已下架")
        manage, relist = self.url("manage"), self.url("relist")
        self.client.post(reverse("accounts:request_deletion"))
        self.assertNotContains(self.client.get(manage), relist)
        self.assertContains(self.client.post(relist, follow=True), "目前無法重新上架。")
        self.seller.refresh_from_db()
        self.client.post(
            reverse(
                "accounts:withdraw_deletion", args=[self.seller.deletion_request_id]
            )
        )
        self.assertContains(self.client.get(manage), f'action="{relist}"')
        self.assertContains(self.client.post(relist, follow=True), "已重新上架")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

    def test_pending_seller_can_edit_and_unlist(self):
        self.client.post(reverse("accounts:request_deletion"))
        manage, unlist = self.url("manage"), self.url("unlist")
        page = self.client.get(manage)
        self.assertContains(page, self.url("edit"))
        self.assertContains(page, f'action="{unlist}"')
        self.assertRedirects(self.edit(), manage)
        self.listing.refresh_from_db()
        self.assertEqual((self.listing.price, self.listing.status), (50, "上架中"))
        self.assertContains(self.client.post(unlist, follow=True), "已下架")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "已下架")

    def test_status_actions_are_private_and_never_unlock_orders(self):
        for action, status in (("unlist", "上架中"), ("relist", "已下架")):
            Listing.objects.update(status=status)
            self.client.force_login(self.other)
            self.assertEqual(self.client.post(self.url(action)).status_code, 404)
            self.listing.refresh_from_db()
            self.assertEqual(self.listing.status, status)
        self.client.force_login(self.seller)
        for status in ("交易中", "已售出"):
            Listing.objects.update(status=status)
            for action in ("unlist", "relist"):
                page = self.client.post(self.url(action), follow=True)
                self.assertContains(page, "操作未完成")
                self.assertNotContains(page, self.url(action))
                self.listing.refresh_from_db()
                self.assertEqual(self.listing.status, status)

    def edit(self, **changes):
        data = {
            "revision": self.listing.revision,
            "condition": "4",
            "price": "50",
            "notes": "書角輕微磨痕",
            "shipping": ["delivery"],
            "payment": ["electronic"],
        }
        return self.client.post(self.url("edit"), data | changes)

    def test_edit_preserves_status_photos_and_order_snapshot(self):
        order = self.cancelled_order()
        original = self.listing.photos.get()
        for status in ("上架中", "已下架"):
            Listing.objects.update(status=status, price=350, condition="3")
            self.assertContains(self.client.get(self.url("manage")), self.url("edit"))
            page = self.client.get(self.url("edit"))
            self.assertContains(page, 'value="350"')
            self.assertContains(page, original.image.url)
            self.assertNotContains(page, 'name="title"')
            self.assertRedirects(self.edit(), self.url("manage"))
            self.listing.refresh_from_db()
            self.assertEqual(self.listing.price, 50)
            self.assertEqual(self.listing.condition, "4")
            self.assertEqual(self.listing.notes, "書角輕微磨痕")
            self.assertEqual(self.listing.status, status)
            self.assertEqual(self.listing.photos.get(), original)
            self.assertEqual(self.listing.shipping, ["delivery"])
            self.assertEqual(self.listing.payment, ["electronic"])
            order.refresh_from_db()
            self.assertEqual(
                (order.price, order.shipping, order.payment), (350, "pickup", "bank")
            )

    def test_cannot_replace_or_modify_shared_book(self):
        original_id = self.listing.book_id
        other_book = self.create_listing("另一本書", seller=self.other).book
        for key, value in (
            ("book", other_book.pk),
            ("book_id", other_book.pk),
            ("title", "修改書名"),
            ("isbn", "080442957X"),
            ("author", "修改作者"),
        ):
            with self.subTest(key=key):
                page = self.edit(**{key: value})
                self.assertContains(page, "無法修改書籍資料")
                self.listing.refresh_from_db()
                self.assertEqual(self.listing.price, 350)
                self.assertEqual(self.listing.book_id, original_id)
                self.assertEqual(self.listing.book.title, "資料結構")
                self.assertFalse(self.listing.book.isbn)
                self.assertFalse(self.listing.book.author)

    def test_remove_and_append_photos_keeps_order(self):
        first = self.listing.photos.get()
        second = self.listing.photos.create(position=2, image="photos/second.png")
        response = self.edit(
            remove_photos=[first.pk], photos=[photo("WEBP"), photo("JPEG")]
        )
        self.assertRedirects(response, self.url("manage"))
        photos = list(self.listing.photos.all())
        self.assertEqual([item.position for item in photos], [1, 2, 3])
        self.assertEqual(photos[0], second)
        self.assertTrue(photos[1].image.name.endswith(".webp"))
        self.assertTrue(photos[2].image.name.endswith(".jpg"))

    def test_invalid_edit_keeps_only_checked_photo_removals(self):
        first = self.listing.photos.get()
        second = self.listing.photos.create(position=2, image="photos/second.png")
        page = self.edit(price="49", remove_photos=[first.pk])
        self.assertContains(
            page,
            f'<input type="checkbox" name="remove_photos" value="{first.pk}" checked>',
            html=True,
        )
        self.assertContains(
            page,
            f'<input type="checkbox" name="remove_photos" value="{second.pk}">',
            html=True,
        )
        self.assertEqual(self.listing.photos.count(), 2)

    def test_edit_json_points_to_bad_upload_after_kept_photos(self):
        response = self.client.post(
            self.url("edit"),
            {"photos": [photo("GIF")]},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("第 2 張", response.json()["errors"]["photos"][0])

    def test_reserve_rejects_stale_server_snapshot(self):
        self.assertRedirects(self.edit(), self.url("manage"))
        with self.assertRaises(ListingUnavailable):
            place_order(self.listing, self.other, PICKUP)
        self.assertFalse(self.listing.orders.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")

    def test_checkout_reminds_buyer_after_edit(self):
        checkout = reverse("orders:create", args=[self.listing.pk])
        reminder = "賣家剛修改了這筆刊登，訂單沒有成立"
        self.client.force_login(self.other)
        page = self.client.get(checkout)
        self.assertContains(page, "350")
        self.assertNotContains(page, reminder)
        revision = '<input type="hidden" name="revision" value="{}">'
        self.assertContains(page, revision.format(0), html=True)
        self.client.force_login(self.seller)
        self.assertRedirects(
            self.edit(price=370, shipping="pickup", payment="bank"), self.url("manage")
        )
        self.client.force_login(self.other)
        page = self.client.post(checkout, PICKUP | {"revision": 0})
        self.assertContains(page, reminder)
        self.assertContains(page, "370")
        self.assertContains(page, PICKUP["pickup_store"])
        self.assertContains(page, revision.format(1), html=True)
        self.assertFalse(self.listing.orders.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "上架中")
        response = self.client.post(checkout, PICKUP | {"revision": 1})
        self.assertEqual(response.status_code, 302)
        order = self.listing.orders.get()
        self.assertEqual(order.price, 370)
        self.assertEqual(order.pickup_store, PICKUP["pickup_store"])

    def test_saving_without_changes_does_not_remind_buyer(self):
        checkout = reverse("orders:create", args=[self.listing.pk])
        unchanged = {
            "condition": "3",
            "notes": "",
            "price": "350",
            "shipping": ["pickup"],
            "payment": ["bank"],
        }
        self.assertRedirects(self.edit(**unchanged), self.url("manage"))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.revision, 0)
        self.client.force_login(self.other)
        response = self.client.post(checkout, PICKUP | {"revision": 0})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.listing.orders.get().price, 350)

    def test_old_edit_form_cannot_overwrite_saved_changes(self):
        revision = '<input type="hidden" name="revision" value="0">'
        self.assertContains(self.client.get(self.url("edit")), revision, html=True)
        self.edit(price=370, revision=0)
        self.edit(price=380, revision=0)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, 370)

    def test_edit_is_private(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("edit")).status_code, 404)
        self.assertEqual(self.edit().status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url("edit")).status_code, 404)
        self.assertEqual(self.edit().status_code, 404)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, 350)

    def test_ordered_and_sold_listings_are_read_only(self):
        for status in ("交易中", "已售出"):
            Listing.objects.update(status=status)
            self.assertNotContains(
                self.client.get(self.url("manage")), self.url("edit")
            )
            self.assertRedirects(self.client.get(self.url("edit")), self.url("manage"))
            self.assertRedirects(self.edit(photos=[photo()]), self.url("manage"))
            self.listing.refresh_from_db()
            self.assertEqual(self.listing.price, 350)
            self.assertEqual(self.listing.photos.count(), 1)
            self.assertEqual(self.listing.status, status)

    def test_edit_enforces_publish_rules(self):
        first = self.listing.photos.get()
        for field, value in (
            ("condition", "6"),
            ("condition", ""),
            ("price", ""),
            ("price", "49"),
            ("price", "50.1"),
            ("notes", "字" * 201),
            ("shipping", []),
            ("shipping", ["invalid"]),
            ("payment", []),
            ("payment", ["invalid"]),
            ("photos", [photo() for _ in range(5)]),
            ("photos", [photo(size=5 * 1024 * 1024 + 1)]),
            ("photos", [photo("GIF")]),
        ):
            with self.subTest(field=field):
                page = self.edit(**{field: value})
                self.assertIn(field, page.context["form"].errors)
        page = self.edit(remove_photos=[first.pk])
        self.assertIn("photos", page.context["form"].errors)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, 350)
        self.assertEqual(self.listing.photos.get(), first)

    def test_cannot_remove_another_listings_photo(self):
        other = self.create_listing("別人的書", seller=self.other)
        original = other.photos.get()
        page = self.edit(remove_photos=[original.pk])
        self.assertContains(page, "實拍照已變更")
        self.assertEqual(other.photos.get(), original)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, 350)

    def test_reservation_during_edit_blocks_all_changes(self):
        original = self.listing.photos.get()
        data = QueryDict(mutable=True)
        data.update(
            {
                "condition": "5",
                "price": "600",
                "shipping": "delivery",
                "payment": "electronic",
            }
        )
        form = EditListingForm(data, photos=[original])
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(Listing.objects.get(pk=self.listing.pk).reserve())
        self.assertFalse(update_listing(self.listing, form))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, "交易中")
        self.assertEqual(self.listing.price, 350)
        self.assertEqual(self.listing.photos.get(), original)

    def test_replaced_photo_deleted_only_after_commit(self):
        original = self.listing.photos.get()
        original.image.save("original.png", photo())
        old_name = original.image.name
        self.assertTrue(default_storage.exists(old_name))
        with self.captureOnCommitCallbacks(execute=True):
            response = self.edit(remove_photos=[original.pk], photos=[photo()])
            self.assertRedirects(response, self.url("manage"))
            self.assertTrue(default_storage.exists(old_name))
        self.assertFalse(default_storage.exists(old_name))
        self.assertTrue(default_storage.exists(self.listing.photos.get().image.name))

    def test_photo_changes_rollback_on_storage_failure(self):
        original = self.listing.photos.get()
        original.image.save("original.png", photo())
        self.assertTrue(default_storage.exists(original.image.name))
        saved = []
        write = default_storage.save

        def fail_write(name, content, **kwargs):
            saved.append(write(name, content, **kwargs))
            raise OSError("寫入失敗")

        with (
            self.captureOnCommitCallbacks(execute=True),
            patch.object(default_storage, "save", side_effect=fail_write),
            self.assertRaisesMessage(OSError, "寫入失敗"),
        ):
            self.edit(remove_photos=[original.pk], photos=[photo()])
        self.assertTrue(default_storage.exists(original.image.name))
        self.assertFalse(default_storage.exists(saved[0]))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.price, 350)
        self.assertEqual(self.listing.photos.get(), original)
        self.assertEqual(self.listing.revision, 0)
