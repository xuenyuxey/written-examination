from datetime import date

import pytest

from apps.analytics.models import ClusterDailyStat, DepartmentDailyStat
from apps.analytics.tasks import collect_daily_instance_stats
from apps.inventory.models import Instance
from apps.organization.models import Cluster, Department

pytestmark = pytest.mark.django_db

STAT_DATE = "2026-11-25"


def test_daily_stats_group_by_department_and_cluster(
    cluster, instance_factory, other_department
):
    second_cluster = Cluster.objects.create(
        name="离线数仓",
        code="dw",
        department=other_department,
        db_type=Cluster.DBType.POSTGRESQL,
    )
    empty_department = Department.objects.create(name="空部门", code="empty")

    instance_factory(cluster)
    instance_factory(cluster, status=Instance.Status.INACTIVE)
    instance_factory(second_cluster, port=5432)

    result = collect_daily_instance_stats(STAT_DATE)
    target = date.fromisoformat(STAT_DATE)

    assert result == {
        "stat_date": STAT_DATE,
        "department_rows": 3,
        "cluster_rows": 2,
    }

    first_department_stat = DepartmentDailyStat.objects.get(
        stat_date=target, department=cluster.department
    )
    assert first_department_stat.total_count == 2
    assert first_department_stat.active_count == 1

    second_department_stat = DepartmentDailyStat.objects.get(
        stat_date=target, department=other_department
    )
    assert second_department_stat.total_count == 1
    assert second_department_stat.active_count == 1

    empty_stat = DepartmentDailyStat.objects.get(
        stat_date=target, department=empty_department
    )
    assert empty_stat.total_count == 0

    cluster_stat = ClusterDailyStat.objects.get(
        stat_date=target, cluster=cluster
    )
    assert cluster_stat.total_count == 2
    assert cluster_stat.active_count == 1


def test_daily_stats_is_idempotent(cluster, instance_factory):
    instance_factory(cluster)
    instance_factory(cluster, status=Instance.Status.INACTIVE)

    collect_daily_instance_stats(STAT_DATE)
    collect_daily_instance_stats(STAT_DATE)

    target = date.fromisoformat(STAT_DATE)
    assert DepartmentDailyStat.objects.filter(stat_date=target).count() == 1
    assert ClusterDailyStat.objects.filter(stat_date=target).count() == 1
    stat = ClusterDailyStat.objects.get(stat_date=target)
    assert stat.total_count == 2
    assert stat.active_count == 1


def test_daily_stats_uses_local_today_by_default(cluster, instance_factory):
    instance_factory(cluster)
    result = collect_daily_instance_stats()
    assert DepartmentDailyStat.objects.filter(
        stat_date=date.fromisoformat(result["stat_date"])
    ).exists()
