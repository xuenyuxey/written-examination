"""密码轮换核心逻辑。

并发控制：
1. 先用一条原子 UPDATE 抢占轮换权（rotation_state=in_progress）；
2. 网络改密在事务外执行，避免长时间持锁；
3. 成功后加密新密码并落库，同时释放轮换权；
4. 失败时保留旧密文并释放轮换权，由任务按需重试；
5. 超过 CREDENTIAL_ROTATION_STALE_MINUTES 仍处于 in_progress 的凭证可被重新抢占，
   防止 worker 崩溃导致永久锁死。
"""
import logging
import secrets
import string
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.common.crypto import DecryptionError, decrypt_secret, encrypt_secret
from apps.inventory.models import Instance

from .adapters import BasePasswordChanger, PasswordChangeError, get_password_changer
from .models import InstanceCredential, PasswordRotationLog

logger = logging.getLogger(__name__)

# 排除引号、反斜杠、反引号等容易在 SQL / Shell 中引发问题的字符
PASSWORD_CHARS = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
SYMBOLS = "!@#$%^&*()-_=+"


def generate_password(length: int = 24) -> str:
    """生成满足大小写、数字、符号要求的随机密码。"""
    while True:
        password = "".join(secrets.choice(PASSWORD_CHARS) for _ in range(length))
        if (
            any(char.islower() for char in password)
            and any(char.isupper() for char in password)
            and any(char.isdigit() for char in password)
            and any(char in SYMBOLS for char in password)
        ):
            return password


@dataclass(frozen=True)
class RotationOutcome:
    instance_id: int
    status: str  # rotated / failed / skipped
    error: str = ""
    retryable: bool = False


def _release_claim(credential_pk: int) -> None:
    InstanceCredential.objects.filter(pk=credential_pk).update(
        rotation_state=InstanceCredential.RotationState.IDLE,
        rotation_started_at=None,
        updated_at=timezone.now(),
    )


def _record_failure(
    credential: InstanceCredential,
    trigger: str,
    started_at,
    message: str,
    *,
    retryable: bool,
) -> RotationOutcome:
    # 失败路径的统一收尾：先释放轮换权，再写审计日志，最后返回结果给任务层
    _release_claim(credential.pk)
    try:
        PasswordRotationLog.objects.create(
            instance=credential.instance,
            trigger=trigger,
            status=PasswordRotationLog.Status.FAILED,
            error_message=message[:2000],
            started_at=started_at,
            finished_at=timezone.now(),
        )
    except Exception:  # pragma: no cover - 审计日志失败不应掩盖原始错误
        logger.exception("写入密码轮换失败日志出错")
    logger.warning("实例 %s 密码轮换失败: %s", credential.instance_id, message)
    return RotationOutcome(
        instance_id=credential.instance_id,
        status="failed",
        error=message,
        retryable=retryable,
    )


