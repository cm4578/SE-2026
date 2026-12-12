from django.contrib import admin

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
