"""M04 本人使用接口业务：签到（approved -> in_use）与归还（in_use -> completed）。

签到仅限本人（三类角色均可，不支持管理员代签）；账号冻结不影响已批准预约的签到。
请求到达若已越过窗口而扫描器尚未处理，则在同一事务内调用 violation_service 的
apply_* 惰性结算并提交，再返回对应 409 原因码。
"""

from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core import rules
from app.core.database import begin_write
from app.core.db_errors import is_lock_timeout
from app.core.exceptions import ApiError
from app.core.timeutil import iso_utc, utcnow
from app.models.approval import Violation
from app.models.approval_schemas import ReturnForm
from app.models.enums import (
    CustodyHoldReason,
    ReservationStatus,
    ReasonCode,
)
from app.models.reservation import EquipmentCustody
from app.models.reservation_schemas import ReservationDetail
from app.repos import approval_repo, reservation_repo, resource_repo, user_repo
from app.services import violation_service
from app.services.reservation_service import (
    BUSY_MESSAGE,
    _reason,
    detail_view,
)
from app.services.resource_service import unavailable_cause


def _view(db: Session, party: approval_repo.ReservationParty, now: datetime, *,
          approval=None, violation: Violation | None = None,
          custody: EquipmentCustody | None = None) -> ReservationDetail:
    """以加锁后的事务内状态组装响应详情；未显式给出的附属行回查已提交数据。"""
    if approval is None or violation is None or custody is None:
        joined_approval, joined_violation, joined_custody = approval_repo.decision_row(
            db, party.reservation.id)
        approval = approval if approval is not None else joined_approval
        violation = violation if violation is not None else joined_violation
        custody = custody if custody is not None else joined_custody
    return detail_view(party.reservation, party.equipment, party.lab, now,
                       approval=approval, violation=violation, custody=custody)


def check_in(db: Session, user, reservation_id: int) -> dict:
    try:
        return _check_in(db, user, reservation_id)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _check_in(db: Session, user, reservation_id: int) -> dict:
    now = utcnow()
    begin_write(db)
    if reservation_repo.get_owned(db, reservation_id, user.id) is None:
        raise ApiError(404, "预约不存在", _reason(ReasonCode.RESERVATION_NOT_FOUND))
    party = approval_repo.lock_reservation_party(db, reservation_id)
    reservation, equipment, lab = party.reservation, party.equipment, party.lab
    opens = reservation.start_at - timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    deadline = reservation.start_at + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    if reservation.status == ReservationStatus.IN_USE.value:
        return {"reservation": _view(db, party, now), "replayed": True}
    if reservation.status != ReservationStatus.APPROVED.value:
        raise ApiError(409, "预约当前状态不可签到",
                       _reason(ReasonCode.STATUS_NOT_CHECKINABLE, status=reservation.status))
    if now < opens:
        raise ApiError(409, "签到尚未开放",
                       _reason(ReasonCode.CHECKIN_NOT_OPEN, checkin_opens_at=iso_utc(opens),
                               checkin_deadline=iso_utc(deadline)))
    if now > deadline:
        # 惰性结算：本事务内完成 no_show 结算并提交，再按窗口关闭拒绝；
        # data.outcome 区分违约结算（violated）与免责系统取消（cancelled）。
        outcome = violation_service.apply_no_show(db, party, now)
        db.commit()
        if outcome == "cancelled":
            message = "签到窗口已关闭；结算时设备被其他预约持有或不可用，本单已免责取消，不记违约"
        else:
            message = "签到窗口已关闭，预约已按违约处理"
        raise ApiError(409, message,
                       _reason(ReasonCode.CHECKIN_WINDOW_CLOSED, checkin_deadline=iso_utc(deadline),
                               outcome=outcome or "violated"))
    cause = unavailable_cause(equipment, lab)
    if cause is not None:
        raise ApiError(409, "设备当前不可交接",
                       _reason(ReasonCode.EQUIPMENT_UNAVAILABLE, cause=cause))
    custody = resource_repo.custodies(db, [equipment.id]).get(equipment.id)
    from app.repos.teaching_repo import open_loans

    if open_loans(db, [equipment.id]):
        raise ApiError(409, "教学领用设备尚未归还", {"reason": "teaching_custody"})
    if custody is not None:
        raise ApiError(409, "设备实物尚被其他预约持有，暂不能签到",
                       _reason(ReasonCode.EQUIPMENT_IN_CUSTODY))
    reservation.status = ReservationStatus.IN_USE.value
    reservation.checked_in_at = now
    custody = EquipmentCustody(equipment_id=equipment.id, reservation_id=reservation.id,
                               user_id=user.id, hold_reason=CustodyHoldReason.IN_USE.value, held_at=now)
    db.add(custody)
    user_repo.record_operation(db, "reservation_checkin", "success", int(now.timestamp()),
                               actor_id=user.id, target_type="reservation", target_id=str(reservation.id))
    view = _view(db, party, now, custody=custody)
    db.commit()
    return {"reservation": view, "replayed": False}


def return_reservation(db: Session, user, reservation_id: int, form: ReturnForm) -> dict:
    try:
        return _return(db, user, reservation_id, form)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _return(db: Session, user, reservation_id: int, form: ReturnForm) -> dict:
    now = utcnow()
    begin_write(db)
    if reservation_repo.get_owned(db, reservation_id, user.id) is None:
        raise ApiError(404, "预约不存在", _reason(ReasonCode.RESERVATION_NOT_FOUND))
    party = approval_repo.lock_reservation_party(db, reservation_id)
    reservation, equipment, lab = party.reservation, party.equipment, party.lab
    if reservation.status == ReservationStatus.COMPLETED.value and reservation.returned_by == user.id:
        return {"reservation": _view(db, party, now), "replayed": True}
    if reservation.status == ReservationStatus.VIOLATED.value:
        raise ApiError(409, "已逾期，须由管理员确认实物归还",
                       _reason(ReasonCode.RETURN_DEADLINE_PASSED, return_deadline=iso_utc(
                           reservation.end_at + timedelta(seconds=rules.LATE_RETURN_GRACE_SECONDS))))
    if reservation.status != ReservationStatus.IN_USE.value:
        raise ApiError(409, "预约当前状态不可归还",
                       _reason(ReasonCode.STATUS_NOT_RETURNABLE, status=reservation.status))
    deadline = reservation.end_at + timedelta(seconds=rules.LATE_RETURN_GRACE_SECONDS)
    if now > deadline:
        # 惰性结算：本事务内完成 late_return 结算并提交，再按逾期拒绝。
        violation_service.apply_late_return(db, party, now)
        db.commit()
        raise ApiError(409, "已超过归还宽限期，须由管理员确认实物归还",
                       _reason(ReasonCode.RETURN_DEADLINE_PASSED, return_deadline=iso_utc(deadline)))
    reservation.status = ReservationStatus.COMPLETED.value
    reservation.returned_at = now
    reservation.returned_by = user.id
    reservation.return_note = form.condition_note
    db.execute(delete(EquipmentCustody).where(EquipmentCustody.reservation_id == reservation.id))
    reservation_repo.delete_slots(db, reservation.id)
    user_repo.record_operation(db, "reservation_return", "success", int(now.timestamp()),
                               actor_id=user.id, target_type="reservation", target_id=str(reservation.id))
    view = _view(db, party, now, custody=None)
    db.commit()
    return {"reservation": view, "replayed": False}
