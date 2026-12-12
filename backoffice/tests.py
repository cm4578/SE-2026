from django.test import TestCase
from django.utils import timezone

from accounts.models import User

from .models import AdminLog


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
