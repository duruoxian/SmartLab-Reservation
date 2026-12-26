"""M03 业务规则与事务并发控制：预约创建、本人列表、详情与自助取消。

全局加锁顺序固定为 t_user -> t_equipment -> t_reservation -> t_res_slot / t_equipment_custody
/ t_notification_event；MySQL 行锁 + READ COMMITTED 下按序加锁避免死锁，
SQLite 由 BEGIN IMMEDIATE 写事务串行化。唯一键冲突经 db_errors 精准映射回业务原因码。
"""

import secrets
from datetime import date, datetime, time as time_of_day, timedelta

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core import rules
from app.core.database import begin_write
from app.core.db_errors import is_lock_timeout, unique_constraint_name
from app.core.exceptions import ApiError, unauthorized
from app.core.logging import get_logger
from app.core.security import account_disabled, is_frozen
from app.core.timeutil import UTC, iso_utc, local_date, to_local, utcnow, zone
from app.models import reservation_schemas as schemas
from app.models.approval import ApprovalLog, Violation
from app.models.entities import User
from app.models.enums import (
    SELF_CANCELLABLE_STATUSES,
    AccountStatus,
    EquipmentStatus,
    NotificationEventType,
    ReasonCode,
    ReservationStatus,
    SUSPENDING_HOLD_REASONS,
)
from app.models.notification import NotificationEvent
from app.models.reservation import EquipmentCustody, Reservation, ResSlot
from app.repos import approval_repo
from app.repos import reservation_repo as repo
from app.repos import resource_repo, user_repo
from app.services.resource_service import MAX_BOOKING_DAYS, SLOT_MINUTES, open_local_slot_starts

MAX_ACTIVE_RESERVATIONS = 3
MIN_DURATION_MINUTES = 30
MAX_DURATION_MINUTES = 480
CANCEL_WINDOW_SECONDS = 2 * 3600
NO_RETRY_LIMIT = 3
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
BUSY_MESSAGE = "当前预约请求繁忙，请稍后重试"

logger = get_logger(__name__)


def _reason(code: ReasonCode, **extra) -> dict:
    data = {"reason": code.value}
    data.update(extra)
    return data


def _crockford10() -> str:
    value = secrets.randbits(50)
    chars = []
    for _ in range(10):
        chars.append(_CROCKFORD[value & 0b11111])
        value >>= 5
    return "".join(reversed(chars))


def _reservation_no(day: date) -> str:
    return f"R{day.strftime('%Y%m%d')}-{_crockford10()}"


