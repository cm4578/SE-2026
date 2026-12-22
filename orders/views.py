import logging
from functools import wraps
from math import ceil

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import DatabaseError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)

from accounts.models import RecipientInfo, User
from catalog.models import Listing
from config.notices import pop_notice

from .forms import (
    CancelOrderForm,
    DisputeForm,
    DisputeResponseForm,
    OrderForm,
    ReviewForm,
)
from .models import Order
from .services import (
    CancellationFailed,
    CompletionFailed,
    ListingUnavailable,
    NotOrderParty,
    NotOrderSeller,
    OrderNotPendingShipment,
    OrderRejected,
    active_review_deadline,
    can_dispute,
    cancel_order,
    cancellation_source,
    confirm_receipt,
    my_orders,
    open_dispute,
    place_order,
    rating_summary,
    receipt_deadline,
    received_reviews,
    respond_to_dispute,
    ship_order,
    submit_review,
    sync_orders,
    sync_shipping_deadlines,
)

logger = logging.getLogger(__name__)

MY_ORDERS_PAGE_SIZE = 10
REVIEWS_PAGE_SIZE = 10

# 個人檔案的收件資訊欄位，名稱和下單表單相同（F1）。
RECIPIENT_FIELDS = ("recipient_name", "phone", "pickup_store", "address")


def saved_recipient(user) -> dict[str, str]:
    """個人檔案存的收件資訊，只回傳有填的欄位，用來帶入下單表單（#21 驗收條件 2）。"""
    info = RecipientInfo.objects.filter(user=user).first()
    values = {name: getattr(info, name, "") for name in RECIPIENT_FIELDS}
    return {name: value for name, value in values.items() if value}


def order_notice_tag(order_pk: int) -> str:
    return f"order-{order_pk}"


def listing_unavailable(request, listing):
    # 連按兩次送出時，第二次會遇到自己剛成立的訂單，直接帶到那筆訂單。
    own_order = (
        Order.objects.filter(listing=listing, buyer=request.user)
        .exclude(status=Order.Status.CANCELLED)
        .first()
    )
    if own_order:
        return redirect("orders:detail", pk=own_order.pk)
    return render(request, "orders/unavailable.html")


@login_required
@require_http_methods(["GET", "POST"])
def order_create(request, listing_pk):
    listing = get_object_or_404(
        Listing.objects.select_related("book", "seller"), pk=listing_pk
    )
    # 回到刊登詳細頁說明不能下單的原因（Q73）。
    if request.user.pk == listing.seller_id or not request.user.can_buy():
        return redirect("catalog:listing_detail", pk=listing.pk)
    saved = saved_recipient(request.user)
    form = OrderForm(request.POST or None, listing=listing, initial=saved)
    # 買家打開下單頁之後賣家改了刊登：訂單不成立，顯示最新內容並提醒買家。
    current = str(listing.revision)
    changed = request.POST.get("revision", current) != current
    if request.method == "POST" and form.is_valid() and not changed:
        try:
            order = place_order(listing, request.user, form.cleaned_data)
        except ListingUnavailable:
            return listing_unavailable(request, listing)
        except OrderRejected:
            return redirect("catalog:listing_detail", pk=listing.pk)
        messages.success(request, "已下單", extra_tags=order_notice_tag(order.pk))
        return redirect("orders:detail", pk=order.pk)

    # 成立訂單時由 place_order 同步，只有要顯示表單時才在這裡同步。
    sync_shipping_deadlines(listing.orders.all())
    try:
        listing.refresh_from_db(
            fields=["status"], from_queryset=Listing.objects.filter(Listing.PUBLIC)
        )
    except Listing.DoesNotExist:
        if request.method == "POST":
            return listing_unavailable(request, listing)
        return render(request, "catalog/unavailable.html")
    return render(
        request,
        "orders/checkout.html",
        {
            "form": form,
            "listing": listing,
            "photo": listing.photos.first(),
            "prefilled": bool(saved),
            "changed": changed,
        },
    )


@login_required
@require_GET
def order_detail(request, pk):
    return render_order_detail(request, pk, CancelOrderForm())


def render_order_detail(
    request, pk, cancel_form, review_form=None, dispute_form=None, response_form=None
):
    order = get_my_orders(request, pk)
    if cancel_form.errors and order.status != Order.Status.PENDING_SHIPMENT:
        return redirect_cancel_not_pending(request, pk)
    is_buyer = request.user.pk == order.buyer_id
    if is_buyer and can_dispute(order):
        dispute_form = dispute_form or DisputeForm()
    elif dispute_form:
        return dispute_unavailable(request, pk)
    if not is_buyer and can_respond(order):
        response_form = response_form or DisputeResponseForm()
    elif response_form:
        return response_unavailable(request, pk)
    deadline = active_review_deadline(order, request.user)
    review = get_own_review(request, order)
    if deadline and not review:
        review_form = review_form or ReviewForm()
    elif review_form is not None:
        return redirect_review_unavailable(request, pk)
    shipment = getattr(order, "shipment", None)
    return render(
        request,
        "orders/detail.html",
        {
            "order": order,
            "is_buyer": is_buyer,
            "dispute_form": dispute_form,
            "response_form": response_form,
            "cancel_form": cancel_form,
            "review_form": review_form,
            "review": review,
            "review_deadline": deadline,
            "photo": order.listing.photos.first(),
            "shipment": shipment,
            "receipt_deadline": shipment and receipt_deadline(shipment),
            "notice": pop_notice(request, order_notice_tag(order.pk)),
            "nav_current": "orders",
        },
    )


