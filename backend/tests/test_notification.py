"""M05 消息通知测试：元数据一致、Outbox 投递与重试、临近提醒、被动鉴权、消息 REST 与公告。"""

import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from app.core import rules
from app.core.database import Base, SessionLocal
from app.core.security import decode_token
from app.core.timeutil import UTC, iso_utc, utcnow
from app.models.entities import AuthSession, OperationLog, User
from app.models.enums import (
    AccountStatus,
    CATEGORY_EVENTS,
    EVENT_CATEGORY,
    NotificationEventType,
    ReservationStatus,
)
from app.models.notification import Notification, NotificationEvent
from app.models.reservation import Reservation
from app.repos import notification_repo
from app.services import notification_dispatcher
from tests.factories import (auth_headers, make_equipment, make_lab, make_reservation, make_user)

SH = ZoneInfo("Asia/Shanghai")
SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "smartlab_schema_mysql80.sql"
BACKEND_DIR = Path(__file__).resolve().parents[1]

NOW = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
START = datetime(2026, 12, 21, 1, 0, tzinfo=UTC)
END = datetime(2026, 12, 21, 3, 0, tzinfo=UTC)
WHEN = "2026-12-21 09:00–11:00"
START_LOCAL = "2026-12-21 09:00"
RES_NO = "R20261220-TEST0001"

_sql_log = {"active": False, "statements": [], "count": 0}


@event.listens_for(Engine, "before_cursor_execute")
def _track_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
    if _sql_log["active"]:
        _sql_log["statements"].append(statement)
        _sql_log["count"] += 1


@contextmanager
def _capture_sql():
    _sql_log.update(active=True, statements=[], count=0)
    try:
        yield _sql_log
    finally:
        _sql_log["active"] = False


def _base_payload(user_id: int, **overrides) -> dict:
    data = {
        "reservation_no": RES_NO,
        "user_id": user_id,
        "equipment_id": 1,
        "equipment_name": "数字示波器",
        "lab_id": 1,
        "lab_name": "软件工程实验室",
        "time_zone": "Asia/Shanghai",
        "start_at": iso_utc(START),
        "end_at": iso_utc(END),
    }
    data.update(overrides)
    return data


def _add_event(*, event_type: str, payload: dict, reservation_id: int | None = None,
               event_key: str | None = None, **fields) -> int:
    values = {
        "event_key": event_key or f"{event_type}:{uuid4().hex}",
        "event_type": event_type,
        "reservation_id": reservation_id,
        "payload": payload,
        "available_at": fields.pop("available_at", utcnow()),
    }
    values.update(fields)
    with SessionLocal.begin() as db:
        event = NotificationEvent(**values)
        db.add(event)
        db.flush()
        return event.id


def _seed_notification(*, user_id: int, event_type: str, created_at: datetime,
                       read_at: datetime | None = None, deleted_at: datetime | None = None,
                       reservation_id: int | None = None, title: str | None = None,
                       content: str | None = None) -> tuple[int, int]:
    with SessionLocal.begin() as db:
        event = NotificationEvent(
            event_key=f"{event_type}:{uuid4().hex}",
            event_type=event_type,
            reservation_id=reservation_id,
            payload={},
            status="sent",
            attempt_count=1,
            available_at=created_at,
            created_at=created_at,
            processed_at=created_at,
        )
        db.add(event)
        db.flush()
        notification = Notification(
            event_id=event.id,
            recipient_id=user_id,
            title=title or f"标题-{event_type}",
            content=content or f"正文-{event_type}",
            created_at=created_at,
            read_at=read_at,
            deleted_at=deleted_at,
        )
        db.add(notification)
        db.flush()
        return event.id, notification.id


def _event_messages(event_id: int) -> list[tuple[int, str, str]]:
    with SessionLocal() as db:
        rows = db.execute(
            select(Notification.recipient_id, Notification.title, Notification.content)
            .where(Notification.event_id == event_id)
            .order_by(Notification.id)
        ).all()
        return [(int(recipient_id), title, content) for recipient_id, title, content in rows]


def _notification_count() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Notification)) or 0


def test_notification_tables_match_sql_metadata():
    sql = SQL_PATH.read_text(encoding="utf-8")
    match = re.search(r"CREATE TABLE t_notification \((.*?)\n\) ENGINE", sql, re.S)
    assert match, "SQL 脚本缺少 t_notification"
    body = match.group(1)
    table = Base.metadata.tables["t_notification"]
    assert set(table.columns.keys()) == set(re.findall(r"^  ([a-z_]+) [A-Z]", body, re.M))
    for name in ("uq_notice_event_recipient", "ix_notice_recipient_list", "ix_notice_recipient_unread",
                 "fk_notice_event", "fk_notice_recipient"):
        assert name in body
    names = {getattr(constraint, "name", None) for constraint in table.constraints}
    names |= {index.name for index in table.indexes}
    assert {"uq_notice_event_recipient", "ix_notice_recipient_list", "ix_notice_recipient_unread",
            "fk_notice_event", "fk_notice_recipient"} <= names
    assert len(Base.metadata.tables) == 21
    assert set(EVENT_CATEGORY) == {item.value for item in NotificationEventType}
    assert set(CATEGORY_EVENTS) == {"reservation", "violation", "custody", "announcement"}
    assert {event for group in CATEGORY_EVENTS.values() for event in group} == set(EVENT_CATEGORY)


