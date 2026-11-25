"""创建演示用部门 / 集群 / 实例 / 凭证，可重复执行。"""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.common.crypto import encrypt_secret
from apps.credentials.models import InstanceCredential
from apps.credentials.services import generate_password
from apps.inventory.models import Instance
from apps.organization.models import Cluster, Department

DEPARTMENTS = [
    {"name": "研发中心", "code": "rnd", "description": "研发部门"},
    {"name": "数据平台部", "code": "data", "description": "数据平台与数仓"},
]

CLUSTERS = [
    {
        "name": "交易核心集群",
        "code": "core-trade",
        "department_code": "rnd",
        "db_type": Cluster.DBType.MYSQL,
        "environment": Cluster.Environment.PROD,
        "instances": [
            {"host": "10.0.1.11", "port": 3306},
            {"host": "10.0.1.12", "port": 3306},
        ],
    },
    {
        "name": "用户中心集群",
        "code": "user-center",
        "department_code": "rnd",
        "db_type": Cluster.DBType.MYSQL,
        "environment": Cluster.Environment.PROD,
        "instances": [{"host": "10.0.2.21", "port": 3306}],
    },
    {
        "name": "离线数仓",
        "code": "data-warehouse",
        "department_code": "data",
        "db_type": Cluster.DBType.POSTGRESQL,
        "environment": Cluster.Environment.PROD,
        "instances": [
            {"host": "10.0.3.31", "port": 5432, "db_name": "dw"},
            {"host": "10.0.3.32", "port": 5432, "db_name": "dw"},
        ],
    },
    {
        "name": "研发测试集群",
        "code": "rnd-test",
        "department_code": "rnd",
        "db_type": Cluster.DBType.MYSQL,
        "environment": Cluster.Environment.TEST,
        "instances": [{"host": "10.0.9.91", "port": 3306, "status": Instance.Status.INACTIVE}],
    },
]


class Command(BaseCommand):
    help = "创建演示数据（部门、集群、实例、加密凭证）"

    @transaction.atomic
    def handle(self, *args, **options):
        departments = {}
        for payload in DEPARTMENTS:
            department, _ = Department.objects.get_or_create(
                code=payload["code"],
                defaults={
                    "name": payload["name"],
                    "description": payload["description"],
                },
            )
            departments[department.code] = department

        created_instances = 0
        created_credentials = 0
        for index, payload in enumerate(CLUSTERS, start=1):
            cluster, _ = Cluster.objects.get_or_create(
                code=payload["code"],
                defaults={
                    "name": payload["name"],
                    "department": departments[payload["department_code"]],
                    "db_type": payload["db_type"],
                    "environment": payload["environment"],
                },
            )
            for seq, endpoint in enumerate(payload["instances"], start=1):
                instance, created = Instance.objects.get_or_create(
                    cluster=cluster,
                    host=endpoint["host"],
                    port=endpoint["port"],
                    defaults={
                        "name": f"{cluster.code}-{seq:02d}",
                        "db_name": endpoint.get("db_name", ""),
                        "role": Instance.Role.PRIMARY,
                        "status": endpoint.get("status", Instance.Status.ACTIVE),
                    },
                )
                if created:
                    created_instances += 1
                if not InstanceCredential.objects.filter(instance=instance).exists():
                    cipher, key_version = encrypt_secret(generate_password())
                    InstanceCredential.objects.create(
                        instance=instance,
                        username="app_rw",
                        encrypted_password=cipher,
                        encryption_key_version=key_version,
                        rotated_at=timezone.now(),
                    )
                    created_credentials += 1

        self.stdout.write(
            self.style.SUCCESS(
                "演示数据就绪："
                f"部门 {Department.objects.count()} 个，"
                f"集群 {Cluster.objects.count()} 个，"
                f"实例 {Instance.objects.count()} 个"
                f"（本次新增实例 {created_instances}、凭证 {created_credentials}）"
            )
        )
