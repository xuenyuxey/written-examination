import django_filters

from .models import Cluster, Department


class DepartmentFilter(django_filters.FilterSet):
    class Meta:
        model = Department
        fields = {
            "name": ["icontains"],
            "code": ["icontains"],
            "parent": ["exact"],
        }


class ClusterFilter(django_filters.FilterSet):
    department = django_filters.NumberFilter(field_name="department_id")

    class Meta:
        model = Cluster
        fields = {
            "name": ["icontains"],
            "code": ["icontains"],
            "db_type": ["exact"],
            "environment": ["exact"],
        }