def test_all_event_types_deliver_expected_recipients_and_content():
    applicant = make_user("student", name="张同学")
    admin_active = make_user("admin", name="王管理")
    admin_other = make_user("admin", name="李管理")
    admin_disabled = make_user("admin", name="停用管理")
    teacher = make_user("teacher", name="赵老师")
    disabled_student = make_user("student", name="停用学生")
    with SessionLocal.begin() as db:
        db.get(User, admin_disabled.id).status = AccountStatus.DISABLED.value
        db.get(User, disabled_student.id).status = AccountStatus.DISABLED.value

    lab = make_lab(lab_name="软件工程实验室", time_zone="Asia/Shanghai")
    equipment = make_equipment(lab, equipment_name="数字示波器")
    reservation_id = make_reservation(
        equipment, applicant.id, START, END, reservation_no=RES_NO,
        status=ReservationStatus.APPROVED.value)
    base = _base_payload(applicant.id, equipment_id=equipment, lab_id=lab)
    equip = "「数字示波器」（软件工程实验室）"
    ident = f"张同学（{applicant.user_no}）"
    frozen_until = int(datetime(2027, 1, 20, 2, 0, tzinfo=UTC).timestamp())

    ids = {
        "created": _add_event(event_type="reservation_created", payload=base,
                              reservation_id=reservation_id, available_at=NOW),
        "cancelled": _add_event(event_type="reservation_cancelled", payload=base,
                                reservation_id=reservation_id, available_at=NOW),
        "cancelled_system": _add_event(
            event_type="reservation_cancelled",
            payload=dict(base, cancel_reason="设备维护停用"),
            reservation_id=reservation_id, available_at=NOW),
        "approved": _add_event(event_type="reservation_approved",
                               payload=dict(base, decision="approve", opinion="请按时使用"),
                               reservation_id=reservation_id, available_at=NOW),
        "rejected": _add_event(event_type="reservation_rejected",
                               payload=dict(base, decision="reject", opinion="时段冲突"),
                               reservation_id=reservation_id, available_at=NOW),
        "reminder": _add_event(event_type="reservation_reminder", payload=base,
                               reservation_id=reservation_id, available_at=NOW),
        "no_show": _add_event(event_type="reservation_no_show", payload=base,
                              reservation_id=reservation_id, available_at=NOW),
        "late_return": _add_event(event_type="reservation_late_return", payload=base,
                                  reservation_id=reservation_id, available_at=NOW),
        "frozen": _add_event(
            event_type="account_frozen",
            payload={"user_id": applicant.id, "violation_id": 1,
                     "violation_count": 3, "frozen_until": frozen_until},
            available_at=NOW),
        "unfrozen": _add_event(event_type="account_unfrozen",
                               payload={"user_id": applicant.id, "violation_id": 1},
                               available_at=NOW),
        "custody": _add_event(
            event_type="custody_released",
            payload=dict(base, received_at="2026-12-21T05:30:00Z"),
            reservation_id=reservation_id, available_at=NOW),
        "announcement": _add_event(
            event_type="system_announcement",
            payload={"title": "系统维护通知", "content": "本周六系统维护。"},
            reservation_id=None, available_at=NOW),
        "legacy": _add_event(
            event_type="reservation_approved",
            payload={key: value for key, value in dict(base, opinion="历史事件").items()
                     if key != "time_zone"},
            reservation_id=reservation_id, available_at=NOW),
        "kolkata": _add_event(
            event_type="reservation_approved",
            payload=dict(base, time_zone="Asia/Kolkata", opinion="异地时区"),
            reservation_id=reservation_id, available_at=NOW),
    }

    summary = notification_dispatcher.dispatch_notification_events(NOW)
    assert summary == {"sent": 14, "retried": 0, "failed": 0, "notifications": 21}

    assert _event_messages(ids["created"]) == [
        (applicant.id, "预约申请已提交",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}，已提交，等待管理员审批。"),
        (admin_active.id, "新的预约申请待审批",
         f"{ident}申请使用{equip}，{WHEN}，预约号{RES_NO}，请及时审批。"),
        (admin_other.id, "新的预约申请待审批",
         f"{ident}申请使用{equip}，{WHEN}，预约号{RES_NO}，请及时审批。"),
    ]
    assert _event_messages(ids["late_return"]) == [
        (applicant.id, "预约违约：逾期未归还",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}，超过结束后 30 分钟仍未归还，记违约 1 次，请尽快交回设备。"),
        (admin_active.id, "设备逾期未归还",
         f"{ident}使用的{equip}已逾期，设备暂停接单，请联系归还后在审批工作台确认。"),
        (admin_other.id, "设备逾期未归还",
         f"{ident}使用的{equip}已逾期，设备暂停接单，请联系归还后在审批工作台确认。"),
    ]
    assert _event_messages(ids["cancelled"]) == [
        (applicant.id, "预约已取消",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}已取消，占用时段已释放。"),
    ]
    assert _event_messages(ids["cancelled_system"]) == [
        (applicant.id, "预约已被系统取消",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}已被系统取消，取消原因：设备维护停用。"),
    ]
    assert _event_messages(ids["approved"]) == [
        (applicant.id, "预约已通过审批",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}已通过审批，请在开始前后 15 分钟内签到；审批意见：请按时使用。"),
    ]
    assert _event_messages(ids["rejected"]) == [
        (applicant.id, "预约未通过审批",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}未通过审批，驳回意见：时段冲突；占用时段已释放。"),
    ]
    assert _event_messages(ids["reminder"]) == [
        (applicant.id, "预约即将开始",
         f"{equip}将于{START_LOCAL}开始，请在开始前后 15 分钟内签到；距开始已不足 2 小时，无法自助取消。"),
    ]
    assert _event_messages(ids["no_show"]) == [
        (applicant.id, "预约违约：未按时签到",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}，未在开始后 15 分钟内签到，记违约 1 次；累计 3 次将冻结 30 天。"),
    ]
    assert _event_messages(ids["frozen"]) == [
        (applicant.id, "预约资格已冻结", "累计违约3次，预约资格冻结至2027-01-20 10:00。"),
    ]
    assert _event_messages(ids["unfrozen"]) == [
        (applicant.id, "预约资格已恢复", "管理员已解除冻结，可重新申请；违约记录保留。"),
    ]
    assert _event_messages(ids["custody"]) == [
        (applicant.id, "设备归还已确认",
         f"管理员已确认{equip}（{RES_NO}）实物归还，确认时间2026-12-21 13:30。"),
    ]
    announcement_messages = _event_messages(ids["announcement"])
    assert len(announcement_messages) == 4
    assert {recipient for recipient, _, _ in announcement_messages} == {
        applicant.id, admin_active.id, admin_other.id, teacher.id}
    assert all(title == "系统维护通知" and content == "本周六系统维护。"
               for _, title, content in announcement_messages)
    assert _event_messages(ids["legacy"]) == [
        (applicant.id, "预约已通过审批",
         f"您预约的{equip}，{WHEN}，预约号{RES_NO}已通过审批，请在开始前后 15 分钟内签到；审批意见：历史事件。"),
    ]
    assert _event_messages(ids["kolkata"]) == [
        (applicant.id, "预约已通过审批",
         f"您预约的{equip}，2026-12-21 06:30–08:30，预约号{RES_NO}已通过审批，请在开始前后 15 分钟内签到；审批意见：异地时区。"),
    ]
    with SessionLocal() as db:
        all_recipients = set(db.scalars(select(Notification.recipient_id)).all())
        assert admin_disabled.id not in all_recipients
        assert disabled_student.id not in all_recipients


