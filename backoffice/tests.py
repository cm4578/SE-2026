from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User

from .models import AdminLog
from .services import record_admin_action


class AdminLogTests(TestCase):
    def test_log_keeps_actor_and_time_after_account_deletion(self):
        actor = User.objects.create_superuser("admin@example.com")
        actor_id = actor.pk
        start = timezone.now()
        AdminLog.objects.create(
            actor_id=actor_id,
            actor_account=actor.email,
            action=AdminLog.Action.EDIT_CATEGORY,
            target_type="分類",
            target_id=7,
            result="更名成功",
        )
        end = timezone.now()
        actor.delete()

        log = AdminLog.objects.get()
        self.assertEqual(log.actor_id, actor_id)
        self.assertEqual(log.actor_account, "admin@example.com")
        self.assertLessEqual(start, log.created_at)
        self.assertLessEqual(log.created_at, end)


class RecordAdminActionTests(TestCase):
    def setUp(self):
        self.actor = User.objects.create_superuser("admin@example.com")

    def test_records_all_admin_actions(self):
        cases = [
            ("停權", "使用者", "正常", "停權"),
            ("解除停權", "使用者", "停權", "正常"),
            ("停用帳號", "使用者", "啟用", "停用"),
            ("啟用帳號", "使用者", "停用", "啟用"),
            ("刪除帳號", "使用者", "啟用", "已刪除"),
            ("下架刊登", "刊登", "上架中", "已下架"),
            ("解除下架限制", "刊登", "限制中", "已解除"),
            ("編輯分類", "分類", "", ""),
            ("推進物流", "物流", "已出貨", "配送中"),
            ("裁決爭議", "爭議", "爭議處理中", "訂單完成"),
        ]
        for action, target_type, before, after in cases:
            with self.subTest(action=action):
                record_admin_action(
                    actor=self.actor,
                    action=AdminLog.Action(action),
                    target_type=target_type,
                    target_id=1,
                    result="成功",
                    before_state=before,
                    after_state=after,
                )
        self.assertCountEqual(
            AdminLog.objects.values_list("action", flat=True),
            [case[0] for case in cases],
        )

    def test_rolled_back_operation_leaves_no_log(self):
        with transaction.atomic():
            record_admin_action(
                actor=self.actor,
                action=AdminLog.Action.EDIT_CATEGORY,
                target_type="分類",
                target_id=7,
                result="更名成功",
            )
            transaction.set_rollback(True)
        self.assertFalse(AdminLog.objects.exists())

    def test_records_completed_action_with_both_states(self):
        record_admin_action(
            actor=self.actor,
            action=AdminLog.Action.ADVANCE_SHIPMENT,
            target_type="物流",
            target_id=42,
            result="成功",
            before_state="已出貨",
            after_state="配送中",
        )

        log = AdminLog.objects.get()
        self.assertEqual(log.actor_id, self.actor.pk)
        self.assertEqual(log.actor_account, self.actor.email)
        self.assertIsNotNone(log.created_at)
        self.assertEqual(log.action, "推進物流")
        self.assertEqual(log.target_type, "物流")
        self.assertEqual(log.target_id, 42)
        self.assertEqual(log.result, "成功")
        self.assertEqual(log.before_state, "已出貨")
        self.assertEqual(log.after_state, "配送中")

    def test_records_action_without_state_change(self):
        record_admin_action(
            actor=self.actor,
            action=AdminLog.Action.EDIT_CATEGORY,
            target_type="分類",
            target_id=7,
            result="更名成功",
        )

        log = AdminLog.objects.get()
        self.assertEqual(log.result, "更名成功")
        self.assertEqual((log.before_state, log.after_state), ("", ""))

    def test_only_active_admin_can_record_action(self):
        staff = User.objects.create_user("staff@example.com", is_staff=True)
        self.actor.is_active = False
        for actor in (AnonymousUser(), staff, self.actor):
            with self.subTest(actor=actor), self.assertRaises(PermissionDenied):
                record_admin_action(
                    actor=actor,
                    action=AdminLog.Action.EDIT_CATEGORY,
                    target_type="分類",
                    target_id=7,
                    result="更名成功",
                )
        self.assertFalse(AdminLog.objects.exists())

    def test_rejects_incomplete_or_unknown_action(self):
        data = {
            "actor": self.actor,
            "action": AdminLog.Action.REMOVE_LISTING,
            "target_type": "刊登",
            "target_id": 3,
            "result": "成功",
            "before_state": "上架中",
            "after_state": "已下架",
        }
        for invalid in (
            {"action": "未知"},
            {"result": ""},
            {"before_state": ""},
            {"after_state": ""},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                record_admin_action(**(data | invalid))
        self.assertFalse(AdminLog.objects.exists())
