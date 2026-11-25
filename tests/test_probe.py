import pytest

pytestmark = pytest.mark.django_db


class _FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_probe_reachable_updates_instance(api_client, instance, monkeypatch):
    def fake_create_connection(address, timeout=None):
        assert address == (instance.host, instance.port)
        return _FakeConnection()

    monkeypatch.setattr(
        "apps.inventory.services.socket.create_connection", fake_create_connection
    )

    response = api_client.post(f"/api/instances/{instance.id}/probe/")
    assert response.status_code == 200, response.data
    assert response.data["reachable"] is True
    assert response.data["latency_ms"] is not None
    assert "X-Request-Duration-Ms" in response

    instance.refresh_from_db()
    assert instance.last_probe_ok is True
    assert instance.last_probe_latency_ms is not None
    assert instance.last_probe_error == ""


def test_probe_unreachable_records_error(api_client, instance, monkeypatch):
    def fake_create_connection(address, timeout=None):
        raise ConnectionRefusedError("connection refused")

    monkeypatch.setattr(
        "apps.inventory.services.socket.create_connection", fake_create_connection
    )

    response = api_client.post(f"/api/instances/{instance.id}/probe/")
    assert response.status_code == 200
    assert response.data["reachable"] is False
    assert "connection refused" in response.data["error"]

    instance.refresh_from_db()
    assert instance.last_probe_ok is False
    assert "connection refused" in instance.last_probe_error


def test_batch_probe_reports_missing_ids(
    api_client, cluster, instance, instance_factory, monkeypatch
):
    second = instance_factory(cluster, host="10.0.0.2")

    def fake_create_connection(address, timeout=None):
        return _FakeConnection()

    monkeypatch.setattr(
        "apps.inventory.services.socket.create_connection", fake_create_connection
    )

    response = api_client.post(
        "/api/instances/probe-batch/",
        {"instance_ids": [instance.id, second.id, 999999]},
        format="json",
    )
    assert response.status_code == 200, response.data
    assert len(response.data["results"]) == 2
    assert response.data["missing_instance_ids"] == [999999]
    assert all(item["reachable"] for item in response.data["results"])
