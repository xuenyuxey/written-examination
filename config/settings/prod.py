"""生产配置：敏感配置必须显式提供，不允许使用开发兜底值。"""
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403

DEBUG = False

if not env("DJANGO_SECRET_KEY", default=""):
    raise ImproperlyConfigured("生产环境必须设置 DJANGO_SECRET_KEY")

if not CREDENTIAL_ENCRYPTION_KEYS:
    raise ImproperlyConfigured("生产环境必须设置 CREDENTIAL_ENCRYPTION_KEYS")

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False

# 若部署在 HTTPS 反向代理之后，可在 .env 中开启
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = env.bool("USE_X_FORWARDED_HOST", default=False)
