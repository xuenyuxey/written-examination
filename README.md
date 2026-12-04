# 数据库实例管理系统

基于 **Django 5.2 + Django REST Framework + Celery** 的企业内部数据库实例管理系统，实例/集群/部门建模、CRUD、TCP 探活、12 小时密码轮换与加密存储、每日统计、请求耗时中间件。

## 功能对照

| 题目要求 | 实现位置（文件 → 关键函数/类） |
|---|---|
| 1. 实例、集群、部门模型 | `apps/organization/models.py` → `Department`、`Cluster`；`apps/inventory/models.py` → `Instance`；支撑模型：`InstanceCredential`、`PasswordRotationLog`、`DepartmentDailyStat`、`ClusterDailyStat`、`RequestMetric` |
| 2. CRUD 接口 + TCP 探活 API | `apps/organization/views.py` → `DepartmentViewSet`、`ClusterViewSet`；`apps/inventory/views.py` → `InstanceViewSet`（CRUD 继承自 `ModelViewSet`，自定义 `probe`、`probe_batch`）；`apps/inventory/services.py` → `_tcp_probe`、`_probe_many`、`probe_instance`、`probe_instances`；`apps/inventory/serializers.py` → `InstanceSerializer.validate/create/update/_save_credential` |
| 3. 每 12 小时随机轮换密码并加密记录 | 定时：`config/settings/base.py` → `CELERY_BEAT_SCHEDULE["rotate-instance-passwords"]`；任务：`apps/credentials/tasks.py` → `rotate_all_passwords`、`rotate_instance_password`；核心：`apps/credentials/services.py` → `rotate_instance_credential`、`generate_password`；改密：`apps/credentials/adapters.py` → `MySQLPasswordChanger.change_password`、`PostgreSQLPasswordChanger.change_password`；加密：`apps/common/crypto.py` → `encrypt_secret`、`decrypt_secret` |
| 4. 每天 00:00 按部门/集群统计并入库 | 定时：`config/settings/base.py` → `CELERY_BEAT_SCHEDULE["collect-daily-instance-stats"]`；任务：`apps/analytics/tasks.py` → `collect_daily_instance_stats`；模型：`apps/analytics/models.py` → `DepartmentDailyStat`、`ClusterDailyStat`；补数：`apps/analytics/management/commands/collect_stats.py` → `Command.handle` |
| 5. 请求耗时中间件 | 注册：`config/settings/base.py` → `MIDDLEWARE`；实现：`apps/observability/middleware.py` → `RequestDurationMiddleware.__call__/__acall__/_finish/_persist`；模型：`apps/observability/models.py` → `RequestMetric` |
| 附加：审计、探活快照、OpenAPI、Docker、测试 | 审计：`PasswordRotationLog`；探活快照：`Instance.last_probe_*`；OpenAPI：`config/urls.py` + `@extend_schema`；Docker：`Dockerfile` / `docker-compose.yml`；测试：`tests/test_*.py` |

> 更细的函数级映射（每个函数的职责、请求调用链、测试分布）见
> [docs/FEATURE_MAP.md](docs/FEATURE_MAP.md)。

## 技术栈

- Python 3.13 / Django 5.2 LTS / DRF 3.16
- PostgreSQL 16（开发可切 SQLite）
- Celery 5.5 + Redis（broker / result backend / beat）
- cryptography（Fernet 对称加密）
- drf-spectacular（OpenAPI）、pytest + pytest-django

## 目录结构

```
config/
  settings/            # base / dev / prod / test 分层配置
  celery.py            # Celery 入口
  urls.py              # 路由 + OpenAPI 文档
apps/
  common/              # 抽象模型、加解密工具、分页、seed_demo 命令
  organization/        # Department、Cluster
  inventory/           # Instance、TCP 探活
  credentials/         # 凭证、改密适配器、轮换服务、Celery 任务
  analytics/           # 部门/集群每日统计
  observability/       # 请求耗时中间件与指标
tests/                 # 37 个单元/接口测试
docs/                  # 请求链路串讲等设计文档
docker-compose.yml     # web / worker / beat / postgres / redis
```

> 从 HTTP 请求到数据库的完整调用链、异步任务链路和每一步的设计原因，
> 见 [docs/REQUEST_FLOW.md](docs/REQUEST_FLOW.md)。代码里也按同样的顺序加了中文注释。

## 数据模型

```
Department 1 ── N Cluster 1 ── N Instance 1 ── 1 InstanceCredential
     │                              │
     └── N DepartmentDailyStat      └── N PasswordRotationLog
                ClusterDailyStat
```

- **Department**：`code` 唯一，`parent` 自关联支持部门树。
- **Cluster**：归属部门，带 `db_type`（MySQL/PostgreSQL）与环境（prod/test/...）。
- **Instance**：`(cluster, host, port)` 唯一；`db_name` 供 PostgreSQL 改密连接使用；保存最近探活结果。
- **InstanceCredential**：与实例 1:1，密码以 Fernet 密文存入 `BinaryField`；`rotation_state` 用于并发抢占。
- **PasswordRotationLog**：每次轮换的成功/失败审计。
- **DepartmentDailyStat / ClusterDailyStat**：`(stat_date, 维度)` 唯一，保证统计幂等。
- **RequestMetric**：方法、路径、状态码、耗时、用户、IP。

