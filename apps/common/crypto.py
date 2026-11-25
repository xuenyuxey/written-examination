"""凭证加解密。

使用 cryptography 的 Fernet（AES-128-CBC + HMAC-SHA256）：
- 可逆，便于轮换时用旧密码连接数据库；
- MultiFernet 支持密钥轮换：列表第一个密钥用于加密，其余用于解密历史数据；
- 主密钥必须来自环境变量 / 密钥管理服务，绝不落库、绝不进 git。
"""
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class DecryptionError(Exception):
    """密文无法解密（密钥缺失、密文被篡改或密钥不匹配）。"""


def _get_keys() -> list[str]:
    keys = getattr(settings, "CREDENTIAL_ENCRYPTION_KEYS", None) or []
    if isinstance(keys, str):
        keys = [key.strip() for key in keys.split(",") if key.strip()]
    if not keys:
        raise ImproperlyConfigured(
            "未配置 CREDENTIAL_ENCRYPTION_KEYS，无法加解密数据库凭证"
        )
    return keys


def _build_cipher() -> MultiFernet:
    fernets = []
    for key in _get_keys():
        fernets.append(Fernet(key.encode("utf-8") if isinstance(key, str) else key))
    return MultiFernet(fernets)


def encrypt_secret(value: str) -> tuple[bytes, int]:
    """加密明文，返回 (密文字节, 密钥版本号)。"""
    if not value:
        raise ValueError("待加密内容不能为空")
    token = _build_cipher().encrypt(value.encode("utf-8"))
    version = int(getattr(settings, "CREDENTIAL_ENCRYPTION_KEY_VERSION", 1))
    return token, version


def decrypt_secret(token: bytes | str) -> str:
    if not token:
        raise DecryptionError("密文为空")
    if isinstance(token, str):
        token = token.encode("utf-8")
    try:
        return _build_cipher().decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise DecryptionError("凭证解密失败，请检查加密密钥配置是否变更") from exc
