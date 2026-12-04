# 从 HTTP 请求到数据库：完整链路串讲

这份文档按“一次请求怎么走”的顺序，把项目从接入层、中间件、路由、DRF、ORM 到数据库串起来，并说明每个设计点的原因。配合代码里的中文注释阅读即可。

---

## 1. 总览

### 同步链路（普通 CRUD）

```
客户端 curl / 浏览器
        │
        ▼
gunicorn / runserver（WSGI）或 ASGI Server
        │
        ▼
Django Middleware 链
  SecurityMiddleware
  RequestDurationMiddleware   ← 计时开始，响应时结算
  WhiteNoise / Session / CSRF / Auth ...
        │
        ▼
URL Router（config/urls.py，DRF Router）
        │
        ▼
DRF ViewSet（apps/*/views.py）
  认证 → 权限 → 过滤/搜索/排序 → 分页
        │
        ▼
Serializer（apps/*/serializers.py）
  入参校验 / 出参序列化 / 敏感字段读写控制
        │
        ▼
Django ORM（QuerySet）
        │
        ▼
PostgreSQL / SQLite
        │
        ▼
响应原路返回，RequestDurationMiddleware 在 finally 中：
  - 写响应头 X-Request-Duration-Ms
  - 按配置把一条记录写入 observability_requestmetric
```

### 异步链路（密码轮换）

```
HTTP API（rotate-password）
        │  只做校验 + task.delay()
        ▼
Celery 任务消息 ──► Redis（broker）
                        │
                        ▼
                   Celery Worker
                        │
                        ▼
              credentials/services.py
              抢占轮换权 → 解密旧密码 → 生成新密码
                        │
                        ▼
              credentials/adapters.py
              MySQL / PostgreSQL 真实改密
                        │
                        ▼
        新密码 Fernet 加密 ──► credentials_instancecredential
        审计结果           ──► credentials_passwordrotationlog
```

### 定时链路

```
Celery Beat（单实例）
  ├─ 00:00 / 12:00 → rotate_all_passwords → 按实例 fan-out
  └─ 每天 00:00    → collect_daily_instance_stats → 写两张统计表
```

---

## 2. 读请求：`GET /api/instances/`

### 第 1 步：接入层与中间件

入口在 `config/settings/base.py` 的 `MIDDLEWARE`。

请求是**自上而下**穿过中间件列表的，响应再**自下而上**返回。`RequestDurationMiddleware` 被放在靠前的位置，因此它统计到的是包含认证、会话、CSRF、视图执行在内的完整耗时。

`apps/observability/middleware.py` 的 `__call__`：

1. 请求进入时记录 `time.perf_counter()` 起点；
2. 调用 `self.get_response(request)` 进入下游；
3. 在 `finally` 中调用 `_finish()`，无论成功还是异常都会结算。

### 第 2 步：URL 路由

`config/urls.py` 通过 DRF `DefaultRouter` 注册了三个 ViewSet：

```python
router.register("departments", DepartmentViewSet)
router.register("clusters", ClusterViewSet)
router.register("instances", InstanceViewSet)
```

Router 自动生成：

- `GET/POST /api/instances/`
- `GET/PUT/PATCH/DELETE /api/instances/{id}/`

ViewSet 上的 `@action` 还会生成探活、批量探活、手动轮换等自定义路由。

### 第 3 步：DRF ViewSet 的固定处理顺序

以 `InstanceViewSet.list` 为例，DRF 依次完成：

1. **认证**：Session 或 HTTP Basic；
2. **权限**：全局 `IsAuthenticated`，未登录直接拒绝；
3. **取查询集**：`InstanceViewSet.queryset`，并通过 `select_related` 预加载
   `cluster__department` 和 `credential`，避免序列化时 N+1 查询；
4. **过滤/搜索/排序**：`DjangoFilterBackend` + `SearchFilter` + `OrderingFilter`，
   具体规则在 `apps/inventory/filters.py`；