def test_admin_applicant_is_not_duplicated():
    admin_applicant = make_user("admin", name="陈管理")
    other_admin = make_user("admin", name="周管理")
    disabled_admin = make_user("admin", name="停用管理")
    with SessionLocal.begin() as db:
        db.get(User, disabled_admin.id).status = AccountStatus.DISABLED.value
    lab = make_lab()
    equipment = make_equipment(lab)
    reservation_id = make_reservation(
        equipment, admin_applicant.id, START, END, reservation_no=RES_NO,
        status=ReservationStatus.APPROVED.value)
    event_id = _add_event(
        event_type="reservation_created",
        payload=_base_payload(admin_applicant.id, equipment_id=equipment, lab_id=lab),
        reservation_id=reservation_id, available_at=NOW)
    summary = notification_dispatcher.dispatch_notification_events(NOW)
    assert summary == {"sent": 1, "retried": 0, "failed": 0, "notifications": 2}
    assert [(recipient, title) for recipient, title, _ in _event_messages(event_id)] == [
        (admin_applicant.id, "预约申请已提交"),
        (other_admin.id, "新的预约申请待审批"),
    ]


def test_dispatch_is_idempotent():
    applicant = make_user()
    lab = make_lab()
    equipment = make_equipment(lab)
    reservation_id = make_reservation(
        equipment, applicant.id, START, END, reservation_no=RES_NO,
        status=ReservationStatus.APPROVED.value)
    event_id = _add_event(
        event_type="reservation_approved",
        payload=_base_payload(applicant.id, equipment_id=equipment, lab_id=lab),
        reservation_id=reservation_id, available_at=NOW)
    first = notification_dispatcher.dispatch_notification_events(NOW)
    assert first == {"sent": 1, "retried": 0, "failed": 0, "notifications": 1}
    second = notification_dispatcher.dispatch_notification_events(NOW)
    assert second == {"sent": 0, "retried": 0, "failed": 0, "notifications": 0}
    assert _notification_count() == 1

    with SessionLocal.begin() as db:
        event = db.get(NotificationEvent, event_id)
        event.status = "pending"
        event.available_at = NOW
        event.locked_until = None
        event.attempt_count = 0

    third = notification_dispatcher.dispatch_notification_events(NOW)
    assert third == {"sent": 1, "retried": 0, "failed": 0, "notifications": 0}
    assert _notification_count() == 1
    with SessionLocal() as db:
        event = db.get(NotificationEvent, event_id)
        assert event.status == "sent"
        assert event.processed_at == NOW
        assert event.locked_until is None


