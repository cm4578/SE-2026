from django.db import transaction
from django.utils import timezone

from catalog.models import Listing

from .models import Order, Shipment

RECIPIENT_FIELDS = ("recipient_name", "phone", "pickup_store", "address")


class OrderRejected(Exception):
    """這個帳號不能為這筆刊登下單（自己的刊登或 Email 未驗證）。"""


class ListingUnavailable(Exception):
    """刊登已經不是「上架中」，訂單不成立。"""


def place_order(listing: Listing, buyer, data: dict) -> Order:
    """成立一筆「待出貨」訂單，同時把刊登改成「交易中」。

    訂單是改變訂單與刊登狀態的唯一入口，兩筆資料在同一個 transaction 裡更新
    （Wiki「設計審查」第 2 條）。data 是 `OrderForm.cleaned_data`。
    """
    if buyer.pk == listing.seller_id or not buyer.can_buy():
        raise OrderRejected
    with transaction.atomic():
        if not listing.reserve():
            raise ListingUnavailable
        return Order.objects.create(
            listing=listing,
            buyer=buyer,
            price=listing.price,
            shipping=data["shipping"],
            payment=data["payment"],
            **{field: data[field] for field in RECIPIENT_FIELDS},
        )


class NotOrderSeller(Exception):
    """只有這筆訂單的賣家能標記出貨。"""


class OrderNotPendingShipment(Exception):
    """訂單已經不是「待出貨」，不能標記出貨。"""


def ship_order(order: Order, seller) -> Shipment:
    """把「待出貨」的訂單改成「運送中」，並建立「已出貨」的物流紀錄。"""
    if seller.pk != order.listing.seller_id:
        raise NotOrderSeller
    with transaction.atomic():
        # 用條件更新判斷狀態，同時按兩次也只有一次成功。
        shipped = Order.objects.filter(
            pk=order.pk, status=Order.Status.PENDING_SHIPMENT
        ).update(status=Order.Status.SHIPPING)
        if not shipped:
            raise OrderNotPendingShipment
        now = timezone.now()
        # 模擬物流的單號：SIM、出貨日期，再接訂單編號，所以不會重複。
        return Shipment.objects.create(
            order=order,
            shipping=order.shipping,
            tracking_number=f"SIM{timezone.localtime(now):%Y%m%d}{order.pk:03d}",
            shipped_at=now,
        )
