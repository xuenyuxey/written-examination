# 功能与代码映射（函数级）

> 约定：`文件 → 符号`。DRF `ModelViewSet` 自带的
> `list / create / retrieve / update / partial_update / destroy`
> 属于框架继承实现，不重复展开；表里只列项目自己实现的入口和关键函数。

## 一、题目要求

### 1. 实例、集群、部门模型

| 模型 | 文件 → 类 | 关键内容 |
|---|---|---|
| 部门 | `apps/organization/models.py` → `Department` | `code` 唯一、`parent` 自关联部门树、`TimeStampedModel` |
| 集群 | `apps/organization/models.py` → `Cluster` | 归属 `Department`；`DBType`（MySQL/PostgreSQL）、`Environment` 枚举；`db_type` 供改密适配器选择 |
| 实例 | `apps/inventory/models.py` → `Instance` | `Role` / `Status` 枚举；`UniqueConstraint(cluster, host, port)`；`last_probe_*` 探活快照 |
| 凭证（支撑） | `apps/credentials/models.py` → `InstanceCredential` | 与实例 1:1；`encrypted_password`、`rotation_state`、`rotation_started_at` |
| 轮换审计（支撑） | `apps/credentials/models.py` → `PasswordRotationLog` | 成功/失败、触发方式、错误信息、起止时间 |
| 统计（支撑） | `apps/analytics/models.py` → `DepartmentDailyStat`、`ClusterDailyStat` | `(stat_date, 维度)` 唯一约束 |
| 请求指标（支撑） | `apps/observability/models.py` → `RequestMetric` | 方法、路径、状态码、耗时、用户、IP |
| 时间戳基类 | `apps/common/models.py` → `TimeStampedModel` | `created_at` / `updated_at` 抽象基类 |

### 2. CRUD 接口 + TCP 探活 API

| 功能 | 文件 → 符号 | 说明 |
|---|---|---|
| 路由注册 | `config/urls.py` → `router.register(...)` | `DefaultRouter` 自动生成标准 CRUD 路由 |
| 部门 CRUD | `apps/organization/views.py` → `DepartmentViewSet` | 继承 `ModelViewSet` 提供增删改查 |
| 集群 CRUD | `apps/organization/views.py` → `ClusterViewSet` | 继承 `ModelViewSet` 提供增删改查 |
| 实例 CRUD | `apps/inventory/views.py` → `InstanceViewSet` | 继承 `ModelViewSet` 提供增删改查 |
| 部门序列化 | `apps/organization/serializers.py` → `DepartmentSerializer` | `get_cluster_count`、`validate_parent` |
| 集群序列化 | `apps/organization/serializers.py` → `ClusterSerializer` | `get_instance_count`、部门/枚举展示字段 |
| 实例序列化 | `apps/inventory/serializers.py` → `InstanceSerializer` | `validate_host`、`validate`、`create`、`update`、`_save_credential`、`get_has_password` |
| 凭证入参 | `apps/inventory/serializers.py` → `CredentialInputSerializer` | `password` 设置 `write_only=True` |
| 部门过滤 | `apps/organization/filters.py` → `DepartmentFilter` | 名称/编码模糊、父部门精确匹配 |
| 集群过滤 | `apps/organization/filters.py` → `ClusterFilter` | 部门、类型、环境、名称/编码 |
| 实例过滤 | `apps/inventory/filters.py` → `InstanceFilter` | 部门、集群、状态、角色 |
| 分页 | `apps/common/pagination.py` → `StandardPagination` | 默认 20 条，最大 100 条 |
| 单实例探活 | `apps/inventory/views.py` → `InstanceViewSet.probe` | `get_object()` 后调用探活服务 |
| 批量探活 | `apps/inventory/views.py` → `InstanceViewSet.probe_batch` | 最多 100 个；返回缺失 ID |
| TCP 探测 | `apps/inventory/services.py` → `_tcp_probe` | `socket.create_connection`，只做 TCP |
| 批量探测编排 | `apps/inventory/services.py` → `_probe_many` | 线程池做网络，主线程 `bulk_update` 落库 |
| 单/批探活入口 | `apps/inventory/services.py` → `probe_instance`、`probe_instances` | 读取超时配置、返回 `ProbeResult` |
| 探活响应 | `apps/inventory/serializers.py` → `ProbeResultSerializer`、`ProbeBatchRequestSerializer`、`ProbeBatchResultSerializer` | 响应/入参结构 |
| 受保护删除 | `apps/common/exceptions.py` → `api_exception_handler` | `ProtectedError` → HTTP 409 |

### 3. 每 12 小时随机轮换密码并加密记录

