"""M04 违约结算：no_show / late_return 判定、免责系统取消、累计冻结与超时扫描。

惰性结算与后台扫描共用同一 apply_*：签到/归还请求在自身已加锁的事务内调用，
扫描器经 settle_* 以单条独立事务调用。判定时点分别为 start_at + 15min 与
end_at + 30min；违约仅在首次插入 t_violation 时计数，重跑不重复计数、不延长冻结。
"""

from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import rules
from app.core.database import SessionLocal, begin_write
from app.core.db_errors import unique_constraint_name
from app.core.logging import get_logger
from app.core.timeutil import utcnow
from app.models.approval import Violation
from app.models.enums import (
    CustodyHoldReason,
    NotificationEventType,
    ReservationStatus,
    ViolationStatus,
    ViolationType,
)
from app.models.notification import NotificationEvent
from app.models.reservation import Reservation
from app.repos import approval_repo, reservation_repo, resource_repo, user_repo
from app.services.resource_service import unavailable_cause
from app.services.reservation_service import notification_payload

logger = get_logger(__name__)

NO_SHOW_CANCEL_REASON = "系统自动取消：签到截止时设备被占用或不可用，本次不记违约"


def apply_no_show(db: Session, party: approval_repo.ReservationParty, now: datetime) -> str | None:
    """在已按锁序加锁的事务内结算 no_show；返回 'violated' | 'cancelled'，无需结算返回 None。

    免责裁定（D-07）：判定时点设备正被**其他**预约持有且持有始于截止之前
    （custody.reservation_id != 本预约 且 held_at <= due；背靠背预约在截止后才建持有不免责），
    或设备不可用（维护/停用/归档/实验室停用）时转为系统取消——置 cancelled、释放槽位、不记违约。
    设备可用性只能按结算时刻判断，无法回溯截止时点的状态。
    """
    reservation = party.reservation
    due = reservation.start_at + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    if reservation.status != ReservationStatus.APPROVED.value or now <= due:
        return None
    # 免责裁定（D-07）：判定时点设备正被**其他**预约持有且持有始于截止之前
    # （背靠背预约在截止后才建持有不免责），或设备不可用（维护/停用/归档/实验室停用）时
    # 转为系统取消——置 cancelled、释放槽位、不记违约。设备状态只能按结算时刻判断。
    custody = resource_repo.custodies(db, [reservation.equipment_id]).get(reservation.equipment_id)
    cause = unavailable_cause(party.equipment, party.lab)
    held_by_other = (custody is not None and custody.reservation_id != reservation.id
                     and custody.held_at <= due)
    if held_by_other or cause is not None:
        reservation.status = ReservationStatus.CANCELLED.value
        reservation.cancel_reason = NO_SHOW_CANCEL_REASON
        reservation_repo.delete_slots(db, reservation.id)
        payload = notification_payload(reservation, party.equipment, party.lab)
        payload["cancel_reason"] = NO_SHOW_CANCEL_REASON
        db.add(NotificationEvent(
            event_key=f"reservation_cancelled:{reservation.id}",
            event_type=NotificationEventType.RESERVATION_CANCELLED.value,
            reservation_id=reservation.id, payload=payload, available_at=now,
        ))
        user_repo.record_operation(db, "reservation_system_cancel", "success", int(now.timestamp()),
                                   target_user_id=reservation.user_id, target_type="reservation",
                                   target_id=str(reservation.id), detail=cause or "equipment_in_custody")
        return "cancelled"
    reservation.status = ReservationStatus.VIOLATED.value
    reservation_repo.delete_slots(db, reservation.id)
    _register_violation(db, party, ViolationType.NO_SHOW.value, due, now)
    payload = notification_payload(reservation, party.equipment, party.lab)
    payload["violation_type"] = ViolationType.NO_SHOW.value
    db.add(NotificationEvent(
        event_key=f"reservation_no_show:{reservation.id}",
        event_type=NotificationEventType.RESERVATION_NO_SHOW.value,
        reservation_id=reservation.id, payload=payload, available_at=now,
    ))
    user_repo.record_operation(db, "violation_no_show", "success", int(now.timestamp()),
                               target_user_id=reservation.user_id, target_type="reservation",
                               target_id=str(reservation.id))
    return "violated"


