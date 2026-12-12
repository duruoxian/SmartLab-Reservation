"""M04 审批与违约管理业务：待审批工作台、审批裁定、实物归还确认与违约解除。

锁序与 M03 一致（t_user -> t_equipment -> t_reservation -> 其余表）；裁定要点：
管理员不可审批本人预约；仅 now < start_at + 15min 允许批准；驳回必填意见并释放槽位；
确认归还后 violated 状态与 open 违约记录保持不变（仅释放 custody 恢复设备接单）。
"""

from datetime import date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core import rules
from app.core.database import begin_write
from app.core.db_errors import is_lock_timeout, unique_constraint_name
from app.core.exceptions import ApiError
from app.core.timeutil import UTC, iso_utc, local_start_of_day, to_local, utcnow, zone
from app.models import approval_schemas as schemas
from app.models.approval import ApprovalLog, Violation
from app.models.entities import User
from app.models.enums import (
    AccountStatus,
    ApprovalDecision,
    CustodyHoldReason,
    NotificationEventType,
    ReservationStatus,
    ReasonCode,
    SUSPENDING_HOLD_REASONS,
    ViolationStatus,
)
from app.models.notification import NotificationEvent
from app.models.reservation import EquipmentCustody, Reservation
from app.models.reservation_schemas import LabRef
from app.repos import approval_repo, reservation_repo, resource_repo, user_repo
from app.services.reservation_service import (
    BUSY_MESSAGE,
    _reason,
    detail_view,
    notification_payload,
)
from app.services.resource_service import unavailable_cause


def _workdays_since(start: date, end: date) -> int:
    """(start, end] 区间内的工作日数（周一至周五，按业务时区）。"""
    days = 0
    cursor = start + timedelta(days=1)
    while cursor <= end:
        days += cursor.weekday() < 5
        cursor += timedelta(days=1)
    return days


def _applicant(applicant) -> schemas.Applicant:
    return schemas.Applicant(id=applicant.id, user_no=applicant.user_no,
                             name=applicant.name, role=applicant.role)


def _equipment_ref(equipment, lab) -> schemas.EquipmentRef:
    return schemas.EquipmentRef(
        id=equipment.id, equipment_code=equipment.equipment_code,
        equipment_name=equipment.equipment_name, model=equipment.model,
        lab=LabRef(id=lab.id, lab_name=lab.lab_name),
    )


def _approve_block(reservation, applicant, equipment, lab, custody, now: datetime,
                   admin_id: int | None = None) -> str | None:
    """与 decide 的批准专属检查同口径的阻断原因（工作台展示用）。"""
    if admin_id is not None and reservation.user_id == admin_id:
        return ReasonCode.SELF_APPROVAL_FORBIDDEN.value
    if now >= reservation.start_at + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS):
        return ReasonCode.APPROVAL_WINDOW_PASSED.value
    if applicant.status != AccountStatus.ENABLED.value:
        return ReasonCode.APPLICANT_DISABLED.value
    if unavailable_cause(equipment, lab) is not None:
        return ReasonCode.EQUIPMENT_UNAVAILABLE.value
    if custody is not None and custody.hold_reason in SUSPENDING_HOLD_REASONS:
        return ReasonCode.EQUIPMENT_SUSPENDED.value
    return None


