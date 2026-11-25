from django.db import models


class DepartmentDailyStat(models.Model):
    """按部门维度的每日实例数量快照。"""

    stat_date = models.DateField("统计日期")
    department = models.ForeignKey(
        "organization.Department",
        verbose_name="部门",
        on_delete=models.CASCADE,
        related_name="daily_stats",
    )
    total_count = models.PositiveIntegerField("实例总数", default=0)
    active_count = models.PositiveIntegerField("启用实例数", default=0)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-stat_date", "department_id"]
        verbose_name = "部门每日统计"
        verbose_name_plural = "部门每日统计"
        constraints = [
            models.UniqueConstraint(
                fields=["stat_date", "department"],
                name="uniq_department_daily_stat",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.stat_date} {self.department_id}: {self.total_count}"


class ClusterDailyStat(models.Model):
    """按集群维度的每日实例数量快照。"""

    stat_date = models.DateField("统计日期")
    cluster = models.ForeignKey(
        "organization.Cluster",
        verbose_name="集群",
        on_delete=models.CASCADE,
        related_name="daily_stats",
    )
    total_count = models.PositiveIntegerField("实例总数", default=0)
    active_count = models.PositiveIntegerField("启用实例数", default=0)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-stat_date", "cluster_id"]
        verbose_name = "集群每日统计"
        verbose_name_plural = "集群每日统计"
        constraints = [
            models.UniqueConstraint(
                fields=["stat_date", "cluster"],
                name="uniq_cluster_daily_stat",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.stat_date} {self.cluster_id}: {self.total_count}"
