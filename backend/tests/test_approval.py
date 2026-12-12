"""M04 审批与签到归还接口测试：教师优先工作台、审批裁定与幂等、签到/归还窗口与惰性结算、
确认归还恢复设备接单、no_show 免责系统取消、签到与扫描竞态、违约累计冻结与解除、权限与 SQL 计数。"""

import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import event, func, select, update
from sqlalchemy.engine import Engine

from app.core import rules
from app.core.database import SessionLocal, begin_write
from app.core.timeutil import UTC, local_date, utcnow
from app.models.approval import ApprovalLog, Violation
from app.models.entities import OperationLog, User
from app.models.enums import AccountStatus, CustodyHoldReason, EquipmentStatus, ViolationStatus
from app.models.notification import NotificationEvent
from app.models.reservation import EquipmentCustody, Reservation, ResSlot
from app.models.resource import Equipment
from app.repos import approval_repo
from app.services import usage_service, violation_service
from tests.factories import (auth_headers, make_custody, make_equipment, make_lab, make_open_week,
                             make_reservation, make_slot, make_user)

SH = ZoneInfo("Asia/Shanghai")

_sql_counter = {"count": 0, "active": False}


@event.listens_for(Engine, "before_cursor_execute")
def _track_sql(_conn, _cursor, _statement, _parameters, _context, _executemany):
    if _sql_counter["active"]:
        _sql_counter["count"] += 1


@contextmanager
def _counting():
    _sql_counter.update(count=0, active=True)
    try:
        yield _sql_counter
    finally:
        _sql_counter["active"] = False


def _booking_day(offset: int = 0):
    return local_date(utcnow(), SH) + timedelta(days=1 + offset)


def to_local_sh(value):
    """aware UTC 时刻 → 上海本地时间（供日期过滤断言计算本地日界）。"""
    return value.astimezone(SH)


def _create_pending(client, headers, equipment_id, day=None, start="09:00", end="10:00") -> int:
    body = {
        "equipment_id": equipment_id,
        "date": (day or _booking_day()).isoformat() if not isinstance(day, str) else day,
        "start_time": start,
        "end_time": end,
        "purpose": "课程实验",
        "request_key": "rk" + uuid4().hex[:20],
    }
    reply = client.post("/api/reservations", headers=headers, json=body)
    assert reply.status_code == 200, reply.text
    return reply.json()["data"]["reservation"]["id"]


def _setup(client):
    lab = make_lab()
    make_open_week(lab)
    return lab, make_equipment(lab)


def _approve(client, admin_headers, reservation_id, decision="approve", comment=None):
    return client.put(f"/api/admin/reservations/{reservation_id}/approve",
                      headers=admin_headers, json={"decision": decision, "comment": comment})


def _confirm_return(client, admin_headers, reservation_id, note="外观完好", received_at=None):
    body = {"condition_note": note}
    if received_at is not None:
        body["received_at"] = received_at
    return client.put(f"/api/admin/reservations/{reservation_id}/confirm-return",
                      headers=admin_headers, json=body)


def _get(reservation_id: int) -> Reservation:
    with SessionLocal() as db:
        return db.get(Reservation, reservation_id)


def _violation_of(reservation_id: int) -> Violation | None:
    with SessionLocal() as db:
        return db.scalar(select(Violation).where(Violation.reservation_id == reservation_id))


def _settle_no_show(reservation_id: int, now=None):
    with SessionLocal() as db:
        return violation_service.settle_no_show(db, reservation_id, now)


def _settle_late_return(reservation_id: int, now=None):
    with SessionLocal() as db:
        return violation_service.settle_late_return(db, reservation_id, now)


def test_pending_list_orders_teacher_first_with_summary_and_flags(client):
    admin_headers = auth_headers(client, make_user("admin"))
    student_a, student_b = make_user(), make_user()
    teacher = make_user("teacher")
    lab = make_lab()
    make_open_week(lab)
    first, second, third = make_equipment(lab), make_equipment(lab), make_equipment(lab)
    id_a = _create_pending(client, auth_headers(client, student_a), first)
    id_b = _create_pending(client, auth_headers(client, student_b), second)
    id_t = _create_pending(client, auth_headers(client, teacher), third)

    # 已过可批时段的申请：expired 徽标且不可批准
    expired_id = make_reservation(first, make_user().id, utcnow() - timedelta(hours=2),
                                  utcnow() - timedelta(hours=1), status="pending")

    reply = client.get("/api/admin/reservations/pending", headers=admin_headers)
    assert reply.status_code == 200, reply.text
    data = reply.json()["data"]
    assert set(data) == {"items", "total", "page", "page_size", "summary"}
    assert data["total"] == 4 and data["page"] == 1 and data["page_size"] == 10
    assert data["summary"] == {"pending": 4, "teacher": 1, "expired": 1}
    ids = [item["id"] for item in data["items"]]
    assert ids == [id_t, id_a, id_b, expired_id], ids

    teacher_item = data["items"][0]
    assert teacher_item["teacher_priority"] is True
    assert teacher_item["applicant"]["role"] == "teacher"
    assert teacher_item["expired"] is False and teacher_item["approvable"] is True
    assert teacher_item["approve_block_reason"] is None
    assert teacher_item["pending_workdays"] == 0 and teacher_item["review_overdue"] is False
    assert set(teacher_item) == {
        "id", "reservation_no", "applicant", "equipment", "time_zone", "date", "start_time",
        "end_time", "start_at", "end_at", "purpose", "created_at", "created_at_local",
        "teacher_priority", "pending_workdays", "review_overdue", "expired", "approvable",
        "approve_block_reason",
    }
    expired_item = data["items"][3]
    assert expired_item["expired"] is True
    assert expired_item["approvable"] is False
    assert expired_item["approve_block_reason"] == "approval_window_passed"


