from django.contrib import admin
from django.contrib.admin.actions import delete_selected
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import transaction

from backoffice.models import AdminLog
from backoffice.services import record_admin_action

from .forms import UserAdminChangeForm, UserAdminCreationForm
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Django 在 delete_queryset 前就寫入 LogEntry，交易須涵蓋整個批次刪除動作。
    actions = [transaction.atomic(delete_selected)]
    add_form = UserAdminCreationForm
    form = UserAdminChangeForm
    ordering = ["email"]
    list_display = [
        "email",
        "nickname",
        "first_name",
        "last_name",
        "email_verified",
        "is_staff",
    ]
    search_fields = ["email", "first_name", "last_name"]
    fieldsets = [
        (None, {"fields": ["email", "password", "email_verified"]}),
        ("個人資料", {"fields": ["nickname", "first_name", "last_name"]}),
        (
            "權限",
            {
                "fields": [
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ]
            },
        ),
        ("重要日期", {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [
        (
            None,
            {
                "classes": ["wide"],
                "fields": ["email", "password1", "password2"],
            },
        ),
    ]

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        if obj is None:
            return readonly_fields
        # 變更 Email 留到後續（PO 決定 Q4）。在後台改 Email 時，新地址會沿用
        # 舊地址的驗證狀態，寄到舊地址的驗證連結也還能用，所以只能查看。
        return [*readonly_fields, "email"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # 切換 is_active（能否登入）要留紀錄（Q101）。新增帳號的表單沒有這個欄位。
        if change and "is_active" in form.changed_data:
            _record_activation_change(request.user, obj)

    def delete_model(self, request, obj):
        # Django 刪除物件後會清空主鍵。
        user_id = obj.pk
        super().delete_model(request, obj)
        _record_user_deletion(request.user, user_id, obj.is_active)

    def delete_queryset(self, request, queryset):
        targets = list(queryset.values_list("pk", "is_active"))
        super().delete_queryset(request, queryset)
        for user_id, is_active in targets:
            _record_user_deletion(request.user, user_id, is_active)


def _record_user_deletion(actor: User, user_id: int, is_active: bool) -> None:
    record_admin_action(
        actor=actor,
        action=AdminLog.Action.DELETE_USER,
        target_type="使用者",
        target_id=user_id,
        result="成功",
        before_state="啟用" if is_active else "停用",
        after_state="已刪除",
    )


def _record_activation_change(actor: User, user: User) -> None:
    record_admin_action(
        actor=actor,
        action=(
            AdminLog.Action.ACTIVATE_USER
            if user.is_active
            else AdminLog.Action.DEACTIVATE_USER
        ),
        target_type="使用者",
        target_id=user.pk,
        result="成功",
        before_state="停用" if user.is_active else "啟用",
        after_state="啟用" if user.is_active else "停用",
    )
