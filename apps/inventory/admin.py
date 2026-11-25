from django.contrib import admin

from .models import Instance


@admin.register(Instance)
class InstanceAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "cluster",
        "host",
        "port",
        "role",
        "status",
        "last_probe_ok",
        "last_probe_latency_ms",
    )
    list_filter = ("status", "role", "cluster__department", "cluster")
    search_fields = ("name", "host", "cluster__name")
    readonly_fields = (
        "last_probe_at",
        "last_probe_ok",
        "last_probe_latency_ms",
        "last_probe_error",
        "created_at",
        "updated_at",
    )
