import django_filters

from .models import Instance


class InstanceFilter(django_filters.FilterSet):
    department = django_filters.NumberFilter(field_name="cluster__department_id")
    cluster = django_filters.NumberFilter(field_name="cluster_id")

    class Meta:
        model = Instance
        fields = {
            "status": ["exact"],
            "role": ["exact"],
        }
