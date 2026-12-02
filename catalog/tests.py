from django.test import TestCase
from django.urls import reverse


class HomePageTests(TestCase):
    def test_home_page_renders_with_base_template(self):
        response = self.client.get(reverse("catalog:home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base.html")
        self.assertTemplateUsed(response, "catalog/home.html")

    def test_base_template_loads_tailwind_and_flowbite(self):
        response = self.client.get(reverse("catalog:home"))
        self.assertContains(response, 'lang="zh-Hant"')
        self.assertContains(response, "/static/css/app.css")
        self.assertContains(response, "/static/js/flowbite.min.js")