def apply_late_return(db: Session, party: approval_repo.ReservationParty, now: datetime) -> str | None:
    """在已按锁序加锁的事务内结算 late_return；返回 'violated'，无需结算返回 None。

    逾期判定时点为 end_at + 30min；实物持有转 overdue 继续占住设备（暂停接单），
    由管理员确认归还后释放。
    """
    reservation = party.reservation
    deadline = reservation.end_at + timedelta(seconds=rules.LATE_RETURN_GRACE_SECONDS)
    if reservation.status != ReservationStatus.IN_USE.value or now <= deadline:
        return None
    reservation.status = ReservationStatus.VIOLATED.value
    custody = resource_repo.custodies(db, [reservation.equipment_id]).get(reservation.equipment_id)
    if custody is not None and custody.reservation_id == reservation.id:
        custody.hold_reason = CustodyHoldReason.OVERDUE.value
    reservation_repo.delete_slots(db, reservation.id)
    _register_violation(db, party, ViolationType.LATE_RETURN.value, deadline, now)
    payload = notification_payload(reservation, party.equipment, party.lab)
    payload["violation_type"] = ViolationType.LATE_RETURN.value
    db.add(NotificationEvent(
        event_key=f"reservation_late_return:{reservation.id}",
        event_type=NotificationEventType.RESERVATION_LATE_RETURN.value,
        reservation_id=reservation.id, payload=payload, available_at=now,
    ))
    user_repo.record_operation(db, "violation_late_return", "success", int(now.timestamp()),
                               target_user_id=reservation.user_id, target_type="reservation",
                               target_id=str(reservation.id))
    return "violated"


def _register_violation(db: Session, party: approval_repo.ReservationParty,
                        violation_type: str, occurred_at: datetime, now: datetime) -> None:
    """SAVEPOINT 内插入违约记录；仅在新插入时计数，达到阈值按 max 冻结 30 天。"""
    user = party.user
    try:
        with db.begin_nested():
            violation = Violation(
                reservation_id=party.reservation.id, violation_type=violation_type,
                status=ViolationStatus.OPEN.value, occurred_at=occurred_at,
            )
            db.add(violation)
            db.flush()
    except IntegrityError as error:
        # 并发扫描/重跑已登记同类型违约：不重复计数、不延长冻结。
        if unique_constraint_name(error) == "uq_violation_res_type":
            return
        raise
    user.violation_count += 1
    if user.violation_count % rules.FREEZE_THRESHOLD:
        return
    frozen_until = max(user.frozen_until or 0, int(now.timestamp()) + rules.FREEZE_SECONDS)
    if frozen_until == user.frozen_until:
        return
    user.frozen_until = frozen_until
    db.add(NotificationEvent(
        event_key=f"account_frozen:{violation.id}",
        event_type=NotificationEventType.ACCOUNT_FROZEN.value,
        reservation_id=party.reservation.id,
        payload={"user_id": user.id, "violation_id": violation.id,
                 "violation_count": user.violation_count, "frozen_until": frozen_until},
        available_at=now,
    ))


def settle_no_show(db: Session, reservation_id: int, now: datetime | None = None) -> str | None:
    """单条独立事务结算 no_show（惰性兜底入口与扫描器共用）。"""
    now = now or utcnow()
    begin_write(db)
    party = approval_repo.lock_reservation_party(db, reservation_id)
    if party is None:
        db.rollback()
        return None
    outcome = apply_no_show(db, party, now)
    db.commit()
    return outcome


def settle_late_return(db: Session, reservation_id: int, now: datetime | None = None) -> str | None:
    """单条独立事务结算 late_return。"""
    now = now or utcnow()
    begin_write(db)
    party = approval_repo.lock_reservation_party(db, reservation_id)
    if party is None:
        db.rollback()
        return None
    outcome = apply_late_return(db, party, now)
    db.commit()
    return outcome


def _settle_once(kind: str, reservation_id: int, now: datetime) -> bool:
    """结算单条预约；返回是否发生状态变更。单条异常回滚后记日志，不中断整轮扫描。"""
    db = SessionLocal()
    try:
        outcome = (settle_no_show(db, reservation_id, now) if kind == "no_show"
                   else settle_late_return(db, reservation_id, now))
        return outcome is not None
    except Exception:
        # False 也可能表示候选已被签到/扫描并发处理（无需结算），由日志区分。
        db.rollback()
        logger.exception("Scan settle %s failed for reservation %s", kind, reservation_id)
        return False
    finally:
        db.close()


def scan_violations(now: datetime | None = None, *, limit: int = 200) -> dict:
    """扫描一轮超时预约：no_show 与 late_return 各至多 limit 条，单条独立事务结算。

    返回 {"no_show": n, "late_return": m}：n/m 为发生状态变更（含免责取消）的条数。
    """
    now = now or utcnow()
    with SessionLocal() as db:
        no_show_ids = approval_repo.scan_candidates(
            db, ReservationStatus.APPROVED.value, Reservation.start_at,
            rules.CHECKIN_GRACE_SECONDS, now, limit)
        late_ids = approval_repo.scan_candidates(
            db, ReservationStatus.IN_USE.value, Reservation.end_at,
            rules.LATE_RETURN_GRACE_SECONDS, now, limit)
    summary = {"no_show": 0, "late_return": 0}
    for reservation_id in no_show_ids:
        if _settle_once("no_show", reservation_id, now):
            summary["no_show"] += 1
    for reservation_id in late_ids:
        if _settle_once("late_return", reservation_id, now):
            summary["late_return"] += 1
    return summary
