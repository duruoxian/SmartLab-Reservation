"""M04 管理端接口：待审批工作台、审批裁定、实物归还确认、持有与违约管理（仅管理员）。"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import ApiError
from app.core.response import response
from app.core.security import require_admin
from app.models.approval_schemas import (
    ApprovalForm,
    ConfirmReturnForm,
    HoldReasonFilter,
    PageSize,
    RelieveForm,
    ViolationStatusFilter,
    ViolationTypeFilter,
)
from app.models.entities import User
from app.services import approval_service as service

MAX_ID = (1 << 63) - 1

router = APIRouter(prefix="/api/admin", tags=["M04 审批与违约"])
Db = Annotated[Session, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_admin)]


def _parse_day(value: str | None, field: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ApiError(400, f"{field} 不是有效的日历日期", {"reason": "invalid_date"}) from error


@router.get("/reservations/pending")
def pending_reservations(
    user: AdminUser, db: Db,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: PageSize = 10,
):
    return response(service.pending_reservations(
        db, user, page=page, page_size=page_size).model_dump())


@router.put("/reservations/{reservation_id}/approve")
def approve_reservation(
    reservation_id: Annotated[int, Path(ge=1, le=MAX_ID)], form: ApprovalForm, user: AdminUser, db: Db,
):
    return response(service.decide(db, user, reservation_id, form), "审批完成")


@router.put("/reservations/{reservation_id}/confirm-return")
def confirm_return(
    reservation_id: Annotated[int, Path(ge=1, le=MAX_ID)], form: ConfirmReturnForm, user: AdminUser, db: Db,
):
    return response(service.confirm_return(db, user, reservation_id, form), "实物归还已确认")


@router.get("/custodies")
def custodies(
    user: AdminUser, db: Db,
    hold_reason: HoldReasonFilter = "all",
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: PageSize = 10,
):
    return response(service.custodies_page(
        db, hold_reason=hold_reason, page=page, page_size=page_size).model_dump())


@router.get("/violations")
def violations(
    user: AdminUser, db: Db,
    user_no: Annotated[str | None, Query(max_length=12)] = None,
    status: ViolationStatusFilter | None = None,
    violation_type: Annotated[ViolationTypeFilter | None, Query(alias="type")] = None,
    from_date: Annotated[str | None, Query(alias="from", pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    to_date: Annotated[str | None, Query(alias="to", pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: PageSize = 10,
):
    return response(service.violations_page(
        db, user_no=user_no, status=status, violation_type=violation_type,
        from_day=_parse_day(from_date, "from"), to_day=_parse_day(to_date, "to"),
        page=page, page_size=page_size,
    ).model_dump())


@router.put("/violations/{violation_id}/relieve")
def relieve_violation(
    violation_id: Annotated[int, Path(ge=1, le=MAX_ID)], form: RelieveForm, user: AdminUser, db: Db,
):
    return response(service.relieve_violation(db, user, violation_id, form), "违约已解除")
