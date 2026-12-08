"""M02 只读接口：实验室与分类、设备列表与详情、14 天时段日历。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import response
from app.core.security import ADMIN, get_current_user
from app.models.entities import User
from app.models.resource_schemas import EquipmentStatusFilter, PageSize
from app.services import resource_service as service

MAX_ID = (1 << 63) - 1

router = APIRouter(prefix="/api", tags=["M02 设备与实验室"])
Db = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get("/labs")
def labs(user: CurrentUser, db: Db):
    return response(service.list_labs(db, admin=user.role == ADMIN).model_dump())


@router.get("/equipments")
def equipments(
    user: CurrentUser, db: Db,
    lab_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    category: Annotated[str | None, Query(max_length=32)] = None,
    keyword: Annotated[str | None, Query(max_length=30)] = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    page_size: PageSize = 10,
    status: Annotated[EquipmentStatusFilter | None, Query()] = None,
    include_archived: bool = False,
):
    admin = user.role == ADMIN
    return response(service.list_equipment(
        db, admin=admin, lab_id=lab_id, category=category, keyword=keyword,
        status=status if admin else None, include_archived=include_archived if admin else False,
        page=page, page_size=page_size,
    ).model_dump())


@router.get("/equipments/{equipment_id}")
def equipment_detail(equipment_id: Annotated[int, Path(ge=1, le=MAX_ID)], user: CurrentUser, db: Db):
    return response(service.get_equipment(db, equipment_id, admin=user.role == ADMIN).model_dump())


@router.get("/equipments/{equipment_id}/slots")
def equipment_slots(
    equipment_id: Annotated[int, Path(ge=1, le=MAX_ID)], user: CurrentUser, db: Db,
    from_date: Annotated[str | None, Query(max_length=10)] = None,
    days: Annotated[int, Query()] = 14,
):
    return response(service.equipment_slots(
        db, equipment_id, admin=user.role == ADMIN, from_date=from_date, days=days,
    ).model_dump())
