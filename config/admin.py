from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.http import HttpRequest


class PlatformAdminAuthenticationForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user) -> None:
        # 不是管理員就在表單擋下，不要建立登入狀態（PR #69 審查）。
        if not user.is_active or not user.is_admin():
            raise ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
                params={"username": self.username_field.verbose_name},
            )


class PlatformAdminSite(AdminSite):
    login_form = PlatformAdminAuthenticationForm

    def has_permission(self, request: HttpRequest) -> bool:
        # 後台與所有管理操作只開放給管理員（#28），角色判斷交給帳號模組。
        # `AnonymousUser` 沒有 `is_admin()`，所以必須先確認已登入再呼叫。
        user = request.user
        return user.is_authenticated and user.is_active and user.is_admin()