| 功能 | 文件 → 符号 | 说明 |
|---|---|---|
| 定时配置 | `config/settings/base.py` → `CELERY_BEAT_SCHEDULE["rotate-instance-passwords"]` | `crontab(minute=0, hour="0,12")` |
| 批量调度 | `apps/credentials/tasks.py` → `rotate_all_passwords` | 只查询启用且有凭证的实例，逐个 `delay` |
| 单实例任务 | `apps/credentials/tasks.py` → `rotate_instance_password` | 任务入口；可重试错误指数退避 |
| 轮换核心 | `apps/credentials/services.py` → `rotate_instance_credential` | 抢占 → 解密 → 生成 → 改密 → 加密落库 → 审计 |
| 密码生成 | `apps/credentials/services.py` → `generate_password` | 24 位，含大小写/数字/符号 |
| 抢占/释放 | `apps/credentials/services.py` → `_release_claim`、`rotate_instance_credential` 内的原子 `UPDATE` | 并发控制与 stale 恢复 |
| 失败收尾 | `apps/credentials/services.py` → `_record_failure` | 释放状态 + 写失败日志 |
| 结果对象 | `apps/credentials/services.py` → `RotationOutcome` | `rotated / failed / skipped` + `retryable` |
| 改密接口 | `apps/credentials/adapters.py` → `BasePasswordChanger.change_password` | 策略模式扩展点 |
| MySQL 改密 | `apps/credentials/adapters.py` → `MySQLPasswordChanger.change_password` | `ALTER USER USER() IDENTIFIED BY` |
| PG 改密 | `apps/credentials/adapters.py` → `PostgreSQLPasswordChanger.change_password` | `ALTER ROLE CURRENT_USER PASSWORD` |
| 模拟改密 | `apps/credentials/adapters.py` → `SimulatedPasswordChanger.change_password` | `SIMULATE_PASSWORD_CHANGE=True` 时使用 |
| 适配器工厂 | `apps/credentials/adapters.py` → `get_password_changer` | 按 `db_type` 选择实现 |
| 加密/解密 | `apps/common/crypto.py` → `encrypt_secret`、`decrypt_secret`、`_build_cipher`、`_get_keys` | Fernet + MultiFernet |
| 初次写入密码 | `apps/inventory/serializers.py` → `InstanceSerializer._save_credential` | 创建/更新实例时加密凭证 |
| 手动触发 | `apps/inventory/views.py` → `InstanceViewSet.rotate_password` | 校验凭证后 `delay`，返回 202 |
| 密钥配置 | `config/settings/base.py` → `CREDENTIAL_ENCRYPTION_KEYS`、`CREDENTIAL_ENCRYPTION_KEY_VERSION` | 环境变量注入 |
| 模拟开关 | `config/settings/base.py` → `SIMULATE_PASSWORD_CHANGE` | 演示/CI 切换 |

### 4. 每天 00:00 按部门/集群统计并入库

| 功能 | 文件 → 符号 | 说明 |
|---|---|---|
| 定时配置 | `config/settings/base.py` → `CELERY_BEAT_SCHEDULE["collect-daily-instance-stats"]` | `crontab(minute=0, hour=0)` |
| 统计任务 | `apps/analytics/tasks.py` → `collect_daily_instance_stats` | 聚合 + 幂等写入 |
| 聚合查询 | 同上，`Department.objects.annotate(...)` / `Cluster.objects.annotate(...)` | `Count(..., filter=Q(...))` 一次算总数/启用数 |
| 幂等写入 | 同上，`update_or_create` + `transaction.atomic()` | 重复执行覆盖，不重复插入 |
| 部门统计模型 | `apps/analytics/models.py` → `DepartmentDailyStat` | `(stat_date, department)` 唯一 |
| 集群统计模型 | `apps/analytics/models.py` → `ClusterDailyStat` | `(stat_date, cluster)` 唯一 |
| 补数命令 | `apps/analytics/management/commands/collect_stats.py` → `Command.handle` | `collect_stats --date YYYY-MM-DD` |

### 5. 请求耗时中间件

| 功能 | 文件 → 符号 | 说明 |
|---|---|---|
| 中间件注册 | `config/settings/base.py` → `MIDDLEWARE` | 放在认证等中间件之前，覆盖完整链路 |
| 同步入口 | `apps/observability/middleware.py` → `RequestDurationMiddleware.__call__` | 记录起点，`finally` 结算 |
| 异步入口 | `apps/observability/middleware.py` → `RequestDurationMiddleware.__acall__` | ASGI 模式；ORM 放同步线程 |
| 结算 | `apps/observability/middleware.py` → `RequestDurationMiddleware._finish` | 写 `X-Request-Duration-Ms`、记日志、触发落库 |
| 落库 | `apps/observability/middleware.py` → `RequestDurationMiddleware._persist` | 开关/排除路径/采样，异常不影响业务 |
| 客户端 IP | `apps/observability/middleware.py` → `RequestDurationMiddleware._client_ip` | 优先 `X-Forwarded-For` |
| 指标模型 | `apps/observability/models.py` → `RequestMetric` | 一次请求一条明细 |
| 业务配置 | `config/settings/base.py` → `REQUEST_METRICS_ENABLED`、`REQUEST_METRIC_SAMPLE_RATE`、`REQUEST_METRIC_EXCLUDE_PREFIXES` | 开关、采样、排除 |

