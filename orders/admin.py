import logging

from django.contrib import admin, messages
from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from django.views.decorators.http import require_POST

from backoffice.models import AdminLog
from backoffice.services import record_admin_action
from catalog.models import CONDITION_GRADES

from .forms import DisputeRulingForm
from .models import Dispute, Order, Shipment
from .services import RulingFailed, advance_shipment, resolve_dispute, sync_orders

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
    readonly_fields = (*list_display, "shipment_link", "dispute_link")
    fields = readonly_fields
    actions = None

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related(
                "listing__book", "listing__seller", "buyer", "shipment", "dispute"
            )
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

    @admin.display(description="書況爭議")
    def dispute_link(self, obj):
        dispute = getattr(obj, "dispute", None)
        if dispute is None:
            return None
        url = reverse("admin:orders_dispute_change", args=[dispute.pk])
        return format_html('<a href="{}">爭議編號 {}</a>', url, dispute.pk)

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


def photo_links(images, alt):
    return format_html_join(
        "",
        '<a href="{0}"><img src="{0}" alt="{1}第 {2} 張" width="160" height="160"'
        ' style="object-fit: contain"></a> ',
        ((image.url, alt, number) for number, image in enumerate(images, 1)),
    )


def is_pending(dispute):
    return not dispute.ruling and dispute.order.status == Order.Status.DISPUTED


@admin.register(Dispute)
class DisputeAdmin(admin.ModelAdmin):
    list_display = (
        "dispute_number",
        "order_number",
        "listing",
        "created_at",
        "ruling_result",
    )
    fieldsets = [
        (
            None,
            {
                "fields": [
                    "dispute_number",
                    "order_link",
                    "order_status",
                    "buyer",
                    "seller",
                    "created_at",
                ]
            },
        ),
        ("原刊登", {"fields": ["listing", "condition", "notes", "listing_photos"]}),
        ("買家開案", {"fields": ["reason", "dispute_photos"]}),
        ("賣家回應", {"fields": ["response", "responded_at"]}),
    ]
    ruling_fieldset = (
        "裁決",
        {"fields": ["ruling_result", "ruling_reason", "ruled_at"]},
    )
    readonly_fields = tuple(
        dict.fromkeys(
            field
            for _, options in (*fieldsets, ruling_fieldset)
            for field in options["fields"]
        )
    )
    actions = None

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related(
                "order__listing__book", "order__listing__seller", "order__buyer"
            )
        )

    def get_fieldsets(self, request, obj=None):
        if obj is not None and obj.ruling:
            return [*self.fieldsets, self.ruling_fieldset]
        return self.fieldsets

    def change_view(self, request, object_id, form_url="", extra_context=None):
        dispute = self.get_object(request, object_id)
        if dispute is not None and is_pending(dispute):
            extra_context = {
                **(extra_context or {}),
                "ruling_form": DisputeRulingForm(),
            }
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.display(description="爭議編號")
    def dispute_number(self, obj):
        return obj.pk

    @admin.display(description="訂單編號")
    def order_number(self, obj):
        return obj.order_id

    @admin.display(description="訂單")
    def order_link(self, obj):
        url = reverse("admin:orders_order_change", args=[obj.order_id])
        return format_html('<a href="{}">訂單編號 {}</a>', url, obj.order_id)

    @admin.display(description="訂單狀態")
    def order_status(self, obj):
        return obj.order.status

    @admin.display(description="買家")
    def buyer(self, obj):
        return f"{obj.order.buyer.display_name}（編號 {obj.order.buyer_id}）"

    @admin.display(description="賣家")
    def seller(self, obj):
        return f"{obj.order.seller.display_name}（編號 {obj.order.seller.pk}）"

    @admin.display(description="刊登")
    def listing(self, obj):
        return f"{obj.order.listing.book.title}（編號 {obj.order.listing_id}）"

    @admin.display(description="書況")
    def condition(self, obj):
        name, description = CONDITION_GRADES[obj.order.listing.condition]
        return f"{name}：{description}"

    @admin.display(description="書況補充說明")
    def notes(self, obj):
        return obj.order.listing.notes or "未填寫"

    @admin.display(description="刊登照片")
    def listing_photos(self, obj):
        photos = obj.order.listing.photos.all()
        return photo_links((photo.image for photo in photos), "刊登照片")

    @admin.display(description="書況實拍照")
    def dispute_photos(self, obj):
        photos = obj.photos.all()
        return photo_links((photo.image for photo in photos), "書況實拍照")

    @admin.display(description="賣家回應")
    def response(self, obj):
        if obj.seller_response:
            return obj.seller_response
        return "賣家未在裁決前回應。" if obj.ruling else "賣家尚未回應。"

    @admin.display(description="裁決結果")
    def ruling_result(self, obj):
        return obj.ruling or "待裁決"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        resolve = path(
            "<int:pk>/resolve/",
            self.admin_site.admin_view(require_POST(self.resolve)),
            name="orders_dispute_resolve",
        )
        return [resolve, *super().get_urls()]

    def resolve(self, request, pk):
        dispute = get_object_or_404(self.get_queryset(request), pk=pk)
        form = DisputeRulingForm(request.POST)
        if not form.is_valid():
            for errors in form.errors.values():
                for error in errors:
                    self.message_user(request, error, messages.ERROR)
            return redirect("admin:orders_dispute_change", pk)
        try:
            status = _resolve_and_log(dispute, request.user, **form.cleaned_data)
        except (RulingFailed, DatabaseError):
            logger.exception("爭議 %s 裁決失敗", pk)
            self.message_user(request, "裁決失敗，請稍後再試。", messages.ERROR)
        else:
            if status:
                ruling = form.cleaned_data["ruling"]
                self.message_user(
                    request,
                    f"已裁決{ruling}，訂單改為「{status}」。",
                    messages.SUCCESS,
                )
            else:
                self.message_user(
                    request,
                    "這筆爭議已經裁決，或訂單已經不是「爭議處理中」，無法裁決。",
                    messages.ERROR,
                )
        return redirect("admin:orders_dispute_change", pk)


@transaction.atomic
def _resolve_and_log(dispute, actor, ruling, reason):
    status = resolve_dispute(dispute, ruling, reason)
    if status is None:
        return None
    record_admin_action(
        actor=actor,
        action=AdminLog.Action.RESOLVE_DISPUTE,
        target_type="爭議",
        target_id=dispute.pk,
        result="成功",
        before_state=Order.Status.DISPUTED,
        after_state=status,
    )
    return status