## 快速开始

### 方式一：Docker Compose（推荐）

```bash
cp .env.example .env

# 1) 生成 Django SECRET_KEY
python -c "import secrets; print(secrets.token_urlsafe(50))"
#    把结果写入 .env 的 DJANGO_SECRET_KEY

# 2) 生成凭证加密密钥
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
#    把结果写入 .env 的 CREDENTIAL_ENCRYPTION_KEYS

docker compose up -d --build

# 创建管理员、导入演示数据
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_demo
```

启动后：

- 首页 http://localhost:8000/ 会自动跳转到 API 文档
- OpenAPI 文档：http://localhost:8000/api/docs/
- Django Admin：http://localhost:8000/admin/
- 健康检查：http://localhost:8000/healthz
- 若 8000 被占用，可在 `.env` 中设置 `WEB_PORT=8008`，访问端口随之改变。
- `web` 启动时自动执行 `migrate` 与 `collectstatic`；`worker`、`beat` 独立容器运行。

演示密码轮换时，建议在 `.env` 中设置：

```dotenv
SIMULATE_PASSWORD_CHANGE=True   # 不连接真实数据库，只生成密码并加密落库
```

### 方式二：本地开发

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows Git Bash；PowerShell 用 .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

cp .env.example .env                 # 按上文生成并填入 SECRET_KEY / 加密密钥

# 使用 SQLite 快速体验（或启动本地 PostgreSQL 并用 .env 中的 DATABASE_URL）
export DATABASE_URL=sqlite:///db.sqlite3

python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo

# 终端 1
python manage.py runserver
# 终端 2（需要 Redis）
celery -A config worker -l info
# 终端 3（需要 Redis）
celery -A config beat -l info
```

> 没有 Redis 时，可设置 `CELERY_TASK_ALWAYS_EAGER=True` 让任务同步执行（仅适合本地验证，beat 仍需 Redis）。
> 本地没有真实数据库实例时，将 `SIMULATE_PASSWORD_CHANGE=True`。

## API 一览

所有业务接口要求认证（Session 或 HTTP Basic）。分页默认 20 条，支持 `page`、`page_size`（最大 100）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/api/departments/` | 部门列表 / 新建 |
| GET/PUT/PATCH/DELETE | `/api/departments/{id}/` | 部门详情 / 更新 / 删除 |
| GET/POST | `/api/clusters/` | 集群列表 / 新建 |
| GET/PUT/PATCH/DELETE | `/api/clusters/{id}/` | 集群详情 / 更新 / 删除 |
| GET/POST | `/api/instances/` | 实例列表 / 新建 |
| GET/PUT/PATCH/DELETE | `/api/instances/{id}/` | 实例详情 / 更新 / 删除 |
| POST | `/api/instances/{id}/probe/` | 探测单个实例 TCP 端口 |
| POST | `/api/instances/probe-batch/` | 批量探测，最多 100 个 |
| POST | `/api/instances/{id}/rotate-password/` | 手动触发一次密码轮换（202） |
| GET | `/api/schema/`、`/api/docs/` | OpenAPI schema / Swagger UI |
| GET | `/healthz` | 健康检查（不记录耗时指标） |

过滤参数：

- 实例：`department`、`cluster`、`status`、`role`、`search`（名称/主机/集群）、`ordering`。
- 集群：`department`、`db_type`、`environment`、`search`。

示例：

```bash
# 创建实例并携带初始账号密码（密码只写不读）
curl -u admin:your-password -X POST http://localhost:8000/api/instances/ \
  -H 'Content-Type: application/json' \
  -d '{
        "name": "order-db-01",
        "cluster": 1,
        "host": "10.0.0.10",
        "port": 3306,
        "credential": {"username": "app_rw", "password": "InitPassw0rd!"}
      }'

# 探活
curl -u admin:your-password -X POST http://localhost:8000/api/instances/1/probe/
# => {"instance_id":1,"host":"10.0.0.10","port":3306,"reachable":true,...,"latency_ms":3.2}

# 手动触发轮换
curl -u admin:your-password -X POST http://localhost:8000/api/instances/1/rotate-password/
```

## 请求链路串讲

一次请求如何经过中间件、URL、ViewSet、Serializer、ORM 落到数据库；
密码轮换如何从 API 投递到 Celery worker 再连接目标库，
详见 **[docs/REQUEST_FLOW.md](docs/REQUEST_FLOW.md)**。

## 关键设计说明

### 1. 凭证加密与密钥轮换

- 使用 `cryptography` 的 **Fernet**（AES-128-CBC + HMAC-SHA256）可逆加密，因为轮换密码前需要用旧密码连接数据库；Django 自带的单向哈希不适用。
- 密钥来自 `CREDENTIAL_ENCRYPTION_KEYS` 环境变量，支持逗号分隔多个密钥并由 `MultiFernet` 管理：第一个用于加密，其余用于解密历史密文。轮换密钥时把新密钥放到第一位，旧密文仍可读。
- `prod` 配置在缺少密钥或 `SECRET_KEY` 时直接启动失败；`.env` 已加入 `.gitignore`。
- 密码字段 `editable=False`，接口序列化器只返回 `has_password` / `credential_username` / `credential_rotated_at`，明文永不进入响应或日志。