def test_failed_delivery_backoff_and_isolation(monkeypatch):
    applicant = make_user()
    failing_id = _add_event(
        event_type="account_frozen",
        payload={"user_id": applicant.id, "violation_count": 3, "frozen_until": 1},
        available_at=NOW)
    good_id = _add_event(
        event_type="account_unfrozen",
        payload={"user_id": applicant.id},
        available_at=NOW)
    original = notification_dispatcher._resolve_messages

    def broken(db, event, now):
        if event.id == failing_id:
            raise RuntimeError("render boom")
        return original(db, event, now)

    monkeypatch.setattr(notification_dispatcher, "_resolve_messages", broken)

    first = notification_dispatcher.dispatch_notification_events(NOW)
    assert first == {"sent": 1, "retried": 1, "failed": 0, "notifications": 1}
    with SessionLocal() as db:
        event = db.get(NotificationEvent, failing_id)
        assert (event.status, event.attempt_count) == ("pending", 1)
        assert event.available_at == NOW + timedelta(seconds=60)
        assert event.locked_until is None
        assert db.get(NotificationEvent, good_id).status == "sent"

    next_available = NOW + timedelta(seconds=60)
    assert notification_dispatcher.dispatch_notification_events(
        next_available - timedelta(seconds=1)) == {"sent": 0, "retried": 0, "failed": 0, "notifications": 0}

    for attempt, backoff in ((2, 120), (3, 240), (4, 480)):
        cursor = next_available
        result = notification_dispatcher.dispatch_notification_events(cursor)
        assert result == {"sent": 0, "retried": 1, "failed": 0, "notifications": 0}
        with SessionLocal() as db:
            event = db.get(NotificationEvent, failing_id)
            assert event.status == "pending" and event.attempt_count == attempt
            assert event.available_at == cursor + timedelta(seconds=backoff)
            assert event.locked_until is None
            next_available = event.available_at

    cursor = next_available
    final = notification_dispatcher.dispatch_notification_events(cursor)
    assert final == {"sent": 0, "retried": 0, "failed": 1, "notifications": 0}
    with SessionLocal() as db:
        event = db.get(NotificationEvent, failing_id)
        assert event.status == "failed" and event.attempt_count == 5
        assert event.processed_at == cursor and event.locked_until is None

    unknown_at = cursor + timedelta(seconds=1)
    unknown_id = _add_event(event_type="mystery_event", payload={}, available_at=unknown_at)
    unknown = notification_dispatcher.dispatch_notification_events(unknown_at)
    assert unknown == {"sent": 0, "retried": 0, "failed": 1, "notifications": 0}
    with SessionLocal() as db:
        event = db.get(NotificationEvent, unknown_id)
        assert event.status == "failed" and event.attempt_count == 1
        assert event.processed_at == unknown_at and event.locked_until is None


def test_expired_processing_lease_is_reclaimed():
    applicant = make_user()
    expired_id = _add_event(
        event_type="account_unfrozen", payload={"user_id": applicant.id},
        available_at=NOW - timedelta(minutes=5), status="processing",
        locked_until=NOW - timedelta(seconds=1), attempt_count=1)
    active_id = _add_event(
        event_type="account_unfrozen", payload={"user_id": applicant.id},
        available_at=NOW - timedelta(minutes=5), status="processing",
        locked_until=NOW + timedelta(seconds=60), attempt_count=1)
    result = notification_dispatcher.dispatch_notification_events(NOW)
    assert result == {"sent": 1, "retried": 0, "failed": 0, "notifications": 1}
    with SessionLocal() as db:
        expired = db.get(NotificationEvent, expired_id)
        assert expired.status == "sent" and expired.attempt_count == 2
        assert expired.locked_until is None and expired.processed_at == NOW
        active = db.get(NotificationEvent, active_id)
        assert active.status == "processing" and active.attempt_count == 1


def test_scan_upcoming_reminders_and_cancel_skip():
    applicant = make_user()
    lab = make_lab(time_zone="Asia/Shanghai")
    equipment = make_equipment(lab, equipment_name="数字示波器")
    due_one = make_reservation(
        equipment, applicant.id, NOW + timedelta(hours=1), NOW + timedelta(hours=2),
        reservation_no="RREM-1", status=ReservationStatus.APPROVED.value)
    make_reservation(
        equipment, applicant.id, NOW + timedelta(hours=3), NOW + timedelta(hours=4),
        reservation_no="RREM-2", status=ReservationStatus.APPROVED.value)
    make_reservation(
        equipment, applicant.id, NOW + timedelta(hours=1), NOW + timedelta(hours=2),
        reservation_no="RREM-3", status=ReservationStatus.PENDING.value)
    make_reservation(
        equipment, applicant.id, NOW - timedelta(minutes=30), NOW + timedelta(minutes=30),
        reservation_no="RREM-4", status=ReservationStatus.APPROVED.value)

    assert notification_dispatcher.scan_upcoming_reminders(NOW) == 1
    with SessionLocal() as db:
        events = db.scalars(select(NotificationEvent).where(
            NotificationEvent.event_type == "reservation_reminder")).all()
        assert len(events) == 1
        event = events[0]
        assert event.event_key == f"reservation_reminder:{due_one}"
        assert event.reservation_id == due_one
        assert event.payload["time_zone"] == "Asia/Shanghai"
        assert event.payload["reservation_no"] == "RREM-1"
        assert event.available_at == NOW
    assert notification_dispatcher.scan_upcoming_reminders(NOW) == 0

    first_dispatch = notification_dispatcher.dispatch_notification_events(NOW)
    assert first_dispatch == {"sent": 1, "retried": 0, "failed": 0, "notifications": 1}
    with SessionLocal() as db:
        note = db.scalar(select(Notification).where(Notification.event_id == event.id))
        assert note.recipient_id == applicant.id
        assert note.title == "预约即将开始"
        start_local = (NOW + timedelta(hours=1)).astimezone(SH).strftime("%Y-%m-%d %H:%M")
        assert f"「数字示波器」（软件工程实验室）将于{start_local}开始" in note.content

    cancelled_id = make_reservation(
        equipment, applicant.id, NOW + timedelta(hours=1, minutes=30),
        NOW + timedelta(hours=2, minutes=30), reservation_no="RREM-5",
        status=ReservationStatus.APPROVED.value)
    assert notification_dispatcher.scan_upcoming_reminders(NOW) == 1
    with SessionLocal.begin() as db:
        db.get(Reservation, cancelled_id).status = ReservationStatus.CANCELLED.value
    cancel_dispatch = notification_dispatcher.dispatch_notification_events(NOW)
    assert cancel_dispatch == {"sent": 1, "retried": 0, "failed": 0, "notifications": 0}
    with SessionLocal() as db:
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_reminder:{cancelled_id}"))
        assert event.status == "sent"
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.event_id == event.id)) == 0

    started_later = make_reservation(
        equipment, applicant.id, NOW + timedelta(hours=1), NOW + timedelta(hours=2),
        reservation_no="RREM-6", status=ReservationStatus.APPROVED.value)
    assert notification_dispatcher.scan_upcoming_reminders(NOW) == 1
    late_dispatch = notification_dispatcher.dispatch_notification_events(NOW + timedelta(hours=2))
    assert late_dispatch == {"sent": 1, "retried": 0, "failed": 0, "notifications": 0}
    with SessionLocal() as db:
        event = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_reminder:{started_later}"))
        assert event.status == "sent"
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.event_id == event.id)) == 0


