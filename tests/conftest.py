import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.common.crypto import encrypt_secret
from apps.credentials.models import InstanceCredential
from apps.inventory.models import Instance
from apps.organization.models import Cluster, Department


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(
        username="tester", password="tester-pass-123"
    )


@pytest.fixture
def api_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def unauthenticated_client():
    return APIClient()


@pytest.fixture
def department(db):
    return Department.objects.create(name="研发中心", code="rnd")


@pytest.fixture
def other_department(db):
    return Department.objects.create(name="数据平台部", code="data")


@pytest.fixture
def cluster(department):
    return Cluster.objects.create(
        name="交易核心集群",
        code="core-trade",
        department=department,
        db_type=Cluster.DBType.MYSQL,
        environment=Cluster.Environment.PROD,
    )


@pytest.fixture
def instance(cluster):
    return Instance.objects.create(
        name="db-01",
        cluster=cluster,
        host="10.0.0.1",
        port=3306,
    )


@pytest.fixture
def credential(instance):
    cipher, key_version = encrypt_secret("OldPassw0rd!xyz")
    return InstanceCredential.objects.create(
        instance=instance,
        username="app_rw",
        encrypted_password=cipher,
        encryption_key_version=key_version,
        rotated_at=timezone.now(),
    )


@pytest.fixture
def instance_factory(db):
    counter = {"n": 0}

    def make(cluster, *, status=Instance.Status.ACTIVE, host=None, port=None, name=None):
        counter["n"] += 1
        return Instance.objects.create(
            name=name or f"inst-{counter['n']}",
            cluster=cluster,
            host=host or f"10.0.1.{counter['n']}",
            port=port or 3306,
            status=status,
        )

    return make
