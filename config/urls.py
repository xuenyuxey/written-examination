"""URL 配置。

一个 HTTP 请求进入 Django 后：
1. 先经过 settings.MIDDLEWARE 定义的中间件链；
2. 再由这里的 urlpatterns 匹配路径；
3. 命中 ViewSet / 视图函数后，进入 DRF 的请求处理流程。

DRF Router 会根据 ViewSet 自动生成标准 RESTful 路由，不需要手写每个
list / detail 的 path。
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from apps.inventory.views import InstanceViewSet
from apps.organization.views import ClusterViewSet, DepartmentViewSet
from config.views import healthz

# Router 自动生成：
#   GET/POST              /api/instances/
#   GET/PUT/PATCH/DELETE  /api/instances/{id}/
# ViewSet 上的 @action 会额外生成 /api/instances/{id}/probe/ 这类自定义路由。
router = DefaultRouter()
router.register("departments", DepartmentViewSet, basename="department")
router.register("clusters", ClusterViewSet, basename="cluster")
router.register("instances", InstanceViewSet, basename="instance")

urlpatterns = [
    # 根路径不承载业务，直接跳到交互式 API 文档，避免首页 404
    path(
        "",
        RedirectView.as_view(url="/api/docs/", permanent=False),
        name="home",
    ),
    path("admin/", admin.site.urls),
    # 健康检查：给容器 / 负载均衡使用，不查数据库，也不写入请求耗时指标
    path("healthz", healthz, name="healthz"),
    # 所有业务 API 都挂在 /api/ 下，交给 Router 分发
    path("api/", include(router.urls)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