def test_passive_auth_unread_count_does_not_extend_session_or_renew_token(client):
    account = make_user("student", name="张同学")
    headers = auth_headers(client, account)
    token = headers["Authorization"].split()[1]
    sid = decode_token(token)["sid"]
    now = int(time.time())
    with SessionLocal.begin() as db:
        db.get(AuthSession, sid).last_activity_at = now - 600

    with _capture_sql() as log:
        reply = client.get("/api/notifications/unread-count", headers=headers)
    assert reply.status_code == 200, reply.text
    assert reply.json()["data"] == {"unread_count": 0, "latest_id": 0}
    assert "X-SmartLab-Token" not in reply.headers
    with SessionLocal() as db:
        assert db.get(AuthSession, sid).last_activity_at == now - 600
    assert log["count"] > 0
    normalized = [statement.lstrip().upper() for statement in log["statements"]]
    assert not any(item.startswith(("BEGIN IMMEDIATE", "UPDATE", "INSERT", "DELETE"))
                   for item in normalized), log["statements"]

    control = client.get("/api/notifications", headers=headers)
    assert control.status_code == 200
    assert "X-SmartLab-Token" in control.headers
    with SessionLocal() as db:
        assert db.get(AuthSession, sid).last_activity_at >= int(time.time()) - 1

    with SessionLocal.begin() as db:
        db.get(AuthSession, sid).last_activity_at = int(time.time()) - 1801
    expired = client.get("/api/notifications/unread-count", headers=headers)
    assert expired.status_code == 401
    assert "X-SmartLab-Token" not in expired.headers

    fresh_headers = auth_headers(client, account)
    with SessionLocal.begin() as db:
        db.get(User, account.id).status = AccountStatus.DISABLED.value
    disabled = client.get("/api/notifications/unread-count", headers=fresh_headers)
    assert disabled.status_code == 403
    assert disabled.json()["data"] == {"reason": "account_disabled"}
    assert "X-SmartLab-Token" not in disabled.headers


