"""Celery 应用入口。

HTTP 请求只负责“投递任务”（.delay / .apply_async），
真正的密码轮换、统计等耗时操作由独立 worker 进程消费 Redis 中的任务，
从而避免把长耗时逻辑塞进 Web 请求生命周期。
"""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("db_instance_manager")
# 从 Django settings 中读取所有 CELERY_* 配置（broker、beat、序列化等）
app.config_from_object("django.conf:settings", namespace="CELERY")
# 自动发现各 app 下的 tasks.py，注册任务
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f"Request: {self.request!r}")
