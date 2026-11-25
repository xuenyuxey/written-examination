from django.db import models

from apps.common.models import TimeStampedModel


class Department(TimeStampedModel):
    """部门，支持父子层级。"""

    name = models.CharField("部门名称", max_length=128)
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
    """数据库集群，隶属于一个部门，同一集群使用相同数据库类型。"""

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
