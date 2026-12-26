from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.response import response
from app.core.security import require_admin, require_roles
from app.models import teaching_schemas as forms
from app.models.entities import User
from app.models.teaching import TeachingTerm
from app.services import teaching_service as service

router = APIRouter(prefix="/api/teaching", tags=["M08 教学资源"])
Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_admin)]
Teacher = Annotated[User, Depends(require_roles("teacher"))]
TeachingUser = Annotated[User, Depends(require_roles("admin", "teacher"))]


@router.get("/terms")
def terms(user: Admin, db: Db):
    return response([{"id": term.id, "name": term.name, "starts_on": term.starts_on.isoformat(),
                      "ends_on": term.ends_on.isoformat()}
                     for term in db.scalars(select(TeachingTerm).order_by(TeachingTerm.starts_on.desc()))])


@router.post("/terms")
def create_term(form: forms.TermForm, user: Admin, db: Db):
    return response(service.create_term(db, user, form))


@router.get("/assignments")
def assignments(user: TeachingUser, db: Db):
    return response(service.assignments(db, user))


@router.post("/assignments")
def assign(form: forms.AssignmentForm, user: Admin, db: Db):
    return response(service.assign(db, user, form))


@router.get("/plans")
def plans(user: TeachingUser, db: Db):
    return response(service.plans(db, user))


@router.post("/plans")
def submit(form: forms.PlanForm, user: Teacher, db: Db):
    return response(service.submit(db, user, form))


@router.put("/plans/{plan_id}")
def resubmit(plan_id: forms.Id, form: forms.PlanForm, user: Teacher, db: Db):
    return response(service.submit(db, user, form, plan_id))


@router.put("/plans/{plan_id}/review")
def review(plan_id: forms.Id, form: forms.ReviewForm, user: Admin, db: Db):
    return response(service.review_plan(db, user, plan_id, form))


@router.post("/sessions/{session_id}/change-preview")
def preview(session_id: forms.Id, form: forms.ChangeForm, user: Teacher, db: Db):
    return response(service.propose_change(db, user, session_id, form, preview=True))


@router.post("/sessions/{session_id}/changes")
def change(session_id: forms.Id, form: forms.ChangeForm, user: Teacher, db: Db):
    return response(service.propose_change(db, user, session_id, form))


@router.put("/changes/{change_id}/review")
def review_change(change_id: forms.Id, form: forms.ReviewForm, user: Admin, db: Db):
    return response(service.review_change(db, user, change_id, form))


@router.post("/sessions/{session_id}/collect")
def collect(session_id: forms.Id, form: forms.CollectForm, user: Teacher, db: Db):
    return response(service.collect(db, user, session_id, form))


@router.post("/sessions/{session_id}/return")
def return_equipment(session_id: forms.Id, form: forms.ReturnForm, user: Teacher, db: Db):
    return response(service.return_equipment(db, user, session_id, form))


@router.put("/sessions/{session_id}/loans/{loan_id}/verify")
def verify(session_id: forms.Id, loan_id: forms.Id, user: Admin, db: Db):
    return response(service.resolve_condition(db, user, session_id, loan_id))