def rotate_instance_credential(
    instance_id: int,
    *,
    trigger: str = PasswordRotationLog.Trigger.SCHEDULED,
    changer: BasePasswordChanger | None = None,
) -> RotationOutcome:
    """轮换单个实例的账号密码。返回结果不会抛出业务异常。"""
    # ---- 步骤 1：原子抢占轮换权 ----
    # 只有 idle 或“in_progress 但已经超时”的凭证能被抢占。
    # 这条 UPDATE 是并发控制的核心：多个 worker 同时处理同一实例时，只有一个能成功。
    now = timezone.now()
    stale_before = now - timedelta(
        minutes=settings.CREDENTIAL_ROTATION_STALE_MINUTES
    )
    claimable = Q(rotation_state=InstanceCredential.RotationState.IDLE) | (
        Q(rotation_state=InstanceCredential.RotationState.IN_PROGRESS)
        & (
            Q(rotation_started_at__lt=stale_before)
            | Q(rotation_started_at__isnull=True)
        )
    )
    claimed = (
        InstanceCredential.objects.filter(instance_id=instance_id)
        .filter(claimable)
        .update(
            rotation_state=InstanceCredential.RotationState.IN_PROGRESS,
            rotation_started_at=now,
            updated_at=now,
        )
    )
    if not claimed:
        if not InstanceCredential.objects.filter(instance_id=instance_id).exists():
            return RotationOutcome(
                instance_id=instance_id,
                status="failed",
                error="实例未配置账号密码",
            )
        return RotationOutcome(
            instance_id=instance_id,
            status="skipped",
            error="实例已停用或另一任务正在轮换",
        )

    # ---- 步骤 2：读取凭证并确认实例仍处于启用状态 ----
    credential = (
        InstanceCredential.objects.select_related("instance__cluster")
        .filter(instance_id=instance_id)
        .first()
    )
    if credential is None:
        return RotationOutcome(
            instance_id=instance_id, status="skipped", error="凭证已被删除"
        )

    instance = credential.instance
    if instance.status != Instance.Status.ACTIVE:
        _release_claim(credential.pk)
        return RotationOutcome(
            instance_id=instance_id, status="skipped", error="实例已停用"
        )

    # ---- 步骤 3：解密旧密码 -> 生成新密码 -> 真正连库改密 ----
    # 这段网络 IO 不放在数据库事务里，避免连接超时把行锁/事务拖住。
    started_at = timezone.now()
    try:
        if not credential.encrypted_password:
            raise PasswordChangeError(
                "实例未保存初始密码，无法连接数据库改密", retryable=False
            )
        # 用旧密码建立连接，这也是密码必须“可逆加密”而不是哈希的原因
        old_password = decrypt_secret(credential.encrypted_password)
        new_password = generate_password()
        # 适配器按数据库类型选择：MySQL 走 PyMySQL，PG 走 psycopg
        active_changer = changer or get_password_changer(instance.cluster.db_type)
        active_changer.change_password(
            host=instance.host,
            port=instance.port,
            db_name=instance.db_name,
            username=credential.username,
            old_password=old_password,
            new_password=new_password,
            timeout=settings.CREDENTIAL_CONNECT_TIMEOUT,
        )
    except DecryptionError as exc:
        return _record_failure(
            credential, trigger, started_at, str(exc), retryable=False
        )
    except PasswordChangeError as exc:
        return _record_failure(
            credential, trigger, started_at, str(exc), retryable=exc.retryable
        )
    except Exception as exc:  # noqa: BLE001 - 未预期异常不应让任务崩溃
        logger.exception("实例 %s 密码轮换出现未预期异常", instance_id)
        return _record_failure(
            credential,
            trigger,
            started_at,
            f"未预期异常: {exc}",
            retryable=False,
        )

    # ---- 步骤 4：只有数据库侧改密成功，才加密新密码并落库 ----
    # 这里再开一个短事务，保证“更新密文 + 释放轮换权”要么都成功、要么都失败。
    try:
        cipher, key_version = encrypt_secret(new_password)
        with transaction.atomic():
            updated = InstanceCredential.objects.filter(pk=credential.pk).update(
                encrypted_password=cipher,
                encryption_key_version=key_version,
                rotated_at=timezone.now(),
                rotation_state=InstanceCredential.RotationState.IDLE,
                rotation_started_at=None,
                updated_at=timezone.now(),
            )
    except Exception as exc:  # noqa: BLE001
        # 数据库侧密码已经改变，但新密码未能安全落库，需要人工介入
        logger.critical(
            "实例 %s 数据库密码已修改但加密落库失败，请人工处理: %s",
            instance_id,
            exc,
        )
        _release_claim(credential.pk)
        return RotationOutcome(
            instance_id=instance_id,
            status="failed",
            error=f"密码已修改但加密落库失败: {exc}",
            retryable=False,
        )

    if not updated:
        logger.critical("实例 %s 的凭证记录在轮换过程中消失", instance_id)
        return RotationOutcome(
            instance_id=instance_id,
            status="failed",
            error="凭证记录已消失，数据库密码可能已变更",
            retryable=False,
        )

    # ---- 步骤 5：写成功审计日志 ----
    # 日志写入失败不影响轮换结果（密码已经安全落库），只额外告警
    try:
        PasswordRotationLog.objects.create(
            instance=instance,
            trigger=trigger,
            status=PasswordRotationLog.Status.SUCCESS,
            started_at=started_at,
            finished_at=timezone.now(),
        )
    except Exception:  # pragma: no cover
        logger.exception("实例 %s 轮换成功但审计日志写入失败", instance_id)

    logger.info("实例 %s(%s) 密码轮换成功", instance_id, instance)
    return RotationOutcome(instance_id=instance_id, status="rotated")