def pending_reservations(db: Session, admin, *, page: int, page_size: int) -> schemas.PendingListResponse:
    now = utcnow()
    # 已过可批时段与条目判定同口径：start_at + 15min <= now，即 start_at <= now - 15min。
    total, teacher, expired = approval_repo.pending_summary(
        db, now - timedelta(seconds=rules.CHECKIN_GRACE_SECONDS))
    items = []
    for reservation, applicant, equipment, lab, custody in approval_repo.pending_page(db, page, page_size):
        # 时间展示与工作日计数一律按设备所在实验室时区，与标称 time_zone 保持一致。
        tz = zone(lab.time_zone)
        workdays = _workdays_since(to_local(reservation.created_at, tz).date(), to_local(now, tz).date())
        block = _approve_block(reservation, applicant, equipment, lab, custody, now, admin_id=admin.id)
        start_local = to_local(reservation.start_at, tz)
        end_local = to_local(reservation.end_at, tz)
        items.append(schemas.PendingItem(
            id=reservation.id, reservation_no=reservation.reservation_no,
            applicant=_applicant(applicant), equipment=_equipment_ref(equipment, lab),
            time_zone=lab.time_zone, date=start_local.date().isoformat(),
            start_time=start_local.strftime("%H:%M"), end_time=end_local.strftime("%H:%M"),
            start_at=iso_utc(reservation.start_at), end_at=iso_utc(reservation.end_at),
            purpose=reservation.purpose, created_at=iso_utc(reservation.created_at),
            created_at_local=to_local(reservation.created_at, tz).strftime("%Y-%m-%d %H:%M"),
            teacher_priority=(applicant.role == "teacher"),
            pending_workdays=workdays, review_overdue=(workdays > rules.REVIEW_OVERDUE_WORKDAYS),
            expired=(now >= reservation.start_at + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)),
            approvable=(block is None), approve_block_reason=block,
        ))
    return schemas.PendingListResponse(
        items=items, total=total, page=page, page_size=page_size,
        summary=schemas.PendingSummary(pending=total, teacher=teacher, expired=expired),
    )


def _view(db: Session, party: approval_repo.ReservationParty, now: datetime, *,
          approval: ApprovalLog | None = None, violation: Violation | None = None,
          custody: EquipmentCustody | None = None):
    """以事务内状态组装详情；未显式给出的附属行回查已提交数据（DML 已执行，所见即终态）。"""
    if approval is None or violation is None or custody is None:
        joined_approval, joined_violation, joined_custody = approval_repo.decision_row(
            db, party.reservation.id)
        approval = approval if approval is not None else joined_approval
        violation = violation if violation is not None else joined_violation
        custody = custody if custody is not None else joined_custody
    return detail_view(party.reservation, party.equipment, party.lab, now,
                       approval=approval, violation=violation, custody=custody)


def _ensure_approvable(db: Session, party: approval_repo.ReservationParty, now: datetime) -> None:
    reservation, applicant, equipment, lab = party.reservation, party.user, party.equipment, party.lab
    if now >= reservation.start_at + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS):
        raise ApiError(409, "已超过可批准时段（开始后 15 分钟内须完成审批）",
                       _reason(ReasonCode.APPROVAL_WINDOW_PASSED))
    if applicant.status != AccountStatus.ENABLED.value:
        # 409 而非 403 account_disabled：禁用的是申请人而非操作管理员，
        # 避免客户端把 403 误判为管理员自身凭证失效而强制登出。
        raise ApiError(409, "申请人账号已被禁用，无法批准该预约",
                       _reason(ReasonCode.APPLICANT_DISABLED))
    cause = unavailable_cause(equipment, lab)
    if cause is not None:
        raise ApiError(409, "设备当前不可批准使用",
                       _reason(ReasonCode.EQUIPMENT_UNAVAILABLE, cause=cause))
    custody = resource_repo.custodies(db, [equipment.id]).get(equipment.id)
    if custody is not None and custody.hold_reason in SUSPENDING_HOLD_REASONS:
        raise ApiError(409, "设备实物尚未交回，暂不能批准新预约",
                       _reason(ReasonCode.EQUIPMENT_SUSPENDED, hold_reason=custody.hold_reason))