def test_reject_requires_opinion_and_releases_slots(client):
    admin_headers = auth_headers(client, make_user("admin"))
    owner = make_user()
    lab, equipment = _setup(client)
    reservation_id = _create_pending(client, auth_headers(client, owner), equipment)

    missing = _approve(client, admin_headers, reservation_id, "reject", comment="   ")
    assert missing.status_code == 400
    assert missing.json()["data"] == {"reason": "opinion_required"}

    rejected = _approve(client, admin_headers, reservation_id, "reject", comment="时段与教学安排冲突")
    assert rejected.status_code == 200, rejected.text
    result = rejected.json()["data"]
    assert result["replayed"] is False
    item = result["reservation"]
    assert item["status"] == "rejected"
    assert item["approval_decision"] == "reject"
    assert item["approval_opinion"] == "时段与教学安排冲突"
    assert item["decided_at"].endswith("Z")

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ResSlot)
                         .where(ResSlot.reservation_id == reservation_id)) == 0
    # 时段释放后他人可再约同一时段
    other_headers = auth_headers(client, make_user())
    assert _create_pending(client, other_headers, equipment) > 0

    # 同决定幂等重放；异决定 409 status_changed
    replay = _approve(client, admin_headers, reservation_id, "reject", comment="补一次留痕")
    assert replay.status_code == 200 and replay.json()["data"]["replayed"] is True
    flip = _approve(client, admin_headers, reservation_id, "approve")
    assert flip.status_code == 409
    assert flip.json()["data"]["reason"] == "status_changed"


def test_approve_holds_slots_and_replays(client):
    admin_headers = auth_headers(client, make_user("admin"))
    owner = make_user()
    headers = auth_headers(client, owner)
    lab, equipment = _setup(client)
    reservation_id = _create_pending(client, headers, equipment)

    approved = _approve(client, admin_headers, reservation_id, "approve", comment="同意")
    assert approved.status_code == 200, approved.text
    result = approved.json()["data"]
    assert result["replayed"] is False
    item = result["reservation"]
    assert item["status"] == "approved" and item["approval_decision"] == "approve"
    assert item["approval_opinion"] == "同意"
    assert item["can_check_in"] is False  # 预约在明天，窗口未开放

    with SessionLocal() as db:
        # 批准保留计划槽位，等待签到
        assert db.scalar(select(func.count()).select_from(ResSlot)
                         .where(ResSlot.reservation_id == reservation_id)) == 2
        log = db.scalar(select(ApprovalLog).where(ApprovalLog.reservation_id == reservation_id))
        assert log is not None and log.decision == "approve"
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_approved:{reservation_id}"))
        assert event is not None and event.event_type == "reservation_approved"
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "reservation_approve", OperationLog.target_id == str(reservation_id)))
        assert audit is not None

    replay = _approve(client, admin_headers, reservation_id, "approve")
    assert replay.status_code == 200 and replay.json()["data"]["replayed"] is True


def test_admin_cannot_approve_own_reservation(client):
    admin = make_user("admin")
    admin_headers = auth_headers(client, admin)
    lab, equipment = _setup(client)
    reservation_id = _create_pending(client, admin_headers, equipment)
    reply = _approve(client, admin_headers, reservation_id, "approve")
    assert reply.status_code == 403
    assert reply.json()["data"] == {"reason": "self_approval_forbidden"}
    assert _get(reservation_id).status == "pending"


def test_concurrent_approve_only_one_decision_row(client):
    admin_headers = auth_headers(client, make_user("admin"))
    lab, equipment = _setup(client)
    reservation_id = _create_pending(client, auth_headers(client, make_user()), equipment)

    def hit(_index):
        return _approve(client, admin_headers, reservation_id, "approve")

    with ThreadPoolExecutor(max_workers=3) as pool:
        replies = list(pool.map(hit, range(3)))
    assert all(reply.status_code == 200 for reply in replies), [r.text for r in replies]
    replays = [reply.json()["data"]["replayed"] for reply in replies]
    assert replays.count(False) == 1 and replays.count(True) == 2

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ApprovalLog)) == 1
        assert db.scalar(select(func.count()).select_from(NotificationEvent).where(
            NotificationEvent.event_type == "reservation_approved")) == 1


def test_approval_window_passed_blocks_approve(client):
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    owner = make_user()
    now = utcnow().replace(microsecond=0)
    reservation_id = make_reservation(equipment, owner.id, now - timedelta(hours=2),
                                      now - timedelta(hours=1), status="pending")
    reply = _approve(client, admin_headers, reservation_id, "approve")
    assert reply.status_code == 409
    assert reply.json()["data"]["reason"] == "approval_window_passed"
    assert _get(reservation_id).status == "pending"


def test_non_admin_gets_403_with_permission_denied_audit(client):
    student_headers = auth_headers(client, make_user())
    reply = client.get("/api/admin/reservations/pending", headers=student_headers)
    assert reply.status_code == 403
    with SessionLocal() as db:
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "permission_denied").order_by(OperationLog.id.desc()))
        assert audit is not None and audit.result == "admin"
    assert client.put("/api/admin/reservations/1/approve",
                      headers=student_headers, json={"decision": "approve"}).status_code == 403


def test_pending_list_query_count_is_constant(client):
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab()
    make_open_week(lab)
    equipments = [make_equipment(lab) for _ in range(13)]

    single = _create_pending(client, auth_headers(client, make_user()), equipments[0])
    with _counting() as counter_single:
        client.get("/api/admin/reservations/pending", headers=admin_headers)

    for index in range(12):
        _create_pending(client, auth_headers(client, make_user()), equipments[index % 12],
                        day=_booking_day(index % 14 + 1), start="09:00", end="10:00")
    with _counting() as counter_bulk:
        reply = client.get("/api/admin/reservations/pending", headers=admin_headers,
                           params={"page_size": 20})
    assert reply.status_code == 200
    assert len(reply.json()["data"]["items"]) == 13
    assert counter_bulk["count"] == counter_single["count"], (counter_bulk["count"], counter_single["count"])


