"""TCP 端口探活。"""
import logging
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from .models import Instance

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProbeResult:
    instance_id: int
    host: str
    port: int
    reachable: bool
    latency_ms: float | None
    error: str
    checked_at: datetime


def _tcp_probe(host: str, port: int, timeout: float) -> tuple[bool, float, str]:
    """只做 TCP 连接探测，不执行任何数据库协议握手。"""
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            latency_ms = (time.perf_counter() - started) * 1000
            return True, round(latency_ms, 3), ""
    except OSError as exc:
        latency_ms = (time.perf_counter() - started) * 1000
        return False, round(latency_ms, 3), f"{type(exc).__name__}: {exc}"[:255]


def _probe_many(instances: list[Instance], timeout: float) -> list[ProbeResult]:
    if not instances:
        return []

    # 网络探测放到线程池；数据库写入统一回到当前线程，避免连接跨线程问题
    if len(instances) == 1:
        raw_results = [_tcp_probe(instances[0].host, instances[0].port, timeout)]
    else:
        max_workers = max(1, min(settings.PROBE_MAX_WORKERS, len(instances)))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(_tcp_probe, instance.host, instance.port, timeout)
                for instance in instances
            ]
            raw_results = [future.result() for future in futures]

    checked_at = timezone.now()
    results: list[ProbeResult] = []
    for instance, (reachable, latency_ms, error) in zip(instances, raw_results):
        instance.last_probe_at = checked_at
        instance.last_probe_ok = reachable
        instance.last_probe_latency_ms = latency_ms
        instance.last_probe_error = error
        instance.updated_at = checked_at
        results.append(
            ProbeResult(
                instance_id=instance.pk,
                host=instance.host,
                port=instance.port,
                reachable=reachable,
                latency_ms=latency_ms,
                error=error,
                checked_at=checked_at,
            )
        )

    Instance.objects.bulk_update(
        instances,
        [
            "last_probe_at",
            "last_probe_ok",
            "last_probe_latency_ms",
            "last_probe_error",
            "updated_at",
        ],
    )
    return results


def probe_instance(instance: Instance, timeout: float | None = None) -> ProbeResult:
    effective_timeout = (
        timeout if timeout is not None else settings.PROBE_TIMEOUT_SECONDS
    )
    return _probe_many([instance], effective_timeout)[0]


def probe_instances(
    instances, timeout: float | None = None
) -> list[ProbeResult]:
    effective_timeout = (
        timeout if timeout is not None else settings.PROBE_TIMEOUT_SECONDS
    )
    return _probe_many(list(instances), effective_timeout)
