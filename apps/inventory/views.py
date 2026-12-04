"""实例 API（HTTP 请求进入 DRF 后的核心处理层）。

DRF 的 ModelViewSet 已经把标准请求拆成固定步骤：

    URL 匹配 -> 认证/权限 -> 过滤/搜索/排序 -> 分页
      -> 序列化器 -> ORM -> PostgreSQL

本文件补充实例特有的三类动作：
- 单个探活：TCP 连接 + 回写最近探活结果；
- 批量探活：线程池并发，数据库写回主线程；
- 手动轮换：只负责投递 Celery 任务，立即返回 202，不在 Web 请求里做长耗时改密。
"""
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response

from apps.credentials.models import InstanceCredential
from apps.credentials.tasks import rotate_instance_password as rotate_instance_password_task
from django_filters.rest_framework import DjangoFilterBackend

from .filters import InstanceFilter
from .models import Instance
from .serializers import (
    InstanceSerializer,
    ProbeBatchRequestSerializer,
    ProbeBatchResultSerializer,
    ProbeResultSerializer,
    RotationTaskSerializer,
)
from .services import probe_instance, probe_instances


class InstanceViewSet(viewsets.ModelViewSet):
    # 列表/详情共用的基础查询集：
    # - select_related 提前 join 集群、部门、凭证，避免序列化时 N+1 查询；
    # - 具体过滤条件由下面的 filter_backends + InstanceFilter 追加。
    queryset = Instance.objects.select_related(
        "cluster__department", "credential"
    ).order_by("id")
    serializer_class = InstanceSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = InstanceFilter
    search_fields = ["name", "host", "cluster__name", "cluster__code"]
    ordering_fields = ["id", "name", "created_at", "last_probe_at"]
    ordering = ["id"]

    @extend_schema(
        request=None,
        responses=ProbeResultSerializer,
        description="探测实例 TCP 端口是否可达，并记录最近一次探活结果。",
    )
    @action(detail=True, methods=["post"], url_path="probe")
    def probe(self, request, pk=None):
        # get_object() 已经完成主键查找 + 权限校验 + 过滤器约束
        instance = self.get_object()
        # service 层负责：TCP 探测 -> 回写 last_probe_* 字段 -> 返回本次结果
        result = probe_instance(instance)
        return Response(ProbeResultSerializer(result).data)

    @extend_schema(
        request=ProbeBatchRequestSerializer,
        responses=ProbeBatchResultSerializer,
        description="批量探测实例 TCP 端口，单次最多 100 个。",
    )
    @action(detail=False, methods=["post"], url_path="probe-batch")
    def probe_batch(self, request):
        # 单独用一个 Serializer 校验请求体：至少 1 个、最多 100 个 ID
        payload = ProbeBatchRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        instance_ids = payload.validated_data["instance_ids"]

        # 只查询真实存在且通过权限/过滤的实例；不存在的 ID 单独返回给调用方
        instances = list(self.get_queryset().filter(id__in=instance_ids))
        found_ids = {instance.id for instance in instances}
        missing_ids = sorted(set(instance_ids) - found_ids)
        results = probe_instances(instances)

        return Response(
            {
                "results": ProbeResultSerializer(results, many=True).data,
                "missing_instance_ids": missing_ids,
            }
        )

    @extend_schema(
        request=None,
        responses={202: RotationTaskSerializer},
        description="手动触发一次密码轮换（异步任务），用于验证定时任务逻辑。",
    )
    @action(detail=True, methods=["post"], url_path="rotate-password")
    def rotate_password(self, request, pk=None):
        instance = self.get_object()
        # 没有凭证就无法连库改密，直接 400，不投递注定失败的任务
        if not InstanceCredential.objects.filter(instance=instance).exists():
            return Response(
                {"detail": "该实例尚未配置账号密码"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # 只投递任务到 Redis，Web 进程立刻返回；实际改密由 Celery worker 执行
        async_result = rotate_instance_password_task.delay(instance.pk, "manual")
        # 202 Accepted：表示“已受理”，不是“已完成”
        return Response(
            {"task_id": getattr(async_result, "id", None), "status": "queued"},
            status=status.HTTP_202_ACCEPTED,
        )