def decide(db: Session, admin, reservation_id: int, form: schemas.ApprovalForm) -> dict:
    try:
        return _decide(db, admin, reservation_id, form)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _decide(db: Session, admin, reservation_id: int, form: schemas.ApprovalForm) -> dict:
    now = utcnow()
    begin_write(db)
    party = approval_repo.reservation_party(db, reservation_id)
    if party is None:
        raise ApiError(404, "预约不存在", _reason(ReasonCode.RESERVATION_NOT_FOUND))
    if party.reservation.user_id == admin.id:
        raise ApiError(403, "管理员不能审批本人的预约",
                       _reason(ReasonCode.SELF_APPROVAL_FORBIDDEN))
    party = approval_repo.lock_reservation_party(db, reservation_id)
    reservation = party.reservation
    decision = ApprovalDecision(form.decision)
    approval = approval_repo.approval_for(db, reservation_id)
    if reservation.status != ReservationStatus.PENDING.value:
        if approval is not None and approval.decision == decision.value:
            return {"reservation": _view(db, party, now, approval=approval), "replayed": True}
        raise ApiError(409, "预约状态已变化，本次审批未生效",
                       _reason(ReasonCode.STATUS_CHANGED, status=reservation.status))
    if decision is ApprovalDecision.REJECT and not (form.comment or "").strip():
        raise ApiError(400, "驳回必须填写审批意见", _reason(ReasonCode.OPINION_REQUIRED))
    if decision is ApprovalDecision.APPROVE:
        _ensure_approvable(db, party, now)
        reservation.status = ReservationStatus.APPROVED.value
    else:
        reservation_repo.delete_slots(db, reservation_id)
        reservation.status = ReservationStatus.REJECTED.value
    opinion = (form.comment or "").strip() or None
    try:
        with db.begin_nested():
            approval = ApprovalLog(reservation_id=reservation_id, approver_id=admin.id,
                                   decision=decision.value, opinion=opinion, decided_at=now)
            db.add(approval)
            db.flush()
    except IntegrityError as error:
        if unique_constraint_name(error) != "uq_approval_res":
            raise
        # 并发审批：另一管理员已落最终记录，回滚本事务后按幂等/冲突口径重查返回。
        db.rollback()
        return _decide_after_conflict(db, reservation_id, decision.value)
    payload = notification_payload(reservation, party.equipment, party.lab)
    payload["decision"] = decision.value
    payload["opinion"] = opinion
    event_type = (NotificationEventType.RESERVATION_APPROVED if decision is ApprovalDecision.APPROVE
                  else NotificationEventType.RESERVATION_REJECTED)
    db.add(NotificationEvent(event_key=f"{event_type.value}:{reservation_id}",
                             event_type=event_type.value, reservation_id=reservation_id,
                             payload=payload, available_at=now))
    user_repo.record_operation(db, "reservation_approve" if decision is ApprovalDecision.APPROVE
                               else "reservation_reject", "success", int(now.timestamp()),
                               actor_id=admin.id, target_user_id=reservation.user_id,
                               target_type="reservation", target_id=str(reservation_id), detail=opinion)
    view = _view(db, party, now, approval=approval)
    db.commit()
    return {"reservation": view, "replayed": False}


def _decide_after_conflict(db: Session, reservation_id: int, decision: str) -> dict:
    """uq_approval_res 冲突后的新事务复核：同决定幂等重放，异决定 409 status_changed。"""
    approval = approval_repo.approval_for(db, reservation_id)
    reservation = db.get(Reservation, reservation_id)
    equipment, lab = reservation_repo.equipment_with_lab(db, reservation.equipment_id)
    if approval is not None and approval.decision == decision:
        return {"reservation": detail_view(reservation, equipment, lab, utcnow(), approval=approval),
                "replayed": True}
    raise ApiError(409, "预约状态已变化，本次审批未生效",
                   _reason(ReasonCode.STATUS_CHANGED, status=reservation.status))


