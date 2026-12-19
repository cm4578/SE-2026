import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Count, F, Q, QuerySet, Sum
from django.utils import timezone

from accounts.models import User
from catalog.models import Listing

from .models import Dispute, DisputePhoto, Order, Review, Shipment

logger = logging.getLogger(__name__)

RECIPIENT_FIELDS = ("recipient_name", "phone", "pickup_store", "address")


def my_orders(user):
    return Order.objects.filter(Q(buyer=user) | Q(listing__seller=user))


def active_review_deadline(order: Order, reviewer) -> datetime | None:
    if (
        reviewer.is_deleted
        or reviewer.is_suspended
        or order.status != Order.Status.COMPLETED
        or order.completed_at is None
    ):
        return None
    deadline = order.completed_at + timedelta(days=settings.REVIEW_DEADLINE_DAYS)
    return deadline if timezone.now() < deadline else None


def submit_review(order: Order, reviewer, *, stars: int, comment: str) -> bool:
    if reviewer.pk == order.buyer_id:
        reviewee = order.seller
    elif reviewer.pk == order.listing.seller_id:
        reviewee = order.buyer
    else:
        raise NotOrderParty
    if active_review_deadline(order, reviewer) is None:
        return False
    # 並行新增撞到唯一約束時，get_or_create 會重讀原評價，不覆寫內容。
    _, created = order.reviews.get_or_create(
        reviewer=reviewer,
        defaults={"reviewee": reviewee, "stars": stars, "comment": comment},
    )
    return created


@dataclass(frozen=True)
class RatingSummary:
    """使用者收到的評價筆數與平均星等。還沒有評價時，平均是 None。"""

    average: Decimal | None
    count: int


def rating_summary(user) -> RatingSummary:
    """依 #37 成功送出的評價全部算進平均（Q51），四捨五入到小數點後一位（Q32）。

    帳號刪除前後收到的評價都算。平均用十進位計算：round() 會把 4.25 捨成 4.2，
    浮點數也可能把 4.05 算成 4.0。
    """
    totals = Review.objects.filter(reviewee=user).aggregate(
        total=Sum("stars"), count=Count("pk")
    )
    if not totals["count"]:
        return RatingSummary(average=None, count=0)
    average = Decimal(totals["total"]) / totals["count"]
    return RatingSummary(
        average=average.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP),
        count=totals["count"],
    )


def received_reviews(user) -> QuerySet[Review]:
    """使用者收到的評價，依送出時間由新到舊（同 Q60、Q102）。"""
    return (
        Review.objects.filter(reviewee=user)
        .select_related("reviewer")
        .order_by("-created_at", "-pk")
    )


def has_open_orders(user):
    orders = my_orders(user)
    sync_orders(orders)
    return orders.exclude(
        status__in=[Order.Status.COMPLETED, Order.Status.CANCELLED]
    ).exists()


class OrderRejected(Exception):
    """這個帳號不能為這筆刊登下單。"""


class ListingUnavailable(Exception):
    """刊登已不開放購買，訂單不成立。"""


def place_order(listing: Listing, buyer, data: dict) -> Order:
    """成立一筆「待出貨」訂單，同時把刊登改成「交易中」。

    訂單是改變訂單與刊登狀態的唯一入口，兩筆資料在同一個 transaction 裡更新
    （Wiki「設計審查」第 2 條）。data 是 `OrderForm.cleaned_data`。
    """
    if buyer.pk == listing.seller_id or not buyer.can_buy():
        raise OrderRejected
    sync_shipping_deadlines(listing.orders.all())
    with transaction.atomic():
        if not listing.reserve():
            raise ListingUnavailable
        # SQLite 在保留刊登時取得寫入鎖，這時再確認買家，失敗就連同刊登一起回滾。
        if not User.objects.get(pk=buyer.pk).can_buy():
            listing.status = "上架中"
            raise OrderRejected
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
    """訂單已經不是「待出貨」，不能標記出貨或自行取消。"""


