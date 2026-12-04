"""不同数据库的改密适配器（策略模式）。

为什么使用实例自身的账号连接：
- 不需要额外维护 root / superuser 凭证；
- MySQL 和 PostgreSQL 都允许角色修改自己的密码；
- 连接成功本身就是对“旧密码仍然有效”的一次校验。

适配器只负责“连接目标库 + 执行改密 SQL”，
密码生成、加密、审计、并发控制都在 service 层，职责边界清晰。

错误分两类：
- retryable=True：网络/连接类问题，Celery 可以退避重试；
- retryable=False：认证失败、权限不足等，重试也不会成功。
"""
import logging
from abc import ABC, abstractmethod

from django.conf import settings

logger = logging.getLogger(__name__)


class PasswordChangeError(Exception):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class BasePasswordChanger(ABC):
    """扩展点：新增一种数据库，只需要实现这个接口并注册到 PASSWORD_CHANGERS。"""

    @abstractmethod
    def change_password(
        self,
        *,
        host: str,
        port: int,
        db_name: str,
        username: str,
        old_password: str,
        new_password: str,
        timeout: int,
    ) -> None:
        raise NotImplementedError


class MySQLPasswordChanger(BasePasswordChanger):
    def change_password(self, *, host, port, db_name, username, old_password, new_password, timeout):
        try:
            import pymysql
        except ImportError as exc:  # pragma: no cover - 依赖已声明
            raise PasswordChangeError("未安装 PyMySQL，无法轮换 MySQL 密码") from exc

        try:
            conn = pymysql.connect(
                host=host,
                port=int(port),
                user=username,
                password=old_password,
                connect_timeout=max(1, int(timeout)),
                charset="utf8mb4",
                autocommit=False,
            )
        except pymysql.err.OperationalError as exc:
            code = exc.args[0] if exc.args else None
            # 1044/1045: 数据库或账号无权限/密码错误，重试没有意义
            retryable = code not in (1044, 1045)
            raise PasswordChangeError(
                f"连接 MySQL 失败: {exc}", retryable=retryable
            ) from exc
        except Exception as exc:
            raise PasswordChangeError(
                f"连接 MySQL 失败: {exc}", retryable=True
            ) from exc

        try:
            with conn.cursor() as cursor:
                # PyMySQL 使用客户端转义，%s 占位可安全处理引号等特殊字符
                cursor.execute("ALTER USER USER() IDENTIFIED BY %s", (new_password,))
            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise PasswordChangeError(
                f"修改 MySQL 密码失败: {exc}", retryable=False
            ) from exc
        finally:
            conn.close()


class PostgreSQLPasswordChanger(BasePasswordChanger):
    def change_password(self, *, host, port, db_name, username, old_password, new_password, timeout):
        try:
            import psycopg
            from psycopg import sql
        except ImportError as exc:  # pragma: no cover - 依赖已声明
            raise PasswordChangeError("未安装 psycopg，无法轮换 PostgreSQL 密码") from exc

        try:
            conn = psycopg.connect(
                host=host,
                port=int(port),
                dbname=db_name or "postgres",
                user=username,
                password=old_password,
                connect_timeout=max(1, int(timeout)),
            )
        except psycopg.OperationalError as exc:
            state = getattr(exc, "sqlstate", None)
            # 28P01: invalid_password; 28000: invalid_authorization_specification
            retryable = state not in ("28P01", "28000")
            raise PasswordChangeError(
                f"连接 PostgreSQL 失败: {exc}", retryable=retryable
            ) from exc
        except Exception as exc:
            raise PasswordChangeError(
                f"连接 PostgreSQL 失败: {exc}", retryable=True
            ) from exc

        try:
            with conn.cursor() as cursor:
                statement = sql.SQL("ALTER ROLE CURRENT_USER PASSWORD {}").format(
                    sql.Literal(new_password)
                )
                cursor.execute(statement)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise PasswordChangeError(
                f"修改 PostgreSQL 密码失败: {exc}", retryable=False
            ) from exc
        finally:
            conn.close()


class SimulatedPasswordChanger(BasePasswordChanger):
    """本地演示 / CI 使用：不真正连接数据库。"""

    def change_password(self, *, host, port, db_name, username, old_password, new_password, timeout):
        logger.info(
            "[SIMULATE] 模拟修改实例 %s:%s 账号 %s 的密码", host, port, username
        )


PASSWORD_CHANGERS: dict[str, type[BasePasswordChanger]] = {
    "mysql": MySQLPasswordChanger,
    "postgresql": PostgreSQLPasswordChanger,
}


def get_password_changer(db_type: str) -> BasePasswordChanger:
    """工厂函数：根据数据库类型和运行模式返回具体适配器。

    SIMULATE_PASSWORD_CHANGE=True 时统一走模拟实现，
    这样没有真实实例也能演示完整的任务链路 / 跑 CI。
    """
    if getattr(settings, "SIMULATE_PASSWORD_CHANGE", False):
        return SimulatedPasswordChanger()
    changer_cls = PASSWORD_CHANGERS.get(db_type)
    if changer_cls is None:
        raise PasswordChangeError(f"不支持的数据库类型: {db_type}", retryable=False)
    return changer_cls()
