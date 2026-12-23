from django.contrib import admin

from .models import AdminLog


@admin.register(AdminLog)
class AdminLogAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "actor_account",
        "action",
        "target_type",
        "target_id",
        "result",
        "before_state",
        "after_state",
    )
    readonly_fields = (*list_display, "actor_id")
    ordering = ("-created_at", "-pk")
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
