from django.urls import reverse

from accounts.models import User

from .models import Order
from .tests import PICKUP, OrderTestData


class OrderAdminEdgeTests(OrderTestData):
    def test_deleted_users_show_placeholder_and_number(self):
        self.client.force_login(User.objects.create_superuser("admin@example.test"))
        order = Order.objects.create(
            listing=self.listing, buyer=self.buyer, price=350, **PICKUP
        )
        User.objects.filter(pk__in=[self.buyer.pk, self.seller.pk]).update(
            is_deleted=True
        )
        for url in (
            reverse("admin:orders_order_changelist"),
            reverse("admin:orders_order_change", args=[order.pk]),
        ):
            page = self.client.get(url)
            for user in (self.buyer, self.seller):
                with self.subTest(url=url, user_id=user.pk):
                    self.assertContains(page, f"已刪除的使用者（編號 {user.pk}）")
                    self.assertNotContains(page, user.nickname)