def test_checkin_window_replay_and_privacy(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)

    # 窗口未开放（早于开始前 15 分钟）
    early = make_reservation(equipment, owner.id, now + timedelta(hours=2),
                             now + timedelta(hours=3), status="approved")
    make_slot(early, equipment, owner.id, (now + timedelta(hours=2)).astimezone(UTC))
    reply = client.put(f"/api/reservations/{early}/checkin", headers=headers)
    assert reply.status_code == 409
    data = reply.json()["data"]
    assert data["reason"] == "checkin_not_open"
    assert data["checkin_opens_at"].endswith("Z") and data["checkin_deadline"].endswith("Z")

    # 窗口内成功签到
    due = make_reservation(equipment, owner.id, now + timedelta(minutes=5),
                           now + timedelta(hours=1), status="approved")
    make_slot(due, equipment, owner.id, (now + timedelta(minutes=5)).astimezone(UTC))
    listing = client.get("/api/reservations/my", headers=headers).json()["data"]["items"]
    can_check = [item for item in listing if item["id"] == due][0]
    assert can_check["can_check_in"] is True

    reply = client.put(f"/api/reservations/{due}/checkin", headers=headers)
    assert reply.status_code == 200, reply.text
    item = reply.json()["data"]["reservation"]
    assert item["status"] == "in_use" and item["checked_in_at"] is not None
    assert item["custody_hold_reason"] == "in_use" and item["can_return"] is True

    replay = client.put(f"/api/reservations/{due}/checkin", headers=headers)
    assert replay.status_code == 200 and replay.json()["data"]["replayed"] is True

    # 状态不允许：pending / completed
    pending = make_reservation(equipment, owner.id, now + timedelta(days=2),
                               now + timedelta(days=2, hours=1), status="pending")
    reply = client.put(f"/api/reservations/{pending}/checkin", headers=headers)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "status_not_checkinable", "status": "pending"}

    # 越权与不存在一律 404
    other = auth_headers(client, make_user())
    assert client.put(f"/api/reservations/{due}/checkin", headers=other).status_code == 404
    assert client.put("/api/reservations/999999/checkin", headers=headers).status_code == 404

    with SessionLocal() as db:
        custody = db.scalar(select(EquipmentCustody).where(EquipmentCustody.equipment_id == equipment))
        assert custody is not None and custody.reservation_id == due
        assert custody.hold_reason == CustodyHoldReason.IN_USE.value
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "reservation_checkin", OperationLog.target_id == str(due)))
        assert audit is not None and audit.actor_id == owner.id


def test_checkin_blocked_by_custody_and_unavailable_equipment(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    held = make_equipment(lab)
    maintenance = make_equipment(lab, status=EquipmentStatus.MAINTENANCE.value)
    now = utcnow().replace(microsecond=0)

    holder = make_user()
    holder_res = make_reservation(held, holder.id, now + timedelta(minutes=5),
                                  now + timedelta(hours=1), status="in_use",
                                  checked_in_at=now + timedelta(minutes=5))
    make_custody(held, holder_res, holder.id, CustodyHoldReason.IN_USE.value)
    # 窗口检查先于 custody 检查，busy 必须落在签到窗口内（start ± 15min）
    busy = make_reservation(held, owner.id, now + timedelta(minutes=5), now + timedelta(hours=1, minutes=5),
                            status="approved")
    reply = client.put(f"/api/reservations/{busy}/checkin", headers=headers)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "equipment_in_custody"}

    blocked = make_reservation(maintenance, owner.id, now + timedelta(minutes=5),
                               now + timedelta(hours=1), status="approved")
    reply = client.put(f"/api/reservations/{blocked}/checkin", headers=headers)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "equipment_unavailable", "cause": "maintenance"}


def test_late_checkin_lazily_settles_no_show(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    start = now - timedelta(hours=2)
    reservation_id = make_reservation(equipment, owner.id, start, start + timedelta(hours=1),
                                      status="approved")
    make_slot(reservation_id, equipment, owner.id, start.astimezone(UTC))

    reply = client.put(f"/api/reservations/{reservation_id}/checkin", headers=headers)
    assert reply.status_code == 409
    data = reply.json()["data"]
    assert data["reason"] == "checkin_window_closed"
    assert data["checkin_deadline"] == (start + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
                                        ).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 惰性结算已在同一事务提交：violated + 违约记录 + 释放槽位 + 通知与审计
    reservation = _get(reservation_id)
    assert reservation.status == "violated"
    violation = _violation_of(reservation_id)
    assert violation is not None and violation.violation_type == "no_show"
    assert violation.status == "open"
    assert violation.occurred_at == start + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ResSlot)
                         .where(ResSlot.reservation_id == reservation_id)) == 0
        assert db.get(User, owner.id).violation_count == 1
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_no_show:{reservation_id}"))
        assert event is not None and event.event_type == "reservation_no_show"
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "violation_no_show", OperationLog.target_id == str(reservation_id)))
        assert audit is not None


def test_return_flow_validation_and_replay(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    start = now - timedelta(minutes=30)
    reservation_id = make_reservation(equipment, owner.id, start, start + timedelta(hours=2),
                                      status="in_use", checked_in_at=start)
    make_slot(reservation_id, equipment, owner.id, start.astimezone(UTC))
    make_custody(equipment, reservation_id, owner.id, CustodyHoldReason.IN_USE.value)

    empty = client.put(f"/api/reservations/{reservation_id}/return", headers=headers,
                       json={"condition_note": "   "})
    assert empty.status_code == 400
    long = client.put(f"/api/reservations/{reservation_id}/return", headers=headers,
                      json={"condition_note": "x" * 101})
    assert long.status_code == 400

    reply = client.put(f"/api/reservations/{reservation_id}/return", headers=headers,
                       json={"condition_note": "设备运行正常，探头已归位"})
    assert reply.status_code == 200, reply.text
    data = reply.json()["data"]
    assert data["replayed"] is False
    item = data["reservation"]
    assert item["status"] == "completed"
    assert item["return_note"] == "设备运行正常，探头已归位"
    assert item["returned_at"] is not None and item["returned_at"].endswith("Z")
    assert item["custody_hold_reason"] is None and item["can_return"] is False

    replay = client.put(f"/api/reservations/{reservation_id}/return", headers=headers,
                        json={"condition_note": "重复提交"})
    assert replay.status_code == 200 and replay.json()["data"]["replayed"] is True

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ResSlot)
                         .where(ResSlot.reservation_id == reservation_id)) == 0
        assert db.scalar(select(func.count()).select_from(EquipmentCustody)
                         .where(EquipmentCustody.equipment_id == equipment)) == 0
        reservation = db.get(Reservation, reservation_id)
        assert reservation.returned_by == owner.id
    assert _violation_of(reservation_id) is None

    # 非本人 404；无归还记录的状态 409 status_not_returnable
    assert client.put(f"/api/reservations/{reservation_id}/return",
                      headers=auth_headers(client, make_user()),
                      json={"condition_note": "x"}).status_code == 404
    pending = make_reservation(equipment, owner.id, utcnow() + timedelta(days=2),
                               utcnow() + timedelta(days=2, hours=1), status="pending")
    reply = client.put(f"/api/reservations/{pending}/return", headers=headers,
                       json={"condition_note": "x"})
    assert reply.status_code == 409
    assert reply.json()["data"]["reason"] == "status_not_returnable"


