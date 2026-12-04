"""TCP 端口探活。

探测流程：
1. socket.create_connection 只建立 TCP 连接，不执行数据库协议握手；
2. 批量探测时把“网络等待”放进线程池，避免串行超时；
3. 数据库写入统一回到调用线程，用 bulk_update 批量更新，
   既避免跨线程复用连接，也比逐条 save 少很多 SQL。
"""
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
    """只做 TCP 连接探测，不执行任何数据库协议握手。

    返回 (是否可达, 耗时毫秒, 错误信息)。超时也算一种“不可达”，
    耗时照样记录，便于判断是网络慢还是端口直接拒绝。
    """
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

    # 阶段一：只做网络探测。
    # 单实例直接同步执行，省掉线程池开销；批量才并发，且限制最大并发数。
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

    # 阶段二：回到当前线程，把结果汇总写回模型实例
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

    # 阶段三：一次 bulk_update 写完所有实例的探活字段，减少 SQL 次数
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