## 二、附加项

| 附加项 | 文件 → 符号 |
|---|---|
| OpenAPI Schema / Swagger | `config/urls.py` → `SpectacularAPIView`、`SpectacularSwaggerView`；`config/settings/base.py` → `SPECTACULAR_SETTINGS` |
| 接口文档注解 | `apps/inventory/views.py` → `InstanceViewSet.probe`、`probe_batch`、`rotate_password` 上的 `@extend_schema` |
| 轮换审计 | `apps/credentials/models.py` → `PasswordRotationLog`；`apps/credentials/admin.py` → `PasswordRotationLogAdmin` |
| 探活结果快照 | `apps/inventory/models.py` → `Instance.last_probe_at / last_probe_ok / last_probe_latency_ms / last_probe_error`（最近一次，不是完整历史） |
| 健康检查 | `config/views.py` → `healthz`；`config/urls.py` → `/healthz` |
| 统一异常 | `apps/common/exceptions.py` → `api_exception_handler` |
| 演示数据 | `apps/common/management/commands/seed_demo.py` → `Command.handle` |
| Docker 部署 | `Dockerfile`、`docker-compose.yml`（web / worker / beat / db / redis）；`config/settings/prod.py`；`.env.example` |
| 生产配置校验 | `config/settings/prod.py`（缺少密钥直接启动失败） |

## 三、HTTP 请求 → 函数调用链

| 请求 | 调用链 |
|---|---|
| `GET /api/instances/` | `RequestDurationMiddleware.__call__` → `InstanceViewSet`（继承 `list`）→ `InstanceFilter` / 搜索 / 分页 → `InstanceSerializer` → ORM → `RequestDurationMiddleware._finish` / `_persist` |
| `POST /api/instances/` | `__call__` → `InstanceViewSet`（继承 `create`）→ `InstanceSerializer.validate` → `create` → `_save_credential` → `encrypt_secret` → ORM |
| `POST /api/instances/{id}/probe/` | `__call__` → `InstanceViewSet.probe` → `probe_instance` → `_probe_many` → `_tcp_probe` → `Instance.objects.bulk_update` |
| `POST /api/instances/probe-batch/` | `__call__` → `InstanceViewSet.probe_batch` → `probe_instances` → `_probe_many`（线程池）→ `bulk_update` |
| `POST /api/instances/{id}/rotate-password/` | `__call__` → `InstanceViewSet.rotate_password` → `rotate_instance_password.delay` → Redis → worker → `rotate_instance_password` → `rotate_instance_credential` → 适配器 → 加密落库 |
| 每 12 小时定时轮换 | Beat → `rotate_all_passwords` → 多个 `rotate_instance_password` → `rotate_instance_credential` |
| 每天 00:00 统计 | Beat → `collect_daily_instance_stats` → `annotate(Count(...))` → `update_or_create` |

## 四、测试映射

| 测试文件 | 覆盖内容 | 用例数 |
|---|---|---|
| `tests/test_api.py` | 认证、根路径跳转、部门 CRUD、过滤、搜索、实例创建/更新、密码不外泄、唯一约束、受保护删除 409 | 11 |
| `tests/test_probe.py` | 单实例可达/不可达、批量探活与缺失 ID | 3 |
| `tests/test_rotation.py` | 密码生成、轮换成功、失败保留旧密码、可重试/永久错误、并发跳过、stale 抢占、停用实例、无凭证、手动接口、fan-out | 12 |
| `tests/test_stats.py` | 部门/集群两维度、0 实例维度、幂等重跑、默认日期 | 3 |
| `tests/test_middleware.py` | 响应头、指标落库、排除路径、关闭开关 | 3 |
| `tests/test_crypto.py` | 加解密、密文篡改、MultiFernet 密钥轮换、空密文 | 4 |
| `tests/test_schedule.py` | beat 任务配置存在 | 1 |
| **合计** | | **37** |

公共 fixture 在 `tests/conftest.py`：`user`、`api_client`、`department`、`cluster`、`instance`、`credential`、`instance_factory`。
