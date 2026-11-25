from django.contrib import admin

from .models import InstanceCredential, PasswordRotationLog


@admin.register(InstanceCredential)
class InstanceCredentialAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "instance",
        "username",
        "rotation_state",
        "rotated_at",
    )
    search_fields = ("instance__name", "instance__host", "username")
    list_filter = ("rotation_state",)
    exclude = ("encrypted_password",)
    readonly_fields = (
        "encryption_key_version",
        "rotated_at",
        "rotation_state",
        "rotation_started_at",
        "created_at",
        "updated_at",
    )


@admin.register(PasswordRotationLog)
class PasswordRotationLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "instance",
        "trigger",
        "status",
        "started_at",
        "finished_at",
    )
    list_filter = ("status", "trigger")
    search_fields = ("instance__name", "instance__host")
    readonly_fields = (
        "instance",
        "trigger",
        "status",
        "error_message",
        "started_at",
        "finished_at",
        "created_at",
    )

    def has_add_permission(self, request):
        return False
