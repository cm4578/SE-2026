from unittest.mock import patch
from uuid import uuid4

from django.contrib.admin.models import LogEntry
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from backoffice.models import AdminLog

from .models import Book, Category, Listing


class CategoryAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin@example.test")
        cls.category = Category.objects.get(name="童書")

    def setUp(self):
        self.client.force_login(self.admin)
        self.list_url = reverse("admin:catalog_category_changelist")
        self.change_url = reverse(
            "admin:catalog_category_change", args=[self.category.pk]
        )

    def test_admin_can_find_category_list_and_name_field(self):
        index = self.client.get(reverse("admin:index"))
        self.assertContains(index, f'<a href="{self.list_url}">書籍分類</a>', html=True)
        self.assertContains(self.client.get(self.change_url), "分類名稱")

    def test_category_list_follows_seed_order(self):
        response = self.client.get(self.list_url)
        categories = response.context["cl"].result_list
        self.assertEqual([category.pk for category in categories], list(range(1, 9)))

    def test_admin_can_open_and_rename_all_eight_categories(self):
        for pk in range(1, 9):
            with self.subTest(pk=pk):
                category = Category.objects.get(pk=pk)
                url = reverse("admin:catalog_category_change", args=[pk])
                self.assertContains(self.client.get(url), 'name="name"')

                new_name = f"新版{category.name}"
                response = self.client.post(url, {"name": new_name})
                self.assertRedirects(response, self.list_url)
                category.refresh_from_db()
                self.assertEqual(category.name, new_name)

    def test_rename_preserves_book_and_updates_publish_form_and_public_detail(self):
        seller = User.objects.create_user("seller@example.test", email_verified=True)
        book = Book.objects.create(title="月亮的故事", category=self.category)
        listing = Listing.objects.create(
            book=book,
            seller=seller,
            publish_id=uuid4(),
            condition="4",
            price=150,
            shipping=["pickup"],
            payment=["bank"],
        )

        response = self.client.post(self.change_url, {"name": "兒童讀物"})

        self.assertRedirects(response, self.list_url)
        book.refresh_from_db()
        self.assertEqual(book.category_id, self.category.pk)
        self.assertEqual(book.category.name, "兒童讀物")
        self.client.force_login(seller)
        publish = self.client.get(reverse("catalog:listing_create"))
        self.assertContains(
            publish, f'<option value="{self.category.pk}">兒童讀物</option>', html=True
        )
        self.client.logout()
        detail = self.client.get(reverse("catalog:listing_detail", args=[listing.pk]))
        self.assertContains(detail, "兒童讀物")
        self.assertNotContains(detail, "童書")

    def test_admin_cannot_add_or_save_as_new(self):
        add_url = reverse("admin:catalog_category_add")
        self.assertNotContains(self.client.get(self.list_url), add_url)
        self.assertEqual(self.client.post(add_url, {"name": "新分類"}).status_code, 403)
        response = self.client.post(
            self.change_url, {"name": "新分類", "_saveasnew": "1"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Category.objects.count(), 8)

    def test_admin_cannot_delete_used_or_unused_category(self):
        Book.objects.create(title="月亮的故事", category=self.category)
        for category in (self.category, Category.objects.get(name="其他")):
            with self.subTest(category=category):
                url = reverse("admin:catalog_category_delete", args=[category.pk])
                response = self.client.post(url, {"post": "yes"})
                self.assertEqual(response.status_code, 403)
                self.assertTrue(Category.objects.filter(pk=category.pk).exists())
        self.assertNotContains(self.client.get(self.change_url), 'class="deletelink"')

    def test_admin_cannot_bulk_delete_categories(self):
        ids = list(Category.objects.values_list("pk", flat=True))
        self.client.post(
            self.list_url,
            {"action": "delete_selected", "_selected_action": ids, "post": "yes"},
        )
        self.assertCountEqual(Category.objects.values_list("pk", flat=True), ids)
        listing = self.client.get(self.list_url)
        self.assertNotContains(listing, "delete_selected")
        self.assertNotContains(listing, 'name="_selected_action"')

    def test_only_seeded_categories_are_editable(self):
        extra = Category.objects.create(name="額外分類")
        listing = self.client.get(self.list_url)
        self.assertContains(listing, self.change_url)
        self.assertNotContains(listing, extra.name)

        url = reverse("admin:catalog_category_change", args=[extra.pk])
        self.client.post(url, {"name": "另一個名稱"})
        extra.refresh_from_db()
        self.assertEqual(extra.name, "額外分類")

    def test_each_rename_records_actor_category_and_both_names(self):
        for name in ("兒童讀物", "繪本"):
            self.assertRedirects(
                self.client.post(self.change_url, {"name": name}), self.list_url
            )

        logs = AdminLog.objects.order_by("pk")
        self.assertEqual(
            list(logs.values_list("before_state", "after_state")),
            [("童書", "兒童讀物"), ("兒童讀物", "繪本")],
        )
        for log in logs:
            self.assertEqual(log.actor_id, self.admin.pk)
            self.assertEqual(log.actor_account, self.admin.email)
            self.assertEqual(log.action, "編輯分類")
            self.assertEqual(log.target_type, "分類")
            self.assertEqual(log.target_id, self.category.pk)
            self.assertEqual(log.result, "成功")

    def test_rename_writes_one_django_log_entry_for_category_and_admin(self):
        response = self.client.post(self.change_url, {"name": "兒童讀物"})

        self.assertRedirects(response, self.list_url)
        self.assertEqual(LogEntry.objects.count(), 1)
        entry = LogEntry.objects.get()
        self.assertTrue(entry.is_change())
        self.assertEqual(entry.user_id, self.admin.pk)
        self.assertEqual(entry.get_edited_object(), self.category)

    def test_unchanged_name_records_nothing(self):
        response = self.client.post(self.change_url, {"name": "  童書  "})

        self.assertRedirects(response, self.list_url)
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_rename_rolls_back_when_log_fails(self):
        with patch(
            "catalog.admin.record_admin_action",
            side_effect=RuntimeError("紀錄寫入失敗"),
        ):
            with self.assertRaisesRegex(RuntimeError, "紀錄寫入失敗"):
                self.client.post(self.change_url, {"name": "兒童讀物"})

        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "童書")
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_response_failure_rolls_back_rename_and_both_logs(self):
        def fail_after_logs(request, obj):
            self.assertEqual(Category.objects.get(pk=obj.pk).name, "兒童讀物")
            self.assertEqual(AdminLog.objects.count(), 1)
            self.assertEqual(LogEntry.objects.count(), 1)
            raise RuntimeError("產生回應失敗")

        with patch(
            "catalog.admin.CategoryAdmin.response_change", side_effect=fail_after_logs
        ):
            with self.assertRaisesRegex(RuntimeError, "產生回應失敗"):
                self.client.post(self.change_url, {"name": "兒童讀物"})

        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "童書")
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_invalid_name_preserves_category_and_records_nothing(self):
        for name in ("   ", "字" * 101):
            with self.subTest(name=name):
                response = self.client.post(self.change_url, {"name": name})
                self.assertEqual(response.status_code, 200)
                self.assertIn("name", response.context["adminform"].form.errors)
                self.category.refresh_from_db()
                self.assertEqual(self.category.name, "童書")
                self.assertFalse(AdminLog.objects.exists())

    def test_duplicate_name_ignores_english_case(self):
        Category.objects.filter(pk=4).update(name="Comics")
        for name in ("其他", "Comics", "comics", "  COMICS  "):
            with self.subTest(name=name):
                response = self.client.post(self.change_url, {"name": name})
                self.assertContains(
                    response, "已經有同名的分類，英文大小寫不同也算同名。"
                )
                self.category.refresh_from_db()
                self.assertEqual(self.category.name, "童書")
                self.assertFalse(AdminLog.objects.exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Category.objects.create(name="COMICS")

    def test_admin_can_change_english_case_of_own_name(self):
        comics = Category.objects.get(pk=4)
        comics.name = "Comics"
        comics.save()
        url = reverse("admin:catalog_category_change", args=[comics.pk])

        self.assertRedirects(self.client.post(url, {"name": "comics"}), self.list_url)

        comics.refresh_from_db()
        self.assertEqual(comics.name, "comics")
        log = AdminLog.objects.get()
        self.assertEqual((log.before_state, log.after_state), ("Comics", "comics"))

    def test_non_admin_cannot_rename_category(self):
        staff = User.objects.create_user("staff@example.test", is_staff=True)
        self.client.force_login(staff)
        response = self.client.post(self.change_url, {"name": "兒童讀物"})

        self.assertRedirects(
            response, f"{reverse('admin:login')}?next={self.change_url}"
        )
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "童書")
        self.assertFalse(AdminLog.objects.exists())