def get_own_review(request, order):
    review = None
    if order.status == Order.Status.COMPLETED:
        review = order.reviews.filter(reviewer=request.user).first()
    return review


def get_my_orders(request, pk):
    orders = my_orders(request.user).filter(pk=pk)
    sync_orders(orders)
    order = get_object_or_404(
        orders.select_related(
            "listing__book", "listing__seller", "buyer", "shipment", "dispute"
        )
    )
    return order


def requested_page(value) -> int:
    try:
        return max(int(value), 1)
    except (TypeError, ValueError):
        return 1


@require_GET
def user_reviews(request, pk):
    """公開評價頁：訪客也能看，帳號刪除後照常顯示，名稱改成「已刪除的使用者」。"""
    reviewee = get_object_or_404(User, pk=pk)
    rating = rating_summary(reviewee)
    # 「看更多評價」的做法同我的訂單：第 N 頁顯示前 10×N 筆（Q95）。
    last_page = max(ceil(rating.count / REVIEWS_PAGE_SIZE), 1)
    page = min(requested_page(request.GET.get("page")), last_page)
    shown = page * REVIEWS_PAGE_SIZE
    return render(
        request,
        "orders/user_reviews.html",
        {
            "reviewee": reviewee,
            "rating": rating,
            "reviews": list(received_reviews(reviewee)[:shown]),
            "next_page": page + 1 if shown < rating.count else None,
        },
    )


@login_required
@require_GET
def order_list(request):
    # 篩選與「看更多訂單」的做法同首頁：第 N 頁顯示前 10×N 筆（Q95）。
    status = request.GET.get("status")
    if status not in Order.Status.values:
        status = ""
    orders = my_orders(request.user)
    sync_orders(orders)
    if status:
        orders = orders.filter(status=status)
    total = orders.count()
    last_page = max(ceil(total / MY_ORDERS_PAGE_SIZE), 1)
    page = min(requested_page(request.GET.get("page")), last_page)
    shown = page * MY_ORDERS_PAGE_SIZE
    return render(
        request,
        "orders/list.html",
        {
            "orders": list(
                orders.select_related("listing__book")
                .prefetch_related("listing__photos")
                .order_by("-placed_at", "-pk")[:shown]
            ),
            "status": status,
            "statuses": Order.Status.values,
            "next_page": page + 1 if shown < total else None,
            "nav_current": "orders",
        },
    )


def login_required_to_detail(view):
    """未登入時先登入，登入後回到訂單詳情。

    訂單操作只接受 POST。用 `login_required` 的話，登入後會用 GET 開啟原網址，
    得到 405。
    """

    @wraps(view)
    def wrapper(request, pk):
        if not request.user.is_authenticated:
            return redirect_to_login(reverse("orders:detail", args=[pk]))
        return view(request, pk)

    return wrapper


@login_required_to_detail
@require_POST
def order_ship(request, pk):
    tag = order_notice_tag(pk)
    try:
        order = get_object_or_404(Order.objects.select_related("listing"), pk=pk)
        ship_order(order, request.user)
    except NotOrderSeller:
        raise Http404 from None
    except OrderNotPendingShipment:
        messages.error(
            request, "這筆訂單已經不是「待出貨」，無法標記出貨。", extra_tags=tag
        )
    except DatabaseError:
        logger.exception("訂單 %s 標記出貨失敗", pk)
        messages.error(request, "標記出貨失敗，請稍後再試。", extra_tags=tag)
    else:
        messages.success(request, "已標記出貨", extra_tags=tag)
    return redirect("orders:detail", pk=pk)


@login_required_to_detail
@require_POST
def order_confirm_receipt(request, pk):
    tag = order_notice_tag(pk)
    orders = Order.objects.filter(pk=pk, buyer=request.user)
    try:
        sync_orders(orders)
        order = get_object_or_404(orders.select_related("shipment"))
        confirmed = confirm_receipt(order)
    except (CompletionFailed, DatabaseError):
        logger.exception("訂單 %s 確認收貨失敗", pk)
        messages.error(request, "確認收貨失敗，請稍後再試。", extra_tags=tag)
    else:
        if confirmed:
            messages.success(request, "已確認收貨", extra_tags=tag)
    return redirect("orders:detail", pk=pk)