def _slot_starts(start_at: datetime, end_at: datetime) -> list[datetime]:
    count = int((end_at - start_at).total_seconds() // (SLOT_MINUTES * 60))
    return [start_at + timedelta(minutes=SLOT_MINUTES * index) for index in range(count)]


def _parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ApiError(400, "date 不是有效的日历日期",
                       _reason(ReasonCode.INVALID_DATE)) from error


def _resolve_times(
    form: schemas.ReservationCreate, tz,
) -> tuple[date, datetime, datetime, datetime, datetime]:
    """本地 date/HH:MM → (本地日, 本地起止, aware UTC 起止)；业务校验由事务步骤执行。"""
    day = _parse_day(form.date)
    start_local = datetime.combine(day, time_of_day.fromisoformat(form.start_time))
    end_local = datetime.combine(day, time_of_day.fromisoformat(form.end_time))
    start_at = start_local.replace(tzinfo=tz).astimezone(UTC)
    end_at = end_local.replace(tzinfo=tz).astimezone(UTC)
    return day, start_local, end_local, start_at, end_at


def _validate_local_times(start_local: datetime, end_local: datetime,
                          start_at: datetime, end_at: datetime, tz) -> None:
    """DST 缺口/重叠回环一致性与 UTC 30 分钟网格校验。"""
    for local, value in ((start_local, start_at), (end_local, end_at)):
        if to_local(value, tz).replace(tzinfo=None) != local:
            raise ApiError(400, "所选时间在夏令时切换期间不存在或存在歧义，请调整时段",
                           _reason(ReasonCode.INVALID_LOCAL_TIME))
    for value in (start_at, end_at):
        if value.minute % SLOT_MINUTES or value.second or value.microsecond:
            raise ApiError(400, "实验室时区与 30 分钟预约网格无法对齐",
                           _reason(ReasonCode.UNSUPPORTED_TIME_ZONE))


def _validate_duration(start_at: datetime, end_at: datetime) -> None:
    duration = end_at - start_at
    if not timedelta(minutes=MIN_DURATION_MINUTES) <= duration <= timedelta(minutes=MAX_DURATION_MINUTES):
        raise ApiError(400, "结束时间须晚于开始时间，时长为 30 分钟～8 小时",
                       _reason(ReasonCode.INVALID_TIME_RANGE))


def _validate_window(day: date, tz, now: datetime) -> None:
    today = local_date(now, tz)
    if not today + timedelta(days=1) <= day <= today + timedelta(days=MAX_BOOKING_DAYS):
        raise ApiError(400, f"预约日期须为明天起 {MAX_BOOKING_DAYS} 天内",
                       _reason(ReasonCode.OUTSIDE_BOOKING_WINDOW))


def notification_payload(reservation: Reservation, equipment, lab) -> dict:
    return {
        "reservation_no": reservation.reservation_no,
        "user_id": reservation.user_id,
        "equipment_id": equipment.id,
        "equipment_name": equipment.equipment_name,
        "lab_id": lab.id,
        "lab_name": lab.lab_name,
        "time_zone": lab.time_zone,
        "start_at": iso_utc(reservation.start_at),
        "end_at": iso_utc(reservation.end_at),
    }


def _cancel_fields(reservation: Reservation, now: datetime, tz) -> tuple[bool, str | None, str | None, str | None]:
    """(cancellable, cancel_block_reason, cancel_deadline, cancel_deadline_local)。"""
    deadline = reservation.start_at - timedelta(seconds=CANCEL_WINDOW_SECONDS)
    deadline_utc = iso_utc(deadline)
    deadline_local = to_local(deadline, tz).strftime("%Y-%m-%d %H:%M")
    if reservation.status not in SELF_CANCELLABLE_STATUSES:
        return False, ReasonCode.STATUS_NOT_CANCELLABLE.value, None, None
    if reservation.start_at - now < timedelta(seconds=CANCEL_WINDOW_SECONDS):
        return False, ReasonCode.CANCEL_DEADLINE_PASSED.value, deadline_utc, deadline_local
    return True, None, deadline_utc, deadline_local


def _fmt_local(value: datetime, tz) -> str:
    return to_local(value, tz).strftime("%Y-%m-%d %H:%M")


def item_view(
    reservation: Reservation, equipment, lab, now: datetime, *,
    approval: ApprovalLog | None = None, violation: Violation | None = None,
    custody: EquipmentCustody | None = None,
) -> schemas.ReservationItem:
    """预约条目视图：取消、审批、签到/归还窗口与违约、实物持有字段一次成型（M03/M04 共用）。"""
    tz = zone(lab.time_zone)
    start_local = to_local(reservation.start_at, tz)
    end_local = to_local(reservation.end_at, tz)
    cancellable, block_reason, deadline, deadline_local = _cancel_fields(reservation, now, tz)
    checkin_opens = reservation.start_at - timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    checkin_deadline = reservation.start_at + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    return_deadline = reservation.end_at + timedelta(seconds=rules.LATE_RETURN_GRACE_SECONDS)
    return schemas.ReservationItem(
        id=reservation.id, reservation_no=reservation.reservation_no,
        equipment=schemas.EquipmentRef(
            id=equipment.id, equipment_code=equipment.equipment_code,
            equipment_name=equipment.equipment_name, model=equipment.model,
            lab=schemas.LabRef(id=lab.id, lab_name=lab.lab_name),
        ),
        time_zone=lab.time_zone, date=start_local.date().isoformat(),
        start_time=start_local.strftime("%H:%M"), end_time=end_local.strftime("%H:%M"),
        start_at=iso_utc(reservation.start_at), end_at=iso_utc(reservation.end_at),
        purpose=reservation.purpose, status=reservation.status,
        cancel_reason=reservation.cancel_reason, approval_opinion=approval.opinion if approval else None,
        created_at=iso_utc(reservation.created_at),
        created_at_local=to_local(reservation.created_at, tz).strftime("%Y-%m-%d %H:%M"),
        cancellable=cancellable, cancel_block_reason=block_reason, cancel_deadline=deadline,
        cancel_deadline_local=deadline_local,
        approval_decision=approval.decision if approval else None,
        decided_at=iso_utc(approval.decided_at) if approval else None,
        decided_at_local=_fmt_local(approval.decided_at, tz) if approval else None,
        can_check_in=(reservation.status == ReservationStatus.APPROVED.value
                      and checkin_opens <= now <= checkin_deadline),
        checkin_opens_at=iso_utc(checkin_opens), checkin_opens_at_local=_fmt_local(checkin_opens, tz),
        checkin_deadline=iso_utc(checkin_deadline), checkin_deadline_local=_fmt_local(checkin_deadline, tz),
        can_return=(reservation.status == ReservationStatus.IN_USE.value and now <= return_deadline),
        return_deadline=iso_utc(return_deadline), return_deadline_local=_fmt_local(return_deadline, tz),
        returned_at=iso_utc(reservation.returned_at) if reservation.returned_at else None,
        returned_at_local=_fmt_local(reservation.returned_at, tz) if reservation.returned_at else None,
        return_note=reservation.return_note,
        violation_type=violation.violation_type if violation else None,
        violation_status=violation.status if violation else None,
        custody_hold_reason=custody.hold_reason if custody else None,
    )


def detail_view(
    reservation: Reservation, equipment, lab, now: datetime, *,
    approval: ApprovalLog | None = None, violation: Violation | None = None,
    custody: EquipmentCustody | None = None,
) -> schemas.ReservationDetail:
    return schemas.ReservationDetail(
        **item_view(reservation, equipment, lab, now,
                    approval=approval, violation=violation, custody=custody).model_dump(),
        updated_at=iso_utc(reservation.updated_at),
        checked_in_at=iso_utc(reservation.checked_in_at) if reservation.checked_in_at else None,
    )


def _replay_payload(reservation: Reservation, equipment, lab, now: datetime,
                    *, approval: ApprovalLog | None = None, violation: Violation | None = None,
                    custody: EquipmentCustody | None = None) -> dict:
    return {"reservation": detail_view(reservation, equipment, lab, now, approval=approval,
                                       violation=violation, custody=custody), "replayed": True}


def _same_fingerprint(existing: Reservation, form: schemas.ReservationCreate,
                      start_at: datetime, end_at: datetime) -> bool:
    return (existing.equipment_id, existing.start_at, existing.end_at, existing.purpose) == (
        form.equipment_id, start_at, end_at, form.purpose)


def _replay_or_conflict(db: Session, user_id: int, form: schemas.ReservationCreate,
                        start_at: datetime, end_at: datetime, now: datetime) -> dict:
    """uq_res_user_request 冲突后的新事务复核：同指纹返还原记录，否则视为键冲突。"""
    existing = repo.find_request(db, user_id, form.request_key)
    if existing is not None and _same_fingerprint(existing, form, start_at, end_at):
        row = repo.equipment_with_lab(db, form.equipment_id)
        if row is not None:
            return _replay_payload(existing, row[0], row[1], now)
    raise ApiError(409, "request_key 已被其他预约内容占用，请更换后重试",
                   _reason(ReasonCode.REQUEST_KEY_CONFLICT))


def _equipment_not_found() -> ApiError:
    return ApiError(404, "设备不存在或当前不可预约", _reason(ReasonCode.EQUIPMENT_NOT_FOUND))


def _insert_reservation(db: Session, *, day: date, user: User,
                        form: schemas.ReservationCreate, equipment,
                        start_at: datetime, end_at: datetime) -> Reservation:
    """SAVEPOINT 内写入预约单：uq_res_no 随机撞号时最多重试 NO_RETRY_LIMIT 次。

    重试耗尽仍撞号时原样上抛 IntegrityError，由 create_reservation 统一映射为 409 reservation_busy。
    """
    last_error: IntegrityError | None = None
    for _attempt in range(NO_RETRY_LIMIT):
        try:
            with db.begin_nested():
                reservation = Reservation(
                    reservation_no=_reservation_no(day), user_id=user.id, equipment_id=equipment.id,
                    request_key=form.request_key, start_at=start_at, end_at=end_at, purpose=form.purpose,
                )
                db.add(reservation)
                db.flush()
            return reservation
        except IntegrityError as error:
            if unique_constraint_name(error) != "uq_res_no":
                raise
            last_error = error
    assert last_error is not None
    raise last_error


def cancel_without_penalty(db, reservation, equipment, lab, actor_id, reason, now):
    """Administrative cancellation inside the caller's transaction."""
    repo.delete_slots(db, reservation.id)
    reservation.status = ReservationStatus.CANCELLED.value
    reservation.cancel_reason = reason
    db.add(NotificationEvent(
        event_key=f"reservation_cancelled:{reservation.id}",
        event_type=NotificationEventType.RESERVATION_CANCELLED.value,
        reservation_id=reservation.id,
        payload={**notification_payload(reservation, equipment, lab), "cancel_reason": reason},
        available_at=now,
    ))
    user_repo.record_operation(db, "reservation_admin_cancel", "success", int(now.timestamp()),
                               actor_id=actor_id, target_type="reservation",
                               target_id=str(reservation.id), detail=reason)


def _create(db: Session, user: User, form: schemas.ReservationCreate) -> dict:
    now = utcnow()
    begin_write(db)

    # 1. 锁定并检查申请人账号状态。
    locked = repo.lock_user(db, user.id)
    if locked is None:
        raise unauthorized("登录已失效，请重新登录")
    if locked.status != AccountStatus.ENABLED:
        raise account_disabled()

    # 2. 解析目标设备的实验室时区并换算本地时间（供幂等指纹比对）。
    tz_name = repo.lab_time_zone(db, form.equipment_id)
    if tz_name is None:
        raise _equipment_not_found()
    tz = zone(tz_name)
    day, start_local, end_local, start_at, end_at = _resolve_times(form, tz)

    # 3. (user_id, request_key) 幂等：同指纹重放，异指纹冲突。
    existing = repo.find_request(db, user.id, form.request_key)
    if existing is not None:
        if _same_fingerprint(existing, form, start_at, end_at):
            row = repo.equipment_with_lab(db, form.equipment_id)
            if row is not None:
                return _replay_payload(existing, row[0], row[1], now)
        raise ApiError(409, "request_key 已被其他预约内容占用，请更换后重试",
                       _reason(ReasonCode.REQUEST_KEY_CONFLICT))

    # 4. 冻结检查。
    if is_frozen(locked, int(now.timestamp())):
        raise ApiError(403, "账号预约功能已被冻结",
                       _reason(ReasonCode.ACCOUNT_FROZEN, frozen_until=locked.frozen_until))

    # 5. 锁定设备并按可见性检查（归档/停用实验室/停用设备统一 404）。
    row = repo.equipment_with_lab(db, form.equipment_id, lock=True)
    if row is None:
        raise _equipment_not_found()
    equipment, lab = row
    if (equipment.archived_at is not None or not lab.is_active
            or equipment.status == EquipmentStatus.DISABLED.value):
        raise _equipment_not_found()

    # 6. 设备接单状态与实物持有暂停检查。
    if equipment.status != EquipmentStatus.ACTIVE.value:
        raise ApiError(409, "设备当前不可预约",
                       _reason(ReasonCode.EQUIPMENT_UNAVAILABLE, cause=equipment.status))
    custody = resource_repo.custodies(db, [equipment.id]).get(equipment.id)
    if custody is not None and custody.hold_reason in SUSPENDING_HOLD_REASONS:
        raise ApiError(409, "设备暂停接收新预约",
                       _reason(ReasonCode.EQUIPMENT_SUSPENDED, hold_reason=custody.hold_reason))

    # 7. 日期窗口、本地时间有效性与开放时段校验。
    _validate_window(day, tz, now)
    _validate_local_times(start_local, end_local, start_at, end_at, tz)
    _validate_duration(start_at, end_at)
    slots = _slot_starts(start_at, end_at)
    allowed = set(open_local_slot_starts(day, resource_repo.list_open_hours(db, lab.id), tz))
    if any(slot not in allowed for slot in slots):
        raise ApiError(400, "所选时段不在实验室开放时间内",
                       _reason(ReasonCode.OUTSIDE_OPEN_HOURS))

    from app.repos import teaching_repo
    from app.models.teaching import TeachingSession

    if teaching_repo.overlapping_sessions(db, lab.id, equipment.category_code, start_at, end_at):
        raise ApiError(409, "所选时段与教学课次重叠，同类设备暂停个人预约",
                       {"reason": "teaching_restricted"})
    loan = teaching_repo.open_loans(db, [equipment.id]).get(equipment.id)
    if loan and teaching_repo.custody_blocks(
            loan, start_at, end_at, db.get(TeachingSession, loan.session_id).end_at, now):
        raise ApiError(409, "设备仍在教学领用中", {"reason": "teaching_custody"})

    # 8. 个人有效预约上限。
    active = repo.active_count(db, user.id, now)
    if active >= MAX_ACTIVE_RESERVATIONS:
        raise ApiError(409, f"您已有 {MAX_ACTIVE_RESERVATIONS} 条有效预约，暂无法再申请",
                       _reason(ReasonCode.ACTIVE_LIMIT_EXCEEDED, limit=MAX_ACTIVE_RESERVATIONS, active=active))

    # 9. 槽位预检：优先本人冲突，其次设备冲突。
    user_conflicts = repo.user_slot_conflicts(db, user.id, slots)
    if user_conflicts:
        raise ApiError(409, "您在所选时段已有预约",
                       _reason(ReasonCode.USER_SLOT_CONFLICT,
                               conflict_slots=[iso_utc(slot) for slot in sorted(user_conflicts)]))
    equipment_conflicts = repo.equipment_slot_conflicts(db, equipment.id, slots)
    if equipment_conflicts:
        raise ApiError(409, "该设备所选时段已被预约",
                       _reason(ReasonCode.EQUIPMENT_SLOT_CONFLICT,
                               conflict_slots=[iso_utc(slot) for slot in sorted(equipment_conflicts)]))

    # 10. 写预约单（撞号重试）+ 槽位 + 通知事件 + 审计，整笔提交。
    reservation = _insert_reservation(db, day=day, user=user, form=form,
                                      equipment=equipment, start_at=start_at, end_at=end_at)
    for slot in slots:
        db.add(ResSlot(reservation_id=reservation.id, slot_start=slot,
                       equipment_id=equipment.id, user_id=user.id))
    db.add(NotificationEvent(
        event_key=f"reservation_created:{reservation.id}",
        event_type=NotificationEventType.RESERVATION_CREATED.value,
        reservation_id=reservation.id, payload=notification_payload(reservation, equipment, lab),
        available_at=now,
    ))
    user_repo.record_operation(
        db, "reservation_create", "success", int(now.timestamp()), actor_id=user.id,
        target_type="reservation", target_id=str(reservation.id),
        detail=f"{equipment.equipment_code} {day.isoformat()} {form.start_time}-{form.end_time}",
    )
    db.commit()
    return {"reservation": detail_view(reservation, equipment, lab, now), "replayed": False}


def create_reservation(db: Session, user: User, form: schemas.ReservationCreate) -> dict:
    try:
        return _create(db, user, form)
    except IntegrityError as error:
        db.rollback()
        name = unique_constraint_name(error)
        if name == "uq_slot_equipment_time":
            raise ApiError(409, "该设备所选时段刚被他人预约",
                           _reason(ReasonCode.EQUIPMENT_SLOT_CONFLICT)) from error
        if name == "uq_slot_user_time":
            raise ApiError(409, "您在所选时段已有预约",
                           _reason(ReasonCode.USER_SLOT_CONFLICT)) from error
        if name == "uq_res_no":
            # 预约编号连续 NO_RETRY_LIMIT 次随机撞号：按繁忙处理，由客户端稍后重试。
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        if name == "uq_res_user_request":
            tz_name = repo.lab_time_zone(db, form.equipment_id)
            if tz_name is None:
                raise _equipment_not_found() from error
            _, _, _, start_at, end_at = _resolve_times(form, zone(tz_name))
            return _replay_or_conflict(db, user.id, form, start_at, end_at, utcnow())
        # 未知约束不属于业务冲突：记录日志后原样上抛，由 RequestIdMiddleware 返回 500。
        logger.exception("Unexpected integrity error (constraint=%r) on reservation create", name)
        raise
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise


def my_reservations(db: Session, user: User, *, status: str | None, page: int, page_size: int) -> schemas.MyReservationsResponse:
    now = utcnow()
    counts = repo.status_counts(db, user.id)
    status_counts = {"all": sum(counts.values())}
    for state in ReservationStatus:
        status_counts[state.value] = counts.get(state.value, 0)
    total = status_counts["all"] if status is None else counts.get(status, 0)
    rows = repo.my_page(db, user.id, status, page, page_size)
    return schemas.MyReservationsResponse(
        items=[item_view(reservation, equipment, lab, now, approval=approval,
                         violation=violation, custody=custody)
               for reservation, equipment, lab, approval, violation, custody in rows],
        total=total, page=page, page_size=page_size, status_counts=status_counts,
    )


def reservation_detail(db: Session, user: User, reservation_id: int) -> schemas.ReservationDetail:
    row = repo.owned_detail_row(db, reservation_id, user.id)
    if row is None:
        raise ApiError(404, "预约不存在", _reason(ReasonCode.RESERVATION_NOT_FOUND))
    reservation, equipment, lab, approval, violation, custody = row
    return detail_view(reservation, equipment, lab, utcnow(),
                       approval=approval, violation=violation, custody=custody)


def _cancel(db: Session, user: User, reservation_id: int, form: schemas.ReservationCancel | None) -> dict:
    now = utcnow()
    begin_write(db)
    # 先无锁定位本人预约，再按全局锁序 t_user -> t_equipment -> t_reservation 加锁（D-12）。
    if repo.get_owned(db, reservation_id, user.id) is None:
        raise ApiError(404, "预约不存在", _reason(ReasonCode.RESERVATION_NOT_FOUND))
    party = approval_repo.lock_reservation_party(db, reservation_id)
    reservation, equipment, lab = party.reservation, party.equipment, party.lab
    if reservation.status == ReservationStatus.CANCELLED.value:
        return _replay_payload(reservation, equipment, lab, now)
    if reservation.status not in SELF_CANCELLABLE_STATUSES:
        raise ApiError(409, "预约当前状态不可取消",
                       _reason(ReasonCode.STATUS_NOT_CANCELLABLE, status=reservation.status))
    if reservation.start_at - now < timedelta(seconds=CANCEL_WINDOW_SECONDS):
        raise ApiError(409, "距开始不足 2 小时，无法自助取消",
                       _reason(ReasonCode.CANCEL_DEADLINE_PASSED,
                               cancel_deadline=iso_utc(reservation.start_at - timedelta(seconds=CANCEL_WINDOW_SECONDS))))
    repo.delete_slots(db, reservation.id)
    reservation.status = ReservationStatus.CANCELLED.value
    reservation.cancel_reason = ((form.reason or "").strip() or None) if form is not None else None
    db.add(NotificationEvent(
        event_key=f"reservation_cancelled:{reservation.id}",
        event_type=NotificationEventType.RESERVATION_CANCELLED.value,
        reservation_id=reservation.id,
        payload=notification_payload(reservation, equipment, lab), available_at=now,
    ))
    user_repo.record_operation(db, "reservation_cancel", "success", int(now.timestamp()),
                               actor_id=user.id, target_type="reservation", target_id=str(reservation.id))
    db.commit()
    return {"reservation": detail_view(reservation, equipment, lab, now), "replayed": False}


def cancel_reservation(db: Session, user: User, reservation_id: int,
                       form: schemas.ReservationCancel | None) -> dict:
    try:
        return _cancel(db, user, reservation_id, form)
    except OperationalError as error:
        db.rollback()
        if is_lock_timeout(error):
            raise ApiError(409, BUSY_MESSAGE, _reason(ReasonCode.RESERVATION_BUSY)) from error
        raise
