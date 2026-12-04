"""基础配置：dev / prod / test 共用。"""
from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    DJANGO_SECRET_KEY=(str, ""),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
)
# 本地开发时读取项目根目录的 .env；文件不存在时静默跳过
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
if not SECRET_KEY:
    # dev 兜底；prod.py 会强制要求显式配置
    SECRET_KEY = "django-insecure-development-only-key-change-me"

DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # 第三方
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    # 业务
    "apps.common",
    "apps.organization",
    "apps.inventory",
    "apps.credentials",
    "apps.analytics",
    "apps.observability",
]

# 中间件的执行顺序：请求自上而下穿过列表，响应自下而上返回。
# 耗时中间件放在靠前的位置，才能把认证、会话、CSRF、视图执行都算进总耗时。
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # 横切逻辑：记录开始时间 -> 交给下游 -> 响应返回时算耗时、写响应头、落库
    "apps.observability.middleware.RequestDurationMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# 数据库连接串由环境变量注入：本地默认 SQLite / Docker 中为 PostgreSQL，
# 代码本身不感知具体数据库，便于开发和部署切换。
DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://postgres:postgres@localhost:5432/db_instance_manager",
    )
}
# 复用连接，减少每个请求重新建连的开销
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
# DRF 的全局请求处理约定：
# - 认证：Session（浏览器/Admin）或 Basic Auth（curl/脚本）
# - 权限：默认所有 API 必须登录
# - 过滤：兼容 URL 查询参数 + 搜索 + 排序
# - 分页：统一 20 条/页，避免列表接口拖垮数据库
# - 异常：ProtectedError 统一转成 409，而不是 500
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "数据库实例管理系统 API",
    "DESCRIPTION": "企业内部数据库实例、集群、部门管理；探活；密码轮换与统计。",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

# ---------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/1")
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 240
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_TASK_EAGER_PROPAGATES = True

# Celery Beat 只负责“按时把任务投递到 broker（Redis）”，真正执行的是 worker。
# 这里用 crontab 而不是 timedelta，是为了让执行时间点可预测：
# - 每 12 小时：每天 00:00 和 12:00
# - 每天统计：00:00
CELERY_BEAT_SCHEDULE = {
    "rotate-instance-passwords": {
        "task": "apps.credentials.tasks.rotate_all_passwords",
        "schedule": crontab(minute=0, hour="0,12"),
    },
    "collect-daily-instance-stats": {
        "task": "apps.analytics.tasks.collect_daily_instance_stats",
        "schedule": crontab(minute=0, hour=0),
    },
}

# ---------------------------------------------------------------------------
# 业务配置
# ---------------------------------------------------------------------------
# 主密钥放第一位；追加新密钥可用于轮换，旧密文仍可由 MultiFernet 解密
CREDENTIAL_ENCRYPTION_KEYS = env.list("CREDENTIAL_ENCRYPTION_KEYS", default=[])
CREDENTIAL_ENCRYPTION_KEY_VERSION = env.int("CREDENTIAL_ENCRYPTION_KEY_VERSION", default=1)
CREDENTIAL_CONNECT_TIMEOUT = env.int("CREDENTIAL_CONNECT_TIMEOUT", default=5)
CREDENTIAL_ROTATION_STALE_MINUTES = env.int("CREDENTIAL_ROTATION_STALE_MINUTES", default=15)

# True 时不连接真实数据库，方便演示 / CI
SIMULATE_PASSWORD_CHANGE = env.bool("SIMULATE_PASSWORD_CHANGE", default=False)

PROBE_TIMEOUT_SECONDS = env.float("PROBE_TIMEOUT_SECONDS", default=3.0)
PROBE_MAX_WORKERS = env.int("PROBE_MAX_WORKERS", default=10)

REQUEST_METRICS_ENABLED = env.bool("REQUEST_METRICS_ENABLED", default=True)
REQUEST_METRIC_SAMPLE_RATE = env.float("REQUEST_METRIC_SAMPLE_RATE", default=1.0)
REQUEST_METRIC_EXCLUDE_PREFIXES = env.list(
    "REQUEST_METRIC_EXCLUDE_PREFIXES",
    default=["/static/", "/healthz", "/admin/jsi18n", "/api/schema", "/api/docs"],
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {
            "format": "{asctime} {levelname} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "simple",
        },
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
    },
}
