from uuid import uuid4

from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminPasswordChangeForm
from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import path
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from backoffice.models import AdminLog
from backoffice.services import record_admin_action
from catalog.models import Listing
from orders.services import has_open_orders

from .forms import UserAdminChangeForm, UserAdminCreationForm
from .models import User


class DeletionBlocked(Exception):
    pass


class AccountDeleted(Exception):
    pass


def _update_user(user, **changes):
    current = User.objects.filter(pk=user.pk, is_deleted=False)
    # 只改群組或權限時沒有帳號欄位可寫，仍須在 Django 儲存關聯前檢查。
    matched = current.update(**changes) if changes else current.exists()
    if not matched:
        raise AccountDeleted


class UserAdminPasswordChangeForm(AdminPasswordChangeForm):
    def save(self, commit=True):
        user = super().save(commit=False)
        if commit:
            _update_user(user, password=user.password)
        return user


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    actions = ["delete_selected"]
    add_form = UserAdminCreationForm
    form = UserAdminChangeForm
    change_password_form = UserAdminPasswordChangeForm
    ordering = ["email"]
    list_display = [
        "email",
        "nickname",
        "first_name",
        "last_name",
        "email_verified",
        "role",
        "is_suspended",
        "pending_deletion",
    ]
    search_fields = ["nickname", "email"]
    search_help_text = "搜尋暱稱或註冊 Email"

    fieldsets = [
        (
            None,
            {"fields": ["suspension_status", "email", "password", "email_verified"]},
        ),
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

    def get_search_results(self, request, queryset, search_term):
        keyword = search_term.strip()
        if keyword:
            queryset = queryset.filter(
                Q(nickname__icontains=keyword) | Q(email__icontains=keyword)
            )
        return queryset, False

    @admin.display(description="角色")
    def role(self, obj):
        return "管理員" if obj.is_admin() else "一般使用者"

    @admin.display(description="停權狀態")
    def suspension_status(self, obj):
        return "停權中" if obj.is_suspended else "正常"

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        if obj is None:
            return readonly_fields
        # 變更 Email 留到後續（PO 決定 Q4）。在後台改 Email 時，新地址會沿用
        # 舊地址的驗證狀態，寄到舊地址的驗證連結也還能用，所以只能查看。
        return [*readonly_fields, "email", "suspension_status"]

    def get_urls(self):
        view = self.admin_site.admin_view(
            require_http_methods(["GET", "POST"])(self.suspension_view)
        )
        return [
            path(
                "<int:object_id>/suspend/",
                view,
                {"suspend": True},
                name="accounts_user_suspend",
            ),
            path(
                "<int:object_id>/unsuspend/",
                view,
                {"suspend": False},
                name="accounts_user_unsuspend",
            ),
            *super().get_urls(),
        ]

    def suspension_view(self, request, object_id, suspend):
        user = self.get_object(request, object_id)
        if user is None:
            raise Http404
        if not self.has_change_permission(request, user) or (
            suspend and user.is_admin()
        ):
            raise PermissionDenied
        if request.method == "POST":
            self._set_suspension(request, user, suspend)
            return redirect("admin:accounts_user_change", user.pk)
        context = {
            **self.admin_site.each_context(request),
            "title": "停權使用者" if suspend else "解除停權",
            "opts": self.opts,
            "target": user,
            "suspend": suspend,
        }
        return render(request, "accounts/confirm_suspension.html", context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        try:
            return super().change_view(request, object_id, form_url, extra_context)
        except AccountDeleted:
            return self._deleted_response(request)

    @transaction.atomic
    def _set_suspension(self, request, user, suspended):
        target = User.objects.filter(
            pk=user.pk, is_deleted=False, is_suspended=not suspended
        )
        if suspended:
            target = target.exclude(is_staff=True, is_superuser=True)
        if not target.update(is_suspended=suspended):
            self.message_user(request, "帳號狀態已變更，未執行操作。", messages.WARNING)
            return
        action = (
            AdminLog.Action.SUSPEND_USER
            if suspended
            else AdminLog.Action.UNSUSPEND_USER
        )
        record_admin_action(
            actor=request.user,
            action=action,
            target_type="使用者",
            target_id=user.pk,
            result="成功",
            before_state="正常" if suspended else "停權",
            after_state="停權" if suspended else "正常",
        )
        self.log_change(request, user, action.label)
        self.message_user(request, f"已{action.label}。", messages.SUCCESS)

    def user_change_password(self, request, id, form_url=""):
        try:
            return super().user_change_password(request, id, form_url)
        except AccountDeleted:
            return self._deleted_response(request)

    def _deleted_response(self, request):
        self.message_user(request, "帳號已刪除，無法儲存變更。", messages.ERROR)
        return redirect("admin:accounts_user_changelist")

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        changes = {
            field.name: getattr(obj, field.name)
            for field in obj._meta.concrete_fields
            if field.name in form.changed_data
        }
        _update_user(obj, **changes)
        # 切換 is_active（能否登入）要留紀錄（Q101）。新增帳號的表單沒有這個欄位。
        if "is_active" in changes:
            _record_activation_change(request.user, obj)

    def get_queryset(self, request):
        # 刪除後保留交易關聯，但不能再從帳號管理頁重新啟用。
        return super().get_queryset(request).filter(is_deleted=False)

    @admin.display(boolean=True, description="申請刪除")
    def pending_deletion(self, obj):
        return obj.deletion_request_id is not None

    def delete_view(self, request, object_id, extra_context=None):
        user = self.get_object(request, object_id)
        if user is None:
            raise Http404
        if not self.has_delete_permission(request, user):
            raise PermissionDenied
        return self._confirm_deletion(request, [user])

    @admin.action(permissions=["delete"], description="刪除所選帳號")
    def delete_selected(self, request, queryset):
        return self._confirm_deletion(request, list(queryset), bulk=True)

    def _confirm_deletion(self, request, users, *, bulk=False):
        if request.POST.get("post") == "yes":
            try:
                self.delete_queryset(request, users)
            except DeletionBlocked as error:
                self.message_user(request, str(error), messages.ERROR)
            else:
                self.message_user(request, "已刪除帳號。", messages.SUCCESS)
            return redirect("admin:accounts_user_changelist")
        blocked = ""
        if any(not user.deletion_request_id for user in users):
            blocked = "只有提出刪除申請的帳號才能刪除。"
        elif any(has_open_orders(user) for user in users):
            blocked = "仍有進行中的訂單或爭議，無法刪除帳號。"
        context = {
            **self.admin_site.each_context(request),
            "title": "刪除帳號",
            "opts": self.opts,
            "targets": users,
            "bulk": bulk,
            "blocked": blocked,
        }
        return render(request, "accounts/confirm_deletion.html", context)

    def delete_model(self, request, obj):
        self.delete_queryset(request, [obj])

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        # Django 會重建勾選清單，已被其他管理員刪除的帳號只剩確認頁的欄位。
        confirmed = {key for key in request.POST if key.startswith("request_")}
        if not confirmed or confirmed != {f"request_{user.pk}" for user in queryset}:
            raise DeletionBlocked("帳號清單已變更，未刪除帳號。")
        for user in queryset:
            request_id = user.deletion_request_id
            tokens = request.POST.getlist(f"request_{user.pk}")
            if not request_id or tokens != [str(request_id)]:
                raise DeletionBlocked("刪除申請無效，未刪除帳號。")
            changed = User.objects.filter(
                pk=user.pk,
                deletion_request_id=request_id,
                is_active=user.is_active,
                is_deleted=False,
            ).update(
                is_deleted=True,
                is_active=False,
                deletion_request_id=None,
                password=make_password(None),
                # 原 Email 移到 deleted_email，讓同一個 Email 能註冊新帳號（Q106）。
                deleted_email=F("email"),
                email=f"deleted-{uuid4().hex}@deleted.invalid",
            )
            if not changed:
                raise DeletionBlocked("帳號狀態已變更，未刪除帳號。")
            if has_open_orders(user):
                raise DeletionBlocked("仍有進行中的訂單或爭議，未刪除帳號。")
            user.email_verifications.filter(
                used_at__isnull=True, replaced_at__isnull=True
            ).update(replaced_at=timezone.now())
            Listing.objects.filter(seller=user, status="上架中").update(status="已下架")
            _record_user_deletion(request.user, user.pk, user.is_active)
        self.log_deletions(request, queryset)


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
