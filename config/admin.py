from django.contrib.admin import AdminSite
from django.http import HttpRequest


class PlatformAdminSite(AdminSite):
    def has_permission(self, request: HttpRequest) -> bool:
        # 後台與所有管理操作只開放給管理員（#28），角色判斷交給帳號模組。
        user = request.user
        return user.is_active and user.is_admin()
