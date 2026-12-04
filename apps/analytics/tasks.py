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
    # 默认统计“本地日期”，与 TIME_ZONE=Asia/Shanghai 保持一致；
    # 指定日期时支持补数（management command 会传 --date）。
    target_date = date.fromisoformat(stat_date) if stat_date else timezone.localdate()

    # 以部门/集群为主表做 LEFT JOIN，没有实例的部门/集群也记录 0。
    # Count(filter=...) 生成 SQL 的 FILTER (WHERE ...) 聚合，一次查询就能算出
    # 总数和启用数，避免“先查列表再在 Python 里数”的 N+1。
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

    # 两张表在同一个事务里更新：避免只写成功部门、没写集群的中间状态。
    # update_or_create + 唯一约束 => 同一天重复执行是“覆盖”而不是“重复插入”。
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
