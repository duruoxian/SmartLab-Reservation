import binascii
from base64 import b64decode
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import ApiError
from app.core.response import response
from app.core.security import require_admin
from app.models import admin_schemas as forms
from app.models.entities import User
from app.services import admin_service as service

router = APIRouter(prefix="/api/admin/management", tags=["M06 后台管理"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_admin)]
Page = Annotated[int, Query(ge=1, le=100000)]
Keyword = Annotated[str, Query(max_length=100)]


class ExcelForm(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=2_800_000)]


@router.get("/labs")
def labs(user: Admin, db: Db):
    return response(service.labs(db))


@router.post("/labs")
def new_lab(form: forms.LabForm, user: Admin, db: Db):
    return response(service.save_lab(db, user, form))


@router.put("/labs/{key}")
def update_lab(key: forms.Id, form: forms.LabForm, user: Admin, db: Db):
    return response(service.save_lab(db, user, form, key))


@router.get("/equipment")
def equipment(user: Admin, db: Db, keyword: Keyword = "", page: Page = 1):
    return response(service.equipment(db, keyword, page))


@router.post("/equipment")
def new_equipment(form: forms.EquipmentForm, user: Admin, db: Db):
    return response(service.save_equipment(db, user, form))


@router.put("/equipment/{key}")
def update_equipment(key: forms.Id, form: forms.EquipmentForm, user: Admin, db: Db):
    return response(service.save_equipment(db, user, form, key))


@router.delete("/equipment/{key}")
def archive(key: forms.Id, user: Admin, db: Db):
    return response(service.archive_equipment(db, user, key))


@router.post("/equipment/import")
def import_equipment(form: ExcelForm, user: Admin, db: Db):
    try:
        content = b64decode(form.content, validate=True)
    except (ValueError, binascii.Error) as error:
        raise ApiError(400, "Excel 内容无法读取") from error
    return response(service.import_equipment(db, user, content))


@router.get("/users")
def users(user: Admin, db: Db, keyword: Keyword = "", page: Page = 1,
          role: Literal["admin", "student", "teacher"] | None = None):
    return response(service.users(db, keyword, role, page))


@router.put("/users/{key}/status")
def user_status(key: forms.Id, form: forms.StatusForm, user: Admin, db: Db):
    return response(service.set_user_status(db, user, key, form.enabled))


@router.get("/operations")
def operations(user: Admin, db: Db, page: Page = 1, actor_id: forms.Id | None = None,
               action: Annotated[str | None, Query(max_length=36)] = None,
               since: Annotated[int | None, Query(ge=0)] = None,
               until: Annotated[int | None, Query(ge=0)] = None):
    return response(service.operations(db, actor_id, action, since, until, page))

