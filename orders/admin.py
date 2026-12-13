from django.contrib import admin

from .models import Order, Shipment
from .services import sync_shipments


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = (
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
        if request.method == "GET":
            sync_shipments(Order.objects.all())
        return super().changelist_view(request, extra_context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if request.method == "GET" and object_id.isdecimal():
            sync_shipments(Order.objects.filter(shipment__pk=object_id))
        return super().change_view(request, object_id, form_url, extra_context)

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
