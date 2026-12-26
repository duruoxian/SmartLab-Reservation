"""M08 学期任课、课次与教学实物交接。"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.timeutil import UtcDateTime
from app.models.types import Id


class TeachingTerm(Base):
    __tablename__ = "t_teaching_term"
    __table_args__ = (CheckConstraint("starts_on <= ends_on", name="ck_teach_term_dates"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    starts_on: Mapped[date]
    ends_on: Mapped[date]


class TeachingAssignment(Base):
    __tablename__ = "t_teaching_assignment"
    __table_args__ = (UniqueConstraint("term_id", "course", "teacher_id", name="uq_teach_assignment"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("t_teaching_term.id"))
    course: Mapped[str] = mapped_column(String(100))
    teacher_id: Mapped[int] = mapped_column(ForeignKey("t_user.id"))


class TeachingPlan(Base):
    __tablename__ = "t_teaching_plan"

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("t_teaching_assignment.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    opinion: Mapped[str] = mapped_column(String(300), default="")


class TeachingSession(Base):
    __tablename__ = "t_teaching_session"
    __table_args__ = (
        Index("ix_teach_session_scope", "lab_id", "category_code", "start_at"),
        CheckConstraint("start_at < end_at AND minimum > 0", name="ck_teach_session_demand"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("t_teaching_plan.id"), index=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("t_lab.id"))
    category_code: Mapped[str] = mapped_column(String(32))
    start_at: Mapped[datetime] = mapped_column(UtcDateTime)
    end_at: Mapped[datetime] = mapped_column(UtcDateTime)
    minimum: Mapped[int]


class TeachingChange(Base):
    __tablename__ = "t_teaching_change"
    __table_args__ = (CheckConstraint("start_at < end_at", name="ck_teach_change_time"),)

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("t_teaching_session.id"), index=True)
    start_at: Mapped[datetime] = mapped_column(UtcDateTime)
    end_at: Mapped[datetime] = mapped_column(UtcDateTime)
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    opinion: Mapped[str] = mapped_column(String(300), default="")


class TeachingLoan(Base):
    __tablename__ = "t_teaching_loan"
    __table_args__ = (
        Index("ix_teach_loan_open", "equipment_id", "returned_at"),
        UniqueConstraint("session_id", "equipment_id", name="uq_teach_session_equipment"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("t_teaching_session.id"))
    equipment_id: Mapped[int] = mapped_column(ForeignKey("t_equipment.id"))
    collected_at: Mapped[datetime] = mapped_column(UtcDateTime)
    returned_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    condition: Mapped[str | None] = mapped_column("return_condition", String(200))
    needs_review: Mapped[bool] = mapped_column(default=False)

