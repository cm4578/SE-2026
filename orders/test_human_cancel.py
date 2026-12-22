from . import services
from .models import Order
from .services import place_order
from .tests import OrderTestData, create_user


class CancelOrderTest(OrderTestData):
    def setUp(self):
        self.order = place_order(self.listing, self.buyer, self.order_data())

    def test_cancellation_source_buyer_state(self):
        state = services.cancellation_source(self.order, self.buyer)
        self.assertEqual(state, Order.CancellationSource.BUYER)

    def test_cancellation_source_seller_state(self):
        state = services.cancellation_source(self.order, self.seller)
        self.assertEqual(state, Order.CancellationSource.SELLER)

    def test_cancellation_source_exception(self):
        test_user = create_user("testsomeoneuser@test.example.tw")
        with self.assertRaises(services.NotOrderParty):
            services.cancellation_source(self.order, test_user)

    def test_cancel_order_successful_of_not_empty_enter(self):
        seller_buyer_list = [self.seller, self.buyer]
        seller_buyer_source_list = [
            Order.CancellationSource.SELLER,
            Order.CancellationSource.BUYER,
        ]
        reason = "測試取消"

        for i in range(len(seller_buyer_list)):
            seller_or_buyer = seller_buyer_list[i]
            seller_or_buyer_source = seller_buyer_source_list[i]

            services.cancel_order(self.order, seller_or_buyer, reason)
            self.order.refresh_from_db()
            self.listing.refresh_from_db()
            self.assertEqual(self.order.status, Order.Status.CANCELLED)
            self.assertEqual(self.listing.status, "上架中")

            self.assertEqual(self.order.cancelled_by, seller_or_buyer_source)
            self.assertEqual(self.order.cancellation_reason, reason)
            self.assertIsNotNone(self.order.cancelled_at)

            self.order = place_order(self.listing, self.buyer, self.order_data())
            self.order.refresh_from_db()
            self.listing.refresh_from_db()
            self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
            self.assertEqual(self.listing.status, "交易中")

    def test_cancel_order_rejected_of_empty_enter(self):
        error_str = ["    ", ""]
        seller_buyer_list = [self.seller, self.buyer]

        for i in range(len(error_str)):
            reason = error_str[i]
            seller_or_buyer = seller_buyer_list[i]

            with self.assertRaises(services.MissingCancellationReason):
                services.cancel_order(self.order, seller_or_buyer, reason)
            self.order.refresh_from_db()
            self.listing.refresh_from_db()
            self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)
            self.assertEqual(self.listing.status, "交易中")

    def test_cancel_order_when_already_ship(self):
        self.assertEqual(self.order.status, Order.Status.PENDING_SHIPMENT)

        seller_buyer_list = [self.seller, self.buyer]

        services.ship_order(self.order, self.seller)
        self.order.refresh_from_db()
        self.listing.refresh_from_db()

        self.assertEqual(self.order.status, Order.Status.SHIPPING)
        self.assertEqual(self.listing.status, "交易中")

        for i in range(len(seller_buyer_list)):
            seller_or_buyer = seller_buyer_list[i]

            with self.assertRaises(services.OrderNotPendingShipment):
                services.cancel_order(self.order, seller_or_buyer, "測試")

            self.order.refresh_from_db()
            self.listing.refresh_from_db()
            self.assertEqual(self.order.status, Order.Status.SHIPPING)
            self.assertEqual(self.listing.status, "交易中")
