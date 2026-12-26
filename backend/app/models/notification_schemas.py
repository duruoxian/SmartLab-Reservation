"""M05 消息通知请求与响应模型：消息列表、未读计数、已读、软删除与公告发布。"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.models.reservation_schemas import Input

MAX_ID = (1 << 63) - 1

NotificationTypeFilter = Literal["reservation", "violation", "custody", "announcement"]


class ReadBatchForm(Input):
    ids: Annotated[list[Annotated[int, Field(ge=1, le=MAX_ID)]], Field(min_length=1, max_length=100)]


class AnnouncementForm(Input):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class NotificationItem(BaseModel):
    id: int
    type: str
    event_type: str
    title: str
    content: str
    reservation_id: int | None
    is_read: bool
    read_at: str | None
    created_at: str
    created_at_local: str


class NotificationListResponse(BaseModel):
    items: list[NotificationItem]
    total: int
    page: int
    page_size: int
    unread_count: int
    latest_id: int


class UnreadCountResponse(BaseModel):
    unread_count: int
    latest_id: int


class ReadResult(BaseModel):
    notification: NotificationItem
    unread_count: int


class ReadBatchResult(BaseModel):
    updated: int
    unread_count: int


class ReadAllResult(BaseModel):
    updated: int
    unread_count: int


class DeleteResult(BaseModel):
    id: int
    unread_count: int


class AnnouncementResult(BaseModel):
    announcement_id: int
    title: str
    content: str
    status: str
    created_at: str
    created_at_local: str
