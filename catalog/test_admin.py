from uuid import uuid4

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

    def test_invalid_name_preserves_category_and_records_nothing(self):
        for name in ("   ", "其他", "字" * 101):
            with self.subTest(name=name):
                response = self.client.post(self.change_url, {"name": name})
                self.assertEqual(response.status_code, 200)
                self.assertIn("name", response.context["adminform"].form.errors)
                self.category.refresh_from_db()
                self.assertEqual(self.category.name, "童書")
                self.assertFalse(AdminLog.objects.exists())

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
