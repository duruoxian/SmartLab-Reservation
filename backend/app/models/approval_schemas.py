"""M04 请求参数别名与响应模型：审批、签到归还、实物归还确认、持有列表与违约管理。"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.models.reservation_schemas import EquipmentRef, Input
from app.models.resource_schemas import PageSize

DecisionInput = Literal["approve", "reject"]
HoldReasonFilter = Literal["suspended", "overdue", "admin_pending", "in_use", "all"]
ViolationTypeFilter = Literal["no_show", "late_return"]
ViolationStatusFilter = Literal["open", "resolved"]


class ApprovalForm(Input):
    decision: DecisionInput
    comment: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)] = None


class ReturnForm(Input):
    condition_note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class ConfirmReturnForm(ReturnForm):
    # ISO 8601 且必须带时区偏移（如 2026-12-10T14:30:00+08:00）；缺省由服务端取当前时间。
    received_at: datetime | None = None

    @field_validator("received_at")
    @classmethod
    def _require_offset(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("received_at 必须为带时区偏移的 ISO 8601 时刻")
        return value


class RelieveForm(Input):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Applicant(BaseModel):
    id: int
    user_no: str
    name: str
    role: str


class PendingItem(BaseModel):
    id: int
    reservation_no: str
    applicant: Applicant
    equipment: EquipmentRef
    time_zone: str
    date: str
    start_time: str
    end_time: str
    start_at: str
    end_at: str
    purpose: str
    created_at: str
    created_at_local: str
    teacher_priority: bool
    pending_workdays: int
    review_overdue: bool
    expired: bool
    approvable: bool
    approve_block_reason: str | None


class PendingSummary(BaseModel):
    pending: int
    teacher: int
    expired: int


class PendingListResponse(BaseModel):
    items: list[PendingItem]
    total: int
    page: int
    page_size: int
    summary: PendingSummary


class CustodyItem(BaseModel):
    equipment_id: int
    equipment: EquipmentRef
    reservation_id: int
    reservation_no: str
    holder: Applicant
    hold_reason: str
    held_at: str
    held_at_local: str
    end_at: str
    end_at_local: str
    overdue_minutes: int


class CustodyCounts(BaseModel):
    in_use: int
    overdue: int
    admin_pending: int


class CustodyListResponse(BaseModel):
    items: list[CustodyItem]
    total: int
    page: int
    page_size: int
    counts: CustodyCounts


class ViolationItem(BaseModel):
    id: int
    reservation_id: int
    reservation_no: str
    applicant: Applicant
    equipment: EquipmentRef
    violation_type: str
    status: str
    occurred_at: str
    occurred_at_local: str
    resolved_at: str | None
    resolved_at_local: str | None
    resolved_by: int | None
    resolver_name: str | None
    resolution_note: str | None


class ViolationListResponse(BaseModel):
    items: list[ViolationItem]
    total: int
    page: int
    page_size: int


class RelieveResult(BaseModel):
    violation: ViolationItem
    replayed: bool
