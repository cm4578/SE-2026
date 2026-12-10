from math import ceil

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)

from accounts.models import RecipientInfo
from catalog.models import Listing

from .forms import OrderForm
from .models import Order
from .services import (
    ListingUnavailable,
    NotOrderSeller,
    OrderNotPendingShipment,
    OrderRejected,
    place_order,
    ship_order,
)

MY_ORDERS_PAGE_SIZE = 10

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
    # 自己的刊登或 Email 未驗證：回到刊登詳細頁，那裡會說明原因（Q73）。
    if request.user.pk == listing.seller_id or not request.user.can_buy():
        return redirect("catalog:listing_detail", pk=listing.pk)
    if request.method == "GET" and listing.status != "上架中":
        return render(request, "catalog/unavailable.html")
    saved = saved_recipient(request.user)
    form = OrderForm(request.POST or None, listing=listing, initial=saved)
    if request.method == "POST":
        if listing.status != "上架中":
            return listing_unavailable(request, listing)
        if form.is_valid():
            try:
                order = place_order(listing, request.user, form.cleaned_data)
            except ListingUnavailable:
                return listing_unavailable(request, listing)
            except OrderRejected:
                return redirect("catalog:listing_detail", pk=listing.pk)
            messages.success(request, "已下單", extra_tags=order_notice_tag(order.pk))
            return redirect("orders:detail", pk=order.pk)
    return render(
        request,
        "orders/checkout.html",
        {
            "form": form,
            "listing": listing,
            "photo": listing.photos.first(),
            "prefilled": bool(saved),
        },
    )


def pop_notice(request, tag: str):
    """取出這個頁面的提示，其他頁面的提示放回去，留給它們自己的頁面顯示。"""
    notice = None
    for message in messages.get_messages(request):
        if message.extra_tags == tag:
            notice = message
        else:
            messages.add_message(
                request, message.level, message.message, extra_tags=message.extra_tags
            )
    return notice


@login_required
@require_GET
def order_detail(request, pk):
    order = get_object_or_404(
        Order.objects.select_related(
            "listing__book", "listing__seller", "buyer", "shipment"
        ),
        pk=pk,
    )
    is_buyer = request.user.pk == order.buyer_id
    if not is_buyer and request.user.pk != order.listing.seller_id:
        raise Http404
    return render(
        request,
        "orders/detail.html",
        {
            "order": order,
            "is_buyer": is_buyer,
            "photo": order.listing.photos.first(),
            "shipment": getattr(order, "shipment", None),
            "notice": pop_notice(request, order_notice_tag(order.pk)),
            "nav_current": "orders",
        },
    )


def requested_page(value) -> int:
    try:
        return max(int(value), 1)
    except (TypeError, ValueError):
        return 1


@login_required
@require_GET
def order_list(request):
    # 篩選與「看更多訂單」的做法同首頁：第 N 頁顯示前 10×N 筆（Q95）。
    status = request.GET.get("status")
    if status not in Order.Status.values:
        status = ""
    orders = Order.objects.filter(
        Q(buyer=request.user) | Q(listing__seller=request.user)
    )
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


@login_required
@require_POST
def order_ship(request, pk):
    order = get_object_or_404(Order.objects.select_related("listing"), pk=pk)
    tag = order_notice_tag(order.pk)
    try:
        ship_order(order, request.user)
    except NotOrderSeller:
        raise Http404 from None
    except OrderNotPendingShipment:
        messages.error(
            request, "這筆訂單已經不是「待出貨」，無法標記出貨。", extra_tags=tag
        )
    else:
        messages.success(request, "已標記出貨", extra_tags=tag)
    return redirect("orders:detail", pk=order.pk)
