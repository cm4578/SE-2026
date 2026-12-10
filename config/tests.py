from django.conf import settings
from django.contrib import messages
from django.contrib.messages.storage.session import SessionStorage
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory, SimpleTestCase

from . import settings as project_settings
from .notices import pop_notice


class SettingsTests(SimpleTestCase):
    def test_language_and_time_zone(self):
        self.assertEqual(settings.LANGUAGE_CODE, "zh-hant")
        self.assertEqual(settings.TIME_ZONE, "Asia/Taipei")
        self.assertTrue(settings.USE_TZ)

    def test_media_settings(self):
        self.assertEqual(project_settings.MEDIA_URL, "media/")
        self.assertEqual(settings.MEDIA_URL, "/media/")
        self.assertEqual(settings.MEDIA_ROOT, settings.BASE_DIR / "media")

    def test_project_templates_dir(self):
        self.assertIn(settings.BASE_DIR / "templates", settings.TEMPLATES[0]["DIRS"])

    def test_apps_installed(self):
        self.assertIn("accounts", settings.INSTALLED_APPS)
        self.assertIn("catalog", settings.INSTALLED_APPS)


class PopNoticeTests(SimpleTestCase):
    """提示由上一個 request 存進 session，下一個 request 才讀出來。"""

    def request(self, session: dict) -> HttpRequest:
        request = RequestFactory().get("/")
        request.session = session
        request._messages = SessionStorage(request)
        return request

    def next_request(self, request: HttpRequest) -> HttpRequest:
        request._messages.update(HttpResponse())
        return self.request(request.session)

    def test_takes_only_this_pages_notice(self):
        request = self.request({})
        messages.success(request, "別頁的提示", extra_tags="listing-1")
        messages.success(request, "第一次", extra_tags="profile")
        messages.success(request, "這頁的提示", extra_tags="profile")
        request = self.next_request(request)

        notice = pop_notice(request, "profile")

        self.assertEqual(notice.message, "這頁的提示")
        request = self.next_request(request)
        left = [(m.message, m.extra_tags) for m in messages.get_messages(request)]
        self.assertEqual(left, [("別頁的提示", "listing-1")])

    def test_returns_none_without_notice(self):
        self.assertIsNone(pop_notice(self.request({}), "profile"))
