"""M03 请求参数别名与响应模型。"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.resource_schemas import PageSize

ReservationStatusFilter = Literal[
    "pending", "approved", "rejected", "in_use", "completed", "cancelled", "violated",
]

HHMM_GRID = r"^([01]\d|2[0-3]):(00|30)$"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReservationCreate(Input):
    equipment_id: Annotated[int, Field(ge=1, le=(1 << 63) - 1)]
    date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    start_time: Annotated[str, StringConstraints(pattern=HHMM_GRID)]
    end_time: Annotated[str, StringConstraints(pattern=HHMM_GRID)]
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    request_key: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,64}$")]


class ReservationCancel(Input):
    reason: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)] = None


class LabRef(BaseModel):
    id: int
    lab_name: str


class EquipmentRef(BaseModel):
    id: int
    equipment_code: str
    equipment_name: str
    model: str | None
    lab: LabRef


class ReservationItem(BaseModel):
    id: int
    reservation_no: str
    equipment: EquipmentRef
    time_zone: str
    date: str
    start_time: str
    end_time: str
    start_at: str
    end_at: str
    purpose: str
    status: str
    cancel_reason: str | None
    approval_opinion: str | None
    created_at: str
    created_at_local: str
    cancellable: bool
    cancel_block_reason: str | None
    cancel_deadline: str | None
    cancel_deadline_local: str | None
    # M04 审批、签到归还与违约视图字段（1:1 LEFT JOIN，无则 None）。
    approval_decision: str | None
    decided_at: str | None
    decided_at_local: str | None
    can_check_in: bool
    checkin_opens_at: str | None
    checkin_opens_at_local: str | None
    checkin_deadline: str | None
    checkin_deadline_local: str | None
    can_return: bool
    return_deadline: str | None
    return_deadline_local: str | None
    returned_at: str | None
    returned_at_local: str | None
    return_note: str | None
    violation_type: str | None
    violation_status: str | None
    custody_hold_reason: str | None


class ReservationDetail(ReservationItem):
    updated_at: str
    checked_in_at: str | None


class MyReservationsResponse(BaseModel):
    items: list[ReservationItem]
    total: int
    page: int
    page_size: int
    status_counts: dict[str, int]
