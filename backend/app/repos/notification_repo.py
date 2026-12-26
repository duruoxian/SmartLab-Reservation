"""M05 数据访问：本人消息分页与计数、未读汇总、已读与软删除。"""

from datetime import datetime

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.models.notification import Notification, NotificationEvent


def _filters(user_id: int, *, is_read: bool | None = None,
             event_types: tuple[str, ...] | None = None) -> list:
    filters = [Notification.recipient_id == user_id, Notification.deleted_at.is_(None)]
    if is_read is True:
        filters.append(Notification.read_at.is_not(None))
    elif is_read is False:
        filters.append(Notification.read_at.is_(None))
    if event_types is not None:
        filters.append(NotificationEvent.event_type.in_(event_types))
    return filters


def page_rows(db: Session, user_id: int, *, is_read: bool | None,
              event_types: tuple[str, ...] | None, page: int,
              page_size: int) -> list[tuple[Notification, NotificationEvent]]:
    rows = db.execute(
        select(Notification, NotificationEvent)
        .join(NotificationEvent, NotificationEvent.id == Notification.event_id)
        .where(*_filters(user_id, is_read=is_read, event_types=event_types))
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [(row[0], row[1]) for row in rows]


def total(db: Session, user_id: int, *, is_read: bool | None,
          event_types: tuple[str, ...] | None) -> int:
    return db.scalar(
        select(func.count()).select_from(Notification)
        .join(NotificationEvent, NotificationEvent.id == Notification.event_id)
        .where(*_filters(user_id, is_read=is_read, event_types=event_types))
    ) or 0


def unread_summary(db: Session, user_id: int) -> tuple[int, int]:
    """未删除消息的 (未读数, 最大消息 ID)；无消息时均为 0。"""
    unread, latest = db.execute(
        select(
            func.sum(case((Notification.read_at.is_(None), 1), else_=0)),
            func.max(Notification.id),
        ).where(Notification.recipient_id == user_id, Notification.deleted_at.is_(None))
    ).one()
    return int(unread or 0), int(latest or 0)


def owned_row(db: Session, notification_id: int,
              user_id: int) -> tuple[Notification, NotificationEvent] | None:
    row = db.execute(
        select(Notification, NotificationEvent)
        .join(NotificationEvent, NotificationEvent.id == Notification.event_id)
        .where(Notification.id == notification_id, Notification.recipient_id == user_id,
               Notification.deleted_at.is_(None))
        .execution_options(populate_existing=True)
    ).first()
    return (row[0], row[1]) if row else None


def mark_read(db: Session, notification_id: int, user_id: int, now: datetime) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.id == notification_id, Notification.recipient_id == user_id,
               Notification.deleted_at.is_(None))
        .values(read_at=func.coalesce(Notification.read_at, now))
    )
    return result.rowcount


def mark_batch_read(db: Session, ids: list[int], user_id: int, now: datetime) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.id.in_(ids), Notification.recipient_id == user_id,
               Notification.deleted_at.is_(None), Notification.read_at.is_(None))
        .values(read_at=now)
    )
    return result.rowcount


def mark_all_read(db: Session, user_id: int, now: datetime) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.recipient_id == user_id, Notification.deleted_at.is_(None),
               Notification.read_at.is_(None))
        .values(read_at=now)
    )
    return result.rowcount


def soft_delete(db: Session, notification_id: int, user_id: int, now: datetime) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.id == notification_id, Notification.recipient_id == user_id,
               Notification.deleted_at.is_(None))
        .values(deleted_at=now)
    )
    return result.rowcount
