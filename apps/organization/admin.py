from django.contrib import admin

from .models import Cluster, Department


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "code", "parent", "created_at")
    search_fields = ("name", "code")
    list_filter = ("parent",)


@admin.register(Cluster)
class ClusterAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "code", "department", "db_type", "environment", "created_at")
    search_fields = ("name", "code", "department__name")
    list_filter = ("db_type", "environment", "department")
