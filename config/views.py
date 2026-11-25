"""根级健康检查。"""
from django.http import JsonResponse


def healthz(request):
    return JsonResponse({"status": "ok"})