5. **分页**：`StandardPagination`，默认 20 条，最大 100 条；
6. **序列化**：`InstanceSerializer` 把模型对象转成 JSON。

### 第 4 步：Serializer 决定“什么能返回给前端”

`apps/inventory/serializers.py` 中：

- `cluster_name`、`department_name`、`db_type`：只读展示字段；
- `credential`：`write_only=True`，请求可以带密码，响应永远不会出现密码；
- `credential_username`、`credential_rotated_at`、`has_password`：只读的凭证摘要；
- `last_probe_*`：只读，由探活接口回写。

所以列表响应里有 `has_password: true`、`credential_username: "app_rw"`，但没有密码字段。

### 第 5 步：ORM 生成 SQL

上面的 QuerySet 最终会生成类似：

```sql
SELECT instance.*, cluster.*, department.*, credential.*
FROM inventory_instance AS instance
INNER JOIN organization_cluster AS cluster ON ...
INNER JOIN organization_department AS department ON ...
LEFT OUTER JOIN credentials_instancecredential AS credential ON ...
ORDER BY instance.id
LIMIT 20;
```

`select_related` 把这些表一次性 JOIN 出来，而不是每条实例再查一次集群/部门。

### 第 6 步：响应返回与中间件结算

DRF 把序列化结果交给 Renderer 输出 JSON。响应回到 `RequestDurationMiddleware`：

1. `_finish()` 计算总耗时；
2. 写入响应头 `X-Request-Duration-Ms`；
3. `_persist()` 过滤路径、采样后，向 `observability_requestmetric` 插入一条记录；
4. 指标写入失败只记日志，不影响业务响应。

### 观察点

```bash
curl -i -u demo:DemoPass!2026 http://localhost:8008/api/instances/
# 看 X-Request-Duration-Ms

docker compose exec web python manage.py shell -c \
  "from apps.observability.models import RequestMetric; print(RequestMetric.objects.last().__dict__)"
```

---

## 3. 写请求：`POST /api/instances/`

### 第 1 步：入参校验

请求体示例：

```json
{
  "name": "order-db-01",
  "cluster": 1,
  "host": "10.0.0.10",
  "port": 3306,
  "credential": {"username": "app_rw", "password": "InitPassw0rd!"}
}
```

`InstanceSerializer` 做三层校验：

1. 字段级：`host` 正则、`port` 范围（模型 validator）、密码最小长度；
2. 对象级 `validate()`：同一集群下 `(host, port)` 不能重复；
3. 数据库层：`UniqueConstraint(cluster, host, port)` 作为最后一道防线。

### 第 2 步：事务内落库

`InstanceSerializer.create()` 使用 `@transaction.atomic`：

```python
credential_data = validated_data.pop("credential", None)
instance = super().create(validated_data)
if credential_data:
    self._save_credential(instance, credential_data)
```

`_save_credential()`：

1. 调用 `encrypt_secret(password)`，用 Fernet 加密；
2. `InstanceCredential.objects.update_or_create(...)` 写入密文、密钥版本、轮换时间。

数据库层面等价于：

```sql
BEGIN;
INSERT INTO inventory_instance (...) VALUES (...);
INSERT INTO credentials_instancecredential (... encrypted_password ...) VALUES (...);
COMMIT;
```

任何一步失败都会整体回滚，不会出现“实例建好了但密码没存进去”。

### 第 3 步：返回结果

序列化器只返回 `has_password=true`、`credential_username` 等摘要，不返回明文密码，也不返回写入口的 `credential` 字段。

---

## 4. 探活：`POST /api/instances/{id}/probe/`

### 单实例

1. `InstanceViewSet.probe()` 调 `get_object()`，完成主键查找 + 权限校验；
2. `apps/inventory/services.py::probe_instance()`：
   - `socket.create_connection((host, port), timeout=...)` 只做 TCP 连接；
   - 记录耗时；
   - 异常（拒绝、超时）也转成结构化结果；
