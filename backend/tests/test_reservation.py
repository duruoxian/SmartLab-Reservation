"""M03 预约接口测试：创建校验、幂等、并发抢槽、上限、列表分页、越权与自助取消。"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import PrimaryKeyConstraint, UniqueConstraint, event, func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from app.core.database import Base, SessionLocal
from app.core.timeutil import UTC, iso_utc, local_date, utcnow
from app.main import app
from app.models.entities import OperationLog, User
from app.models.enums import CustodyHoldReason, EquipmentStatus
from app.models.notification import NotificationEvent
from app.models.reservation import Reservation, ResSlot
from app.services import reservation_service
from tests.factories import (auth_headers, make_custody, make_equipment, make_lab, make_open_hour,
                             make_open_week, make_reservation, make_slot, make_user)

SH = ZoneInfo("Asia/Shanghai")
SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "smartlab_schema_mysql80.sql"
RESERVATION_FIELDS = {
    "id", "reservation_no", "equipment", "time_zone", "date", "start_time", "end_time",
    "start_at", "end_at", "purpose", "status", "cancel_reason", "approval_opinion", "created_at",
    "created_at_local",
    "cancellable", "cancel_block_reason", "cancel_deadline", "cancel_deadline_local",
    "updated_at", "checked_in_at",
    # M04 审批、签到归还与违约视图字段。
    "approval_decision", "decided_at", "decided_at_local", "can_check_in",
    "checkin_opens_at", "checkin_opens_at_local", "checkin_deadline", "checkin_deadline_local",
    "can_return", "return_deadline", "return_deadline_local", "returned_at", "returned_at_local",
    "return_note", "violation_type", "violation_status", "custody_hold_reason",
}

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


def _window():
    today = local_date(utcnow(), SH)
    return today, today + timedelta(days=1), today + timedelta(days=14)


def _booking_day(offset: int = 0) -> date:
    _, window_start, _ = _window()
    return window_start + timedelta(days=offset)


def _slot_utc(day, hhmm: str) -> datetime:
    return datetime.combine(day, time.fromisoformat(hhmm), tzinfo=SH).astimezone(UTC)


def _create(client, headers, equipment_id, day=None, start="09:00", end="10:00",
            purpose="课程实验", request_key=None, **overrides):
    body = {
        "equipment_id": equipment_id,
        "date": day.isoformat() if isinstance(day, date) else (day or _booking_day().isoformat()),
        "start_time": start,
        "end_time": end,
        "purpose": purpose,
        "request_key": request_key or ("rk" + uuid4().hex[:20]),
    }
    body.update(overrides)
    return client.post("/api/reservations", headers=headers, json=body)


def _setup_equipment(**lab_fields):
    lab = make_lab(**lab_fields)
    make_open_week(lab)
    return lab, make_equipment(lab)


def test_create_reservation_persists_slots_event_and_audit(client):
    headers = auth_headers(client, make_user())
    _, equipment = _setup_equipment()

    reply = _create(client, headers, equipment, start="09:00", end="11:00", purpose="信号测量实验")
    assert reply.status_code == 200, reply.text
    data = reply.json()["data"]
    assert data["replayed"] is False
    item = data["reservation"]
    assert set(item) == RESERVATION_FIELDS
    assert item["status"] == "pending" and item["approval_opinion"] is None
    assert item["cancellable"] is True and item["cancel_block_reason"] is None
    assert item["cancel_deadline"] is not None
    assert item["time_zone"] == "Asia/Shanghai" and item["date"] == _booking_day().isoformat()
    assert item["start_time"] == "09:00" and item["end_time"] == "11:00"
    assert item["equipment"]["id"] == equipment and item["equipment"]["lab"]["lab_name"]

    reservation_id = item["id"]
    with SessionLocal() as db:
        slots = db.scalars(select(ResSlot.slot_start).where(ResSlot.reservation_id == reservation_id)).all()
        assert len(slots) == 4 and all(slot.minute in (0, 30) for slot in slots)
        notice = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_created:{reservation_id}"))
        assert notice is not None and notice.event_type == "reservation_created"
        assert notice.status == "pending" and notice.reservation_id == reservation_id
        assert notice.payload["equipment_id"] == equipment
        audit = db.scalar(select(OperationLog).where(
            OperationLog.action == "reservation_create", OperationLog.target_id == str(reservation_id)))
        assert audit is not None and audit.detail is not None
        assert "信号测量实验" not in audit.detail and audit.target_type == "reservation"

    # 教师与管理员亦可预约本人（改用次日，避开已占用时段）
    for index, role in enumerate(("teacher", "admin")):
        role_headers = auth_headers(client, make_user(role))
        reply = _create(client, role_headers, equipment, day=_booking_day(index + 1))
        assert reply.status_code == 200, reply.text


def test_idempotent_request_key_replay_and_fingerprint_conflict(client):
    headers = auth_headers(client, make_user())
    _, equipment = _setup_equipment()
    key = "rk" + uuid4().hex[:20]

    first = _create(client, headers, equipment, request_key=key, purpose="首次提交")
    assert first.status_code == 200
    original = first.json()["data"]["reservation"]

    replay = _create(client, headers, equipment, request_key=key, purpose="首次提交")
    assert replay.status_code == 200
    assert replay.json()["data"]["replayed"] is True
    assert replay.json()["data"]["reservation"]["id"] == original["id"]

    conflict = _create(client, headers, equipment, request_key=key, purpose="不同用途")
    assert conflict.status_code == 409
    assert conflict.json()["data"] == {"reason": "request_key_conflict"}

    changed_time = _create(client, headers, equipment, request_key=key,
                           purpose="首次提交", start="10:00", end="11:00")
    assert changed_time.status_code == 409
    assert changed_time.json()["data"]["reason"] == "request_key_conflict"

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Reservation)) == 1
        assert db.scalar(select(func.count()).select_from(NotificationEvent)) == 1


def test_same_equipment_slot_concurrent_only_one_wins(client):
    _, equipment = _setup_equipment()
    day = _booking_day()
    # 十名不同用户抢同一设备同一时段：预检先查本人冲突，因此使用不同用户以验证设备维度互斥。
    headers_list = [auth_headers(client, make_user()) for _ in range(10)]

    def hit(index: int):
        return _create(client, headers_list[index], equipment, day=day,
                       request_key=f"rk-conc-eq-{index:02d}")

    with ThreadPoolExecutor(max_workers=10) as pool:
        replies = list(pool.map(hit, range(10)))
    winners = [reply for reply in replies if reply.status_code == 200]
    losers = [reply for reply in replies if reply.status_code != 200]
    assert len(winners) == 1, [reply.status_code for reply in replies]
    assert all(reply.status_code == 409 for reply in losers)
    assert all(reply.json()["data"]["reason"] == "equipment_slot_conflict" for reply in losers)

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ResSlot)) == 2


def test_same_user_concurrent_on_different_equipment_only_one_wins(client):
    account = make_user()
    headers = auth_headers(client, account)
    _, first = _setup_equipment()
    _, second = _setup_equipment()
    day = _booking_day()

    def hit(index: int):
        equipment = first if index % 2 == 0 else second
        return _create(client, headers, equipment, day=day, request_key=f"rk-conc-user-{index:02d}")

    with ThreadPoolExecutor(max_workers=5) as pool:
        replies = list(pool.map(hit, range(5)))
    codes = sorted(reply.status_code for reply in replies)
    assert codes.count(200) == 1, codes
    losers = [reply for reply in replies if reply.status_code != 200]
    assert all(reply.json()["data"]["reason"] == "user_slot_conflict" for reply in losers)


def test_active_reservation_limit_is_three(client):
    headers = auth_headers(client, make_user())
    lab = make_lab()
    make_open_week(lab)
    equipments = [make_equipment(lab) for _ in range(4)]

    for offset in range(3):
        reply = _create(client, headers, equipments[offset], day=_booking_day(offset))
        assert reply.status_code == 200, reply.text

    fourth = _create(client, headers, equipments[3], day=_booking_day(3))
    assert fourth.status_code == 409
    data = fourth.json()["data"]
    assert data["reason"] == "active_limit_exceeded"
    assert data["limit"] == 3 and data["active"] == 3

    # 取消一条后额度释放
    listing = client.get("/api/reservations/my", headers=headers).json()["data"]
    target = listing["items"][0]["id"]
    assert client.put(f"/api/reservations/{target}/cancel", headers=headers).status_code == 200
    assert _create(client, headers, equipments[3], day=_booking_day(3)).status_code == 200


def test_frozen_user_receives_403_account_frozen(client):
    account = make_user()
    headers = auth_headers(client, account)
    _, equipment = _setup_equipment()
    frozen_until = int(utcnow().timestamp()) + 86400
    with SessionLocal.begin() as db:
        db.execute(update(User).where(User.id == account.id).values(frozen_until=frozen_until))

    reply = _create(client, headers, equipment)
    assert reply.status_code == 403
    data = reply.json()["data"]
    assert data["reason"] == "account_frozen" and data["frozen_until"] == frozen_until


def test_equipment_unavailable_and_suspended_scenarios(client):
    headers = auth_headers(client, make_user())
    lab = make_lab()
    make_open_week(lab)
    inactive_lab = make_lab(is_active=False)
    make_open_week(inactive_lab)
    maintenance = make_equipment(lab, status=EquipmentStatus.MAINTENANCE.value)
    disabled = make_equipment(lab, status=EquipmentStatus.DISABLED.value)
    archived = make_equipment(lab, archived_at=utcnow())
    on_inactive_lab = make_equipment(inactive_lab)
    overdue = make_equipment(lab)
    admin_pending = make_equipment(lab)
    holder = make_user()
    now = utcnow()
    for equipment_id, reason in ((overdue, CustodyHoldReason.OVERDUE.value),
                                 (admin_pending, CustodyHoldReason.ADMIN_PENDING.value)):
        reservation_id = make_reservation(equipment_id, holder.id, now, now + timedelta(hours=1))
        make_custody(equipment_id, reservation_id, holder.id, reason)

    reply = _create(client, headers, maintenance)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "equipment_unavailable", "cause": "maintenance"}

    for equipment_id in (disabled, archived, on_inactive_lab):
        reply = _create(client, headers, equipment_id)
        assert reply.status_code == 404, (equipment_id, reply.status_code)
        assert reply.json()["data"] == {"reason": "equipment_not_found"}

    for equipment_id, hold in ((overdue, "overdue"), (admin_pending, "admin_pending")):
        reply = _create(client, headers, equipment_id)
        assert reply.status_code == 409
        assert reply.json()["data"] == {"reason": "equipment_suspended", "hold_reason": hold}

    assert client.post("/api/reservations", headers=headers, json={"equipment_id": 999999}).status_code == 400
    missing = _create(client, headers, 987654321)
    assert missing.status_code == 404 and missing.json()["data"]["reason"] == "equipment_not_found"


def test_time_window_grid_and_open_hours_validation(client):
    headers = auth_headers(client, make_user())
    restricted_lab = make_lab()
    for weekday in range(1, 8):
        make_open_hour(restricted_lab, weekday, "09:00", "11:00")
    restricted = make_equipment(restricted_lab)
    wide_lab, wide = _setup_equipment()
    today, window_start, window_end = _window()

    # 预约窗口：今天与第 15 天拒绝，第 1 天与第 14 天接受
    reply = _create(client, headers, wide, day=today)
    assert reply.status_code == 400
    assert reply.json()["data"]["reason"] == "outside_booking_window"
    reply = _create(client, headers, wide, day=window_end + timedelta(days=1))
    assert reply.status_code == 400
    assert reply.json()["data"]["reason"] == "outside_booking_window"
    reply = _create(client, headers, restricted, day=window_start, start="09:00", end="10:00")
    assert reply.status_code == 200
    reply = _create(client, headers, restricted, day=window_end, start="09:00", end="10:00")
    assert reply.status_code == 200

    # 开放时段之外
    reply = _create(client, headers, restricted, day=_booking_day(), start="07:00", end="08:00")
    assert reply.status_code == 400
    assert reply.json()["data"]["reason"] == "outside_open_hours"
    reply = _create(client, headers, restricted, day=_booking_day(), start="10:30", end="11:30")
    assert reply.status_code == 400
    assert reply.json()["data"]["reason"] == "outside_open_hours"

    # 非 30 分钟网格 / 非法时刻
    for start, end in (("09:10", "10:00"), ("9:00", "10:00"), ("09:00", "11:15"), ("24:00", "25:00")):
        reply = _create(client, headers, wide, start=start, end=end)
        assert reply.status_code == 400, (start, end)

    # 时长与先后（400 invalid_time_range）
    reply = _create(client, headers, wide, start="08:00", end="17:00")
    assert reply.status_code == 400
    assert reply.json()["data"]["reason"] == "invalid_time_range"
    reply = _create(client, headers, wide, start="10:00", end="09:30")
    assert reply.status_code == 400
    assert reply.json()["data"]["reason"] == "invalid_time_range"
    reply = _create(client, headers, wide, start="09:00", end="09:00")
    assert reply.status_code == 400

    # 非法日历日期（400 invalid_date）
    reply = _create(client, headers, wide, day=f"{window_start.year}-02-30")
    assert reply.status_code == 400
    assert reply.json()["data"]["reason"] == "invalid_date"


def test_my_reservations_pagination_filter_counts_without_n_plus_one(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    equipment = make_equipment(lab)

    for offset in range(12):
        make_reservation(equipment, owner.id, _slot_utc(_booking_day(offset), "09:00"),
                         _slot_utc(_booking_day(offset), "10:00"),
                         status="pending" if offset % 3 else "cancelled")

    def fetch(**params):
        merged = {"page_size": 10}
        merged.update(params)
        return client.get("/api/reservations/my", headers=headers, params=merged)

    with _counting() as counter:
        page1 = fetch()
    assert page1.status_code == 200
    body = page1.json()["data"]
    assert set(body) == {"items", "total", "page", "page_size", "status_counts"}
    assert (body["total"], body["page"], body["page_size"]) == (12, 1, 10)
    assert len(body["items"]) == 10
    counts = body["status_counts"]
    assert set(counts) == {"all", "pending", "approved", "rejected", "in_use", "completed", "cancelled", "violated"}
    assert counts["all"] == 12 and counts["pending"] == 8 and counts["cancelled"] == 4
    ids_first = [item["id"] for item in body["items"]]
    assert ids_first == sorted(ids_first, reverse=True)

    with _counting() as counter:
        page2 = fetch(page=2)
    assert page2.status_code == 200
    assert len(page2.json()["data"]["items"]) == 2
    assert {item["id"] for item in page2.json()["data"]["items"]}.isdisjoint(ids_first)

    # 零 N+1：单条数据用户的查询次数与 12 条数据用户完全一致
    single = make_user()
    single_headers = auth_headers(client, single)
    make_reservation(equipment, single.id, _slot_utc(_booking_day(), "09:00"),
                     _slot_utc(_booking_day(), "10:00"))
    with _counting() as counter_single:
        client.get("/api/reservations/my", headers=single_headers)
    assert counter["count"] == counter_single["count"], (counter["count"], counter_single["count"])

    # 状态筛选与计数
    filtered = fetch(status="cancelled")
    assert filtered.status_code == 200
    data = filtered.json()["data"]
    assert data["total"] == 4 and len(data["items"]) == 4
    assert all(item["status"] == "cancelled" for item in data["items"])
    assert data["status_counts"]["all"] == 12

    for bad in ({"status": "bogus"}, {"page": 0}, {"page": 100001}, {"page_size": 30}):
        assert fetch(**bad).status_code == 400


def test_reservation_detail_privacy_and_404(client):
    owner = make_user()
    other = auth_headers(client, make_user())
    _, equipment = _setup_equipment()
    reply = _create(client, auth_headers(client, owner), equipment)
    reservation_id = reply.json()["data"]["reservation"]["id"]

    detail = client.get(f"/api/reservations/{reservation_id}",
                        headers=auth_headers(client, owner))
    assert detail.status_code == 200
    data = detail.json()["data"]
    assert {"updated_at", "checked_in_at"} <= set(data)
    assert data["checked_in_at"] is None

    assert client.get(f"/api/reservations/{reservation_id}", headers=other).status_code == 404
    assert client.get(f"/api/reservations/{reservation_id}").status_code == 401
    foreign_cancel = client.put(f"/api/reservations/{reservation_id}/cancel", headers=other)
    assert foreign_cancel.status_code == 404
    assert foreign_cancel.json()["data"] == {"reason": "reservation_not_found"}
    assert client.get("/api/reservations/987654321",
                      headers=auth_headers(client, owner)).status_code == 404


def test_cancel_boundary_replay_and_slot_release(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    _, equipment = _setup_equipment()
    day = _booking_day()

    created = _create(client, headers, equipment, day=day, start="09:00", end="10:00",
                      purpose="边界测试")
    assert created.status_code == 200
    reservation_id = created.json()["data"]["reservation"]["id"]

    cancelled = client.put(f"/api/reservations/{reservation_id}/cancel",
                           headers=headers, json={"reason": "计划有变"})
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["replayed"] is False
    item = cancelled.json()["data"]["reservation"]
    assert item["status"] == "cancelled" and item["cancel_reason"] == "计划有变"
    assert item["cancellable"] is False
    assert item["cancel_block_reason"] == "status_not_cancellable"

    replay = client.put(f"/api/reservations/{reservation_id}/cancel", headers=headers)
    assert replay.status_code == 200
    assert replay.json()["data"]["replayed"] is True

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ResSlot)) == 0
        events = db.scalars(select(NotificationEvent.event_type)
                            .order_by(NotificationEvent.id)).all()
        assert events == ["reservation_created", "reservation_cancelled"]

    # 槽位释放后可再约同一时段
    rebook = _create(client, headers, equipment, day=day, start="09:00", end="10:00",
                     purpose="再次预约")
    assert rebook.status_code == 200


def test_cancel_deadline_and_status_rules(client):
    owner = make_user()
    headers = auth_headers(client, owner)
    _, equipment = _setup_equipment()
    now = utcnow().replace(microsecond=0)

    # 距开始不足 2 小时 → 409 cancel_deadline_passed（含 cancel_deadline）
    too_late = make_reservation(equipment, owner.id, now + timedelta(minutes=118),
                                now + timedelta(minutes=178))
    make_slot(too_late, equipment, owner.id, (now + timedelta(minutes=118)).astimezone(UTC))
    reply = client.put(f"/api/reservations/{too_late}/cancel", headers=headers)
    assert reply.status_code == 409
    data = reply.json()["data"]
    assert data["reason"] == "cancel_deadline_passed"
    assert data["cancel_deadline"] == iso_utc(now + timedelta(minutes=118) - timedelta(seconds=7200))

    # 距开始略多于 2 小时 → 允许
    in_time = make_reservation(equipment, owner.id, now + timedelta(minutes=122),
                               now + timedelta(minutes=182))
    make_slot(in_time, equipment, owner.id, (now + timedelta(minutes=122)).astimezone(UTC))
    reply = client.put(f"/api/reservations/{in_time}/cancel", headers=headers, json={"reason": "  "})
    assert reply.status_code == 200
    item = reply.json()["data"]["reservation"]
    assert item["cancel_reason"] is None  # 空白原因视为未填

    # 已批准可取消；使用中不可取消（含 status）
    approved = make_reservation(equipment, owner.id, _slot_utc(_booking_day(1), "09:00"),
                                _slot_utc(_booking_day(1), "10:00"), status="approved")
    assert client.put(f"/api/reservations/{approved}/cancel", headers=headers).status_code == 200

    in_use = make_reservation(equipment, owner.id, _slot_utc(_booking_day(2), "09:00"),
                              _slot_utc(_booking_day(2), "10:00"), status="in_use")
    reply = client.put(f"/api/reservations/{in_use}/cancel", headers=headers)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "status_not_cancellable", "status": "in_use"}


def test_unique_constraint_mapped_precisely(client, monkeypatch):
    headers = auth_headers(client, make_user())
    _, equipment = _setup_equipment()
    day = _booking_day()
    holder = make_user()
    start = _slot_utc(day, "09:00")
    end = _slot_utc(day, "10:00")
    reservation_id = make_reservation(equipment, holder.id, start, end)
    make_slot(reservation_id, equipment, holder.id, start)

    # 绕过预检直接触发唯一键，验证 IntegrityError → 原因码精准映射
    monkeypatch.setattr(reservation_service.repo, "equipment_slot_conflicts",
                        lambda db, equipment_id, starts: set())
    reply = _create(client, headers, equipment, day=day, start="09:00", end="10:00")
    assert reply.status_code == 409
    assert reply.json()["data"]["reason"] == "equipment_slot_conflict"


def test_notification_event_matches_sql_metadata():
    sql = SQL_PATH.read_text(encoding="utf-8")
    match = re.search(r"CREATE TABLE t_notification_event \((.*?)\n\) ENGINE", sql, re.S)
    assert match, "SQL 脚本缺少 t_notification_event"
    body = match.group(1)
    columns = set(re.findall(r"^  ([a-z_]+) [A-Z]", body, re.M))
    table = Base.metadata.tables["t_notification_event"]
    assert set(table.columns.keys()) == columns

    uniques = {tuple(c.strip() for c in cols.split(",")) for cols in re.findall(r"UNIQUE KEY \w+ \(([^)]*)\)", body)}
    primary = re.search(r"PRIMARY KEY \(([^)]*)\)", body)
    if primary:
        uniques.add(tuple(c.strip() for c in primary.group(1).split(",")))
    if re.search(r"^  ([a-z_]+) [A-Z][^\n]*PRIMARY KEY", body, re.M):
        uniques.add(("id",))
    orm_uniques = {tuple(column.name for column in constraint.columns) for constraint in table.constraints
                   if isinstance(constraint, (PrimaryKeyConstraint, UniqueConstraint))}
    assert orm_uniques == uniques
    assert "uq_notice_event_key" in body and "ix_notice_event_due" in body
    assert "fk_notice_event_res" in body and "ck_notice_event_status" in body

    reservation_sql = re.search(r"CREATE TABLE t_reservation \((.*?)\n\) ENGINE", sql, re.S).group(1)
    assert "ck_res_return" in reservation_sql
    assert any(getattr(constraint, "name", None) == "ck_res_return"
               for constraint in Reservation.__table__.constraints)


def test_unknown_integrity_error_returns_500(client, monkeypatch, caplog):
    """MJ-1：未知唯一键不属于业务冲突，须记日志并以 500 上抛，而非伪装 409。"""
    owner = make_user()
    headers = auth_headers(client, owner)
    _, equipment = _setup_equipment()
    holder = make_user()
    start = _slot_utc(_booking_day(), "09:00")
    end = _slot_utc(_booking_day(), "10:00")
    reservation_id = make_reservation(equipment, holder.id, start, end)
    make_slot(reservation_id, equipment, holder.id, start)
    monkeypatch.setattr(reservation_service, "unique_constraint_name", lambda exc: None)
    monkeypatch.setattr(reservation_service.repo, "equipment_slot_conflicts",
                        lambda db, equipment_id, starts: set())

    raw = TestClient(app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, logger="smartlab"):
        reply = raw.post("/api/reservations", headers=headers, json={
            "equipment_id": equipment, "date": _booking_day().isoformat(),
            "start_time": "09:00", "end_time": "10:00", "purpose": "未知约束",
            "request_key": "rk-unknown-key-01",
        })
    assert reply.status_code == 500
    body = reply.json()
    assert body["code"] == 500 and body["data"] is None
    assert any("Unexpected integrity error" in record.getMessage() and record.exc_info
               for record in caplog.records)


def test_user_slot_unique_violation_mapped(client, monkeypatch):
    owner = make_user()
    headers = auth_headers(client, owner)
    lab = make_lab()
    make_open_week(lab)
    target = make_equipment(lab)
    other = make_equipment(lab)
    day = _booking_day()
    start = _slot_utc(day, "09:00")
    end = _slot_utc(day, "10:00")
    reservation_id = make_reservation(other, owner.id, start, end)
    make_slot(reservation_id, other, owner.id, start)

    # 绕过本人槽位预检，直接触发 uq_slot_user_time
    monkeypatch.setattr(reservation_service.repo, "user_slot_conflicts",
                        lambda db, user_id, starts: set())
    reply = _create(client, headers, target, day=day, start="09:00", end="10:00")
    assert reply.status_code == 409
    assert reply.json()["data"]["reason"] == "user_slot_conflict"


def test_request_key_unique_violation_replays_or_conflicts(client, monkeypatch):
    """uq_res_user_request 唯一键兜底路径：同指纹重放，异指纹 409。"""
    owner = make_user()
    headers = auth_headers(client, owner)
    _, equipment = _setup_equipment()
    day = _booking_day()
    start = _slot_utc(day, "09:00")
    end = _slot_utc(day, "10:00")

    real_find = reservation_service.repo.find_request
    calls = {"n": 0}

    def find_missing_once(db, user_id, request_key):
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return real_find(db, user_id, request_key)

    # 同指纹 → 重放原记录
    replay_key = "rk" + uuid4().hex[:20]
    original_id = make_reservation(equipment, owner.id, start, end,
                                   request_key=replay_key, purpose="同指纹")
    monkeypatch.setattr(reservation_service.repo, "find_request", find_missing_once)
    reply = _create(client, headers, equipment, day=day, request_key=replay_key, purpose="同指纹")
    assert reply.status_code == 200
    data = reply.json()["data"]
    assert data["replayed"] is True and data["reservation"]["id"] == original_id

    # 异指纹 → 409 request_key_conflict
    calls["n"] = 0
    conflict_key = "rk" + uuid4().hex[:20]
    make_reservation(equipment, owner.id, start, end, request_key=conflict_key, purpose="历史用途")
    reply = _create(client, headers, equipment, day=day, request_key=conflict_key, purpose="新用途")
    assert reply.status_code == 409
    assert reply.json()["data"]["reason"] == "request_key_conflict"


def test_reservation_no_collision_maps_to_busy_409(client, monkeypatch):
    """Batch 3 遗留清理：uq_res_no 连续撞号耗尽重试后映射为 409 reservation_busy，而非 500。"""
    headers = auth_headers(client, make_user())
    _, equipment = _setup_equipment()
    collision = "R20260101-COLLISION"

    def fixed_reservation_no(_day):
        return collision

    # 两笔预约共用同一编号：第一笔占号成功；第二笔 SAVEPOINT 重试全部撞号 → 409。
    monkeypatch.setattr(reservation_service, "_reservation_no", fixed_reservation_no)
    assert _create(client, headers, equipment, day=_booking_day(),
                   start="09:00", end="10:00").status_code == 200
    reply = _create(client, headers, equipment, day=_booking_day(1),
                    start="09:00", end="10:00")
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "reservation_busy"}
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Reservation)) == 1


def test_cancel_lock_timeout_maps_to_reservation_busy(client, monkeypatch):
    owner = make_user()
    headers = auth_headers(client, owner)
    _, equipment = _setup_equipment()
    start = _slot_utc(_booking_day(), "09:00")
    end = _slot_utc(_booking_day(), "10:00")
    reservation_id = make_reservation(equipment, owner.id, start, end)

    def raise_locked(*args, **kwargs):
        raise OperationalError("SELECT ... FOR UPDATE", {}, Exception("database is locked"))

    monkeypatch.setattr(reservation_service.repo, "get_owned", raise_locked)
    reply = client.put(f"/api/reservations/{reservation_id}/cancel", headers=headers)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "reservation_busy"}


def test_my_list_exposes_local_cancel_deadline(client):
    """MJ-2：cancel_deadline_local 按实验室时区格式化，供界面直接展示。"""
    owner = make_user()
    headers = auth_headers(client, owner)
    _, equipment = _setup_equipment()

    reply = _create(client, headers, equipment, start="14:00", end="15:00")
    assert reply.status_code == 200
    day = date.fromisoformat(reply.json()["data"]["reservation"]["date"])
    expected = datetime.combine(day, time(12, 0), tzinfo=SH).strftime("%Y-%m-%d %H:%M")
    item = reply.json()["data"]["reservation"]
    assert item["cancel_deadline_local"] == expected
    assert item["cancel_deadline"].endswith("Z")

    listing = client.get("/api/reservations/my", headers=headers).json()["data"]["items"][0]
    assert listing["cancel_deadline_local"] == expected
    assert listing["cancellable"] is True
