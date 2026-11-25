from django.contrib import admin

from .models import ClusterDailyStat, DepartmentDailyStat


@admin.register(DepartmentDailyStat)
class DepartmentDailyStatAdmin(admin.ModelAdmin):
    list_display = ("stat_date", "department", "total_count", "active_count")
    list_filter = ("stat_date", "department")
    ordering = ("-stat_date", "department_id")


@admin.register(ClusterDailyStat)
class ClusterDailyStatAdmin(admin.ModelAdmin):
    list_display = ("stat_date", "cluster", "total_count", "active_count")
    list_filter = ("stat_date", "cluster")
    ordering = ("-stat_date", "cluster_id")
