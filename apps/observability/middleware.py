"""请求耗时中间件。

- 同步视图和异步视图都支持；
- 响应头写入 X-Request-Duration-Ms；
- 按配置采样写入 RequestMetric 表，排除静态资源 / 健康检查等路径；
- 指标写入失败只记录日志，绝不影响主请求。
"""
import logging
import random
import time

from asgiref.sync import sync_to_async
from django.conf import settings

logger = logging.getLogger(__name__)

HEADER_NAME = "X-Request-Duration-Ms"


class RequestDurationMiddleware:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response

    # ---- 同步链路 ----
    def __call__(self, request):
        started = time.perf_counter()
        response = None
        try:
            response = self.get_response(request)
            return response
        finally:
            self._finish(request, response, time.perf_counter() - started)

    # ---- 异步链路 ----
    async def __acall__(self, request):
        started = time.perf_counter()
        response = None
        try:
            response = await self.get_response(request)
            return response
        finally:
            await sync_to_async(self._finish, thread_sensitive=True)(
                request, response, time.perf_counter() - started
            )

    def _finish(self, request, response, elapsed_seconds: float) -> None:
        duration_ms = elapsed_seconds * 1000
        if response is not None:
            try:
                response[HEADER_NAME] = f"{duration_ms:.3f}"
            except Exception:  # pragma: no cover - 某些流式响应可能不允许设置头
                logger.debug("无法为响应设置耗时头", exc_info=True)

        logger.debug(
            "%s %s -> %s %.3fms",
            request.method,
            request.path,
            getattr(response, "status_code", "-"),
            duration_ms,
        )
        self._persist(request, response, duration_ms)

    def _persist(self, request, response, duration_ms: float) -> None:
        if response is None or not getattr(
            settings, "REQUEST_METRICS_ENABLED", True
        ):
            return

        path = request.path
        excluded_prefixes = getattr(
            settings, "REQUEST_METRIC_EXCLUDE_PREFIXES", []
        )
        if any(path.startswith(prefix) for prefix in excluded_prefixes):
            return

        sample_rate = float(getattr(settings, "REQUEST_METRIC_SAMPLE_RATE", 1.0))
        if sample_rate < 1.0 and random.random() > sample_rate:
            return

        user = getattr(request, "user", None)
        user_id = None
        if user is not None and getattr(user, "is_authenticated", False):
            user_id = getattr(user, "pk", None)

        try:
            from .models import RequestMetric

            RequestMetric.objects.create(
                method=request.method,
                path=path[:512],
                status_code=getattr(response, "status_code", 0),
                duration_ms=round(duration_ms, 3),
                user_id=user_id,
                ip_address=self._client_ip(request)[:64],
            )
        except Exception:  # pragma: no cover - 指标失败不影响业务
            logger.exception("写入请求耗时指标失败")

    @staticmethod
    def _client_ip(request) -> str:
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        return request.META.get("REMOTE_ADDR", "")
