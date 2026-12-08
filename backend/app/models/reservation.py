"""M03 预约写模型：预约单、30 分钟槽占用与设备实物交接（对齐 SQL 建表脚本约束）。"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.timeutil import UtcDateTime, utcnow
from app.models.enums import CustodyHoldReason
from app.models.types import Id


class Reservation(Base):
    __tablename__ = "t_reservation"
    __table_args__ = (
        UniqueConstraint("reservation_no", name="uq_res_no"),
        UniqueConstraint("user_id", "request_key", name="uq_res_user_request"),
        UniqueConstraint("id", "equipment_id", "user_id", name="uq_res_id_party"),
        Index("ix_res_my_list", "user_id", "status", "created_at", "id"),
        Index("ix_res_scan_start", "status", "start_at", "id"),
        Index("ix_res_scan_end", "status", "end_at", "id"),
        Index("ix_res_equipment_time", "equipment_id", "start_at", "id"),
        CheckConstraint("start_at < end_at", name="ck_res_time"),
        CheckConstraint(
            "returned_at IS NULL OR (checked_in_at IS NOT NULL AND returned_at >= checked_in_at "
            "AND returned_by IS NOT NULL)", name="ck_res_return"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'in_use', "
            "'completed', 'cancelled', 'violated')", name="ck_res_status"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    reservation_no: Mapped[str] = mapped_column(String(40))
    user_id: Mapped[int] = mapped_column(ForeignKey("t_user.id"), nullable=False)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("t_equipment.id"), nullable=False)
    request_key: Mapped[str] = mapped_column(String(64))
    start_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    end_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    purpose: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    checked_in_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    returned_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    returned_by: Mapped[int | None] = mapped_column(ForeignKey("t_user.id"))
    return_note: Mapped[str | None] = mapped_column(String(100))
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ResSlot(Base):
    __tablename__ = "t_res_slot"
    __table_args__ = (
        ForeignKeyConstraint(
            ["reservation_id", "equipment_id", "user_id"],
            ["t_reservation.id", "t_reservation.equipment_id", "t_reservation.user_id"],
            name="fk_slot_res",
        ),
        UniqueConstraint("equipment_id", "slot_start", name="uq_slot_equipment_time"),
        UniqueConstraint("user_id", "slot_start", name="uq_slot_user_time"),
        # slot_start 须为 30 分钟网格（MySQL 脚本以 ck_slot_grid 校验，SQLite 由应用层保证）。
    )

    reservation_id: Mapped[int] = mapped_column(Id, primary_key=True)
    slot_start: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)
    equipment_id: Mapped[int] = mapped_column(Id, nullable=False)
    user_id: Mapped[int] = mapped_column(Id, nullable=False)


class EquipmentCustody(Base):
    __tablename__ = "t_equipment_custody"
    __table_args__ = (
        ForeignKeyConstraint(
            ["reservation_id", "equipment_id", "user_id"],
            ["t_reservation.id", "t_reservation.equipment_id", "t_reservation.user_id"],
            name="fk_custody_res",
        ),
        UniqueConstraint("reservation_id", name="uq_custody_res"),
        CheckConstraint("hold_reason IN ('in_use', 'overdue', 'admin_pending')", name="ck_custody_reason"),
    )

    equipment_id: Mapped[int] = mapped_column(Id, primary_key=True)
    reservation_id: Mapped[int] = mapped_column(Id, nullable=False)
    user_id: Mapped[int] = mapped_column(Id, nullable=False)
    hold_reason: Mapped[str] = mapped_column(String(24), default=CustodyHoldReason.IN_USE.value, nullable=False)
    held_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow, nullable=False)