### 2. 密码轮换（每 12 小时）

- beat 配置：`crontab(minute=0, hour="0,12")`，时区 `Asia/Shanghai`。
- `rotate_all_passwords` 只枚举启用且已配置凭证的实例，逐个下发 `rotate_instance_password` 任务，避免单任务长时间执行。
- 单实例流程：
  1. 原子更新 `rotation_state=in_progress` 抢占轮换权，并发任务直接跳过；
  2. 在事务外完成网络改密（避免长事务/行锁）；
  3. 改密成功后才加密新密码并落库；失败保留旧密文并写审计日志；
  4. 可重试错误（连接失败等）由任务指数退避重试 3 次；认证失败等永久错误不重试；
  5. 超过 15 分钟仍为 `in_progress` 的凭证可被重新抢占，防止 worker 崩溃导致死锁。
- 真实改密使用实例自身账号连接：
  - MySQL：`ALTER USER USER() IDENTIFIED BY ...`（PyMySQL 参数化转义）
  - PostgreSQL：`ALTER ROLE CURRENT_USER PASSWORD ...`（psycopg `sql.Literal`）
- `SIMULATE_PASSWORD_CHANGE=True` 时走模拟适配器，便于无真实实例的演示与 CI。
- 若数据库密码已修改但加密落库失败，会记录 CRITICAL 日志并提示人工处理（避免用已失效的旧密码盲目重试）。

### 3. 每日统计（00:00）

- beat 配置：`crontab(minute=0, hour=0)`，统计“本地日期”（`timezone.localdate()`）。
- 以部门和集群为主表做 LEFT JOIN，实例数量为 0 的维度也会记录。
- 写入使用 `update_or_create` + 唯一约束，重复执行同一天不会产生重复行，可安全重跑。
- 支持补数：`python manage.py collect_stats --date 2026-11-24`。

### 4. 请求耗时中间件

- 位于中间件链靠前位置，覆盖认证、会话、视图的完整耗时；同时支持同步与异步视图（`__call__` / `__acall__`）。
- 所有响应写入 `X-Request-Duration-Ms` 头。
- 按采样率写入 `RequestMetric` 表，默认排除 `/static/`、`/healthz`、schema/docs 等路径；指标写入异常只记日志，不影响业务请求。
- 高 QPS 场景可将落库改为批量缓冲或 Celery 异步写，配置项已预留（`REQUEST_METRICS_ENABLED`、`REQUEST_METRIC_SAMPLE_RATE`）。

### 5. 探活

- 仅做 TCP `socket.create_connection`，超时默认 3 秒，不执行数据库协议握手。
- 批量探活用线程池限并发（默认 10），网络探测在线程中执行，数据库写入回到主线程 `bulk_update`，避免连接跨线程问题。
- 结果回写实例的 `last_probe_*` 字段，接口同时返回本次结果。

## 测试

```bash
pytest
```

覆盖范围（37 个用例）：

- 加密/解密、密文篡改、MultiFernet 密钥轮换；
- 部门/集群/实例 CRUD、认证、过滤、搜索、唯一约束、密码不外泄；
- 受 PROTECT 保护的删除返回 409 而不是 500；
- 探活成功/失败/批量与缺失 ID；
- 轮换成功、失败保留旧密码、并发跳过、stale 抢占、停用实例、无凭证；
- 手动轮换接口的成功与 400 分支；
- 每日统计的部门/集群两种维度、0 实例部门、幂等重跑、默认日期；
- 中间件响应头、指标落库、排除路径、关闭开关；
- beat 定时任务配置。

## 安全与运维注意

- **密钥管理**：生产环境请用 KMS/Vault 注入 `CREDENTIAL_ENCRYPTION_KEYS`，不要把密钥写进镜像或仓库。
- **beat 单实例**：生产环境只运行一个 beat，避免定时任务重复触发；任务本身也做了幂等/抢占保护。
- **探活 SSRF**：当前允许探测任意 host/port，生产环境建议增加内网 CIDR 白名单或审批流程。
- **传输安全**：Basic Auth 仅用于演示，生产环境应在 HTTPS 反向代理后使用，或接入 Token/OIDC。
- **审计**：轮换日志已落库，可进一步接入统一审计平台。
- **指标量级**：`RequestMetric` 会持续增长，生产环境建议按时间分区并配置清理策略。

## 已知限制与可扩展点

- 改密使用实例自身账号修改自身密码；若企业规范要求由管理员账号代改，可在 `adapters.py` 增加管理员凭证配置。
- 暂无统计查询 API / 看板，数据可在 Admin 查看或按需增加只读接口。
- 未实现密钥轮换后的全量重加密命令（MultiFernet 已保证旧密文可读，可后续增加 reencrypt 命令）。
- 未接入限流、审计平台、Prometheus 指标导出。