def test_list_filters_pagination_and_no_n_plus_one(client):
    user = make_user("student")
    other = make_user("student")
    headers = auth_headers(client, user)
    lab = make_lab()
    equipment = make_equipment(lab)
    reservation_id = make_reservation(
        equipment, user.id, START, END, reservation_no=RES_NO,
        status=ReservationStatus.APPROVED.value)
    base_time = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
    event_types = ["reservation_approved", "reservation_no_show", "custody_released", "system_announcement"]
    seeded = []
    for index in range(25):
        event_type = event_types[index % len(event_types)]
        created_at = base_time + timedelta(minutes=index)
        read_at = created_at + timedelta(seconds=30) if index % 3 == 0 else None
        _, notification_id = _seed_notification(
            user_id=user.id, event_type=event_type, created_at=created_at,
            read_at=read_at, reservation_id=reservation_id if index == 0 else None)
        seeded.append({"id": notification_id, "event_type": event_type,
                       "created_at": created_at, "read": read_at is not None})
    _seed_notification(user_id=user.id, event_type="reservation_approved",
                       created_at=base_time + timedelta(minutes=99),
                       deleted_at=base_time + timedelta(minutes=100))
    _seed_notification(user_id=other.id, event_type="reservation_approved",
                       created_at=base_time + timedelta(minutes=101))

    expected_unread = sum(1 for item in seeded if not item["read"])
    expected_latest = max(item["id"] for item in seeded)
    expected_sorted = sorted(seeded, key=lambda item: (item["created_at"], item["id"]), reverse=True)

    first = client.get("/api/notifications", headers=headers)
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert (data["total"], data["page"], data["page_size"]) == (25, 1, 20)
    assert data["unread_count"] == expected_unread
    assert data["latest_id"] == expected_latest
    assert [item["id"] for item in data["items"]] == [item["id"] for item in expected_sorted[:20]]
    top = data["items"][0]
    assert set(top) == {"id", "type", "event_type", "title", "content", "reservation_id",
                        "is_read", "read_at", "created_at", "created_at_local"}
    assert top["event_type"] == "reservation_approved" and top["type"] == "reservation"
    assert top["reservation_id"] is None and top["is_read"] is True and top["read_at"] is not None
    assert top["created_at"] == iso_utc(base_time + timedelta(minutes=24))
    assert top["created_at_local"] == "2026-12-20 10:24"

    second = client.get("/api/notifications", headers=headers, params={"page": 2})
    page_two = second.json()["data"]
    assert page_two["total"] == 25 and page_two["page"] == 2
    assert [item["id"] for item in page_two["items"]] == [item["id"] for item in expected_sorted[20:]]
    oldest = page_two["items"][-1]
    assert oldest["id"] == seeded[0]["id"] and oldest["reservation_id"] == reservation_id
    assert oldest["type"] == "reservation" and oldest["is_read"] is True

    unread = client.get("/api/notifications", headers=headers,
                        params={"is_read": "false", "page_size": 50}).json()["data"]
    assert unread["total"] == expected_unread
    assert [item["id"] for item in unread["items"]] == [
        item["id"] for item in expected_sorted if not item["read"]]
    assert all(not item["is_read"] for item in unread["items"])
    read = client.get("/api/notifications", headers=headers,
                      params={"is_read": "true", "page_size": 50}).json()["data"]
    assert read["total"] == 25 - expected_unread
    assert all(item["is_read"] for item in read["items"])

    category_events = {
        "reservation": {"reservation_approved"},
        "violation": {"reservation_no_show"},
        "custody": {"custody_released"},
        "announcement": {"system_announcement"},
    }
    for category, events in category_events.items():
        result = client.get("/api/notifications", headers=headers,
                            params={"type": category, "page_size": 50}).json()["data"]
        expected = [item["id"] for item in expected_sorted if item["event_type"] in events]
        assert result["total"] == len(expected)
        assert [item["id"] for item in result["items"]] == expected
        assert all(item["type"] == category for item in result["items"])
    combined = client.get("/api/notifications", headers=headers,
                          params={"type": "reservation", "is_read": "false",
                                  "page_size": 50}).json()["data"]
    assert combined["total"] == sum(
        1 for item in seeded if item["event_type"] == "reservation_approved" and not item["read"])

    small_user = make_user("student")
    small_headers = auth_headers(client, small_user)
    for index in range(5):
        _seed_notification(user_id=small_user.id, event_type="reservation_approved",
                           created_at=base_time + timedelta(minutes=index))
    client.get("/api/notifications/unread-count", headers=small_headers)
    client.get("/api/notifications/unread-count", headers=headers)
    with _capture_sql() as small_log:
        small_reply = client.get("/api/notifications", headers=small_headers, params={"page_size": 50})
    with _capture_sql() as large_log:
        large_reply = client.get("/api/notifications", headers=headers, params={"page_size": 50})
    assert small_reply.status_code == large_reply.status_code == 200
    assert len(small_reply.json()["data"]["items"]) == 5
    assert len(large_reply.json()["data"]["items"]) == 25
    assert small_log["count"] == large_log["count"]
    assert small_log["count"] >= 3

    assert client.get("/api/notifications").status_code == 401
    for params in ({"page": 0}, {"page": 100001}, {"page_size": 0}, {"page_size": 51},
                   {"type": "bogus"}, {"is_read": "maybe"}):
        bad = client.get("/api/notifications", headers=headers, params=params)
        assert bad.status_code == 400, (params, bad.text)


def test_single_mark_read_idempotent_and_404_isolation(client):
    owner = make_user("student")
    other = make_user("student")
    headers = auth_headers(client, owner)
    other_headers = auth_headers(client, other)
    when = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
    _, owned_id = _seed_notification(user_id=owner.id, event_type="reservation_approved", created_at=when)
    _seed_notification(user_id=owner.id, event_type="reservation_approved", created_at=when)
    _, other_id = _seed_notification(user_id=other.id, event_type="reservation_approved", created_at=when)
    _, deleted_id = _seed_notification(
        user_id=owner.id, event_type="reservation_approved", created_at=when,
        deleted_at=when + timedelta(minutes=1))

    reply = client.put(f"/api/notifications/{owned_id}/read", headers=headers)
    assert reply.status_code == 200, reply.text
    data = reply.json()["data"]
    assert data["unread_count"] == 1
    item = data["notification"]
    assert item["id"] == owned_id and item["is_read"] is True and item["read_at"] is not None
    first_read_at = item["read_at"]
    with SessionLocal() as db:
        stored = db.get(Notification, owned_id).read_at
        assert stored is not None and iso_utc(stored) == first_read_at

    replay = client.put(f"/api/notifications/{owned_id}/read", headers=headers)
    assert replay.status_code == 200
    assert replay.json()["data"]["unread_count"] == 1
    assert replay.json()["data"]["notification"]["read_at"] == first_read_at

    for target in (other_id, 999999, deleted_id):
        denied = client.put(f"/api/notifications/{target}/read", headers=headers)
        assert denied.status_code == 404
        assert denied.json()["data"] == {"reason": "notification_not_found"}
    with SessionLocal() as db:
        assert db.get(Notification, other_id).read_at is None
    assert client.put("/api/notifications/0/read", headers=headers).status_code == 400
    assert client.put(f"/api/notifications/{1 << 63}/read", headers=headers).status_code == 400
    assert client.put(f"/api/notifications/{other_id}/read", headers=other_headers).status_code == 200
    assert client.put(f"/api/notifications/{owned_id}/read").status_code == 401


