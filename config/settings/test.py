"""测试配置：内存 SQLite，Celery 同步执行。"""
from .base import *  # noqa: F401,F403

DEBUG = False
SECRET_KEY = "test-secret-key"
ALLOWED_HOSTS = ["*"]
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_RESULT_BACKEND = "cache+memory://"

CREDENTIAL_ENCRYPTION_KEYS = [
    "sFyqNoeGU-kDvuVX5bj0zspXZ9dggkr1q3H0y2Pm69Y=",
]
CREDENTIAL_ENCRYPTION_KEY_VERSION = 1
CREDENTIAL_CONNECT_TIMEOUT = 1
SIMULATE_PASSWORD_CHANGE = True

REQUEST_METRICS_ENABLED = True
REQUEST_METRIC_SAMPLE_RATE = 1.0
PROBE_TIMEOUT_SECONDS = 0.5
