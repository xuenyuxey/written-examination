"""每日实例数量统计。"""
import logging
from datetime import date

from celery import shared_task
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.inventory.models import Instance
from apps.organization.models import Cluster, Department

from .models import ClusterDailyStat, DepartmentDailyStat

logger = logging.getLogger(__name__)


@shared_task
def collect_daily_instance_stats(stat_date: str | None = None) -> dict:
    """按部门和集群统计实例数量并写入数据库。

    使用 update_or_create + 唯一约束保证幂等，同一天重复执行会覆盖而不是重复插入。
    """
    target_date = date.fromisoformat(stat_date) if stat_date else timezone.localdate()

    # 以部门/集群为主表做 LEFT JOIN，没有实例的部门/集群也记录 0
    department_rows = list(
        Department.objects.annotate(
            total=Count("clusters__instances", distinct=True),
            active=Count(
                "clusters__instances",
                filter=Q(clusters__instances__status=Instance.Status.ACTIVE),
                distinct=True,
            ),
        ).values("id", "total", "active")
    )
    cluster_rows = list(
        Cluster.objects.annotate(
            total=Count("instances"),
            active=Count(
                "instances",
                filter=Q(instances__status=Instance.Status.ACTIVE),
            ),
        ).values("id", "total", "active")
    )

    with transaction.atomic():
        for row in department_rows:
            DepartmentDailyStat.objects.update_or_create(
                stat_date=target_date,
                department_id=row["id"],
                defaults={
                    "total_count": row["total"],
                    "active_count": row["active"],
                },
            )
        for row in cluster_rows:
            ClusterDailyStat.objects.update_or_create(
                stat_date=target_date,
                cluster_id=row["id"],
                defaults={
                    "total_count": row["total"],
                    "active_count": row["active"],
                },
            )

    result = {
        "stat_date": target_date.isoformat(),
        "department_rows": len(department_rows),
        "cluster_rows": len(cluster_rows),
    }
    logger.info("每日实例统计完成: %s", result)
    return result
