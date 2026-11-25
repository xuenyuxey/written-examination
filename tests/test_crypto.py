import pytest
from cryptography.fernet import Fernet
from django.test import override_settings

from apps.common.crypto import DecryptionError, decrypt_secret, encrypt_secret


def test_encrypt_decrypt_roundtrip():
    token, key_version = encrypt_secret("S3cret!pass")
    assert token != b"S3cret!pass"
    assert decrypt_secret(token) == "S3cret!pass"
    assert key_version == 1


def test_tampered_ciphertext_raises():
    token, _ = encrypt_secret("S3cret!pass")
    tampered = token[:-2] + b"xx"
    with pytest.raises(DecryptionError):
        decrypt_secret(tampered)


def test_multi_key_supports_rotation():
    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()

    with override_settings(CREDENTIAL_ENCRYPTION_KEYS=[old_key]):
        token, _ = encrypt_secret("legacy-password")

    # 新密钥放第一位用于加密，旧密钥仍可解密历史密文
    with override_settings(CREDENTIAL_ENCRYPTION_KEYS=[new_key, old_key]):
        assert decrypt_secret(token) == "legacy-password"


def test_empty_ciphertext_raises():
    with pytest.raises(DecryptionError):
        decrypt_secret(b"")
