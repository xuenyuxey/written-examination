import pytest

from apps.observability.models import RequestMetric

pytestmark = pytest.mark.django_db


def test_request_duration_header_and_metric(api_client, department):
    response = api_client.get("/api/departments/")

    assert response.status_code == 200
    assert "X-Request-Duration-Ms" in response
    assert float(response["X-Request-Duration-Ms"]) >= 0

    metric = RequestMetric.objects.get(path="/api/departments/")
    assert metric.method == "GET"
    assert metric.status_code == 200
    assert metric.duration_ms >= 0


def test_excluded_path_is_not_persisted(api_client):
    before = RequestMetric.objects.count()
    response = api_client.get("/healthz")

    assert response.status_code == 200
    assert "X-Request-Duration-Ms" in response
    assert RequestMetric.objects.count() == before


def test_metrics_can_be_disabled(api_client, department, settings):
    settings.REQUEST_METRICS_ENABLED = False
    response = api_client.get("/api/departments/")

    assert response.status_code == 200
    assert "X-Request-Duration-Ms" in response
    assert RequestMetric.objects.count() == 0
