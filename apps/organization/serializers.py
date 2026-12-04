from rest_framework import serializers

from .models import Cluster, Department


class DepartmentSerializer(serializers.ModelSerializer):
    # 优先使用 ViewSet annotate 出来的值；单对象场景（如 create 响应）才回退到 count()
    cluster_count = serializers.SerializerMethodField()

    class Meta:
        model = Department
        fields = [
            "id",
            "name",
            "code",
            "parent",
            "description",
            "cluster_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_cluster_count(self, obj) -> int:
        if hasattr(obj, "cluster_count"):
            return obj.cluster_count
        return obj.clusters.count()

    def validate_parent(self, value):
        if self.instance is not None and value is not None and value.pk == self.instance.pk:
            raise serializers.ValidationError("上级部门不能是自身")
        return value


class ClusterSerializer(serializers.ModelSerializer):
    # 只读展示字段：接口返回部门名和枚举中文名，前端不用再做映射
    department_name = serializers.CharField(source="department.name", read_only=True)
    db_type_display = serializers.CharField(source="get_db_type_display", read_only=True)
    environment_display = serializers.CharField(
        source="get_environment_display", read_only=True
    )
    instance_count = serializers.SerializerMethodField()

    class Meta:
        model = Cluster
        fields = [
            "id",
            "name",
            "code",
            "department",
            "department_name",
            "db_type",
            "db_type_display",
            "environment",
            "environment_display",
            "description",
            "instance_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_instance_count(self, obj) -> int:
        if hasattr(obj, "instance_count"):
            return obj.instance_count
        return obj.instances.count()