def confirm_return(db: Session, admin, reservation_id: int, form: schemas.ConfirmReturnForm) -> dict:
    try:
        return _confirm_return(db, admin, reservation_id, form)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _confirm_return(db: Session, admin, reservation_id: int, form: schemas.ConfirmReturnForm) -> dict:
    now = utcnow()
    begin_write(db)
    if approval_repo.reservation_party(db, reservation_id) is None:
        raise ApiError(404, "预约不存在", _reason(ReasonCode.RESERVATION_NOT_FOUND))
    party = approval_repo.lock_reservation_party(db, reservation_id)
    reservation = party.reservation
    received_at = form.received_at.astimezone(UTC) if form.received_at is not None else now
    if received_at > now + timedelta(seconds=60) or (
            reservation.checked_in_at is not None and received_at < reservation.checked_in_at):
        raise ApiError(400, "received_at 须不早于签到时间且不晚于当前时间 60 秒",
                       _reason(ReasonCode.INVALID_RECEIVED_AT))
    custody = db.scalar(select(EquipmentCustody).where(EquipmentCustody.reservation_id == reservation_id))
    if custody is None:
        if reservation.returned_at is not None:
            return {"reservation": _view(db, party, now), "replayed": True}
        raise ApiError(409, "该预约没有待确认的实物持有记录", _reason(ReasonCode.NO_CUSTODY))
    # DML 立即执行，确保同事务内的后续查询所见即终态（autoflush 已关闭）。
    db.execute(delete(EquipmentCustody).where(EquipmentCustody.reservation_id == reservation_id))
    reservation.returned_at = received_at
    reservation.returned_by = admin.id
    reservation.return_note = form.condition_note
    if reservation.status == ReservationStatus.IN_USE.value:
        reservation.status = ReservationStatus.COMPLETED.value
        reservation_repo.delete_slots(db, reservation_id)
    # violated 保持原状：违约记录继续保留，仅释放 custody 恢复设备接单。
    payload = notification_payload(reservation, party.equipment, party.lab)
    payload["received_at"] = iso_utc(received_at)
    db.add(NotificationEvent(event_key=f"custody_released:{reservation_id}",
                             event_type=NotificationEventType.CUSTODY_RELEASED.value,
                             reservation_id=reservation_id, payload=payload, available_at=now))
    user_repo.record_operation(db, "custody_confirm_return", "success", int(now.timestamp()),
                               actor_id=admin.id, target_user_id=reservation.user_id,
                               target_type="reservation", target_id=str(reservation_id),
                               detail=form.condition_note)
    view = _view(db, party, now, custody=None)
    db.commit()
    return {"reservation": view, "replayed": False}


CUSTODY_HOLD_FILTERS: dict[str, list[str] | None] = {
    "suspended": [CustodyHoldReason.OVERDUE.value, CustodyHoldReason.ADMIN_PENDING.value],
    "overdue": [CustodyHoldReason.OVERDUE.value],
    "admin_pending": [CustodyHoldReason.ADMIN_PENDING.value],
    "in_use": [CustodyHoldReason.IN_USE.value],
    "all": None,
}


