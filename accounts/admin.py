from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .forms import UserAdminChangeForm, UserAdminCreationForm
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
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
