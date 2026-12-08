"""UTC 时间工具：数据库统一存 naive UTC；实验室本地时间经 zoneinfo 换算。"""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import DateTime, TypeDecorator
from sqlalchemy.dialects.mysql import DATETIME

UTC = timezone.utc
DEFAULT_TIME_ZONE = "Asia/Shanghai"


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """接受 aware datetime 或已是 UTC 的 naive 值，返回 aware UTC。"""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError(f"未知时区: {name}") from error


def to_local(value: datetime, tz: ZoneInfo) -> datetime:
    return as_utc(value).astimezone(tz)


def iso_utc(value: datetime) -> str:
    """aware datetime → "YYYY-MM-DDTHH:MM:SSZ"（API 统一输出的 UTC 时刻格式）。"""
    return as_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_date(now: datetime, tz: ZoneInfo) -> date:
    return to_local(now, tz).date()


def local_start_of_day(day: date, tz: ZoneInfo) -> datetime:
    """本地零点对应的 aware UTC 时刻。"""
    return datetime(day.year, day.month, day.day, tzinfo=tz).astimezone(UTC)


class UtcDateTime(TypeDecorator):
    """DATETIME 列：写入 aware UTC（存为 naive UTC），读出恢复为 aware UTC；MySQL 使用 DATETIME(3)。"""

    impl = DateTime
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "mysql":
            return dialect.type_descriptor(DATETIME(fsp=3))
        return dialect.type_descriptor(DateTime())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if not isinstance(value, datetime) or value.tzinfo is None:
            raise ValueError("UtcDateTime 需要 aware datetime，请使用 timeutil.utcnow()")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return None if value is None else value.replace(tzinfo=UTC)