class NotOrderParty(Exception):
    """只有這筆訂單的買家或賣家能操作。"""


class MissingCancellationReason(ValueError):
    """手動取消必須填寫非空白原因。"""


class CancellationFailed(Exception):
    """刊登無法從「交易中」回到「上架中」，整筆取消必須撤回。"""


def cancellation_source(order: Order, user) -> str:
    """登入者是這筆訂單的買家還是賣家，記成取消方。"""
    if user.pk == order.buyer_id:
        return Order.CancellationSource.BUYER
    if user.pk == order.listing.seller_id:
        return Order.CancellationSource.SELLER
    raise NotOrderParty


def cancel_order(order: Order, user, reason: str) -> None:
    """取消待出貨的訂單，並在同一筆交易內恢復刊登。"""
    source = cancellation_source(order, user)
    reason = reason.strip()
    if not reason:
        raise MissingCancellationReason

    if not _cancel(order, source, reason):
        sync_shipping_deadlines(Order.objects.filter(pk=order.pk))
        raise OrderNotPendingShipment


def _shipping_limit():
    return timedelta(hours=settings.SHIPPING_DEADLINE_HOURS)


def _pending_order(order):
    return Order.objects.filter(pk=order.pk, status=Order.Status.PENDING_SHIPMENT)


@transaction.atomic
def _cancel(order, source, reason):
    pending = _pending_order(order)
    if source == Order.CancellationSource.SYSTEM:
        pending = pending.filter(placed_at=order.placed_at)
        cancelled_at = order.placed_at + _shipping_limit()
    else:
        cancelled_at = timezone.now()
        pending = pending.filter(placed_at__gt=cancelled_at - _shipping_limit())
    cancelled = pending.update(
        status=Order.Status.CANCELLED,
        cancelled_by=source,
        cancellation_reason=reason,
        cancelled_at=cancelled_at,
    )
    if not cancelled:
        return False
    released = Listing.objects.filter(pk=order.listing_id, status="交易中").update(
        status="上架中"
    )
    if not released:
        raise CancellationFailed
    return True


def sync_shipping_deadlines(
    orders: QuerySet[Order], *, now: datetime | None = None
) -> None:
    """補上逾期未出貨的取消，取消時間以各筆訂單的期限為準。"""
    now = now or timezone.now()
    limit = _shipping_limit()
    due = orders.filter(
        status=Order.Status.PENDING_SHIPMENT, placed_at__lte=now - limit
    )
    for order in due.only("listing_id", "placed_at"):
        try:
            _cancel(order, Order.CancellationSource.SYSTEM, "")
        except CancellationFailed:
            logger.exception(
                "訂單 %s 逾期取消失敗，刊登 %s 無法恢復上架", order.pk, order.listing_id
            )


def ship_order(order: Order, seller) -> Shipment:
    """把「待出貨」的訂單改成「運送中」，並建立「已出貨」的物流紀錄。"""
    if seller.pk != order.listing.seller_id:
        raise NotOrderSeller
    with transaction.atomic():
        pending = _pending_order(order)
        now = timezone.now()
        shipped = pending.filter(placed_at__gt=now - _shipping_limit()).update(
            status=Order.Status.SHIPPING
        )
        if shipped:
            # 模擬物流的單號：SIM、出貨日期，再接訂單編號，所以不會重複。
            return Shipment.objects.create(
                order=order,
                shipping=order.shipping,
                tracking_number=f"SIM{timezone.localtime(now):%Y%m%d}{order.pk:03d}",
                shipped_at=now,
            )

    sync_shipping_deadlines(Order.objects.filter(pk=order.pk))
    raise OrderNotPendingShipment


def _active_shipments(orders: QuerySet[Order]) -> QuerySet[Shipment]:
    return Shipment.objects.filter(
        order__in=orders.filter(status=Order.Status.SHIPPING),
        picked_up_at__isnull=True,
    )


def _start_transit(shipments: QuerySet[Shipment]) -> int:
    return shipments.filter(status=Shipment.Status.SHIPPED).update(
        status=Shipment.Status.IN_TRANSIT
    )


