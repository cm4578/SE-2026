from .services import place_order
from .tests import OrderTestData


class CancellationRecordTests(OrderTestData):
    def test_new_order_has_no_cancellation_record(self):
        order = place_order(self.listing, self.buyer, self.order_data())

        self.assertEqual(order.cancelled_by, "")
        self.assertEqual(order.cancellation_reason, "")
        self.assertIsNone(order.cancelled_at)
