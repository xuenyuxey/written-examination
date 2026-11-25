from django.contrib import admin

from .models import RequestMetric


@admin.register(RequestMetric)
class RequestMetricAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "method",
        "path",
        "status_code",
        "duration_ms",
        "user",
        "ip_address",
        "created_at",
    )
    list_filter = ("method", "status_code")
    search_fields = ("path", "ip_address")
    readonly_fields = (
        "method",
        "path",
        "status_code",
        "duration_ms",
        "user",
        "ip_address",
        "created_at",
    )
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
