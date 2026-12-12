"""M03 接口：预约创建（三类角色均可预约本人）、我的预约、详情、自助取消与 M04 签到归还。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import response
from app.core.security import get_current_user
from app.models.approval_schemas import ReturnForm
from app.models.entities import User
from app.models.reservation_schemas import (
    PageSize,
    ReservationCancel,
    ReservationCreate,
    ReservationStatusFilter,
)
from app.services import reservation_service as service
from app.services import usage_service as usage

MAX_ID = (1 << 63) - 1

router = APIRouter(prefix="/api/reservations", tags=["M03 预约管理"])
Db = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("")
def create_reservation(form: ReservationCreate, user: CurrentUser, db: Db):
    return response(service.create_reservation(db, user, form), "预约申请已提交")


@router.get("/my")
def my_reservations(
    user: CurrentUser, db: Db,
    status: Annotated[ReservationStatusFilter | None, Query()] = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: PageSize = 10,
):
    return response(service.my_reservations(
        db, user, status=status, page=page, page_size=page_size,
    ).model_dump())


@router.get("/{reservation_id}")
def reservation_detail(reservation_id: Annotated[int, Path(ge=1, le=MAX_ID)], user: CurrentUser, db: Db):
    return response(service.reservation_detail(db, user, reservation_id).model_dump())


@router.put("/{reservation_id}/cancel")
def cancel_reservation(
    reservation_id: Annotated[int, Path(ge=1, le=MAX_ID)], user: CurrentUser, db: Db,
    form: ReservationCancel | None = None,
):
    return response(service.cancel_reservation(db, user, reservation_id, form), "预约已取消")


@router.put("/{reservation_id}/checkin")
def check_in(reservation_id: Annotated[int, Path(ge=1, le=MAX_ID)], user: CurrentUser, db: Db):
    return response(usage.check_in(db, user, reservation_id), "签到成功")


@router.put("/{reservation_id}/return")
def return_reservation(
    reservation_id: Annotated[int, Path(ge=1, le=MAX_ID)], form: ReturnForm, user: CurrentUser, db: Db,
):
    return response(usage.return_reservation(db, user, reservation_id, form), "归还成功")