3. 把结果回写到实例的 `last_probe_*` 字段；
4. 返回本次探活结果。

### 批量

`probe_batch()`：

1. 请求体由 `ProbeBatchRequestSerializer` 校验：1–100 个 ID；
2. `get_queryset().filter(id__in=...)` 只取存在的实例；
3. 不存在的 ID 单独放进 `missing_instance_ids`；
4. `probe_instances()` 用线程池并发做网络探测，最大并发由 `PROBE_MAX_WORKERS` 控制；
5. **数据库写入回到主线程**，用一次 `bulk_update` 写完所有探活字段。

为什么网络在线程池、数据库回主线程？网络等待可以并发，但 Django 的数据库连接是线程局部的，跨线程复用容易出问题；批量写回主线程还能减少 SQL 次数。

---

## 5. 密码轮换

### 5.1 手动触发

`POST /api/instances/{id}/rotate-password/`：

1. `rotate_password()` 检查凭证是否存在，没有则直接 400；
2. `rotate_instance_password.delay(instance.pk, "manual")` 把任务投递到 Redis；
3. 立即返回 `202 Accepted` 和 `task_id`，**不在 Web 请求里做真实改密**。

### 5.2 Worker 执行

`apps/credentials/tasks.py::rotate_instance_password` 消费任务，调用
`apps/credentials/services.py::rotate_instance_credential()`。

核心步骤：

1. **原子抢占轮换权**
   `rotation_state=idle` 才能被一条 `UPDATE` 置为 `in_progress`；
   并发任务只有一个能成功，其他直接跳过。
   超过 `CREDENTIAL_ROTATION_STALE_MINUTES`（默认 15 分钟）仍是 `in_progress`
   的凭证可以被重新抢占，防止 worker 崩溃后永久锁死。
2. **读取凭证、检查实例状态**
   实例已停用则释放轮换权并跳过。
3. **事务外做网络改密**
   - 用旧密码解密后连接目标库；
   - 生成 24 位随机密码；
   - 通过适配器执行改密。
   网络 IO 不放进数据库事务，避免连接超时长时间持锁。
4. **成功后加密落库**
   - 只有数据库侧改密成功，才用 Fernet 加密新密码；
   - 在短事务中更新密文、`rotated_at`，并把状态释放回 `idle`。
5. **写审计日志**
   `PasswordRotationLog` 记录 success / failed、触发方式、起止时间、错误信息。

失败时：

- 旧密文保持不变；
- 释放轮换权；
- 写失败日志；
- `retryable=True` 的错误由任务指数退避重试（60s / 120s / 240s，最多 3 次）。

### 5.3 适配器

`apps/credentials/adapters.py` 使用策略模式：

| 数据库 | 连接库 | 改密 SQL |
|---|---|---|
| MySQL | PyMySQL | `ALTER USER USER() IDENTIFIED BY %s` |
| PostgreSQL | psycopg | `ALTER ROLE CURRENT_USER PASSWORD <literal>` |

使用实例自身账号连接，因此不需要额外保存管理员凭证。
`SIMULATE_PASSWORD_CHANGE=True` 时切换为模拟适配器，用于演示和 CI。

### 5.4 定时触发

`config/settings/base.py`：

```python
"rotate-instance-passwords": {
    "task": "apps.credentials.tasks.rotate_all_passwords",
    "schedule": crontab(minute=0, hour="0,12"),
}
```

Beat 每 12 小时投递 `rotate_all_passwords`，后者只做查询和 fan-out：
为每个启用且已配置凭证的实例投递一个独立任务。

---

## 6. 每日统计：每天 00:00

```python
"collect-daily-instance-stats": {
    "task": "apps.analytics.tasks.collect_daily_instance_stats",
    "schedule": crontab(minute=0, hour=0),
}
```

`apps/analytics/tasks.py`：

