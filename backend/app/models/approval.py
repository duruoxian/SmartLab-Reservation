"""M04 审批与违约写模型：审批记录与违约（对齐 SQL 建表脚本约束）。"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.timeutil import UtcDateTime, utcnow
from app.models.enums import ViolationStatus
from app.models.types import Id


class ApprovalLog(Base):
    __tablename__ = "t_approval_log"
    __table_args__ = (
        UniqueConstraint("reservation_id", name="uq_approval_res"),
        Index("ix_approval_date", "decided_at", "id"),
        CheckConstraint("decision IN ('approve', 'reject')", name="ck_approval_decision"),
        # MySQL 脚本以 CHAR_LENGTH(TRIM(opinion)) 校验；SQLite 无 CHAR_LENGTH，用 LENGTH 兼容两者。
        CheckConstraint(
            "decision <> 'reject' OR (opinion IS NOT NULL AND LENGTH(TRIM(opinion)) > 0)",
            name="ck_approval_opinion",
        ),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("t_reservation.id"), nullable=False)
    approver_id: Mapped[int] = mapped_column(ForeignKey("t_user.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    opinion: Mapped[str | None] = mapped_column(String(200))
    decided_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)


class Violation(Base):
    __tablename__ = "t_violation"
    __table_args__ = (
        UniqueConstraint("reservation_id", "violation_type", name="uq_violation_res_type"),
        Index("ix_violation_time_status", "occurred_at", "status", "id"),
        CheckConstraint("violation_type IN ('no_show', 'late_return')", name="ck_violation_type"),
        CheckConstraint("status IN ('open', 'resolved')", name="ck_violation_status"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("t_reservation.id"), nullable=False)
    violation_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=ViolationStatus.OPEN.value, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("t_user.id"))
    resolution_note: Mapped[str | None] = mapped_column(String(200))