def test_late_return_lazily_settles_with_overdue_custody(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    end = now - timedelta(hours=2)
    reservation_id = make_reservation(equipment, owner.id, end - timedelta(hours=2), end,
                                      status="in_use", checked_in_at=end - timedelta(hours=2))
    make_custody(equipment, reservation_id, owner.id, CustodyHoldReason.IN_USE.value)

    reply = client.put(f"/api/reservations/{reservation_id}/return", headers=headers,
                       json={"condition_note": "想补交"})
    assert reply.status_code == 409
    data = reply.json()["data"]
    assert data["reason"] == "return_deadline_passed"
    deadline = end + timedelta(seconds=rules.LATE_RETURN_GRACE_SECONDS)
    assert data["return_deadline"] == deadline.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    reservation = _get(reservation_id)
    assert reservation.status == "violated"
    violation = _violation_of(reservation_id)
    assert violation is not None and violation.violation_type == "late_return"
    assert violation.occurred_at == deadline
    with SessionLocal() as db:
        custody = db.scalar(select(EquipmentCustody).where(EquipmentCustody.equipment_id == equipment))
        assert custody is not None
        assert custody.hold_reason == CustodyHoldReason.OVERDUE.value
        assert custody.reservation_id == reservation_id
        assert db.get(User, owner.id).violation_count == 1
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_late_return:{reservation_id}"))
        assert event is not None


def test_violated_return_needs_admin_confirm_and_reopens_equipment(client):
    admin_headers = auth_headers(client, make_user("admin"))
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    end = now - timedelta(hours=3)
    reservation_id = make_reservation(equipment, owner.id, end - timedelta(hours=1), end,
                                      status="violated", checked_in_at=end - timedelta(hours=1))
    make_custody(equipment, reservation_id, owner.id, CustodyHoldReason.OVERDUE.value)
    violation_id = _register_open_violation(reservation_id, "late_return", end)

    # 本人自助归还被拒
    reply = client.put(f"/api/reservations/{reservation_id}/return", headers=headers,
                       json={"condition_note": "逾期补交"})
    assert reply.status_code == 409
    assert reply.json()["data"]["reason"] == "return_deadline_passed"

    # received_at 校验：早于签到 / 晚于当前 60 秒
    early = _confirm_return(client, admin_headers, reservation_id,
                            received_at=(end - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S+08:00"))
    assert early.status_code == 400 and early.json()["data"]["reason"] == "invalid_received_at"
    future = _confirm_return(client, admin_headers, reservation_id,
                             received_at=(utcnow() + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    assert future.status_code == 400 and future.json()["data"]["reason"] == "invalid_received_at"

    confirmed = _confirm_return(client, admin_headers, reservation_id, note="屏幕完好")
    assert confirmed.status_code == 200, confirmed.text
    item = confirmed.json()["data"]["reservation"]
    assert item["status"] == "violated"  # 保持违约状态
    assert item["violation_type"] == "late_return" and item["violation_status"] == "open"
    assert item["custody_hold_reason"] is None
    assert item["return_note"] == "屏幕完好"

    replay = _confirm_return(client, admin_headers, reservation_id)
    assert replay.status_code == 200 and replay.json()["data"]["replayed"] is True

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(EquipmentCustody)
                         .where(EquipmentCustody.equipment_id == equipment)) == 0
        still = db.get(Violation, violation_id)
        assert still.status == "open"  # 违约记录继续保留
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"custody_released:{reservation_id}"))
        assert event is not None and event.event_type == "custody_released"
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "custody_confirm_return", OperationLog.target_id == str(reservation_id)))
        assert audit is not None

    # 设备接单恢复：该设备未来时段可再次预约成功
    assert _create_pending(client, headers, equipment, day=_booking_day(2)) > 0

    # 无 custody 且未归还 → 409 no_custody
    other_id = make_reservation(equipment, owner.id, utcnow() - timedelta(hours=1),
                                utcnow() + timedelta(hours=1), status="approved")
    reply = _confirm_return(client, admin_headers, other_id)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "no_custody"}


def test_confirm_return_for_in_use_completes(client):
    admin_headers = auth_headers(client, make_user("admin"))
    owner = make_user()
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    reservation_id = make_reservation(equipment, owner.id, now - timedelta(hours=1),
                                      now + timedelta(hours=1), status="in_use",
                                      checked_in_at=now - timedelta(hours=1))
    make_slot(reservation_id, equipment, owner.id, (now - timedelta(hours=1)).astimezone(UTC))
    make_custody(equipment, reservation_id, owner.id, CustodyHoldReason.IN_USE.value)

    reply = _confirm_return(client, admin_headers, reservation_id, note="管理员代收")
    assert reply.status_code == 200, reply.text
    item = reply.json()["data"]["reservation"]
    assert item["status"] == "completed"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ResSlot)
                         .where(ResSlot.reservation_id == reservation_id)) == 0
        assert db.scalar(select(func.count()).select_from(EquipmentCustody)
                         .where(EquipmentCustody.equipment_id == equipment)) == 0


