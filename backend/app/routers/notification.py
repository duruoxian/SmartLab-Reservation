"""M05 接口：站内消息列表、未读轮询、已读、软删除与管理员公告发布。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import response
from app.core.security import get_current_user, get_current_user_passive, require_admin
from app.models.entities import User
from app.models.notification_schemas import AnnouncementForm, NotificationTypeFilter, ReadBatchForm
from app.services import notification_service as service

MAX_ID = (1 << 63) - 1

router = APIRouter(prefix="/api/notifications", tags=["M05 消息通知"])
admin_router = APIRouter(prefix="/api/admin", tags=["M05 消息通知"])
Db = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
PassiveUser = Annotated[User, Depends(get_current_user_passive)]
AdminUser = Annotated[User, Depends(require_admin)]


@router.get("")
def list_notifications(
    user: CurrentUser, db: Db,
    is_read: Annotated[bool | None, Query()] = None,
    notification_type: Annotated[NotificationTypeFilter | None, Query(alias="type")] = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    return response(service.list_notifications(
        db, user, is_read=is_read, notification_type=notification_type,
        page=page, page_size=page_size,
    ))


@router.get("/unread-count")
def unread_count(user: PassiveUser, db: Db):
    return response(service.unread_count(db, user))


@router.put("/read-batch")
def read_batch(form: ReadBatchForm, user: CurrentUser, db: Db):
    return response(service.mark_batch_read(db, user, form), "已标为已读")


@router.put("/read-all")
def read_all(user: CurrentUser, db: Db):
    return response(service.mark_all_read(db, user), "已全部标为已读")


@router.put("/{notification_id}/read")
def mark_read(notification_id: Annotated[int, Path(ge=1, le=MAX_ID)], user: CurrentUser, db: Db):
    return response(service.mark_read(db, user, notification_id), "已标为已读")


@router.delete("/{notification_id}")
def delete_notification(notification_id: Annotated[int, Path(ge=1, le=MAX_ID)], user: CurrentUser, db: Db):
    return response(service.delete_notification(db, user, notification_id), "消息已删除")


@admin_router.post("/announcements")
def publish_announcement(form: AnnouncementForm, admin: AdminUser, db: Db):
    return response(service.publish_announcement(db, admin, form), "公告已发布，约 1 分钟内送达")
