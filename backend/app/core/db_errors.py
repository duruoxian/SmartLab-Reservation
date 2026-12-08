"""数据库层错误的精准识别：唯一约束冲突归因到约束名，锁等待/死锁识别为可重试冲突。

MySQL 8.0 重复键报文形如 ``Duplicate entry '...' for key 't_res_slot.uq_slot_equipment_time'``；
SQLite 形如 ``UNIQUE constraint failed: t_res_slot.equipment_id, t_res_slot.slot_start``，
后者借助 ORM 元数据把列集合反向映射为约束名。
"""

import re

from sqlalchemy import UniqueConstraint
from sqlalchemy.exc import IntegrityError

from app.core.database import Base

_MYSQL_DUP_KEY = re.compile(r"for key '(?:[^']+\.)?([^']+)'")
_SQLITE_UNIQUE = "UNIQUE constraint failed:"


def _origin(exc: BaseException) -> BaseException:
    return getattr(exc, "orig", None) or exc


def unique_constraint_name(exc: BaseException) -> str | None:
    """从 IntegrityError 解析被触发的唯一约束名；无法归因时返回 None。"""
    origin = _origin(exc)
    if not isinstance(exc, IntegrityError):
        return None
    message = str(origin)
    if "Duplicate entry" in message:
        match = _MYSQL_DUP_KEY.search(message)
        return match.group(1) if match else None
    if _SQLITE_UNIQUE in message:
        refs: list[tuple[str, str]] = []
        for ref in message.split(_SQLITE_UNIQUE, 1)[1].split(","):
            table, _, column = ref.strip().partition(".")
            if not column:
                return None
            refs.append((table, column))
        tables = {table for table, _ in refs}
        if len(tables) != 1:
            return None
        table = Base.metadata.tables.get(tables.pop())
        if table is None:
            return None
        columns = {column for _, column in refs}
        for constraint in table.constraints:
            if isinstance(constraint, UniqueConstraint) and (
                {column.name for column in constraint.columns} == columns
            ):
                return constraint.name
    return None


def is_lock_timeout(exc: BaseException) -> bool:
    """MySQL 锁等待超时（1205）/死锁（1213）与 SQLite BUSY（database is locked）。"""
    origin = _origin(exc)
    args = getattr(origin, "args", ())
    if args and args[0] in (1205, 1213):
        return True
    return "database is locked" in str(origin).lower()