def cancelled_by(order, user) -> bool:
    """訂單是否已經由這位使用者取消，例如連按兩次「確認取消訂單」的第二次。"""
    order.refresh_from_db(fields=["status", "cancelled_by"])
    return order.status == Order.Status.CANCELLED and order.cancelled_by == (
        cancellation_source(order, user)
    )


def redirect_cancel_not_pending(request, pk):
    messages.error(
        request,
        "這筆訂單已經不是「待出貨」，無法取消訂單。",
        extra_tags=order_notice_tag(pk),
    )
    return redirect("orders:detail", pk=pk)


@login_required_to_detail
@require_POST
def order_cancel(request, pk):
    form = CancelOrderForm(request.POST)
    if not form.is_valid():
        return render_order_detail(request, pk, form)
    tag = order_notice_tag(pk)
    try:
        order = get_object_or_404(Order.objects.select_related("listing"), pk=pk)
        cancel_order(order, request.user, form.cleaned_data["reason"])
    except NotOrderParty:
        raise Http404 from None
    except OrderNotPendingShipment:
        if not cancelled_by(order, request.user):
            return redirect_cancel_not_pending(request, pk)
        messages.success(request, "已取消訂單", extra_tags=tag)
    except (CancellationFailed, DatabaseError):
        logger.exception("訂單 %s 取消失敗", pk)
        messages.error(request, "取消訂單失敗，請稍後再試。", extra_tags=tag)
    else:
        messages.success(request, "已取消訂單", extra_tags=tag)
    return redirect("orders:detail", pk=pk)


def redirect_review_unavailable(request, pk):
    messages.error(
        request, "這筆訂單目前無法再送出評價。", extra_tags=order_notice_tag(pk)
    )
    return redirect("orders:detail", pk=pk)


def dispute_unavailable(request, pk):
    messages.error(
        request, "這筆訂單目前無法提出書況爭議。", extra_tags=order_notice_tag(pk)
    )
    return redirect("orders:detail", pk=pk)


@login_required_to_detail
@require_POST
def order_review(request, pk):
    form = ReviewForm(request.POST)
    if not form.is_valid():
        return render_order_detail(request, pk, CancelOrderForm(), form)
    tag = order_notice_tag(pk)
    try:
        orders = my_orders(request.user).filter(pk=pk)
        sync_orders(orders)
        order = get_object_or_404(orders.select_related("listing__seller", "buyer"))
        if not submit_review(order, request.user, **form.cleaned_data):
            return redirect_review_unavailable(request, pk)
    except DatabaseError:
        logger.exception("訂單 %s 送出評價失敗", pk)
        messages.error(request, "送出評價失敗，請稍後再試。", extra_tags=tag)
    else:
        messages.success(request, "已送出評價", extra_tags=tag)
    return redirect("orders:detail", pk=pk)


@login_required_to_detail
@require_POST
def order_dispute(request, pk):
    tag = order_notice_tag(pk)
    orders = Order.objects.filter(pk=pk, buyer=request.user)
    try:
        sync_orders(orders)
        order = get_object_or_404(orders.select_related("shipment", "dispute"))
        if not can_dispute(order):
            return dispute_unavailable(request, pk)
        form = DisputeForm(request.POST, request.FILES)
        if not form.is_valid():
            return render_order_detail(
                request, pk, CancelOrderForm(), dispute_form=form
            )
        if not open_dispute(order, **form.cleaned_data):
            return dispute_unavailable(request, pk)
    except (DatabaseError, OSError):
        logger.exception("訂單 %s 提出書況爭議失敗", pk)
        messages.error(request, "提出書況爭議失敗，請稍後再試。", extra_tags=tag)
    else:
        messages.success(request, "已提出書況爭議", extra_tags=tag)
    return redirect("orders:detail", pk=pk)


def can_respond(order):
    return (
        order.status == Order.Status.DISPUTED
        and hasattr(order, "dispute")
        and not order.dispute.seller_response
    )


def response_unavailable(request, pk):
    messages.error(
        request, "這筆訂單目前無法回應書況爭議。", extra_tags=order_notice_tag(pk)
    )
    return redirect("orders:detail", pk=pk)


@login_required_to_detail
@require_POST
def order_dispute_response(request, pk):
    tag = order_notice_tag(pk)
    try:
        order = get_object_or_404(
            Order.objects.select_related("dispute"), pk=pk, listing__seller=request.user
        )
        if not can_respond(order):
            return response_unavailable(request, pk)
        form = DisputeResponseForm(request.POST)
        if not form.is_valid():
            return render_order_detail(
                request, pk, CancelOrderForm(), response_form=form
            )
        if not respond_to_dispute(order, form.cleaned_data["response"]):
            return response_unavailable(request, pk)
    except DatabaseError:
        logger.exception("訂單 %s 回應書況爭議失敗", pk)
        messages.error(request, "回應書況爭議失敗，請稍後再試。", extra_tags=tag)
    else:
        messages.success(request, "已回應書況爭議", extra_tags=tag)
    return redirect("orders:detail", pk=pk)
