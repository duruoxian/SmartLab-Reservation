"""M02 业务规则：可见性、display_status 推导与 14 天 30 分钟时段日历。"""

from collections import defaultdict
from datetime import date, datetime, timedelta
import re

from sqlalchemy.orm import Session

from app.core.exceptions import ApiError
from app.core.pagination import Page
from app.core.timeutil import UTC, as_utc, local_date, local_start_of_day, to_local, utcnow, zone
from app.models import resource_schemas as schemas
from app.models.enums import SUSPENDING_HOLD_REASONS, DisplayStatus, EquipmentStatus, ReasonCode, SlotState
from app.models.reservation import EquipmentCustody
from app.models.resource import Equipment, Lab
from app.repos import resource_repo as repo

SLOT_MINUTES = 30
MAX_BOOKING_DAYS = 14
EquipmentPage = Page[schemas.EquipmentSummary]


def _hm(value) -> str:
    return value.strftime("%H:%M")


def list_labs(db: Session, *, admin: bool) -> schemas.LabsResponse:
    items = [
        schemas.LabSummary(id=lab.id, lab_code=lab.lab_code, lab_name=lab.lab_name, location=lab.location,
                           time_zone=lab.time_zone, is_active=lab.is_active, equipment_count=count)
        for lab, count in repo.list_labs(db, admin=admin)
    ]
    categories = [schemas.CategoryItem(code=item.code, name=item.name) for item in repo.category_items(db)]
    return schemas.LabsResponse(items=items, categories=categories)


def display_status(
    equipment: Equipment, custody: EquipmentCustody | None, reserved_now: bool,
    *, lab_active: bool = True,
) -> tuple[str, bool, str | None]:
    """推导顺序：归档/停用实验室 → maintenance → disabled → 实物持有(in_use) → 当前槽占用(reserved) → idle。

    返回 (display_status, reservable, suspend_reason)。
    """
    if equipment.archived_at is not None:
        return DisplayStatus.DISABLED.value, False, "archived"
    if not lab_active:
        return DisplayStatus.DISABLED.value, False, "lab_inactive"
    if equipment.status == EquipmentStatus.MAINTENANCE.value:
        return DisplayStatus.MAINTENANCE.value, False, None
    if equipment.status == EquipmentStatus.DISABLED.value:
        return DisplayStatus.DISABLED.value, False, None
    if custody is not None:
        if custody.hold_reason in SUSPENDING_HOLD_REASONS:
            return DisplayStatus.IN_USE.value, False, custody.hold_reason
        return DisplayStatus.IN_USE.value, True, None
    if reserved_now:
        return DisplayStatus.RESERVED.value, True, None
    return DisplayStatus.IDLE.value, True, None


def current_slot_start(now: datetime) -> datetime:
    """UTC 下取整到当前 30 分钟槽的起点。"""
    current = as_utc(now)
    return current.replace(minute=current.minute - current.minute % SLOT_MINUTES, second=0, microsecond=0)


def unavailable_cause(equipment: Equipment, lab: Lab) -> str | None:
    """设备当前不可审批/不可交接的原因码（归档、实验室停用、维护、停用）；可用时返回 None。"""
    if equipment.archived_at is not None:
        return "archived"
    if not lab.is_active:
        return "lab_inactive"
    if equipment.status != EquipmentStatus.ACTIVE.value:
        return equipment.status
    return None


def open_local_slot_starts(day: date, hours, tz) -> list[datetime]:
    """某实验室日的全部 30 分钟槽起点（本地开放时段 → aware UTC），M02 与 M03 共用。"""
    starts: list[datetime] = []
    for hour in hours:
        closes = datetime.combine(day, hour.closes_at, tzinfo=tz)
        slot = datetime.combine(day, hour.opens_at, tzinfo=tz)
        while slot + timedelta(minutes=SLOT_MINUTES) <= closes:
            starts.append(slot.astimezone(UTC))
            slot += timedelta(minutes=SLOT_MINUTES)
    return starts


def _summary(
    equipment: Equipment, lab: Lab, categories: dict[str, str],
    custody: EquipmentCustody | None, reserved_now: bool,
) -> schemas.EquipmentSummary:
    display, reservable, suspend_reason = display_status(
        equipment, custody, reserved_now, lab_active=bool(lab.is_active),
    )
    return schemas.EquipmentSummary(
        id=equipment.id, equipment_code=equipment.equipment_code, equipment_name=equipment.equipment_name,
        model=equipment.model, category_code=equipment.category_code,
        category_name=categories.get(equipment.category_code, equipment.category_code),
        lab=schemas.LabRef(id=lab.id, lab_name=lab.lab_name),
        display_status=display, reservable=reservable, suspend_reason=suspend_reason,
    )


def list_equipment(
    db: Session, *, admin: bool, lab_id: int | None, category: str | None, keyword: str | None,
    status: str | None, include_archived: bool, page: int, page_size: int,
) -> EquipmentPage:
    keyword = (keyword or "").strip() or None
    status = status if admin else None
    include_archived = include_archived if admin else False
    rows, total = repo.list_equipment(
        db, admin=admin, lab_id=lab_id, category=category, keyword=keyword, status=status,
        include_archived=include_archived, page=page, page_size=page_size,
    )
    categories = {item.code: item.name for item in repo.category_items(db)}
    ids = [equipment.id for equipment, _ in rows]
    custodies = repo.custodies(db, ids)
    reserved = repo.reserved_equipment_ids(db, ids, current_slot_start(utcnow()))
    items = [
        _summary(equipment, lab, categories, custodies.get(equipment.id), equipment.id in reserved)
        for equipment, lab in rows
    ]
    return EquipmentPage(items=items, total=total, page=page, page_size=page_size)


