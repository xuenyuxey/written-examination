import re

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.common.crypto import encrypt_secret
from apps.credentials.models import InstanceCredential

from .models import Instance

HOST_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")


class CredentialInputSerializer(serializers.Serializer):
    """创建/更新实例时携带的账号密码，只写不读。"""

    username = serializers.CharField(max_length=128)
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        max_length=128,
        trim_whitespace=False,
    )


class ProbeResultSerializer(serializers.Serializer):
    instance_id = serializers.IntegerField()
    host = serializers.CharField()
    port = serializers.IntegerField()
    reachable = serializers.BooleanField()
    latency_ms = serializers.FloatField(allow_null=True)
    error = serializers.CharField(allow_blank=True)
    checked_at = serializers.DateTimeField()


class ProbeBatchRequestSerializer(serializers.Serializer):
    instance_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=1,
        max_length=100,
    )


class ProbeBatchResultSerializer(serializers.Serializer):
    results = ProbeResultSerializer(many=True)
    missing_instance_ids = serializers.ListField(child=serializers.IntegerField())


class RotationTaskSerializer(serializers.Serializer):
    task_id = serializers.CharField(allow_null=True)
    status = serializers.CharField()


class InstanceSerializer(serializers.ModelSerializer):
    cluster_name = serializers.CharField(source="cluster.name", read_only=True)
    department_name = serializers.CharField(
        source="cluster.department.name", read_only=True
    )
    db_type = serializers.CharField(source="cluster.db_type", read_only=True)

    credential = CredentialInputSerializer(write_only=True, required=False)
    credential_username = serializers.CharField(
        source="credential.username", read_only=True, default=None
    )
    credential_rotated_at = serializers.DateTimeField(
        source="credential.rotated_at", read_only=True, default=None
    )
    has_password = serializers.SerializerMethodField()

    class Meta:
        model = Instance
        fields = [
            "id",
            "name",
            "cluster",
            "cluster_name",
            "department_name",
            "db_type",
            "host",
            "port",
            "db_name",
            "role",
            "status",
            "description",
            "has_password",
            "credential",
            "credential_username",
            "credential_rotated_at",
            "last_probe_at",
            "last_probe_ok",
            "last_probe_latency_ms",
            "last_probe_error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "last_probe_at",
            "last_probe_ok",
            "last_probe_latency_ms",
            "last_probe_error",
            "created_at",
            "updated_at",
        ]

    def get_has_password(self, obj) -> bool:
        credential = getattr(obj, "credential", None)
        return bool(credential and credential.encrypted_password)

    def validate_host(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("host 不能为空")
        if not HOST_PATTERN.match(value):
            raise serializers.ValidationError(
                "host 只能包含字母、数字、点、下划线、冒号和短横线"
            )
        return value

    def validate(self, attrs):
        cluster = attrs.get("cluster", getattr(self.instance, "cluster", None))
        host = attrs.get("host", getattr(self.instance, "host", None))
        port = attrs.get("port", getattr(self.instance, "port", None))
        if cluster is not None and host is not None and port is not None:
            qs = Instance.objects.filter(cluster=cluster, host=host, port=port)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    "同一集群下 host + port 已存在，请勿重复录入"
                )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        credential_data = validated_data.pop("credential", None)
        instance = super().create(validated_data)
        if credential_data:
            self._save_credential(instance, credential_data)
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        credential_data = validated_data.pop("credential", None)
        instance = super().update(instance, validated_data)
        if credential_data:
            self._save_credential(instance, credential_data)
        return instance

    @staticmethod
    def _save_credential(instance, data):
        cipher, key_version = encrypt_secret(data["password"])
        InstanceCredential.objects.update_or_create(
            instance=instance,
            defaults={
                "username": data["username"],
                "encrypted_password": cipher,
                "encryption_key_version": key_version,
                "rotated_at": timezone.now(),
                "rotation_state": InstanceCredential.RotationState.IDLE,
                "rotation_started_at": None,
            },
        )