def test_batch_and_all_read_only_affect_self(client):
    user = make_user("student")
    other = make_user("student")
    headers = auth_headers(client, user)
    other_headers = auth_headers(client, other)
    when = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
    own_ids = [_seed_notification(user_id=user.id, event_type="reservation_approved",
                                  created_at=when)[1] for _ in range(3)]
    other_ids = [_seed_notification(user_id=other.id, event_type="reservation_approved",
                                    created_at=when)[1] for _ in range(2)]

    reply = client.put("/api/notifications/read-batch", headers=headers,
                       json={"ids": [own_ids[0], own_ids[0], own_ids[1], 999999, other_ids[0]]})
    assert reply.status_code == 200, reply.text
    assert reply.json()["data"] == {"updated": 2, "unread_count": 1}
    with SessionLocal() as db:
        assert db.get(Notification, own_ids[0]).read_at is not None
        assert db.get(Notification, own_ids[1]).read_at is not None
        assert db.get(Notification, own_ids[2]).read_at is None
        assert all(db.get(Notification, other_id).read_at is None for other_id in other_ids)

    for body in ({"ids": []}, {"ids": [0]}, {"ids": list(range(1, 102))},
                 {"ids": [1 << 63]}, {"ids": [1], "extra": 1}):
        bad = client.put("/api/notifications/read-batch", headers=headers, json=body)
        assert bad.status_code == 400, (body, bad.text)

    all_reply = client.put("/api/notifications/read-all", headers=headers)
    assert all_reply.status_code == 200
    assert all_reply.json()["data"] == {"updated": 1, "unread_count": 0}
    assert client.put("/api/notifications/read-all", headers=headers).json()["data"] == {
        "updated": 0, "unread_count": 0}
    with SessionLocal() as db:
        assert all(db.get(Notification, own_id).read_at is not None for own_id in own_ids)
        assert all(db.get(Notification, other_id).read_at is None for other_id in other_ids)

    other_unread = client.get("/api/notifications/unread-count", headers=other_headers).json()["data"]
    assert other_unread == {"unread_count": 2, "latest_id": max(other_ids)}
    assert client.put("/api/notifications/read-batch", json={"ids": [1]}).status_code == 401
    assert client.put("/api/notifications/read-all").status_code == 401


def test_notification_write_lock_timeout_returns_409(client, monkeypatch):
    user = make_user("student")
    headers = auth_headers(client, user)
    when = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
    _, notification_id = _seed_notification(
        user_id=user.id, event_type="reservation_approved", created_at=when)

    def raise_locked(*_args, **_kwargs):
        raise OperationalError("SELECT t_notification", {}, Exception("database is locked"))

    monkeypatch.setattr(notification_repo, "owned_row", raise_locked)
    reply = client.put(f"/api/notifications/{notification_id}/read", headers=headers)
    assert reply.status_code == 409
    assert reply.json()["data"] == {"reason": "reservation_busy"}


def test_soft_delete_is_per_recipient(client):
    first = make_user("student")
    second = make_user("student")
    first_headers = auth_headers(client, first)
    second_headers = auth_headers(client, second)
    when = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
    with SessionLocal.begin() as db:
        event = NotificationEvent(
            event_key=f"system_announcement:{uuid4().hex}", event_type="system_announcement",
            reservation_id=None, payload={"title": "公告", "content": "内容"},
            status="sent", attempt_count=1, available_at=when, created_at=when, processed_at=when)
        db.add(event)
        db.flush()
        first_note = Notification(event_id=event.id, recipient_id=first.id,
                                  title="公告", content="内容", created_at=when)
        second_note = Notification(event_id=event.id, recipient_id=second.id,
                                   title="公告", content="内容", created_at=when)
        db.add_all([first_note, second_note])
        db.flush()
        first_id, second_id = first_note.id, second_note.id

    deleted = client.delete(f"/api/notifications/{first_id}", headers=first_headers)
    assert deleted.status_code == 200
    assert deleted.json()["data"] == {"id": first_id, "unread_count": 0}
    with SessionLocal() as db:
        assert db.get(Notification, first_id).deleted_at is not None
        assert db.get(Notification, second_id).deleted_at is None

    assert client.get("/api/notifications", headers=first_headers).json()["data"]["total"] == 0
    assert client.get("/api/notifications/unread-count", headers=first_headers).json()["data"] == {
        "unread_count": 0, "latest_id": 0}
    second_list = client.get("/api/notifications", headers=second_headers).json()["data"]
    assert second_list["total"] == 1
    assert second_list["items"][0]["id"] == second_id
    assert second_list["unread_count"] == 1

    assert client.delete(f"/api/notifications/{first_id}", headers=first_headers).status_code == 404
    cross = client.delete(f"/api/notifications/{second_id}", headers=first_headers)
    assert cross.status_code == 404
    assert cross.json()["data"] == {"reason": "notification_not_found"}
    assert client.put(f"/api/notifications/{second_id}/read", headers=second_headers).status_code == 200
    assert client.get("/api/notifications", headers=second_headers).json()["data"]["unread_count"] == 0


