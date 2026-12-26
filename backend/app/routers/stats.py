from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import response
from app.core.security import require_admin
from app.models.entities import User
from app.models.teaching_schemas import Id
from app.services.stats_service import report

router = APIRouter(prefix="/api/stats", tags=["M07 统计报表"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_admin)]
Grain = Literal["day", "week", "month"]
Category = Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_-]{1,32}$")]


@router.get("")
def stats(user: Admin, db: Db, start: date, end: date, grain: Grain = "day",
          lab_id: Id | None = None, category: Category = None, equipment_id: Id | None = None):
    return response(report(db, start, end, grain, lab_id, category, equipment_id))


@router.get("/export")
def export(user: Admin, db: Db, start: date, end: date, grain: Grain = "day",
           lab_id: Id | None = None, category: Category = None, equipment_id: Id | None = None):
    csv = report(db, start, end, grain, lab_id, category, equipment_id)["csv"]
    return Response("\ufeff" + csv, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="smartlab-stats.csv"'})