def get_equipment(db: Session, equipment_id: int, *, admin: bool) -> schemas.EquipmentDetail:
    row = repo.get_equipment(db, equipment_id, admin=admin)
    if row is None:
        raise ApiError(404, "设备不存在或已停用", {"reason": ReasonCode.EQUIPMENT_NOT_FOUND.value})
    equipment, lab = row
    categories = {item.code: item.name for item in repo.category_items(db)}
    custody = repo.custodies(db, [equipment.id]).get(equipment.id)
    reserved = equipment.id in repo.reserved_equipment_ids(db, [equipment.id], current_slot_start(utcnow()))
    summary = _summary(equipment, lab, categories, custody, reserved)
    return schemas.EquipmentDetail(
        **summary.model_dump(),
        specifications=equipment.specifications, usage_note=equipment.usage_note,
        safety_note=equipment.safety_note, status=equipment.status,
        open_hours=[
            schemas.OpenHour(weekday=hour.weekday, opens_at=_hm(hour.opens_at), closes_at=_hm(hour.closes_at))
            for hour in repo.list_open_hours(db, lab.id)
        ],
    )


def _slot_state(
    slot_start_utc: datetime, day: date, now: datetime, window_start: date, window_end: date,
    suspended: bool, occupied: set[datetime],
) -> str:
    if slot_start_utc <= now:
        return SlotState.PAST.value
    if day < window_start or day > window_end:
        return SlotState.OUT_OF_WINDOW.value
    if suspended:
        return SlotState.SUSPENDED.value
    if slot_start_utc in occupied:
        return SlotState.OCCUPIED.value
    return SlotState.AVAILABLE.value


def equipment_slots(
    db: Session, equipment_id: int, *, admin: bool, from_date: str | None, days: int,
) -> schemas.SlotsResponse:
    if not 1 <= days <= MAX_BOOKING_DAYS:
        raise ApiError(400, f"days 取值范围为 1～{MAX_BOOKING_DAYS}", {"reason": ReasonCode.DAYS_OUT_OF_RANGE.value})
    start = None
    if from_date is not None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", from_date):
            raise ApiError(400, "from_date 须为 YYYY-MM-DD 格式", {"reason": ReasonCode.INVALID_FROM_DATE.value})
        try:
            start = date.fromisoformat(from_date)
        except ValueError as error:
            raise ApiError(400, "from_date 须为 YYYY-MM-DD 格式", {"reason": ReasonCode.INVALID_FROM_DATE.value}) from error
    row = repo.get_equipment(db, equipment_id, admin=admin)
    if row is None:
        raise ApiError(404, "设备不存在或已停用", {"reason": ReasonCode.EQUIPMENT_NOT_FOUND.value})
    equipment, lab = row
    tz = zone(lab.time_zone)
    now = utcnow()
    today = local_date(now, tz)
    window_start = today + timedelta(days=1)
    window_end = today + timedelta(days=MAX_BOOKING_DAYS)
    min_from = today - timedelta(days=365)
    max_from = today + timedelta(days=365)
    if start is not None and not (min_from <= start <= max_from):
        raise ApiError(
            400,
            f"from_date 须在 {min_from.isoformat()} 至 {max_from.isoformat()} 之间",
            {"reason": ReasonCode.INVALID_FROM_DATE.value},
        )
    start = start or window_start
    custody = repo.custodies(db, [equipment.id]).get(equipment.id)
    suspended = (
        equipment.archived_at is not None
        or not lab.is_active
        or equipment.status in (EquipmentStatus.MAINTENANCE.value, EquipmentStatus.DISABLED.value)
        or (custody is not None and custody.hold_reason in SUSPENDING_HOLD_REASONS)
    )
    hours_by_weekday: dict[int, list] = defaultdict(list)
    for hour in repo.list_open_hours(db, lab.id):
        hours_by_weekday[hour.weekday].append(hour)
    occupied = repo.occupied_slot_starts(
        db, equipment.id, local_start_of_day(start, tz), local_start_of_day(start + timedelta(days=days), tz),
    )
    from app.repos import teaching_repo
    from app.models.teaching import TeachingSession

    teaching_sessions = teaching_repo.overlapping_sessions(
        db, lab.id, equipment.category_code, local_start_of_day(start, tz),
        local_start_of_day(start + timedelta(days=days), tz))
    loan = teaching_repo.open_loans(db, [equipment.id]).get(equipment.id)
    loan_end = db.get(TeachingSession, loan.session_id).end_at if loan else None
    days_out = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        hours = hours_by_weekday.get(day.isoweekday(), [])
        slots = []
        for slot_utc in open_local_slot_starts(day, hours, tz):
            slot = to_local(slot_utc, tz)
            end_utc = slot_utc + timedelta(minutes=SLOT_MINUTES)
            state = _slot_state(slot_utc, day, now, window_start, window_end, suspended, occupied)
            if state not in {SlotState.PAST.value, SlotState.OUT_OF_WINDOW.value}:
                if any(row.start_at < end_utc and row.end_at > slot_utc for row in teaching_sessions):
                    state = "teaching"
                elif loan and teaching_repo.custody_blocks(loan, slot_utc, end_utc, loan_end, now):
                    state = SlotState.SUSPENDED.value
            slots.append(schemas.Slot(
                start=_hm(slot), end=_hm(slot + timedelta(minutes=SLOT_MINUTES)),
                state=state,
            ))
        days_out.append(schemas.Day(date=day.isoformat(), weekday=day.isoweekday(), open=bool(hours), slots=slots))
    return schemas.SlotsResponse(
        time_zone=lab.time_zone,
        booking_window={"from": window_start.isoformat(), "to": window_end.isoformat()},
        days=days_out,
    )