def _pick_up(shipments: QuerySet[Shipment], picked_up_at) -> bool:
    ready = shipments.filter(status=Shipment.Status.IN_TRANSIT)
    # 更新後物流就不再符合 ready，先保留要連動的訂單編號。
    order_ids = list(ready.values_list("order_id", flat=True))
    if not order_ids:
        return False
    with transaction.atomic():
        updated = ready.filter(order_id__in=order_ids).update(
            status=Shipment.Status.PICKED_UP, picked_up_at=picked_up_at
        )
        if updated:
            Order.objects.filter(
                pk__in=order_ids,
                status=Order.Status.SHIPPING,
                shipment__status=Shipment.Status.PICKED_UP,
            ).update(status=Order.Status.AWAITING_RECEIPT)
    return bool(updated)


def advance_shipment(shipment: Shipment) -> bool:
    """先補上到期轉換，再依畫面上的狀態推進一步。只有手動推進成功才回傳 True。"""
    orders = Order.objects.filter(pk=shipment.order_id)
    now = timezone.now()
    sync_shipments(orders, now=now, skip_due_precheck=True)
    active = _active_shipments(orders)
    if shipment.status == Shipment.Status.SHIPPED:
        return bool(_start_transit(active))
    if shipment.status == Shipment.Status.IN_TRANSIT:
        return _pick_up(active, now)
    return False


def sync_shipments(
    orders: QuerySet[Order],
    *,
    now: datetime | None = None,
    skip_due_precheck: bool = False,
) -> None:
    """依原出貨時間補上已到期的物流轉換（Q43）。"""
    now = now or timezone.now()
    transit = timedelta(hours=settings.SHIPMENT_TRANSIT_HOURS)
    pickup = timedelta(hours=settings.SHIPMENT_PICKUP_HOURS)
    active = _active_shipments(orders)
    due = active.filter(
        Q(status=Shipment.Status.SHIPPED, shipped_at__lte=now - transit)
        | Q(status=Shipment.Status.IN_TRANSIT, shipped_at__lte=now - pickup)
    )
    # 瀏覽時略過不必要的寫入。後台交易直接從條件更新開始，避免 SQLite 讀鎖升級衝突。
    if not skip_due_precheck and not due.exists():
        return
    _start_transit(active.filter(shipped_at__lte=now - transit))
    _pick_up(active.filter(shipped_at__lte=now - pickup), F("shipped_at") + pickup)


def receipt_deadline(shipment: Shipment) -> datetime | None:
    if shipment.picked_up_at is None:
        return None
    return shipment.picked_up_at + timedelta(hours=settings.RECEIPT_CONFIRMATION_HOURS)


class CompletionFailed(Exception):
    """刊登無法從「交易中」改為「已售出」。"""


def _complete_order(order: Order, completed_at: datetime) -> None:
    with transaction.atomic():
        completed = Order.objects.filter(
            pk=order.pk, status=Order.Status.AWAITING_RECEIPT
        ).update(status=Order.Status.COMPLETED, completed_at=completed_at)
        if not completed:
            return
        sold = Listing.objects.filter(pk=order.listing_id, status="交易中").update(
            status="已售出"
        )
        if not sold:
            raise CompletionFailed


def sync_orders(orders: QuerySet[Order], *, now: datetime | None = None) -> None:
    """用同一時間依序補上逾期取消、物流推進與收貨到期完成。"""
    now = now or timezone.now()
    sync_shipping_deadlines(orders, now=now)
    sync_shipments(orders, now=now)
    cutoff = now - timedelta(hours=settings.RECEIPT_CONFIRMATION_HOURS)
    due = orders.filter(
        status=Order.Status.AWAITING_RECEIPT, shipment__picked_up_at__lte=cutoff
    ).select_related("shipment")
    for order in due.only("listing_id", "shipment__picked_up_at"):
        try:
            _complete_order(order, receipt_deadline(order.shipment))
        except CompletionFailed:
            logger.exception(
                "訂單 %s 自動完成失敗，刊登 %s 無法改為已售出",
                order.pk,
                order.listing_id,
            )


