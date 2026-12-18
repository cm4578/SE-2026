import re

from django.test import TestCase
from django.urls import reverse
from django.utils.html import strip_tags

from accounts.models import User
from backoffice.models import AdminLog
from orders.tests import create_listing, create_user


class ListingNumberAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin@example.test"))
        seller = create_user("seller@example.test")
        self.listing = create_listing(seller, pk=907)
        self.assertNotIn(self.listing.pk, (self.listing.book_id, seller.pk))
        self.detail_url = reverse(
            "admin:catalog_listing_change", args=[self.listing.pk]
        )
        self.client.post(self.detail_url, {"operation": "remove", "reason": "書況不符"})
        log = AdminLog.objects.get(target_type="刊登")
        self.assertEqual(log.target_id, self.listing.pk)
        self.number = str(log.target_id)

    def test_first_column_links_listing_number_instead_of_title(self):
        """完成條件 1：清單首欄以操作紀錄的刊登編號連到詳情，書名不再是連結。"""
        response = self.client.get(reverse("admin:catalog_listing_changelist"))
        self.assertEqual(response.status_code, 200)
        table = response.content.decode().split('<table id="result_list">', 1)[-1]
        header, body = table.split("</thead>", 1)
        first_header = header.split("</th>", 1)[0]
        self.assertEqual(strip_tags(first_header).strip(), "刊登編號")

        row = body.split("</tr>", 1)[0]
        first_cell = re.search(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.S)
        self.assertIsNotNone(first_cell)
        self.assertHTMLEqual(
            first_cell[1], f'<a href="{self.detail_url}">{self.number}</a>'
        )
        self.assertIn(self.listing.book.title, strip_tags(row))
        for link in re.findall(r"<a\b[^>]*>(.*?)</a>", row, re.S):
            self.assertNotIn(self.listing.book.title, strip_tags(link))

    def test_detail_shows_readonly_listing_number(self):
        """完成條件 1：詳情顯示操作紀錄的刊登編號，且無法編輯。"""
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        rows = response.content.decode().split('class="form-row')[1:]
        fields = [row for row in rows if "刊登編號" in row.split("</fieldset>")[0]]
        self.assertEqual(len(fields), 1, "詳情應有一個「刊登編號」欄位")
        field = fields[0].split("</fieldset>")[0]
        self.assertRegex(field, r"<label\b[^>]*>\s*刊登編號[：:]?\s*</label>")
        self.assertIn(f'<div class="readonly">{self.number}</div>', field)
        self.assertNotRegex(field, r"<(?:input|select|textarea)\b")