1. 统计日期默认取 `timezone.localdate()`，时区为 `Asia/Shanghai`；
2. 以部门/集群为主表做 LEFT JOIN，没有实例的维度也会写入 0；
3. 用 `Count(..., filter=Q(...))` 一次查出总数和启用数；
4. `transaction.atomic()` 内对两张表执行 `update_or_create`；
5. 唯一约束 `(stat_date, department)` / `(stat_date, cluster)` 保证同一天重复执行
   是覆盖而不是重复插入。

支持补数：

```bash
docker compose exec web python manage.py collect_stats --date 2026-12-01
```

---

## 7. 请求耗时中间件

`apps/observability/middleware.py`：

- 同步链路实现 `__call__`，异步链路实现 `__acall__`；
- 无论成功失败都在 `finally` 结算；
- 响应头 `X-Request-Duration-Ms`；
- 写入 `RequestMetric` 前做三层过滤：
  1. `REQUEST_METRICS_ENABLED` 总开关；
  2. 排除 `/static/`、`/healthz`、schema/docs 等路径；
  3. `REQUEST_METRIC_SAMPLE_RATE` 采样率；
- 写库异常只记录日志，不影响业务请求。

高 QPS 时可以改成 Celery 异步写或本地缓冲批量插入，当前实现优先保证简单、可观察。

---

## 8. 关键设计取舍（面试可展开）

1. **为什么凭证单独建表？**
   实例列表接口天然带不出密码；权限、审计、轮换状态可以独立演进；序列化器只暴露摘要。

2. **为什么用可逆加密而不是 Django 密码哈希？**
   轮换前需要用旧密码连接数据库，哈希无法还原明文。Fernet 提供加密 + HMAC 防篡改，
   `MultiFernet` 支持密钥轮换。

3. **为什么网络改密不放在事务里？**
   目标库可能超时，长时间持锁会拖垮主库连接；因此先抢占状态、事务外改密、成功后再短事务落库。

4. **为什么要原子抢占状态？**
   beat 手动重试、多个 worker 都可能同时处理同一实例；一条条件 `UPDATE` 比“先查后改”更可靠。

5. **为什么用 202 + Celery？**
   改密依赖外部数据库，耗时不可控；Web 请求只负责受理，worker 负责执行和重试。

6. **为什么统计用 update_or_create + 唯一约束？**
   定时任务可能重跑、补数、并发执行，唯一约束保证幂等。

7. **为什么探活网络在线程池、数据库写回主线程？**
   网络等待可并发；Django 数据库连接线程局部，避免跨线程复用；`bulk_update` 减少 SQL。

8. **为什么删除受保护数据返回 409？**
   `PROTECT` 外键阻止误删；统一异常处理把 `ProtectedError` 翻译成 409，而不是 500。

---

## 9. 本地如何自己走一遍

```bash
# 1. 看请求与任务日志
docker compose logs -f web
docker compose logs -f worker
docker compose logs -f beat

# 2. 发一个读请求，看耗时头
curl -i -u demo:DemoPass!2026 http://localhost:8008/api/instances/

# 3. 创建带凭证的实例
curl -u demo:DemoPass!2026 -H 'Content-Type: application/json' \
  -X POST http://localhost:8008/api/instances/ \
  -d '{"name":"demo-db","cluster":1,"host":"redis","port":6379,
       "credential":{"username":"u","password":"InitPassw0rd!"}}'

# 4. 探活 + 手动轮换
curl -u demo:DemoPass!2026 -X POST http://localhost:8008/api/instances/7/probe/
curl -u demo:DemoPass!2026 -X POST http://localhost:8008/api/instances/7/rotate-password/

# 5. 查数据库结果
docker compose exec web python manage.py shell -c \
  "from apps.credentials.models import PasswordRotationLog; print(list(PasswordRotationLog.objects.values()))"
```

测试里也按同样的链路覆盖：`tests/test_api.py`（HTTP -> ORM）、
`tests/test_probe.py`、`tests/test_rotation.py`、`tests/test_stats.py`、
`tests/test_middleware.py`。
