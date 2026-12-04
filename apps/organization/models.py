from django.db import models

from apps.common.models import TimeStampedModel


class Department(TimeStampedModel):
    """部门，支持父子层级。

    自关联 parent 用来表达组织树（如“研发中心 -> 基础架构组”）；
    PROTECT 表示有下级部门或集群时不允许直接删除，避免数据悬空。
    """

    name = models.CharField("部门名称", max_length=128)
    # code 是对外的稳定标识：名称可以改，code 用于接口/报表关联
    code = models.CharField("部门编码", max_length=64, unique=True)
    parent = models.ForeignKey(
        "self",
        verbose_name="上级部门",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
    )
    description = models.TextField("描述", blank=True, default="")

    class Meta:
        ordering = ["id"]
        verbose_name = "部门"
        verbose_name_plural = "部门"

    def __str__(self) -> str:
        return f"{self.name}({self.code})"


class Cluster(TimeStampedModel):
    """数据库集群，隶属于一个部门，同一集群使用相同数据库类型。

    db_type 放在集群而不是实例上，是因为同一集群通常都是同一种引擎；
    改密时通过 instance.cluster.db_type 选择适配器。
    统计按“部门 + 集群”两个维度出数，所以部门外键是统计链路的一部分。
    """

    class DBType(models.TextChoices):
        MYSQL = "mysql", "MySQL"
        POSTGRESQL = "postgresql", "PostgreSQL"

    class Environment(models.TextChoices):
        PROD = "prod", "生产"
        STAGING = "staging", "预发"
        TEST = "test", "测试"
        DEV = "dev", "开发"

    name = models.CharField("集群名称", max_length=128)
    code = models.CharField("集群编码", max_length=64, unique=True)
    # PROTECT：有集群的部门不能删；接口层会把 ProtectedError 翻译成 409
    department = models.ForeignKey(
        Department,
        verbose_name="所属部门",
        on_delete=models.PROTECT,
        related_name="clusters",
    )
    db_type = models.CharField(
        "数据库类型",
        max_length=32,
        choices=DBType.choices,
        default=DBType.MYSQL,
    )
    environment = models.CharField(
        "环境",
        max_length=16,
        choices=Environment.choices,
        default=Environment.PROD,
    )
    description = models.TextField("描述", blank=True, default="")

    class Meta:
        ordering = ["id"]
        verbose_name = "集群"
        verbose_name_plural = "集群"

    def __str__(self) -> str:
        return f"{self.name}({self.code})"
