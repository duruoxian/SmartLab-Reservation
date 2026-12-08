"""M02 资源表：院系、实验室、开放时段与设备（对应 SQL：t_dept、t_lab、t_lab_open_hour、t_equipment）。"""

from datetime import datetime, time

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.timeutil import DEFAULT_TIME_ZONE, UtcDateTime, utcnow
from app.models.enums import EquipmentStatus
from app.models.types import Id


class Dept(Base):
    __tablename__ = "t_dept"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    dept_code: Mapped[str] = mapped_column(String(32))
    dept_name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("dept_code", name="uq_dept_code"),
                      CheckConstraint("is_active IN (0, 1)", name="ck_dept_active"))


class Lab(Base):
    __tablename__ = "t_lab"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    lab_code: Mapped[str] = mapped_column(String(32))
    lab_name: Mapped[str] = mapped_column(String(100))
    dept_id: Mapped[int | None] = mapped_column(ForeignKey("t_dept.id"))
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("t_user.id"))
    location: Mapped[str] = mapped_column(String(160))
    time_zone: Mapped[str] = mapped_column(String(64), default=DEFAULT_TIME_ZONE, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("lab_code", name="uq_lab_code"),
                      CheckConstraint("is_active IN (0, 1)", name="ck_lab_active"))


class LabOpenHour(Base):
    __tablename__ = "t_lab_open_hour"
    __table_args__ = (
        UniqueConstraint("lab_id", "weekday", "opens_at", name="uq_open_lab_day_start"),
        # weekday 为 ISO 星期：1=周一 … 7=周日。
        CheckConstraint("weekday BETWEEN 1 AND 7", name="ck_open_weekday"),
        # 开放时刻须落在 30 分钟网格上（MySQL 脚本以 ck_open_grid 校验，SQLite 由应用层保证）。
        CheckConstraint("opens_at >= '00:00:00' AND opens_at < closes_at AND closes_at <= '23:59:59'",
                        name="ck_open_time"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("t_lab.id"), nullable=False)
    weekday: Mapped[int] = mapped_column(nullable=False)
    opens_at: Mapped[time] = mapped_column(Time, nullable=False)
    closes_at: Mapped[time] = mapped_column(Time, nullable=False)


class Equipment(Base):
    __tablename__ = "t_equipment"
    __table_args__ = (
        Index("ix_equipment_lab_category", "lab_id", "category_code"),
        UniqueConstraint("equipment_code", name="uq_equipment_code"),
        CheckConstraint("status IN ('active', 'maintenance', 'disabled')", name="ck_equipment_status"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    equipment_code: Mapped[str] = mapped_column(String(32))
    equipment_name: Mapped[str] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(64))
    lab_id: Mapped[int] = mapped_column(ForeignKey("t_lab.id"), nullable=False)
    category_code: Mapped[str] = mapped_column(String(32), nullable=False)
    specifications: Mapped[str | None] = mapped_column(Text)
    usage_note: Mapped[str | None] = mapped_column(Text)
    safety_note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default=EquipmentStatus.ACTIVE.value, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow, nullable=False)
