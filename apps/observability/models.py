from django.conf import settings
from django.db import models


class RequestMetric(models.Model):
    """每个请求的耗时记录（由 RequestDurationMiddleware 写入）。

    这是“一次请求一条”的明细表，用于实时排障和后续聚合；
    数据量会持续增长，生产环境建议按时间分区 / 定期归档。
    """

    method = models.CharField("请求方法", max_length=10)
    # path 建索引：按接口排查慢请求是最常见的查询方式
    path = models.CharField("请求路径", max_length=512, db_index=True)
    status_code = models.PositiveSmallIntegerField("响应状态码", default=0)
    duration_ms = models.FloatField("耗时(ms)")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="请求用户",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    ip_address = models.CharField("客户端 IP", max_length=64, blank=True, default="")
    created_at = models.DateTimeField("记录时间", auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "请求耗时"
        verbose_name_plural = "请求耗时"

    def __str__(self) -> str:
        return f"{self.method} {self.path} {self.status_code} {self.duration_ms}ms"
