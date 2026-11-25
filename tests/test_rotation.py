from datetime import timedelta

import pytest
from django.utils import timezone

from apps.common.crypto import decrypt_secret, encrypt_secret
from apps.credentials.adapters import PasswordChangeError, SimulatedPasswordChanger
from apps.credentials.models import InstanceCredential, PasswordRotationLog
from apps.credentials.services import generate_password, rotate_instance_credential
from apps.credentials.tasks import rotate_all_passwords
from apps.inventory.models import Instance

pytestmark = pytest.mark.django_db


class _RetryableFailureChanger(SimulatedPasswordChanger):
    def change_password(self, **kwargs):
        raise PasswordChangeError("连接超时", retryable=True)


class _PermanentFailureChanger(SimulatedPasswordChanger):
    def change_password(self, **kwargs):
        raise PasswordChangeError("账号密码错误", retryable=False)


def test_generate_password_meets_complexity():
    symbols = set("!@#$%^&*()-_=+")
    for _ in range(30):
        password = generate_password()
        assert len(password) == 24
        assert any(char.islower() for char in password)
        assert any(char.isupper() for char in password)
        assert any(char.isdigit() for char in password)
        assert any(char in symbols for char in password)


def test_rotation_success_encrypts_new_password(credential):
    old_cipher = credential.encrypted_password
    outcome = rotate_instance_credential(
        credential.instance_id,
        trigger="manual",
        changer=SimulatedPasswordChanger(),
    )

    assert outcome.status == "rotated"
    credential.refresh_from_db()
    assert credential.encrypted_password != old_cipher
    assert decrypt_secret(credential.encrypted_password) != "OldPassw0rd!xyz"
    assert credential.rotation_state == InstanceCredential.RotationState.IDLE
    assert credential.rotation_started_at is None

    log = PasswordRotationLog.objects.get(instance_id=credential.instance_id)
    assert log.status == PasswordRotationLog.Status.SUCCESS
    assert log.trigger == "manual"


def test_rotation_failure_keeps_old_password(credential):
    old_cipher = credential.encrypted_password
    outcome = rotate_instance_credential(
        credential.instance_id,
        changer=_RetryableFailureChanger(),
    )

    assert outcome.status == "failed"
    assert outcome.retryable is True

    credential.refresh_from_db()
    assert credential.encrypted_password == old_cipher
    assert decrypt_secret(credential.encrypted_password) == "OldPassw0rd!xyz"
    assert credential.rotation_state == InstanceCredential.RotationState.IDLE

    log = PasswordRotationLog.objects.get(instance_id=credential.instance_id)
    assert log.status == PasswordRotationLog.Status.FAILED
    assert "连接超时" in log.error_message


def test_permanent_failure_not_retryable(credential):
    outcome = rotate_instance_credential(
        credential.instance_id, changer=_PermanentFailureChanger()
    )
    assert outcome.status == "failed"
    assert outcome.retryable is False


def test_missing_initial_password_fails(credential):
    credential.encrypted_password = b""
    credential.save(update_fields=["encrypted_password"])

    outcome = rotate_instance_credential(
        credential.instance_id, changer=SimulatedPasswordChanger()
    )
    assert outcome.status == "failed"
    assert "初始密码" in outcome.error


def test_concurrent_rotation_is_skipped(credential):
    InstanceCredential.objects.filter(pk=credential.pk).update(
        rotation_state=InstanceCredential.RotationState.IN_PROGRESS,
        rotation_started_at=timezone.now(),
    )

    outcome = rotate_instance_credential(
        credential.instance_id, changer=SimulatedPasswordChanger()
    )
    assert outcome.status == "skipped"


def test_stale_rotation_can_be_claimed(credential):
    InstanceCredential.objects.filter(pk=credential.pk).update(
        rotation_state=InstanceCredential.RotationState.IN_PROGRESS,
        rotation_started_at=timezone.now() - timedelta(minutes=60),
    )

    outcome = rotate_instance_credential(
        credential.instance_id, changer=SimulatedPasswordChanger()
    )
    assert outcome.status == "rotated"


def test_inactive_instance_is_skipped(credential):
    instance = credential.instance
    instance.status = Instance.Status.INACTIVE
    instance.save(update_fields=["status"])

    outcome = rotate_instance_credential(
        credential.instance_id, changer=SimulatedPasswordChanger()
    )
    assert outcome.status == "skipped"


def test_missing_credential_reports_failure(instance):
    outcome = rotate_instance_credential(
        instance.id, changer=SimulatedPasswordChanger()
    )
    assert outcome.status == "failed"
    assert "未配置账号密码" in outcome.error


def test_manual_rotation_endpoint_rotates_credential(api_client, credential):
    response = api_client.post(
        f"/api/instances/{credential.instance_id}/rotate-password/"
    )
    assert response.status_code == 202
    assert response.data["status"] == "queued"

    credential.refresh_from_db()
    assert decrypt_secret(credential.encrypted_password) != "OldPassw0rd!xyz"


def test_manual_rotation_endpoint_requires_credential(api_client, instance):
    response = api_client.post(f"/api/instances/{instance.id}/rotate-password/")
    assert response.status_code == 400


def test_rotate_all_dispatches_only_active_instances(credential, cluster):
    inactive_instance = Instance.objects.create(
        name="inactive-01",
        cluster=cluster,
        host="10.0.9.9",
        port=3306,
        status=Instance.Status.INACTIVE,
    )
    cipher, key_version = encrypt_secret("InactivePassw0rd!")
    InstanceCredential.objects.create(
        instance=inactive_instance,
        username="app_rw",
        encrypted_password=cipher,
        encryption_key_version=key_version,
        rotated_at=timezone.now(),
    )

    result = rotate_all_passwords()
    assert result == {"dispatched": 1}

    credential.refresh_from_db()
    inactive_credential = InstanceCredential.objects.get(instance=inactive_instance)
    assert decrypt_secret(credential.encrypted_password) != "OldPassw0rd!xyz"
    assert inactive_credential.encrypted_password == cipher
