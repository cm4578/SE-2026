from django.db import models


class AdminLog(models.Model):
    class Action(models.TextChoices):
        SUSPEND_USER = "停權", "停權"
        UNSUSPEND_USER = "解除停權", "解除停權"
        # is_active 控制能否登入，和 Q25 的停權不同，另列兩種類型（Q101）。
        DEACTIVATE_USER = "停用帳號", "停用帳號"
        ACTIVATE_USER = "啟用帳號", "啟用帳號"
        DELETE_USER = "刪除帳號", "刪除帳號"
        REMOVE_LISTING = "下架刊登", "下架刊登"
        LIFT_RESTRICTION = "解除下架限制", "解除下架限制"
        EDIT_CATEGORY = "編輯分類", "編輯分類"
        ADVANCE_SHIPMENT = "推進物流", "推進物流"
        RESOLVE_DISPUTE = "裁決爭議", "裁決爭議"

    # 刪帳後仍須能追查當時的操作者與對象（Q27），不依賴現存帳號或物件。
    actor_id = models.PositiveBigIntegerField("操作者編號")
    actor_account = models.EmailField("操作者帳號")
    created_at = models.DateTimeField("操作時間", auto_now_add=True)
    action = models.CharField("操作類型", max_length=6, choices=Action.choices)
    target_type = models.CharField("對象類型")
    target_id = models.PositiveBigIntegerField("對象編號")
    result = models.TextField("操作結果")
    before_state = models.TextField("操作前狀態", blank=True)
    after_state = models.TextField("操作後狀態", blank=True)

    class Meta:
        verbose_name = "後台操作紀錄"
        verbose_name_plural = "後台操作紀錄"
        default_permissions = ("view",)

    def __str__(self) -> str:
        return f"{self.action}（{self.target_type} {self.target_id}）"
