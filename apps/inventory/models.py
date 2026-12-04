from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.common.models import TimeStampedModel


class Instance(TimeStampedModel):
    """一个可连接的数据库实例。

    设计要点：
    - 集群决定数据库类型（同一集群通常同类引擎），实例只存连接信息；
    - (cluster, host, port) 唯一，防止同一集群重复录入同一端点；
    - last_probe_* 是“最近一次”快照，不存历史；历史探活是后续扩展点。
    """

    class Role(models.TextChoices):
        PRIMARY = "primary", "主库"
        REPLICA = "replica", "从库"

    class Status(models.TextChoices):
        ACTIVE = "active", "启用"
        INACTIVE = "inactive", "停用"

    name = models.CharField("实例名称", max_length=128)
    cluster = models.ForeignKey(
        "organization.Cluster",
        verbose_name="所属集群",
        on_delete=models.PROTECT,
        related_name="instances",
    )
    host = models.CharField("主机地址", max_length=255)
    port = models.PositiveIntegerField(
        "端口",
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
    )
    # PostgreSQL 建连必须指定 dbname；MySQL 可以留空
    db_name = models.CharField(
        "默认库名",
        max_length=128,
        blank=True,
        default="",
        help_text="PostgreSQL 改密时用于建立连接，MySQL 可留空",
    )
    role = models.CharField(
        "角色", max_length=16, choices=Role.choices, default=Role.PRIMARY
    )
    status = models.CharField(
        "状态", max_length=16, choices=Status.choices, default=Status.ACTIVE
    )
    description = models.TextField("描述", blank=True, default="")

    # 最近一次探活结果（列表页直接展示，不用再查额外的历史表）
    last_probe_at = models.DateTimeField("最近探活时间", null=True, blank=True)
    last_probe_ok = models.BooleanField("最近探活是否可达", null=True, blank=True)
    last_probe_latency_ms = models.FloatField("最近探活耗时(ms)", null=True, blank=True)
    last_probe_error = models.CharField(
        "最近探活错误", max_length=255, blank=True, default=""
    )

    class Meta:
        ordering = ["id"]
        verbose_name = "实例"
        verbose_name_plural = "实例"
        # 数据库层兜底：即使绕过接口直接写库，也不能出现重复端点
        constraints = [
            models.UniqueConstraint(
                fields=["cluster", "host", "port"],
                name="uniq_instance_endpoint",
            ),
        ]
        # 统计和列表最常用的组合条件：按集群 + 状态筛选
        indexes = [
            models.Index(
                fields=["cluster", "status"], name="idx_instance_cluster_status"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name}@{self.host}:{self.port}"