def custodies_page(db: Session, *, hold_reason: str, page: int, page_size: int) -> schemas.CustodyListResponse:
    counts = approval_repo.custody_counts(db)
    reasons = CUSTODY_HOLD_FILTERS[hold_reason]
    total = sum(counts[reason] for reason in reasons) if reasons else sum(counts.values())
    now = utcnow()
    items = []
    for custody, reservation, equipment, lab, holder in approval_repo.custody_page(db, reasons, page, page_size):
        overdue_minutes = 0
        if custody.hold_reason == CustodyHoldReason.OVERDUE.value:
            deadline = reservation.end_at + timedelta(seconds=rules.LATE_RETURN_GRACE_SECONDS)
            overdue_minutes = max(0, int((now - deadline).total_seconds() // 60))
        item_tz = zone(lab.time_zone)
        items.append(schemas.CustodyItem(
            equipment_id=equipment.id, equipment=_equipment_ref(equipment, lab),
            reservation_id=reservation.id, reservation_no=reservation.reservation_no,
            holder=_applicant(holder), hold_reason=custody.hold_reason,
            held_at=iso_utc(custody.held_at),
            held_at_local=to_local(custody.held_at, item_tz).strftime("%Y-%m-%d %H:%M"),
            end_at=iso_utc(reservation.end_at),
            end_at_local=to_local(reservation.end_at, item_tz).strftime("%Y-%m-%d %H:%M"),
            overdue_minutes=overdue_minutes,
        ))
    return schemas.CustodyListResponse(
        items=items, total=total, page=page, page_size=page_size,
        counts=schemas.CustodyCounts(**counts),
    )


def violations_page(db: Session, *, user_no: str | None, status: str | None, violation_type: str | None,
                    from_day: date | None, to_day: date | None,
                    page: int, page_size: int) -> schemas.ViolationListResponse:
    tz = zone(rules.APP_TIME_ZONE)
    filters = []
    if user_no:
        filters.append(User.user_no == user_no)
    if status:
        filters.append(Violation.status == status)
    if violation_type:
        filters.append(Violation.violation_type == violation_type)
    if from_day is not None:
        filters.append(Violation.occurred_at >= local_start_of_day(from_day, tz))
    if to_day is not None:
        filters.append(Violation.occurred_at < local_start_of_day(to_day + timedelta(days=1), tz))
    total = approval_repo.violation_total(db, filters)
    items = []
    for violation, reservation, applicant, equipment, lab, resolver in approval_repo.violation_page(
            db, filters, page, page_size):
        item_tz = zone(lab.time_zone)
        items.append(schemas.ViolationItem(
            id=violation.id, reservation_id=reservation.id,
            reservation_no=reservation.reservation_no,
            applicant=_applicant(applicant), equipment=_equipment_ref(equipment, lab),
            violation_type=violation.violation_type, status=violation.status,
            occurred_at=iso_utc(violation.occurred_at),
            occurred_at_local=to_local(violation.occurred_at, item_tz).strftime("%Y-%m-%d %H:%M"),
            resolved_at=iso_utc(violation.resolved_at) if violation.resolved_at else None,
            resolved_at_local=to_local(violation.resolved_at, item_tz).strftime("%Y-%m-%d %H:%M")
            if violation.resolved_at else None,
            resolved_by=violation.resolved_by,
            resolver_name=resolver.name if resolver is not None else None,
            resolution_note=violation.resolution_note,
        ))
    return schemas.ViolationListResponse(items=items, total=total, page=page, page_size=page_size)


def relieve_violation(db: Session, admin, violation_id: int, form: schemas.RelieveForm) -> dict:
    try:
        return _relieve(db, admin, violation_id, form)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def _relieve(db: Session, admin, violation_id: int, form: schemas.RelieveForm) -> dict:
    now = utcnow()
    begin_write(db)
    violation = approval_repo.violation_by_id(db, violation_id)
    if violation is None:
        raise ApiError(404, "违约记录不存在", _reason(ReasonCode.VIOLATION_NOT_FOUND))
    party = approval_repo.lock_reservation_party(db, violation.reservation_id)
    violation = approval_repo.lock_violation(db, violation_id)
    user = party.user
    if violation.status == ViolationStatus.RESOLVED.value:
        # 重放展示实际解除人（可能是此前操作的另一位管理员）。
        resolver = db.get(User, violation.resolved_by) if violation.resolved_by else admin
        return {"violation": _violation_item(party, violation, resolver), "replayed": True}
    violation.status = ViolationStatus.RESOLVED.value
    violation.resolved_at = now
    violation.resolved_by = admin.id
    violation.resolution_note = form.reason
    # 仅在冻结实际生效中（未到期）才清除并通知；已自然到期的冻结无需解除动作。
    if user.frozen_until is not None and user.frozen_until > int(now.timestamp()):
        user.frozen_until = None
        db.add(NotificationEvent(
            event_key=f"account_unfrozen:{violation.id}",
            event_type=NotificationEventType.ACCOUNT_UNFROZEN.value,
            reservation_id=party.reservation.id,
            payload={"user_id": user.id, "violation_id": violation.id}, available_at=now,
        ))
    # violation_count 不回退：解除冻结只清除冻结截止，不删违约历史。
    user_repo.record_operation(db, "violation_relieve", "success", int(now.timestamp()),
                               actor_id=admin.id, target_user_id=user.id,
                               target_type="violation", target_id=str(violation_id),
                               detail=form.reason)
    view = _violation_item(party, violation, admin)
    db.commit()
    return {"violation": view, "replayed": False}


def _violation_item(party: approval_repo.ReservationParty, violation: Violation,
                    resolver) -> schemas.ViolationItem:
    tz = zone(party.lab.time_zone)
    return schemas.ViolationItem(
        id=violation.id, reservation_id=party.reservation.id,
        reservation_no=party.reservation.reservation_no,
        applicant=_applicant(party.user), equipment=_equipment_ref(party.equipment, party.lab),
        violation_type=violation.violation_type, status=violation.status,
        occurred_at=iso_utc(violation.occurred_at),
        occurred_at_local=to_local(violation.occurred_at, tz).strftime("%Y-%m-%d %H:%M"),
        resolved_at=iso_utc(violation.resolved_at) if violation.resolved_at else None,
        resolved_at_local=to_local(violation.resolved_at, tz).strftime("%Y-%m-%d %H:%M")
        if violation.resolved_at else None,
        resolved_by=violation.resolved_by,
        resolver_name=resolver.name if resolver is not None else None,
        resolution_note=violation.resolution_note,
    )
