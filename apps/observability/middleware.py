"""请求耗时中间件（HTTP 链路的第一站）。

以同步模式为例，一次请求的完整顺序是：

    gunicorn
      -> SecurityMiddleware
      -> RequestDurationMiddleware   ← 本文
      -> 认证 / 会话 / CSRF 等中间件
      -> URL 路由
      -> DRF ViewSet
      -> ORM
      -> PostgreSQL

    响应再原路返回，RequestDurationMiddleware 在 finally 中结算总耗时。

因此这里做两件事：
1. 给响应加 X-Request-Duration-Ms 头；
2. 把指标写入 RequestMetric 表（可采样、可排除、可关闭）。

指标写入失败只记日志，绝不能影响业务请求。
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

    # ---- 同步链路（WSGI / gunicorn 默认走这里）----
    def __call__(self, request):
        # 1. 请求刚进入时记下高精度起点
        started = time.perf_counter()
        response = None
        try:
            # 2. 交给下游：其余中间件 -> URL -> DRF ViewSet -> ORM -> 数据库
            response = self.get_response(request)
            return response
        finally:
            # 3. 无论正常返回还是抛异常，都在 finally 里结算耗时
            self._finish(request, response, time.perf_counter() - started)

    # ---- 异步链路（ASGI 部署时 Django 会调用 __acall__）----
    async def __acall__(self, request):
        started = time.perf_counter()
        response = None
        try:
            response = await self.get_response(request)
            return response
        finally:
            # ORM / request.user 是同步 API，放回同步线程执行，避免阻塞事件循环
            await sync_to_async(self._finish, thread_sensitive=True)(
                request, response, time.perf_counter() - started
            )

    def _finish(self, request, response, elapsed_seconds: float) -> None:
        duration_ms = elapsed_seconds * 1000

        # 响应头：调用方 / 网关无需查库就能拿到本次耗时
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
        # 响应头给外部看，落库给内部做统计 / 排障
        self._persist(request, response, duration_ms)

    def _persist(self, request, response, duration_ms: float) -> None:
        # 三层过滤：总开关 -> 路径排除 -> 采样率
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

        # 在同步上下文中读取 request.user，避免异步链路触发同步 ORM 报错
        user = getattr(request, "user", None)
        user_id = None
        if user is not None and getattr(user, "is_authenticated", False):
            user_id = getattr(user, "pk", None)

        try:
            from .models import RequestMetric

            # 直接用 ORM 写入，链路最短、代码最直观；
            # 如果 QPS 很高，可以改成 Celery 异步写或本地缓冲后批量插入。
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
