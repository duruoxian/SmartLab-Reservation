"""M03/M05 通知事件表：预约主链路写入、由后台投递器消费（对应 SQL：t_notification_event）。"""

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.timeutil import UtcDateTime, utcnow
from app.models.enums import NotificationEventStatus
from app.models.types import Id


class Notification(Base):
    __tablename__ = "t_notification"
    __table_args__ = (
        UniqueConstraint("event_id", "recipient_id", name="uq_notice_event_recipient"),
        Index("ix_notice_recipient_list", "recipient_id", "deleted_at", "created_at", "id"),
        Index("ix_notice_recipient_unread", "recipient_id", "deleted_at", "read_at"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("t_notification_event.id", name="fk_notice_event"), nullable=False)
    recipient_id: Mapped[int] = mapped_column(
        ForeignKey("t_user.id", name="fk_notice_recipient"), nullable=False)
    title: Mapped[str] = mapped_column(String(50), nullable=False)
    content: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    deleted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class NotificationEvent(Base):
    __tablename__ = "t_notification_event"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_notice_event_key"),
        Index("ix_notice_event_due", "status", "available_at", "id"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'failed')", name="ck_notice_event_status"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    event_key: Mapped[str] = mapped_column(String(128))
    event_type: Mapped[str] = mapped_column(String(32))
    reservation_id: Mapped[int | None] = mapped_column(ForeignKey("t_reservation.id"))
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default=NotificationEventStatus.PENDING.value, nullable=False)
    attempt_count: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    available_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