def test_announcements_permissions_validation_dispatch(client):
    student = make_user("student")
    teacher = make_user("teacher")
    admin = make_user("admin")
    disabled = make_user("student")
    with SessionLocal.begin() as db:
        db.get(User, disabled.id).status = AccountStatus.DISABLED.value
    student_headers = auth_headers(client, student)
    admin_headers = auth_headers(client, admin)

    denied = client.post("/api/admin/announcements", headers=student_headers,
                         json={"title": "通知", "content": "内容"})
    assert denied.status_code == 403
    with SessionLocal() as db:
        audit = db.scalar(select(OperationLog).where(OperationLog.action == "permission_denied")
                          .order_by(OperationLog.id.desc()))
        assert audit is not None and audit.actor_id == student.id and audit.result == "admin"
    assert client.post("/api/admin/announcements",
                       json={"title": "通知", "content": "内容"}).status_code == 401

    bad_forms = [
        {"title": "   ", "content": "内容"},
        {"title": "标" * 51, "content": "内容"},
        {"title": "标题", "content": ""},
        {"title": "标题", "content": "   "},
        {"title": "标题", "content": "文" * 501},
        {"title": "标题"},
        {"title": "标题", "content": "内容", "extra": "x"},
    ]
    for form in bad_forms:
        bad = client.post("/api/admin/announcements", headers=admin_headers, json=form)
        assert bad.status_code == 400, (form, bad.text)
        assert bad.json()["data"]["errors"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(NotificationEvent).where(
            NotificationEvent.event_type == "system_announcement")) == 0

    reply = client.post(
        "/api/admin/announcements", headers=admin_headers,
        json={"title": "  实验室维护通知  ", "content": "  本周六 8:00 系统维护。  "})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["message"] == "公告已发布，约 1 分钟内送达"
    data = body["data"]
    assert data["title"] == "实验室维护通知"
    assert data["content"] == "本周六 8:00 系统维护。"
    assert data["status"] == "pending" and isinstance(data["announcement_id"], int)
    assert data["created_at"].endswith("Z") and len(data["created_at_local"]) == 16
    with SessionLocal() as db:
        event = db.get(NotificationEvent, data["announcement_id"])
        assert event is not None
        assert event.event_type == "system_announcement" and event.status == "pending"
        assert event.reservation_id is None
        assert event.event_key.startswith("system_announcement:")
        assert event.payload == {"title": "实验室维护通知", "content": "本周六 8:00 系统维护。"}
        audit = db.scalar(select(OperationLog).where(OperationLog.action == "announcement_publish"))
        assert audit is not None and audit.actor_id == admin.id
        assert audit.target_type == "notification_event" and audit.target_id == str(event.id)
        assert audit.detail == "实验室维护通知"
        available_at = event.available_at

    summary = notification_dispatcher.dispatch_notification_events(available_at)
    assert summary == {"sent": 1, "retried": 0, "failed": 0, "notifications": 3}
    expected_recipients = {student.id, teacher.id, admin.id}
    with SessionLocal() as db:
        notes = db.scalars(select(Notification).where(
            Notification.event_id == data["announcement_id"])).all()
        assert {note.recipient_id for note in notes} == expected_recipients
        assert all(note.title == "实验室维护通知" and note.content == "本周六 8:00 系统维护。"
                   for note in notes)


def test_job_cli_runs_three_steps_and_is_repeatable(client):
    assert rules.REMINDER_LEAD_SECONDS == 7200
    assert rules.NOTIFY_INTERVAL_SECONDS == 30
    assert rules.NOTIFY_BATCH_LIMIT == 200
    assert rules.NOTIFY_MAX_ATTEMPTS == 5
    assert rules.NOTIFY_LEASE_SECONDS == 120
    assert rules.NOTIFY_BACKOFF_BASE_SECONDS == 60
    assert rules.NOTIFY_BACKOFF_MAX_SECONDS == 1800

    applicant = make_user("student")
    lab = make_lab()
    equipment = make_equipment(lab)
    start = utcnow() + timedelta(hours=1)
    reservation_id = make_reservation(
        equipment, applicant.id, start, start + timedelta(hours=1),
        reservation_no="RCLI-1", status=ReservationStatus.APPROVED.value)
    _add_event(event_type="account_unfrozen", payload={"user_id": applicant.id},
               available_at=utcnow() - timedelta(seconds=1))

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    outputs = []
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, "-m", "app.jobs.scan"], cwd=BACKEND_DIR,
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "扫描完成" in result.stdout and "no_show" in result.stdout
        assert "临近提醒" in result.stdout and "通知投递" in result.stdout
        outputs.append(result.stdout)
    assert "临近提醒新建 1 条事件" in outputs[0]
    assert "临近提醒新建 0 条事件" in outputs[1]
    assert _notification_count() == 2
    with SessionLocal() as db:
        reminder = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_key == f"reservation_reminder:{reservation_id}"))
        assert reminder is not None and reminder.status == "sent"
        unfrozen = db.scalar(select(NotificationEvent).where(
            NotificationEvent.event_type == "account_unfrozen"))
        assert unfrozen is not None and unfrozen.status == "sent"
