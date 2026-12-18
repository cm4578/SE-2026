import logging

from django.contrib import admin, messages
from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from backoffice.models import AdminLog
from backoffice.services import record_admin_action

from .models import Order, Shipment
from .services import advance_shipment, sync_orders

logger = logging.getLogger(__name__)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "listing_info",
        "buyer_info",
        "seller_info",
        "status",
    )
    readonly_fields = (*list_display, "shipment_link")
    fields = readonly_fields
    actions = None

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("listing__book", "listing__seller", "buyer", "shipment")
        )

    def changelist_view(self, request, extra_context=None):
        if request.method == "GET" and self.has_view_or_change_permission(request):
            sync_orders(Order.objects.all())
        return super().changelist_view(request, extra_context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if (
            request.method == "GET"
            and object_id.isdecimal()
            and self.has_view_or_change_permission(request)
        ):
            sync_orders(Order.objects.filter(pk=object_id))
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.display(description="訂單編號")
    def order_number(self, obj):
        return obj.pk

    @admin.display(description="刊登")
    def listing_info(self, obj):
        return f"{obj.listing.book.title}（編號 {obj.listing_id}）"

    @admin.display(description="買家")
    def buyer_info(self, obj):
        return f"{obj.buyer.display_name}（編號 {obj.buyer_id}）"

    @admin.display(description="賣家")
    def seller_info(self, obj):
        return f"{obj.seller.display_name}（編號 {obj.seller.pk}）"

    @admin.display(description="物流")
    def shipment_link(self, obj):
        shipment = getattr(obj, "shipment", None)
        if shipment is None:
            return None
        url = reverse("admin:orders_shipment_change", args=[shipment.pk])
        return format_html('<a href="{}">物流編號 {}</a>', url, shipment.pk)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = (
        "shipment_number",
        "tracking_number",
        "order_number",
        "order_status",
        "status",
        "shipped_at",
        "picked_up_at",
    )
    readonly_fields = (*list_display, "shipping")
    fields = readonly_fields
    actions = None

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("order")

    def changelist_view(self, request, extra_context=None):
        if request.method == "GET" and self.has_view_or_change_permission(request):
            sync_orders(Order.objects.all())
        return super().changelist_view(request, extra_context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if (
            request.method == "GET"
            and object_id.isdecimal()
            and self.has_view_or_change_permission(request)
        ):
            sync_orders(Order.objects.filter(shipment__pk=object_id))
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.display(description="物流編號")
    def shipment_number(self, obj):
        return obj.pk

    @admin.display(description="訂單編號")
    def order_number(self, obj):
        return obj.order_id

    @admin.display(description="訂單狀態")
    def order_status(self, obj):
        return obj.order.status

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        advance = path(
            "<int:pk>/advance/",
            self.admin_site.admin_view(require_POST(self.advance)),
            name="orders_shipment_advance",
        )
        return [advance, *super().get_urls()]

    def advance(self, request, pk):
        try:
            shipment = get_object_or_404(self.get_queryset(request), pk=pk)
            status = _advance_and_log(
                shipment, request.user, request.POST.get("expected_status")
            )
        except DatabaseError:
            logger.exception("推進物流失敗")
            self.message_user(request, "推進物流失敗，請稍後再試。", messages.ERROR)
        else:
            if status:
                self.message_user(
                    request, f"物流已推進至「{status}」。", messages.SUCCESS
                )
            else:
                self.message_user(
                    request,
                    "無法推進物流，請確認目前的訂單和物流狀態。",
                    messages.ERROR,
                )
        return redirect("admin:orders_shipment_change", pk)


@transaction.atomic
def _advance_and_log(shipment, actor, expected_status):
    next_status = shipment.next_status
    if shipment.status != expected_status or not next_status:
        return None
    if not advance_shipment(shipment):
        return None
    record_admin_action(
        actor=actor,
        action=AdminLog.Action.ADVANCE_SHIPMENT,
        target_type="物流",
        target_id=shipment.pk,
        result="成功",
        before_state=shipment.status,
        after_state=next_status,
    )
    return next_status
