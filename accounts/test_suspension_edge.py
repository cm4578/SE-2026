from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from orders.tests import create_listing, create_user


class SuspensionNoticeTests(TestCase):
    def setUp(self):
        self.member = create_user("member@example.test", is_suspended=True)
        self.client.force_login(self.member)

    def assert_notice(self, url, action):
        for deletion, verified in ((None, True), (uuid4(), True), (None, False)):
            with self.subTest(deletion=bool(deletion), verified=verified):
                self.member.deletion_request_id = deletion
                self.member.email_verified = verified
                self.member.save()
                page = self.client.get(url)
                self.assertContains(page, f"帳號停權期間不能{action}")
                self.assertNotContains(page, "申請刪除帳號期間不能")
                self.assertNotContains(page, "驗證 Email 後才能")
                self.assertNotContains(page, "重寄驗證信")
                self.assertNotContains(page, f"目前無法{action}")

    def test_listing_detail_prioritizes_suspension(self):
        """驗收條件 2：下單時優先提示停權。"""
        listing = create_listing(create_user("seller@example.test"))
        self.assert_notice(reverse("catalog:listing_detail", args=[listing.pk]), "下單")

    def test_publish_prioritizes_suspension(self):
        """驗收條件 2：發布刊登時優先提示停權。"""
        self.assert_notice(reverse("catalog:listing_create"), "發布刊登。")