def test_no_show_excused_system_cancel(client):
    owner = make_user()
    lab = make_lab()
    make_open_week(lab)
    now = utcnow().replace(microsecond=0)

    # 场景 A：判定时点设备正被其他预约持有，且持有始于签到截止之前（held_at <= due）
    held = make_equipment(lab)
    holder = make_user()
    start = now - timedelta(hours=2)
    due = start + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    holder_res = make_reservation(held, holder.id, now - timedelta(hours=1),
                                  now + timedelta(hours=1), status="in_use",
                                  checked_in_at=due)
    make_custody(held, holder_res, holder.id, CustodyHoldReason.IN_USE.value, held_at=due)
    excused = make_reservation(held, owner.id, start, start + timedelta(hours=1),
                               status="approved")
    assert _settle_no_show(excused) == "cancelled"
    reservation = _get(excused)
    assert reservation.status == "cancelled" and reservation.cancel_reason
    assert _violation_of(excused) is None

    # 场景 B：设备已转入维护
    maintenance = make_equipment(lab, status=EquipmentStatus.MAINTENANCE.value)
    excused2 = make_reservation(maintenance, owner.id, start, start + timedelta(hours=1),
                                status="approved")
    assert _settle_no_show(excused2) == "cancelled"
    assert _get(excused2).status == "cancelled"
    assert _violation_of(excused2) is None

    with SessionLocal() as db:
        assert db.get(User, owner.id).violation_count == 0
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_cancelled:{excused}"))
        assert event is not None and event.event_type == "reservation_cancelled"
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "reservation_system_cancel",
            OperationLog.target_id == str(excused)))
        assert audit is not None


def test_no_show_not_excused_when_custody_starts_after_deadline(client):
    """MJ-3：背靠背预约在签到截止后才持有设备（held_at > due）不触发免责，仍判违约。"""
    owner = make_user()
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    start = now - timedelta(hours=2)
    due = start + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)

    follower = make_user()
    follower_res = make_reservation(equipment, follower.id, now - timedelta(minutes=30),
                                    now + timedelta(hours=1), status="in_use",
                                    checked_in_at=now - timedelta(minutes=30))
    make_custody(equipment, follower_res, follower.id, CustodyHoldReason.IN_USE.value,
                 held_at=now - timedelta(minutes=30))
    assert now - timedelta(minutes=30) > due  # 持有始于截止之后

    late = make_reservation(equipment, owner.id, start, start + timedelta(hours=1),
                            status="approved")
    assert _settle_no_show(late) == "violated"
    assert _get(late).status == "violated"
    violation = _violation_of(late)
    assert violation is not None and violation.violation_type == "no_show"
    with SessionLocal() as db:
        assert db.get(User, owner.id).violation_count == 1
        # 追随预约的实物持有不受影响，仍为 in_use
        custody = db.scalar(select(EquipmentCustody).where(EquipmentCustody.equipment_id == equipment))
        assert custody.reservation_id == follower_res
        assert custody.hold_reason == CustodyHoldReason.IN_USE.value


def test_checkin_races_with_scanner(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    start = utcnow().replace(microsecond=0) - timedelta(hours=1)
    reservation_id = make_reservation(equipment, owner.id, start, start + timedelta(hours=1),
                                      status="approved")
    make_slot(reservation_id, equipment, owner.id, start.astimezone(UTC))

    barrier = threading.Barrier(2)
    outcome = {}

    def do_checkin():
        barrier.wait()
        outcome["checkin"] = client.put(
            f"/api/reservations/{reservation_id}/checkin", headers=headers).status_code

    def do_scan():
        barrier.wait()
        outcome["scan"] = _settle_no_show(reservation_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(do_checkin), pool.submit(do_scan)]
        for future in futures:
            future.result()

    reservation = _get(reservation_id)
    violation = _violation_of(reservation_id)
    with SessionLocal() as db:
        custody = db.scalar(select(EquipmentCustody).where(EquipmentCustody.equipment_id == equipment))
        count = db.get(User, owner.id).violation_count
    if outcome["checkin"] == 200:
        # 签到先赢：使用中 + 实物持有 + 无违约
        assert reservation.status == "in_use"
        assert violation is None and count == 0
        assert custody is not None and custody.reservation_id == reservation_id
        assert outcome["scan"] is None
    else:
        # 扫描先赢：违约结算 + 签到被窗口关闭拒绝，绝不出现中间态
        assert outcome["checkin"] == 409
        assert reservation.status == "violated"
        assert violation is not None and violation.violation_type == "no_show"
        assert count == 1
        assert custody is None


def test_violation_freeze_threshold_and_relieve(client):
    admin_headers = auth_headers(client, make_user("admin"))
    owner = make_user()
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)

    # 用显式 now 序列保证冻结时刻可精确断言（第 k 次违约发生在 base + k 小时）
    base = utcnow().replace(microsecond=0)
    frozen_seen = []
    for index in range(1, 7):
        start = base + timedelta(hours=index) - timedelta(hours=2)
        reservation_id = make_reservation(equipment, owner.id, start, start + timedelta(hours=1),
                                          status="approved")
        settle_now = base + timedelta(hours=index)
        assert _settle_no_show(reservation_id, settle_now) == "violated"
        with SessionLocal() as db:
            user = db.get(User, owner.id)
            assert user.violation_count == index
            frozen_seen.append(user.frozen_until)
    # 第 3、6 次触发冻结并顺延；第 4、5 次不延长
    assert frozen_seen[0] is None and frozen_seen[1] is None
    assert frozen_seen[2] is not None and frozen_seen[3] == frozen_seen[2] == frozen_seen[4]
    assert frozen_seen[5] > frozen_seen[2]
    assert frozen_seen[2] == int((base + timedelta(hours=3)).timestamp()) + rules.FREEZE_SECONDS
    assert frozen_seen[5] == int((base + timedelta(hours=6)).timestamp()) + rules.FREEZE_SECONDS

    with SessionLocal() as db:
        freezes = db.scalars(select(NotificationEvent).where(
            NotificationEvent.event_type == "account_frozen")).all()
        assert len(freezes) == 2

    # 冻结用户新预约被拒
    headers = auth_headers(client, owner)
    reply = client.post("/api/reservations", headers=headers, json={
        "equipment_id": equipment, "date": _booking_day().isoformat(),
        "start_time": "09:00", "end_time": "10:00", "purpose": "冻结期申请",
        "request_key": "rk" + uuid4().hex[:20],
    })
    assert reply.status_code == 403 and reply.json()["data"]["reason"] == "account_frozen"

    # 解除冻结：violated -> resolved，frozen_until 清空，计数不回退
    with SessionLocal() as db:
        latest = db.scalar(select(Violation).order_by(Violation.id.desc()).limit(1))
        latest_id = latest.id
    reply = client.put(f"/api/admin/violations/{latest_id}/relieve",
                       headers=admin_headers, json={"reason": "已核实设备完好归还"})
    assert reply.status_code == 200, reply.text
    result = reply.json()["data"]
    assert result["replayed"] is False
    assert result["violation"]["status"] == "resolved"
    assert result["violation"]["resolved_by"] is not None
    assert result["violation"]["resolution_note"] == "已核实设备完好归还"

    replay = client.put(f"/api/admin/violations/{latest_id}/relieve",
                        headers=admin_headers, json={"reason": "重复解除"})
    assert replay.status_code == 200 and replay.json()["data"]["replayed"] is True

    with SessionLocal() as db:
        user = db.get(User, owner.id)
        assert user.frozen_until is None and user.violation_count == 6
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"account_unfrozen:{latest_id}"))
        assert event is not None and event.event_type == "account_unfrozen"
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "violation_relieve", OperationLog.target_id == str(latest_id)))
        assert audit is not None
    assert _create_pending(client, headers, equipment) > 0  # 解冻后可再预约

    # 不存在的违约记录 404；空解除理由 400
    assert client.put("/api/admin/violations/999999/relieve",
                      headers=admin_headers, json={"reason": "x"}).status_code == 404
    empty = client.put(f"/api/admin/violations/{latest_id}/relieve",
                       headers=admin_headers, json={"reason": "   "})
    assert empty.status_code == 400


