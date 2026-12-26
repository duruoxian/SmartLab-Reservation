"""M05 消息中心业务：列表筛选、未读计数、已读/软删除与公告发布。"""

from uuid import uuid4

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core import rules
from app.core.database import begin_write
from app.core.db_errors import is_lock_timeout
from app.core.exceptions import ApiError
from app.core.timeutil import iso_utc, to_local, utcnow, zone
from app.models import notification_schemas as schemas
from app.models.entities import User
from app.models.enums import (
    CATEGORY_EVENTS,
    EVENT_CATEGORY,
    NotificationCategory,
    NotificationEventType,
    ReasonCode,
)
from app.models.notification import NotificationEvent
from app.repos import notification_repo as repo
from app.repos import user_repo
from app.services.reservation_service import BUSY_MESSAGE


def _reason(code: ReasonCode) -> dict:
    return {"reason": code.value}


def _not_found() -> ApiError:
    return ApiError(404, "消息不存在", _reason(ReasonCode.NOTIFICATION_NOT_FOUND))


def _item(notification, event, tz) -> schemas.NotificationItem:
    return schemas.NotificationItem(
        id=notification.id,
        type=EVENT_CATEGORY.get(event.event_type, NotificationCategory.ANNOUNCEMENT.value),
        event_type=event.event_type,
        title=notification.title,
        content=notification.content,
        reservation_id=event.reservation_id,
        is_read=notification.read_at is not None,
        read_at=iso_utc(notification.read_at) if notification.read_at else None,
        created_at=iso_utc(notification.created_at),
        created_at_local=to_local(notification.created_at, tz).strftime("%Y-%m-%d %H:%M"),
    )


def list_notifications(db: Session, user: User, *, is_read: bool | None,
                       notification_type: str | None, page: int,
                       page_size: int) -> dict:
    event_types = CATEGORY_EVENTS[notification_type] if notification_type else None
    tz = zone(rules.APP_TIME_ZONE)
    rows = repo.page_rows(db, user.id, is_read=is_read, event_types=event_types,
                          page=page, page_size=page_size)
    total = repo.total(db, user.id, is_read=is_read, event_types=event_types)
    unread, latest = repo.unread_summary(db, user.id)
    return schemas.NotificationListResponse(
        items=[_item(notification, event, tz) for notification, event in rows],
        total=total, page=page, page_size=page_size,
        unread_count=unread, latest_id=latest,
    ).model_dump()


def unread_count(db: Session, user: User) -> dict:
    """只读汇总，不开启写事务，供被动鉴权的未读数轮询使用。"""
    unread, latest = repo.unread_summary(db, user.id)
    return schemas.UnreadCountResponse(unread_count=unread, latest_id=latest).model_dump()


def mark_read(db: Session, user: User, notification_id: int) -> dict:
    try:
        return _mark_read(db, user, notification_id)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _mark_read(db: Session, user: User, notification_id: int) -> dict:
    now = utcnow()
    begin_write(db)
    if repo.owned_row(db, notification_id, user.id) is None:
        db.rollback()
        raise _not_found()
    repo.mark_read(db, notification_id, user.id, now)
    row = repo.owned_row(db, notification_id, user.id)
    if row is None:
        db.rollback()
        raise _not_found()
    unread, _ = repo.unread_summary(db, user.id)
    item = _item(row[0], row[1], zone(rules.APP_TIME_ZONE))
    db.commit()
    return schemas.ReadResult(notification=item, unread_count=unread).model_dump()


def mark_batch_read(db: Session, user: User, form: schemas.ReadBatchForm) -> dict:
    try:
        return _mark_batch_read(db, user, form)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _mark_batch_read(db: Session, user: User, form: schemas.ReadBatchForm) -> dict:
    now = utcnow()
    ids = list(dict.fromkeys(form.ids))
    begin_write(db)
    updated = repo.mark_batch_read(db, ids, user.id, now)
    unread, _ = repo.unread_summary(db, user.id)
    db.commit()
    return schemas.ReadBatchResult(updated=updated, unread_count=unread).model_dump()


def mark_all_read(db: Session, user: User) -> dict:
    try:
        return _mark_all_read(db, user)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _mark_all_read(db: Session, user: User) -> dict:
    now = utcnow()
    begin_write(db)
    updated = repo.mark_all_read(db, user.id, now)
    db.commit()
    return schemas.ReadAllResult(updated=updated, unread_count=0).model_dump()


def delete_notification(db: Session, user: User, notification_id: int) -> dict:
    try:
        return _delete_notification(db, user, notification_id)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _delete_notification(db: Session, user: User, notification_id: int) -> dict:
    now = utcnow()
    begin_write(db)
    updated = repo.soft_delete(db, notification_id, user.id, now)
    if updated != 1:
        db.rollback()
        raise _not_found()
    unread, _ = repo.unread_summary(db, user.id)
    db.commit()
    return schemas.DeleteResult(id=notification_id, unread_count=unread).model_dump()


def publish_announcement(db: Session, admin: User, form: schemas.AnnouncementForm) -> dict:
    try:
        return _publish_announcement(db, admin, form)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _publish_announcement(db: Session, admin: User, form: schemas.AnnouncementForm) -> dict:
    now = utcnow()
    begin_write(db)
    event = NotificationEvent(
        event_key=f"system_announcement:{uuid4().hex}",
        event_type=NotificationEventType.SYSTEM_ANNOUNCEMENT.value,
        reservation_id=None,
        payload={"title": form.title, "content": form.content},
        available_at=now,
    )
    db.add(event)
    db.flush()
    user_repo.record_operation(
        db, "announcement_publish", "success", int(now.timestamp()),
        actor_id=admin.id, target_type="notification_event", target_id=str(event.id),
        detail=form.title,
    )
    db.commit()
    tz = zone(rules.APP_TIME_ZONE)
    return schemas.AnnouncementResult(
        announcement_id=event.id, title=form.title, content=form.content,
        status="pending", created_at=iso_utc(now),
        created_at_local=to_local(now, tz).strftime("%Y-%m-%d %H:%M"),
    ).model_dump()
