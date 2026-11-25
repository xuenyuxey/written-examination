"""密码轮换定时任务。"""
import logging

from celery import shared_task

from apps.inventory.models import Instance

from .models import PasswordRotationLog
from .services import rotate_instance_credential

logger = logging.getLogger(__name__)


@shared_task
def rotate_all_passwords():
    """Beat 每 12 小时触发：为每个启用实例下发一个独立轮换任务。"""
    instance_ids = list(
        Instance.objects.filter(
            status=Instance.Status.ACTIVE,
            credential__isnull=False,
        ).values_list("id", flat=True)
    )
    for instance_id in instance_ids:
        rotate_instance_password.delay(
            instance_id, PasswordRotationLog.Trigger.SCHEDULED.value
        )
    logger.info("已下发 %s 个实例的密码轮换任务", len(instance_ids))
    return {"dispatched": len(instance_ids)}


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def rotate_instance_password(self, instance_id: int, trigger: str = "scheduled"):
    outcome = rotate_instance_credential(instance_id, trigger=trigger)
    if outcome.status == "failed" and outcome.retryable:
        if self.request.retries < self.max_retries:
            countdown = min(600, 60 * (2 ** self.request.retries))
            raise self.retry(
                exc=RuntimeError(outcome.error),
                countdown=countdown,
            )
        logger.error(
            "实例 %s 密码轮换重试耗尽: %s", instance_id, outcome.error
        )
    return {
        "instance_id": instance_id,
        "status": outcome.status,
        "error": outcome.error,
    }
