"""DRF 统一异常处理。"""
from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        return response

    if isinstance(exc, ProtectedError):
        return Response(
            {
                "detail": "存在关联数据，无法删除。请先处理关联的集群、实例或凭证。"
            },
            status=status.HTTP_409_CONFLICT,
        )

    return None
