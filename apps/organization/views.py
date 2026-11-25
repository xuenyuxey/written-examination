from django.db.models import Count
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter

from .filters import ClusterFilter, DepartmentFilter
from .models import Cluster, Department
from .serializers import ClusterSerializer, DepartmentSerializer

from django_filters.rest_framework import DjangoFilterBackend


class DepartmentViewSet(viewsets.ModelViewSet):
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
