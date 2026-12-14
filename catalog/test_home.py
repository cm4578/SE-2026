import re
from datetime import timedelta
from html import unescape
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Book, Category, Listing

HOME = reverse("catalog:home")


class LatestListingsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = get_user_model().objects.create_user(
            "seller@example.test", nickname="賣家的書櫃", email_verified=True
        )
        cls.category = Category.objects.first()
        cls.start = timezone.now() - timedelta(days=30)

    def create_listing(self, title, minutes, *, author="", isbn=None, **extra):
        book = Book.objects.create(
            title=title, author=author, isbn=isbn, category=self.category
        )
        listing = Listing.objects.create(
            book=book,
            seller=self.seller,
            publish_id=uuid4(),
            condition=extra.pop("condition", "3"),
            price=extra.pop("price", 350),
            shipping=["pickup"],
            payment=["bank"],
            **extra,
        )
        # 首次發布時間是自動填入的，測試裡改成指定的時間才能比較順序。
        published_at = self.start + timedelta(minutes=minutes)
        Listing.objects.filter(pk=listing.pk).update(published_at=published_at)
        listing.photos.create(position=2, image=f"photos/{listing.pk}-2.jpg")
        listing.photos.create(position=1, image=f"photos/{listing.pk}-1.jpg")
        return listing

    def titles(self, response):
        return [listing.book.title for listing in response.context["listings"]]

    def load_more(self, response):
        more = re.search(
            r'<a href="([^"]+)"[^>]*>\s*看更多刊登', response.content.decode()
        )
        return self.client.get(unescape(more.group(1)))

    def test_card_shows_photo_title_condition_and_price(self):
        listing = self.create_listing("資料結構導論", 1, price=12345, condition="4")

        response = self.client.get(HOME)

        detail = reverse("catalog:listing_detail", args=[listing.pk])
        self.assertContains(response, "最新刊登")
        self.assertContains(response, f'href="{detail}"')
        self.assertContains(response, f"photos/{listing.pk}-1.jpg")
        self.assertNotContains(response, f"photos/{listing.pk}-2.jpg")
        self.assertContains(response, "資料結構導論")
        self.assertContains(response, "幾乎全新")
        self.assertContains(response, "12345")
        self.assertNotContains(response, "12,345")

    def test_only_on_sale_newest_first(self):
        self.create_listing("舊的", 1)
        self.create_listing("新的", 3)
        self.create_listing("中間", 2)
        for status in ("交易中", "已售出", "已下架"):
            self.create_listing(status, 10, status=status)

        response = self.client.get(HOME)

        self.assertEqual(self.titles(response), ["新的", "中間", "舊的"])

    def test_relisting_keeps_first_published_time(self):
        older = self.create_listing("先發布", 1)
        self.create_listing("後發布", 2)
        Listing.objects.filter(pk=older.pk).update(status="已下架")
        Listing.objects.filter(pk=older.pk).update(status="上架中")

        response = self.client.get(HOME)

        self.assertEqual(self.titles(response), ["後發布", "先發布"])

    def test_search_matches_part_of_title_or_author(self):
        self.create_listing("軟體工程導論", 1)
        self.create_listing("程式設計", 2, author="台灣軟體協會")
        self.create_listing("資料結構", 3, notes="軟體")

        response = self.client.get(HOME, {"q": "軟體"})

        self.assertEqual(self.titles(response), ["程式設計", "軟體工程導論"])

    def test_whitespace_search_shows_latest_listings(self):
        self.create_listing("舊書", 1)
        self.create_listing("新書", 2)

        response = self.client.get(HOME, {"q": " \t　 "})

        self.assertContains(response, "最新刊登")
        self.assertNotContains(response, "搜尋結果")
        self.assertEqual(self.titles(response), ["新書", "舊書"])

    def test_search_ignores_case_in_title_and_author(self):
        self.create_listing("Python 入門", 1)
        self.create_listing("程式設計", 2, author="Python 社群")
        self.create_listing("資料結構", 3)

        for query in ("python", "PYTHON"):
            with self.subTest(query=query):
                response = self.client.get(HOME, {"q": query})
                self.assertEqual(self.titles(response), ["程式設計", "Python 入門"])

    def test_search_treats_like_special_characters_literally(self):
        for minute, title in enumerate(("A%B", "A_B", r"A\B", "AB", "AXB")):
            self.create_listing(title, minute)

        for query in ("A%B", "A_B", r"A\B"):
            with self.subTest(query=query):
                response = self.client.get(HOME, {"q": query})
                self.assertEqual(self.titles(response), [query])

    def test_search_matches_exact_isbn_without_converting_lengths(self):
        self.create_listing("十碼版", 1, isbn="080442957X")
        self.create_listing("十三碼版", 2, isbn="9780804429573")
        self.create_listing("沒有書號", 3)

        for query, expected in (
            ("0-8044 2957-X", ["十碼版"]),
            ("080442957x", ["十碼版"]),
            ("978-0　8044-2957-3", ["十三碼版"]),
            ("0804429573", []),
            ("080442957", []),
        ):
            with self.subTest(query=query):
                response = self.client.get(HOME, {"q": query})
                self.assertEqual(self.titles(response), expected)

    def test_search_shows_only_public_listings(self):
        self.create_listing("軟體工程", 1)
        for status in ("交易中", "已售出", "已下架"):
            self.create_listing(f"軟體工程（{status}）", 2, status=status)

        def search():
            return self.titles(self.client.get(HOME, {"q": "軟體"}))

        self.client.force_login(self.seller)
        self.client.post(reverse("accounts:request_deletion"))
        self.assertEqual(search(), [])

        self.seller.refresh_from_db()
        self.client.post(
            reverse(
                "accounts:withdraw_deletion", args=[self.seller.deletion_request_id]
            )
        )
        self.assertEqual(search(), ["軟體工程"])

        self.seller.is_deleted = True
        self.seller.save(update_fields=["is_deleted"])
        self.assertEqual(search(), [])

    def test_search_orders_by_first_publication_after_relisting(self):
        older = self.create_listing("軟體工程上冊", 1, status="已下架")
        self.create_listing("軟體工程下冊", 3)
        self.create_listing("軟體工程中冊", 2)
        self.client.force_login(self.seller)
        self.client.post(reverse("catalog:listing_relist", args=[older.pk]))

        response = self.client.get(HOME, {"q": "軟體"})

        self.assertEqual(
            self.titles(response), ["軟體工程下冊", "軟體工程中冊", "軟體工程上冊"]
        )

    def test_home_has_search_form(self):
        response = self.client.get(HOME)

        self.assertContains(response, 'role="search"')
        self.assertContains(response, 'method="get"')
        self.assertContains(response, "書名、作者或 ISBN")
        self.assertContains(response, 'type="search"')
        self.assertContains(response, 'name="q"')

    def test_empty_search_results_keep_query(self):
        self.create_listing("資料結構", 1)

        response = self.client.get(HOME, {"q": '  C++ & "Python"  '})

        self.assertContains(response, "搜尋結果")
        self.assertContains(response, "找不到符合條件的刊登")
        self.assertContains(response, 'value="  C++ &amp; &quot;Python&quot;  "')
        self.assertNotContains(response, "目前還沒有刊登")
        self.assertNotContains(response, "看更多刊登")

    def test_load_more_preserves_search(self):
        for minute in range(1, 14):
            self.create_listing(f"C++ & Python 第{minute}冊", minute)
        self.create_listing("其他書籍", 14)

        response = self.client.get(HOME, {"q": "C++ & Python"})

        expected = [f"C++ & Python 第{i}冊" for i in range(13, 0, -1)]
        self.assertEqual(self.titles(response), expected[:12])
        more = self.load_more(response)
        self.assertEqual(self.titles(more), expected)
        self.assertNotContains(more, "看更多刊登")

    def test_first_twelve_then_more(self):
        for minute in range(1, 26):
            self.create_listing(f"第{minute:02d}本", minute)

        response = self.client.get(HOME)

        expected = [f"第{minute:02d}本" for minute in range(25, 0, -1)]
        self.assertEqual(self.titles(response), expected[:12])
        self.assertContains(response, "看更多刊登")

        response = self.load_more(response)

        self.assertEqual(self.titles(response), expected[:24])
        self.assertContains(response, "看更多刊登")

        response = self.client.get(HOME, {"page": 3})

        self.assertEqual(self.titles(response), expected)
        self.assertNotContains(response, "看更多刊登")

    def test_more_button_loads_without_reload(self):
        for minute in range(1, 14):
            listing = self.create_listing(f"第{minute}本", minute)

        html = self.client.get(HOME).content.decode()

        # home.js 接手「看更多刊登」：抓下一頁，只把還沒顯示的卡片接在清單後面。
        self.assertIn("<ul data-listings", html)
        self.assertIn(f'data-listing="{listing.pk}"', html)
        self.assertRegex(html, r'<a href="\?page=2#listing-13"\s+data-load-more')
        self.assertIn('<div class="mt-8" data-more>', html)
        self.assertIn('src="/static/catalog/home.js" defer', html)

    def test_no_script_without_more_button(self):
        self.create_listing("只有一本", 1)

        response = self.client.get(HOME)

        self.assertNotContains(response, "catalog/home.js")

    def test_no_more_button_with_twelve_or_fewer(self):
        for minute in range(1, 13):
            self.create_listing(f"第{minute}本", minute)

        response = self.client.get(HOME)

        self.assertEqual(len(self.titles(response)), 12)
        self.assertNotContains(response, "看更多刊登")

    def test_invalid_page_shows_first_page(self):
        for minute in range(1, 14):
            self.create_listing(f"第{minute}本", minute)

        for page in ("abc", "0", "-1", ""):
            with self.subTest(page=page):
                response = self.client.get(HOME, {"page": page})
                self.assertEqual(len(self.titles(response)), 12)

    def test_page_beyond_end_shows_all(self):
        for minute in range(1, 14):
            self.create_listing(f"第{minute}本", minute)

        response = self.client.get(HOME, {"page": 10**30})

        self.assertEqual(len(self.titles(response)), 13)
        self.assertNotContains(response, "看更多刊登")

    def test_empty_state(self):
        self.create_listing("已售出的書", 1, status="已售出")

        response = self.client.get(HOME)

        self.assertContains(response, "目前還沒有刊登")
        self.assertNotContains(response, "已售出的書")
        self.assertNotContains(response, "看更多刊登")

    def test_queries_do_not_grow_with_listings(self):
        for minute in range(1, 13):
            self.create_listing(f"第{minute}本", minute)

        # 逾期出貨、總筆數、刊登含書籍、照片。
        with self.assertNumQueries(4):
            self.client.get(HOME)
