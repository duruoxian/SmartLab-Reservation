from datetime import datetime

from sqlalchemy import select

from app.models.teaching import TeachingLoan, TeachingPlan, TeachingSession


def has_plan_overlap(db, session, start_at, end_at):
    return db.scalar(select(TeachingSession.id).where(
        TeachingSession.plan_id == session.plan_id, TeachingSession.id != session.id,
        TeachingSession.start_at < end_at, TeachingSession.end_at > start_at,
    ).limit(1)) is not None


def overlapping_sessions(db, lab_id, category_code, start_at, end_at):
    return list(db.scalars(
        select(TeachingSession).join(TeachingPlan)
        .where(TeachingPlan.status == "approved", TeachingSession.lab_id == lab_id,
               TeachingSession.category_code == category_code,
               TeachingSession.start_at < end_at, TeachingSession.end_at > start_at)
        .order_by(TeachingSession.id)
    ))


def open_loans(db, equipment_ids):
    return {loan.equipment_id: loan for loan in db.scalars(
        select(TeachingLoan).where(TeachingLoan.equipment_id.in_(equipment_ids),
                                   TeachingLoan.returned_at.is_(None))
    )} if equipment_ids else {}


def custody_blocks(loan, start_at: datetime, end_at: datetime, session_end: datetime, now: datetime):
    return loan.collected_at < end_at and (session_end <= now or start_at < session_end)