def test_rescan_same_reservation_is_idempotent(client):
    owner = make_user()
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    end = now - timedelta(hours=2)
    reservation_id = make_reservation(equipment, owner.id, end - timedelta(hours=1), end,
                                      status="in_use", checked_in_at=end - timedelta(hours=1))
    make_custody(equipment, reservation_id, owner.id, CustodyHoldReason.IN_USE.value)

    first = _settle_late_return(reservation_id)
    assert first == "violated"
    second = _settle_late_return(reservation_id)
    assert second is None  # 扫描重跑：状态已终态，不再计数
    with SessionLocal() as db:
        assert db.get(User, owner.id).violation_count == 1
        assert db.scalar(select(func.count()).select_from(Violation)) == 1
        custody = db.scalar(select(EquipmentCustody).where(EquipmentCustody.equipment_id == equipment))
        assert custody.hold_reason == CustodyHoldReason.OVERDUE.value

    # 并发去重：同预约同类型违约受 uq_violation_res_type 保护
    summary = violation_service.scan_violations()
    assert summary["no_show"] == 0 and summary["late_return"] == 0
    with SessionLocal() as db:
        assert db.get(User, owner.id).violation_count == 1


def test_scheduler_disabled_and_rules():
    assert rules.SCAN_ENABLED is False  # conftest 设置 SMARTLAB_SCHEDULER=0
    assert rules.CHECKIN_GRACE_SECONDS == 900
    assert rules.LATE_RETURN_GRACE_SECONDS == 1800
    assert rules.FREEZE_THRESHOLD == 3
    assert rules.FREEZE_SECONDS == 30 * 86400
    assert rules.APP_TIME_ZONE == "Asia/Shanghai"
    assert rules.REVIEW_OVERDUE_WORKDAYS == 2


def test_my_list_and_detail_expose_m04_fields(client):
    admin_headers = auth_headers(client, make_user("admin"))
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    reservation_id = _create_pending(client, headers, equipment)

    _approve(client, admin_headers, reservation_id, "approve", comment="同意使用")
    listing = client.get("/api/reservations/my", headers=headers).json()["data"]["items"]
    item = [row for row in listing if row["id"] == reservation_id][0]
    assert item["approval_decision"] == "approve"
    assert item["approval_opinion"] == "同意使用"
    assert item["decided_at"] is not None and item["violation_type"] is None

    detail = client.get(f"/api/reservations/{reservation_id}", headers=headers).json()["data"]
    assert detail["approval_decision"] == "approve"
    assert detail["checkin_deadline_local"] and detail["return_deadline_local"]


def _register_open_violation(reservation_id: int, violation_type: str, occurred_at: datetime) -> int:
    """为违约态预约补一条 open 违约记录（模拟扫描器产物），返回违约 id。"""
    with SessionLocal.begin() as db:
        violation = Violation(reservation_id=reservation_id, violation_type=violation_type,
                              status=ViolationStatus.OPEN.value, occurred_at=occurred_at)
        db.add(violation)
        db.flush()
        return violation.id


