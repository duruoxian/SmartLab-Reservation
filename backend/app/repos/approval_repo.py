"""M04 数据访问：预约三方加锁、待审批列表、实物持有、违约记录与超时候选。"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from app.models.approval import ApprovalLog, Violation
from app.models.entities import User
from app.models.enums import CustodyHoldReason, ReservationStatus
from app.models.reservation import EquipmentCustody, Reservation
from app.models.resource import Equipment, Lab


@dataclass(frozen=True)
class ReservationParty:
    """预约写路径上下文：预约单、申请人、设备与实验室。"""

    reservation: Reservation
    user: User
    equipment: Equipment
    lab: Lab


def reservation_party(db: Session, reservation_id: int) -> ReservationParty | None:
    """无锁读取预约三方；仅用于写路径定位，最终状态以加锁后的复核为准。"""
    row = db.execute(
        select(Reservation, User, Equipment, Lab)
        .join(User, User.id == Reservation.user_id)
        .join(Equipment, Equipment.id == Reservation.equipment_id)
        .join(Lab, Lab.id == Equipment.lab_id)
        .where(Reservation.id == reservation_id)
    ).first()
    return ReservationParty(*row) if row else None


def lock_reservation_party(db: Session, reservation_id: int) -> ReservationParty | None:
    """按全局锁序 t_user -> t_equipment -> t_reservation 加锁并刷新实例（D-12）。

    先无锁读出三方 id 再依序加锁，避免交叉加锁死锁；MySQL 行锁 + READ COMMITTED 下成立，
    SQLite 由 BEGIN IMMEDIATE 写事务整体串行化。返回的实例均为加锁后的最新状态。
    """
    party = reservation_party(db, reservation_id)
    if party is None:
        return None
    db.scalars(select(User).where(User.id == party.user.id)
               .with_for_update().execution_options(populate_existing=True)).one()
    db.execute(select(Equipment, Lab).join(Lab, Lab.id == Equipment.lab_id)
               .where(Equipment.id == party.equipment.id)
               .with_for_update().execution_options(populate_existing=True))
    db.scalars(select(Reservation).where(Reservation.id == reservation_id)
               .with_for_update().execution_options(populate_existing=True)).one()
    return party


def approval_for(db: Session, reservation_id: int) -> ApprovalLog | None:
    return db.scalar(select(ApprovalLog).where(ApprovalLog.reservation_id == reservation_id))


def decision_row(
    db: Session, reservation_id: int,
) -> tuple[ApprovalLog | None, Violation | None, EquipmentCustody | None]:
    """预约维度 1:1 附属记录（最终审批、最近违约、实物持有），供详情与响应组装。"""
    violation_sq = (
        select(Violation.reservation_id.label("reservation_id"), func.max(Violation.id).label("violation_id"))
        .group_by(Violation.reservation_id).subquery()
    )
    row = db.execute(
        select(ApprovalLog, Violation, EquipmentCustody)
        .select_from(Reservation)
        .outerjoin(ApprovalLog, ApprovalLog.reservation_id == Reservation.id)
        .outerjoin(violation_sq, violation_sq.c.reservation_id == Reservation.id)
        .outerjoin(Violation, Violation.id == violation_sq.c.violation_id)
        .outerjoin(EquipmentCustody, EquipmentCustody.reservation_id == Reservation.id)
        .where(Reservation.id == reservation_id)
    ).first()
    return tuple(row) if row else (None, None, None)


def pending_summary(db: Session, cutoff: datetime) -> tuple[int, int, int]:
    """待审批汇总：(总数, 教师申请数, 已过可批时段数)，单条 SQL。"""
    total, teacher, expired = db.execute(
        select(func.count(),
               func.sum(case((User.role == "teacher", 1), else_=0)),
               func.sum(case((Reservation.start_at <= cutoff, 1), else_=0)))
        .select_from(Reservation)
        .join(User, User.id == Reservation.user_id)
        .where(Reservation.status == ReservationStatus.PENDING.value)
    ).one()
    return int(total or 0), int(teacher or 0), int(expired or 0)


def pending_page(db: Session, page: int, page_size: int) -> list[tuple]:
    """待审批分页：教师优先，同组按提交时间正序；单条 JOIN 带出申请人、设备与实物持有。"""
    rows = db.execute(
        select(Reservation, User, Equipment, Lab, EquipmentCustody)
        .join(User, User.id == Reservation.user_id)
        .join(Equipment, Equipment.id == Reservation.equipment_id)
        .join(Lab, Lab.id == Equipment.lab_id)
        .outerjoin(EquipmentCustody, EquipmentCustody.equipment_id == Equipment.id)
        .where(Reservation.status == ReservationStatus.PENDING.value)
        .order_by(case((User.role == "teacher", 0), else_=1), Reservation.created_at, Reservation.id)
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [tuple(row) for row in rows]


def custody_counts(db: Session) -> dict[str, int]:
    counts = {reason.value: 0 for reason in CustodyHoldReason}
    for reason, count in db.execute(
        select(EquipmentCustody.hold_reason, func.count()).group_by(EquipmentCustody.hold_reason)
    ).all():
        counts[reason] = int(count)
    return counts


def custody_page(db: Session, reasons: list[str] | None, page: int, page_size: int) -> list[tuple]:
    """实物持分页：带出预约、设备、实验室与持有人；reasons 为 None 时不过滤。"""
    filters = [EquipmentCustody.hold_reason.in_(reasons)] if reasons else []
    rows = db.execute(
        select(EquipmentCustody, Reservation, Equipment, Lab, User)
        .join(Reservation, Reservation.id == EquipmentCustody.reservation_id)
        .join(Equipment, Equipment.id == EquipmentCustody.equipment_id)
        .join(Lab, Lab.id == Equipment.lab_id)
        .join(User, User.id == EquipmentCustody.user_id)
        .where(*filters)
        .order_by(EquipmentCustody.held_at.desc(), EquipmentCustody.equipment_id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [tuple(row) for row in rows]


def violation_total(db: Session, filters: list) -> int:
    return db.scalar(
        select(func.count()).select_from(Violation)
        .join(Reservation, Reservation.id == Violation.reservation_id)
        .join(User, User.id == Reservation.user_id)
        .where(*filters)
    ) or 0


def violation_page(db: Session, filters: list, page: int, page_size: int) -> list[tuple]:
    """违约分页：按发生时间倒序，带出预约、申请人、设备与解除人。"""
    resolver = aliased(User)
    rows = db.execute(
        select(Violation, Reservation, User, Equipment, Lab, resolver)
        .join(Reservation, Reservation.id == Violation.reservation_id)
        .join(User, User.id == Reservation.user_id)
        .join(Equipment, Equipment.id == Reservation.equipment_id)
        .join(Lab, Lab.id == Equipment.lab_id)
        .outerjoin(resolver, resolver.id == Violation.resolved_by)
        .where(*filters)
        .order_by(Violation.occurred_at.desc(), Violation.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [tuple(row) for row in rows]


def violation_by_id(db: Session, violation_id: int) -> Violation | None:
    return db.scalar(select(Violation).where(Violation.id == violation_id))


def lock_violation(db: Session, violation_id: int) -> Violation | None:
    return db.scalar(select(Violation).where(Violation.id == violation_id)
                     .with_for_update().execution_options(populate_existing=True))


def scan_candidates(db: Session, status: str, boundary, grace_seconds: int,
                    now: datetime, limit: int) -> list[int]:
    """待结算预约 id：status 匹配且已过判定时点（boundary + grace < now），按判定时点正序。"""
    cutoff = now - timedelta(seconds=grace_seconds)
    return list(db.scalars(
        select(Reservation.id)
        .where(Reservation.status == status, boundary < cutoff)
        .order_by(boundary, Reservation.id)
        .limit(limit)
    ))
