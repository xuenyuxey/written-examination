"""部门 / 集群 API。

这两个 ViewSet 是标准 DRF 读路径的示例：
    URL -> 认证 -> 过滤/搜索/排序 -> 分页 -> 序列化 -> ORM

列表里需要展示“下辖集群数 / 实例数”，所以用 annotate 在数据库侧一次算好，
而不是序列化时每个对象再查一次（避免 N+1）。
"""
from django.db.models import Count
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter

from .filters import ClusterFilter, DepartmentFilter
from .models import Cluster, Department
from .serializers import ClusterSerializer, DepartmentSerializer

from django_filters.rest_framework import DjangoFilterBackend


class DepartmentViewSet(viewsets.ModelViewSet):
    # select_related("parent") 避免序列化父部门名称时逐条查询；
    # annotate(cluster_count=...) 让部门列表直接带上下辖集群数。
    queryset = (
        Department.objects.select_related("parent")
        .annotate(cluster_count=Count("clusters"))
        .order_by("id")
    )
    serializer_class = DepartmentSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = DepartmentFilter
    search_fields = ["name", "code"]
    ordering_fields = ["id", "name", "created_at"]
    ordering = ["id"]


class ClusterViewSet(viewsets.ModelViewSet):
    # 同理：提前 join 部门，并在 SQL 里统计实例数
    queryset = (
        Cluster.objects.select_related("department")
        .annotate(instance_count=Count("instances"))
        .order_by("id")
    )
    serializer_class = ClusterSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = ClusterFilter
    search_fields = ["name", "code", "department__name"]
    ordering_fields = ["id", "name", "created_at"]
    ordering = ["id"]