def test_approve_blocked_for_disabled_applicant_and_unavailable_equipment(client):
    """MJ-1/m-4：批准被阻断场景——禁用申请人 409 applicant_disabled（非 403）、
    设备不可用 409 equipment_unavailable、实物未交回 409 equipment_suspended，
    待审列表阻断原因同口径；驳回不受这些阻断影响。"""
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab()
    make_open_week(lab)
    disabled_eq, maintenance_eq, suspended_eq = (make_equipment(lab) for _ in range(3))

    disabled = make_user()
    disabled_id = _create_pending(client, auth_headers(client, disabled), disabled_eq)
    with SessionLocal.begin() as db:
        db.execute(update(User).where(User.id == disabled.id)
                   .values(status=AccountStatus.DISABLED.value))

    maintenance_id = _create_pending(client, auth_headers(client, make_user()), maintenance_eq)
    with SessionLocal.begin() as db:
        db.execute(update(Equipment).where(Equipment.id == maintenance_eq)
                   .values(status=EquipmentStatus.MAINTENANCE.value))

    suspended_id = _create_pending(client, auth_headers(client, make_user()), suspended_eq)
    holder = make_user()
    holder_res = make_reservation(suspended_eq, holder.id, utcnow() - timedelta(hours=1),
                                  utcnow() + timedelta(hours=1), status="in_use",
                                  checked_in_at=utcnow() - timedelta(hours=1))
    make_custody(suspended_eq, holder_res, holder.id, CustodyHoldReason.OVERDUE.value)

    listing = client.get("/api/admin/reservations/pending", headers=admin_headers).json()["data"]
    blocks = {item["id"]: (item["approvable"], item["approve_block_reason"]) for item in listing["items"]}
    assert blocks[disabled_id] == (False, "applicant_disabled")
    assert blocks[maintenance_id] == (False, "equipment_unavailable")
    assert blocks[suspended_id] == (False, "equipment_suspended")

    reply = _approve(client, admin_headers, disabled_id, "approve")
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "applicant_disabled"}
    assert reply.status_code != 403  # 不得复用 403 account_disabled 触发管理员登出
    assert _approve(client, admin_headers, maintenance_id, "approve").json()["data"] == {
        "reason": "equipment_unavailable", "cause": "maintenance"}
    assert _approve(client, admin_headers, suspended_id, "approve").json()["data"] == {
        "reason": "equipment_suspended", "hold_reason": "overdue"}

    # 驳回仅要求意见，不受申请人禁用/设备阻断影响
    rejected = _approve(client, admin_headers, disabled_id, "reject", comment="账号已禁用")
    assert rejected.status_code == 200 and rejected.json()["data"]["replayed"] is False
    assert _get(disabled_id).status == "rejected"


def test_pending_summary_expired_direction_boundary(client):
    """m-2：summary.expired 与条目判定同口径——start+15min <= now 才计已过期。"""
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab()
    make_open_week(lab)
    now = utcnow().replace(microsecond=0)

    still_open = make_equipment(lab)
    open_id = make_reservation(still_open, make_user().id, now + timedelta(minutes=10),
                               now + timedelta(minutes=70), status="pending")
    expired_eq = make_equipment(lab)
    expired_id = make_reservation(expired_eq, make_user().id, now - timedelta(minutes=16),
                                  now + timedelta(minutes=44), status="pending")

    data = client.get("/api/admin/reservations/pending", headers=admin_headers).json()["data"]
    assert data["total"] == 2
    assert data["summary"]["expired"] == 1  # now+10min 未过期不计入
    flags = {item["id"]: (item["expired"], item["approvable"]) for item in data["items"]}
    assert flags[open_id] == (False, True)
    assert flags[expired_id] == (True, False)
    assert [item["approve_block_reason"] for item in data["items"] if item["id"] == expired_id] == [
        "approval_window_passed"]


def test_custodies_list_filters_counts_and_local_times(client):
    owner = make_user()
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab()
    make_open_week(lab)
    now = utcnow().replace(microsecond=0)

    in_use_eq, overdue_eq, pending_eq = (make_equipment(lab) for _ in range(3))
    in_use_res = make_reservation(in_use_eq, owner.id, now - timedelta(hours=1),
                                  now + timedelta(hours=1), status="in_use",
                                  checked_in_at=now - timedelta(hours=1))
    make_custody(in_use_eq, in_use_res, owner.id, CustodyHoldReason.IN_USE.value)
    late_end = now - timedelta(hours=3)
    overdue_res = make_reservation(overdue_eq, owner.id, late_end - timedelta(hours=1), late_end,
                                   status="violated", checked_in_at=late_end - timedelta(hours=1))
    make_custody(overdue_eq, overdue_res, owner.id, CustodyHoldReason.OVERDUE.value,
                 held_at=late_end)
    pending_res = make_reservation(pending_eq, owner.id, now - timedelta(hours=1),
                                   now + timedelta(hours=1), status="violated",
                                   checked_in_at=now - timedelta(hours=1))
    make_custody(pending_eq, pending_res, owner.id, CustodyHoldReason.ADMIN_PENDING.value)

    all_data = client.get("/api/admin/custodies", headers=admin_headers).json()["data"]
    assert set(all_data) == {"items", "total", "page", "page_size", "counts"}
    assert all_data["total"] == 3
    assert all_data["counts"] == {"in_use": 1, "overdue": 1, "admin_pending": 1}
    item = [row for row in all_data["items"] if row["equipment_id"] == overdue_eq][0]
    assert item["hold_reason"] == "overdue" and item["overdue_minutes"] > 0
    assert item["held_at_local"] and item["end_at_local"] and item["end_at"].endswith("Z")
    assert item["holder"]["user_no"] == owner.user_no

    suspended = client.get("/api/admin/custodies", headers=admin_headers,
                           params={"hold_reason": "suspended"}).json()["data"]
    assert suspended["total"] == 2
    assert {row["equipment_id"] for row in suspended["items"]} == {overdue_eq, pending_eq}
    in_use = client.get("/api/admin/custodies", headers=admin_headers,
                        params={"hold_reason": "in_use"}).json()["data"]
    assert in_use["total"] == 1 and in_use["counts"]["in_use"] == 1
    paged = client.get("/api/admin/custodies", headers=admin_headers,
                       params={"page_size": 10, "page": 2}).json()["data"]
    assert paged["items"] == [] and paged["page"] == 2 and paged["total"] == 3


