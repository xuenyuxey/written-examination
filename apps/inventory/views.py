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
        instance = self.get_object()
        result = probe_instance(instance)
        return Response(ProbeResultSerializer(result).data)

    @extend_schema(
        request=ProbeBatchRequestSerializer,
        responses=ProbeBatchResultSerializer,
        description="批量探测实例 TCP 端口，单次最多 100 个。",
    )
    @action(detail=False, methods=["post"], url_path="probe-batch")
    def probe_batch(self, request):
        payload = ProbeBatchRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        instance_ids = payload.validated_data["instance_ids"]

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
        if not InstanceCredential.objects.filter(instance=instance).exists():
            return Response(
                {"detail": "该实例尚未配置账号密码"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        async_result = rotate_instance_password_task.delay(instance.pk, "manual")
        return Response(
            {"task_id": getattr(async_result, "id", None), "status": "queued"},
            status=status.HTTP_202_ACCEPTED,
        )
