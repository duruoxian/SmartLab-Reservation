"""M03 数据访问：预约单、槽位占用与本人列表统计。"""

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.entities import User
from app.models.reservation import Reservation, ResSlot
from app.models.resource import Equipment, Lab


def equipment_with_lab(db: Session, equipment_id: int, *, lock: bool = False) -> tuple[Equipment, Lab] | None:
    query = (
        select(Equipment, Lab)
        .join(Lab, Lab.id == Equipment.lab_id)
        .where(Equipment.id == equipment_id)
    )
    row = db.execute(query.with_for_update() if lock else query).first()
    return (row[0], row[1]) if row else None


def lab_time_zone(db: Session, equipment_id: int) -> str | None:
    return db.scalar(select(Lab.time_zone).join(Equipment, Equipment.lab_id == Lab.id).where(
        Equipment.id == equipment_id))


def find_request(db: Session, user_id: int, request_key: str) -> Reservation | None:
    return db.scalar(select(Reservation).where(
        Reservation.user_id == user_id, Reservation.request_key == request_key))


def lock_user(db: Session, user_id: int) -> User | None:
    return db.scalars(select(User).where(User.id == user_id)
                      .with_for_update().execution_options(populate_existing=True)).one_or_none()


def active_count(db: Session, user_id: int, now: datetime) -> int:
    """in_use，或待审批/已批准且尚未结束的预约数量（个人并发上限依据）。"""
    return db.scalar(
        select(func.count()).select_from(Reservation).where(
            Reservation.user_id == user_id,
            (Reservation.status == "in_use")
            | (Reservation.status.in_(("pending", "approved")) & (Reservation.end_at > now)),
        )
    ) or 0


def user_slot_conflicts(db: Session, user_id: int, starts: list[datetime]) -> set[datetime]:
    if not starts:
        return set()
    return set(db.scalars(select(ResSlot.slot_start).where(
        ResSlot.user_id == user_id, ResSlot.slot_start.in_(starts))))


def equipment_slot_conflicts(db: Session, equipment_id: int, starts: list[datetime]) -> set[datetime]:
    if not starts:
        return set()
    return set(db.scalars(select(ResSlot.slot_start).where(
        ResSlot.equipment_id == equipment_id, ResSlot.slot_start.in_(starts))))


def get_owned(db: Session, reservation_id: int, user_id: int, *, lock: bool = False) -> Reservation | None:
    query = select(Reservation).where(Reservation.id == reservation_id, Reservation.user_id == user_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)


def status_counts(db: Session, user_id: int) -> dict[str, int]:
    rows = db.execute(
        select(Reservation.status, func.count())
        .where(Reservation.user_id == user_id)
        .group_by(Reservation.status)
    ).all()
    return {status: count for status, count in rows}


def my_page(
    db: Session, user_id: int, status: str | None, page: int, page_size: int,
) -> list[tuple[Reservation, Equipment, Lab]]:
    filters = [Reservation.user_id == user_id]
    if status is not None:
        filters.append(Reservation.status == status)
    rows = db.execute(
        select(Reservation, Equipment, Lab)
        .join(Equipment, Equipment.id == Reservation.equipment_id)
        .join(Lab, Lab.id == Equipment.lab_id)
        .where(*filters)
        .order_by(Reservation.created_at.desc(), Reservation.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [(row[0], row[1], row[2]) for row in rows]


def delete_slots(db: Session, reservation_id: int) -> None:
    db.execute(delete(ResSlot).where(ResSlot.reservation_id == reservation_id))