def test_violations_list_filters_and_counts(client):
    owner = make_user()
    other = make_user()
    admin_headers = auth_headers(client, make_user("admin"))
    lab = make_lab()
    make_open_week(lab)
    eq = make_equipment(lab)
    now = utcnow().replace(microsecond=0)

    # v1 与 v2/v3 相距 27 小时以上，确保落在不同本地日，日期过滤断言确定
    v1 = _register_open_violation(
        make_reservation(eq, owner.id, now - timedelta(hours=31), now - timedelta(hours=30),
                         status="violated"), "no_show", now - timedelta(hours=30))
    _register_open_violation(
        make_reservation(eq, owner.id, now - timedelta(hours=3), now - timedelta(hours=2),
                         status="violated"), "no_show", now - timedelta(hours=3))
    v3 = _register_open_violation(
        make_reservation(eq, other.id, now - timedelta(hours=1), now - timedelta(minutes=30),
                         status="violated"), "late_return", now - timedelta(hours=1))
    v1_local_day = to_local_sh(now - timedelta(hours=30)).date()
    v2_local_day = to_local_sh(now - timedelta(hours=3)).date()
    assert v1_local_day < v2_local_day

    # 解除其中一条，验证 resolved 筛选与解除人展示
    relieved = client.put(f"/api/admin/violations/{v1}/relieve",
                          headers=admin_headers, json={"reason": "已核实"}).json()["data"]
    assert relieved["violation"]["status"] == "resolved"
    assert relieved["violation"]["resolver_name"] and relieved["violation"]["resolved_at_local"]

    all_data = client.get("/api/admin/violations", headers=admin_headers).json()["data"]
    assert set(all_data) == {"items", "total", "page", "page_size"}
    assert all_data["total"] == 3
    occurred = [row["occurred_at"] for row in all_data["items"]]
    assert occurred == sorted(occurred, reverse=True)
    assert all(row["occurred_at_local"] for row in all_data["items"])

    opened = client.get("/api/admin/violations", headers=admin_headers,
                        params={"status": "open"}).json()["data"]
    assert opened["total"] == 2
    late = client.get("/api/admin/violations", headers=admin_headers,
                      params={"type": "late_return"}).json()["data"]
    assert late["total"] == 1 and late["items"][0]["id"] == v3
    mine = client.get("/api/admin/violations", headers=admin_headers,
                      params={"user_no": other.user_no}).json()["data"]
    assert mine["total"] == 1
    single_day = client.get("/api/admin/violations", headers=admin_headers,
                            params={"from": v1_local_day.isoformat(), "to": v1_local_day.isoformat()}
                            ).json()["data"]
    assert single_day["total"] == 1
    later_days = client.get("/api/admin/violations", headers=admin_headers,
                            params={"from": v2_local_day.isoformat()}).json()["data"]
    assert later_days["total"] == 2
    empty = client.get("/api/admin/violations", headers=admin_headers,
                       params={"from": (v2_local_day + timedelta(days=1)).isoformat()}
                       ).json()["data"]
    assert empty["total"] == 0
    assert client.get("/api/admin/violations", headers=admin_headers,
                      params={"from": "2026-13-40"}).status_code == 400


def test_checkin_window_exact_boundaries(client, monkeypatch):
    """m-8：签到窗口 ±15 分钟含边界——opens/deadline 时刻可签，越界 1 秒触发惰性结算。"""
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    frozen = utcnow().replace(microsecond=0)
    monkeypatch.setattr(usage_service, "utcnow", lambda: frozen)

    opens_eq = make_equipment(lab)
    opens_res = make_reservation(opens_eq, owner.id, frozen + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS),
                                 frozen + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS, hours=1),
                                 status="approved")
    reply = client.put(f"/api/reservations/{opens_res}/checkin", headers=headers)
    assert reply.status_code == 200, reply.text  # now == opens（开始前 15 分钟整）

    deadline_eq = make_equipment(lab)
    deadline_start = frozen - timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    deadline_res = make_reservation(deadline_eq, owner.id, deadline_start,
                                    deadline_start + timedelta(hours=1), status="approved")
    reply = client.put(f"/api/reservations/{deadline_res}/checkin", headers=headers)
    assert reply.status_code == 200, reply.text  # now == deadline（开始后 15 分钟整）

    late_eq = make_equipment(lab)
    late_start = frozen - timedelta(seconds=rules.CHECKIN_GRACE_SECONDS + 1)
    late_res = make_reservation(late_eq, owner.id, late_start,
                                late_start + timedelta(hours=1), status="approved")
    reply = client.put(f"/api/reservations/{late_res}/checkin", headers=headers)
    assert reply.status_code == 409
    data = reply.json()["data"]
    assert data["reason"] == "checkin_window_closed"
    assert data["outcome"] == "violated"  # m-3：违约结算路径
    assert _get(late_res).status == "violated"


def test_checkin_lazy_settle_reports_excused_outcome(client):
    """m-3：惰性结算走免责系统取消时，409 data.outcome == cancelled。"""
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    held = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    start = now - timedelta(hours=2)
    due = start + timedelta(seconds=rules.CHECKIN_GRACE_SECONDS)
    holder = make_user()
    holder_res = make_reservation(held, holder.id, due, due + timedelta(hours=2),
                                  status="in_use", checked_in_at=due)
    make_custody(held, holder_res, holder.id, CustodyHoldReason.IN_USE.value, held_at=due)

    excused = make_reservation(held, owner.id, start, start + timedelta(hours=1),
                               status="approved")
    reply = client.put(f"/api/reservations/{excused}/checkin", headers=headers)
    assert reply.status_code == 409
    data = reply.json()["data"]
    assert data["reason"] == "checkin_window_closed"
    assert data["outcome"] == "cancelled"
    assert _get(excused).status == "cancelled"
    assert _violation_of(excused) is None


def test_register_violation_savepoint_dedup(client):
    """m-8：并发/重跑触发 uq_violation_res_type 时由 SAVEPOINT 吞掉，不重复计数、不抛错。"""
    owner = make_user()
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)
    now = utcnow().replace(microsecond=0)
    start = now - timedelta(hours=2)
    reservation_id = make_reservation(equipment, owner.id, start, start + timedelta(hours=1),
                                      status="approved")

    with SessionLocal() as db:
        begin_write(db)
        party = approval_repo.lock_reservation_party(db, reservation_id)
        violation_service._register_violation(db, party, "no_show", start, now)
        db.commit()
    with SessionLocal() as db:
        assert db.get(User, owner.id).violation_count == 1
        assert db.scalar(select(func.count()).select_from(Violation)) == 1

    # 第二次登记同类型违约：uq 冲突被 begin_nested 吞掉，静默返回
    with SessionLocal() as db:
        begin_write(db)
        party = approval_repo.lock_reservation_party(db, reservation_id)
        violation_service._register_violation(db, party, "no_show", start, now)
        db.commit()
    with SessionLocal() as db:
        assert db.get(User, owner.id).violation_count == 1
        assert db.scalar(select(func.count()).select_from(Violation)) == 1
