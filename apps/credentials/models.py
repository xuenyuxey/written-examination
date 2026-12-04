from django.db import models

from apps.common.models import TimeStampedModel


class InstanceCredential(TimeStampedModel):
    """实例的登录账号与加密密码（1:1）。"""

    class RotationState(models.TextChoices):
        IDLE = "idle", "空闲"
        IN_PROGRESS = "in_progress", "轮换中"

    # 一对一把凭证拆出实例表：列表接口天然不会带出密码，权限/审计也能独立演进
    instance = models.OneToOneField(
        "inventory.Instance",
        verbose_name="实例",
        on_delete=models.CASCADE,
        related_name="credential",
    )
    username = models.CharField("账号", max_length=128)
    # 只存 Fernet 密文的字节；editable=False 让它不会出现在 ModelForm / Admin 表单
    encrypted_password = models.BinaryField("加密密码", default=b"", editable=False)
    # 用于密钥轮换审计：记录写入时使用的密钥版本，解密靠 MultiFernet 依次尝试
    encryption_key_version = models.PositiveSmallIntegerField("密钥版本", default=1)
    rotated_at = models.DateTimeField("最近设置/轮换时间", null=True, blank=True)
    # 轮换状态是并发控制的“锁”：idle -> in_progress -> idle
    rotation_state = models.CharField(
        "轮换状态",
        max_length=16,
        choices=RotationState.choices,
        default=RotationState.IDLE,
        editable=False,
    )
    # 配合 stale 超时判断：worker 崩溃后，超时的 in_progress 可以被重新抢占
    rotation_started_at = models.DateTimeField(
        "本轮轮换开始时间", null=True, blank=True, editable=False
    )

    class Meta:
        verbose_name = "实例凭证"
        verbose_name_plural = "实例凭证"

    def __str__(self) -> str:
        return f"{self.instance_id}:{self.username}"

    @property
    def has_password(self) -> bool:
        return bool(self.encrypted_password)


class PasswordRotationLog(models.Model):
    """密码轮换审计日志。"""

    class Trigger(models.TextChoices):
        SCHEDULED = "scheduled", "定时任务"
        MANUAL = "manual", "手动触发"

    class Status(models.TextChoices):
        SUCCESS = "success", "成功"
        FAILED = "failed", "失败"
        SKIPPED = "skipped", "跳过"

    instance = models.ForeignKey(
        "inventory.Instance",
        verbose_name="实例",
        on_delete=models.CASCADE,
        related_name="rotation_logs",
    )
    trigger = models.CharField(
        "触发方式", max_length=16, choices=Trigger.choices
    )
    status = models.CharField("状态", max_length=16, choices=Status.choices)
    error_message = models.TextField("错误信息", blank=True, default="")
    started_at = models.DateTimeField("开始时间")
    finished_at = models.DateTimeField("结束时间")
    created_at = models.DateTimeField("记录时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "密码轮换日志"
        verbose_name_plural = "密码轮换日志"
        indexes = [
            models.Index(
                fields=["instance", "-created_at"],
                name="idx_rotation_log_instance_time",
            ),
        ]

    def __str__(self) -> str:
        return f"#{self.pk} {self.instance_id} {self.status}"