def confirm_receipt(order: Order) -> bool:
    """回傳買家是否已手動確認，含重複送出。"""
    if not hasattr(order, "shipment"):
        return False
    deadline = receipt_deadline(order.shipment)
    if deadline is None:
        return False
    if order.status == Order.Status.AWAITING_RECEIPT:
        _complete_order(order, min(timezone.now(), deadline))
        order.refresh_from_db(fields=["status", "completed_at"])
    # 自動完成的時間等於期限，只有期限前完成才顯示買家確認的提示。
    return (
        order.status == Order.Status.COMPLETED
        and order.completed_at is not None
        and order.completed_at < deadline
    )


def can_dispute(order: Order) -> bool:
    if order.status != Order.Status.AWAITING_RECEIPT or not hasattr(order, "shipment"):
        return False
    deadline = receipt_deadline(order.shipment)
    return (
        deadline is not None
        and timezone.now() < deadline
        and not hasattr(order, "dispute")
    )


def open_dispute(order: Order, *, reason: str, photos: list) -> bool:
    saved = []
    try:
        with transaction.atomic():
            cutoff = timezone.now() - timedelta(
                hours=settings.RECEIPT_CONFIRMATION_HOURS
            )
            eligible = Order.objects.filter(
                pk=order.pk,
                status=Order.Status.AWAITING_RECEIPT,
                shipment__picked_up_at__gt=cutoff,
                dispute__isnull=True,
            )
            if not eligible.update(status=Order.Status.DISPUTED):
                return False
            dispute = Dispute.objects.create(order=order, reason=reason)
            for upload in photos:
                photo = DisputePhoto(dispute=dispute)
                photo.image.save(upload.name, upload, save=False)
                saved.append(photo.image)
                photo.save()
    except Exception:
        # 檔案儲存不會跟著資料庫回滾。
        for image in saved:
            try:
                image.delete(save=False)
            except OSError:
                logger.exception("訂單 %s 清除爭議照片失敗", order.pk)
        raise
    return True


class RulingFailed(Exception):
    """爭議或刊登的狀態和訂單對不上，整筆裁決必須撤回。"""


# 裁決結果對應的訂單與刊登狀態（Q47、F3）。
RULING_OUTCOMES = {
    Dispute.Ruling.SELLER: (Order.Status.COMPLETED, "已售出"),
    Dispute.Ruling.BUYER: (Order.Status.CANCELLED, "已下架"),
}


def resolve_dispute(dispute: Dispute, ruling: str, reason: str) -> str | None:
    """結束「爭議處理中」的訂單，回傳新的訂單狀態。

    已裁決或訂單已不在爭議中時回傳 None。買家有理時刊登改成「已下架」，
    不加管理員下架限制，賣家取回書後可以自行重新上架（F3、Q40）。
    """
    order_status, listing_status = RULING_OUTCOMES[ruling]
    now = timezone.now()
    ended_at = "completed_at" if ruling == Dispute.Ruling.SELLER else "cancelled_at"
    with transaction.atomic():
        ended = Order.objects.filter(
            pk=dispute.order_id, status=Order.Status.DISPUTED
        ).update(status=order_status, **{ended_at: now})
        if not ended:
            return None
        ruled = Dispute.objects.filter(pk=dispute.pk, ruling="").update(
            ruling=ruling, ruling_reason=reason, ruled_at=now
        )
        listing = Listing.objects.filter(
            pk=dispute.order.listing_id, status="交易中"
        ).update(status=listing_status)
        if not (ruled and listing):
            raise RulingFailed
    return order_status


def respond_to_dispute(order: Order, response: str) -> bool:
    pending = Dispute.objects.filter(
        order=order, order__status=Order.Status.DISPUTED, seller_response=""
    )
    return bool(pending.update(seller_response=response, responded_at=timezone.now()))
