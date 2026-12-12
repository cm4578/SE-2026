from django.core.exceptions import PermissionDenied, ValidationError

from accounts.models import User

from .models import AdminLog


def record_admin_action(
    *,
    actor: User,
    action: AdminLog.Action,
    target_type: str,
    target_id: int,
    result: str,
    before_state: str = "",
    after_state: str = "",
) -> AdminLog:
    """在管理操作成功後、同一筆交易提交前呼叫，操作回滾時紀錄也會撤銷。"""
    if not actor.is_authenticated or not actor.is_active or not actor.is_admin():
        raise PermissionDenied
    if bool(before_state) != bool(after_state):
        raise ValidationError("有狀態變更時，須同時記錄操作前後的狀態。")
    log = AdminLog(
        actor_id=actor.pk,
        actor_account=actor.get_username(),
        action=action,
        target_type=target_type,
        target_id=target_id,
        result=result,
        before_state=before_state,
        after_state=after_state,
    )
    log.full_clean()
    log.save()
    return log
