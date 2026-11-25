from django.db import models


class TimeStampedModel(models.Model):
    """带创建/更新时间的抽象基类。"""

    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        abstract = True
