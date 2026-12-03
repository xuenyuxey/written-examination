import pytest

from apps.common.crypto import decrypt_secret
from apps.credentials.models import InstanceCredential
from apps.inventory.models import Instance
from apps.organization.models import Cluster

pytestmark = pytest.mark.django_db


def test_endpoints_require_authentication(unauthenticated_client):
    response = unauthenticated_client.get("/api/instances/")
    assert response.status_code in (401, 403)


def test_root_redirects_to_api_docs(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"] == "/api/docs/"


def test_department_crud(api_client):
    create_response = api_client.post(
        "/api/departments/", {"name": "运维部", "code": "ops"}, format="json"
    )
    assert create_response.status_code == 201, create_response.data
    department_id = create_response.data["id"]

    list_response = api_client.get("/api/departments/")
    assert list_response.status_code == 200
    assert list_response.data["count"] == 1

    detail_response = api_client.get(f"/api/departments/{department_id}/")
    assert detail_response.status_code == 200
    assert detail_response.data["name"] == "运维部"

    patch_response = api_client.patch(
        f"/api/departments/{department_id}/", {"name": "运维中心"}, format="json"
    )
    assert patch_response.status_code == 200
    assert patch_response.data["name"] == "运维中心"

    delete_response = api_client.delete(f"/api/departments/{department_id}/")
    assert delete_response.status_code == 204


def test_cluster_filter_by_department(api_client, cluster, other_department):
    Cluster.objects.create(
        name="数仓",
        code="dw",
        department=other_department,
        db_type=Cluster.DBType.POSTGRESQL,
    )

    response = api_client.get(f"/api/clusters/?department={cluster.department_id}")
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["code"] == "core-trade"


def test_instance_create_encrypts_and_hides_password(api_client, cluster):
    payload = {
        "name": "order-db-01",
        "cluster": cluster.id,
        "host": "10.1.1.1",
        "port": 3306,
        "credential": {"username": "app_rw", "password": "InitPassw0rd!"},
    }
    response = api_client.post("/api/instances/", payload, format="json")
    assert response.status_code == 201, response.data

    data = response.data
    assert data["credential_username"] == "app_rw"
    assert data["has_password"] is True
    assert "password" not in data
    assert "credential" not in data

    credential = InstanceCredential.objects.get(instance_id=data["id"])
    assert credential.encrypted_password != b"InitPassw0rd!"
    assert decrypt_secret(credential.encrypted_password) == "InitPassw0rd!"


def test_instance_update_replaces_credential(api_client, credential):
    response = api_client.patch(
        f"/api/instances/{credential.instance_id}/",
        {"credential": {"username": "app_rw", "password": "NewPassw0rd!"}},
        format="json",
    )
    assert response.status_code == 200, response.data

    credential.refresh_from_db()
    assert decrypt_secret(credential.encrypted_password) == "NewPassw0rd!"


def test_duplicate_endpoint_rejected(api_client, instance, cluster):
    payload = {
        "name": "duplicate",
        "cluster": cluster.id,
        "host": instance.host,
        "port": instance.port,
    }
    response = api_client.post("/api/instances/", payload, format="json")
    assert response.status_code == 400


def test_invalid_port_rejected(api_client, cluster):
    payload = {
        "name": "bad-port",
        "cluster": cluster.id,
        "host": "10.1.1.2",
        "port": 70000,
    }
    response = api_client.post("/api/instances/", payload, format="json")
    assert response.status_code == 400
    assert "port" in response.data


def test_instance_filter_by_department(api_client, instance, other_department):
    other_cluster = Cluster.objects.create(
        name="数仓",
        code="dw",
        department=other_department,
        db_type=Cluster.DBType.POSTGRESQL,
    )
    Instance.objects.create(
        name="dw-01", cluster=other_cluster, host="10.2.0.1", port=5432
    )

    response = api_client.get(
        f"/api/instances/?department={instance.cluster.department_id}"
    )
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["name"] == "db-01"


def test_search_instances(api_client, instance):
    response = api_client.get("/api/instances/?search=10.0.0.1")
    assert response.status_code == 200
    assert response.data["count"] == 1


def test_delete_department_with_clusters_returns_conflict(api_client, cluster):
    response = api_client.delete(f"/api/departments/{cluster.department_id}/")
    assert response.status_code == 409
    assert "关联数据" in response.data["detail"]
