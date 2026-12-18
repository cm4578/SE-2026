from django.contrib import admin, messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect

from backoffice.models import AdminLog
from backoffice.services import record_admin_action
from orders.models import Order
from orders.services import sync_orders

from .models import Category, Listing


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    fields = ("name",)
    ordering = ("pk",)
    actions = None

    def get_queryset(self, request):
        # 0002_categories 固定用編號 1 到 8 建立預設分類，更名後仍能用編號辨識。
        return super().get_queryset(request).filter(pk__range=(1, 8))

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if "name" not in form.changed_data:
            return
        super().save_model(request, obj, form, change)
        record_admin_action(
            actor=request.user,
            action=AdminLog.Action.EDIT_CATEGORY,
            target_type="分類",
            target_id=obj.pk,
            result="成功",
            before_state=form.initial["name"],
            after_state=obj.name,
        )

    def log_change(self, request, obj, message):
        # Django 也會為沒有變更的送出寫入歷史紀錄，此時變更清單是空的。
        if message:
            return super().log_change(request, obj, message)


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = (
        "listing_number",
        "title",
        "seller_info",
        "status",
        "admin_restricted",
    )
    list_select_related = ("book", "seller")
    readonly_fields = (*list_display, "admin_removal_reason")
    fields = readonly_fields
    actions = None

    def changelist_view(self, request, extra_context=None):
        if request.method == "GET" and self.has_view_or_change_permission(request):
            sync_orders(Order.objects.all())
        return super().changelist_view(request, extra_context)

    @admin.display(description="刊登編號")
    def listing_number(self, obj):
        return obj.pk

    @admin.display(description="書名")
    def title(self, obj):
        return obj.book.title

    @admin.display(description="賣家")
    def seller_info(self, obj):
        return f"{obj.seller.display_name}（編號 {obj.seller_id}）"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if object_id.isdecimal() and self.has_view_or_change_permission(request):
            sync_orders(Order.objects.filter(listing_id=object_id))
        operation = request.POST.get("operation")
        if request.method != "POST" or operation not in ("remove", "lift"):
            return super().change_view(request, object_id, form_url, extra_context)
        listing = self.get_object(request, object_id)
        if listing is None:
            raise Http404
        reason = request.POST.get("reason", "").strip()
        if operation == "remove" and not reason:
            self.message_user(request, "請填寫下架原因。", messages.ERROR)
        elif self.update_restriction(request, listing, operation, reason):
            message = (
                "已下架刊登。"
                if operation == "remove"
                else "已解除下架限制，刊登仍為已下架。"
            )
            self.message_user(request, message, messages.SUCCESS)
        elif operation == "remove":
            self.message_user(request, "只有上架中的刊登可以下架。", messages.ERROR)
        else:
            self.message_user(request, "目前無法解除下架限制。", messages.ERROR)
        return redirect("admin:catalog_listing_change", listing.pk)

    @transaction.atomic
    def update_restriction(self, request, listing, operation, reason):
        target = Listing.objects.filter(pk=listing.pk)
        if operation == "remove":
            action = AdminLog.Action.REMOVE_LISTING
            before, after = "上架中", "已下架"
            updated = target.filter(status="上架中", admin_restricted=False).update(
                status="已下架", admin_restricted=True, admin_removal_reason=reason
            )
        else:
            action = AdminLog.Action.LIFT_RESTRICTION
            before, after = "限制中", "已解除"
            updated = target.filter(status="已下架", admin_restricted=True).update(
                admin_restricted=False
            )
        if not updated:
            return False
        record_admin_action(
            actor=request.user,
            action=action,
            target_type="刊登",
            target_id=listing.pk,
            result="成功",
            before_state=before,
            after_state=after,
        )
        # 刊登只保存最近一次原因，每次下架的原因留在這筆刊登的歷史紀錄（Q110）。
        message = f"{action.label}：{reason}" if operation == "remove" else action.label
        self.log_change(request, listing, message)
        return True
