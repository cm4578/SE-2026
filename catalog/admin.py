from django.contrib import admin

from backoffice.models import AdminLog
from backoffice.services import record_admin_action

from .models import Category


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
