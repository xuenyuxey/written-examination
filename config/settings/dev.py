"""本地开发配置。"""
from .base import *  # noqa: F401,F403

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["*"])

# 仅在未配置环境变量时使用，切勿用于生产
DEV_FALLBACK_ENCRYPTION_KEY = "sFyqNoeGU-kDvuVX5bj0zspXZ9dggkr1q3H0y2Pm69Y="
if not CREDENTIAL_ENCRYPTION_KEYS:
    CREDENTIAL_ENCRYPTION_KEYS = [DEV_FALLBACK_ENCRYPTION_KEY]

# 开发时让 WhiteNoise 走 staticfiles finders，未执行 collectstatic 也能加载 admin 静态资源
WHITENOISE_USE_FINDERS = True
