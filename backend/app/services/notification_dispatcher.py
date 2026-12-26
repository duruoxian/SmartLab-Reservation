"""M05 Outbox 消费者与临近提醒：领取通知事件、渲染站内消息并写入 t_notification。

投递以独立短事务领取（status=pending/过期 processing → processing，租约 120 秒），
再以独立事务解析接收人、渲染文本并批量写入；唯一键 (event_id, recipient_id) 兜底幂等。
失败按 attempt_count 指数退避回 pending，达到上限或未知事件类型置 failed。
"""

from datetime import datetime, timedelta

from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import rules
from app.core.database import SessionLocal, begin_write
from app.core.db_errors import unique_constraint_name
from app.core.logging import get_logger
from app.core.security import ADMIN
from app.core.timeutil import UTC, as_utc, to_local, utcnow, zone
from app.models.entities import User
from app.models.enums import (
    AccountStatus,
    EVENT_CATEGORY,
    NotificationEventStatus,
    NotificationEventType,
    ReservationStatus,
)
from app.models.notification import Notification, NotificationEvent
from app.models.reservation import Reservation
from app.repos import approval_repo
from app.services.reservation_service import notification_payload

logger = get_logger(__name__)


class UnknownEventTypeError(Exception):
    """事件类型不在已知枚举内：直接置 failed，不重试。"""


def _parse_time(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def _payload_zone(payload: dict):
    try:
        return zone(payload.get("time_zone") or rules.APP_TIME_ZONE)
    except ValueError:
        return zone(rules.APP_TIME_ZONE)


def _payload_user_id(payload: dict) -> int | None:
    value = payload.get("user_id")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _format_when(payload: dict) -> str:
    tz = _payload_zone(payload)
    start = _parse_time(payload.get("start_at"))
    end = _parse_time(payload.get("end_at"))
    if start is None:
        return ""
    start_text = to_local(start, tz).strftime("%Y-%m-%d %H:%M")
    end_text = to_local(end, tz).strftime("%H:%M") if end is not None else ""
    return f"{start_text}–{end_text}"


def _format_start_local(payload: dict) -> str:
    start = _parse_time(payload.get("start_at"))
    if start is None:
        return ""
    return to_local(start, _payload_zone(payload)).strftime("%Y-%m-%d %H:%M")


def _equipment_label(payload: dict) -> str:
    return f"「{payload.get('equipment_name') or ''}」（{payload.get('lab_name') or ''}）"


def _identity(user: User | None) -> str:
    if user is None:
        return "申请人"
    return f"{user.name}（{user.user_no}）"


def _enabled_admins(db: Session, exclude_id: int | None) -> list[int]:
    rows = db.scalars(
        select(User).where(User.role == ADMIN, User.status == AccountStatus.ENABLED.value)
        .order_by(User.id)
    )
    return [user.id for user in rows if user.id != exclude_id]


def _reminder_still_valid(db: Session, event: NotificationEvent, now: datetime) -> bool:
    if event.reservation_id is None:
        return False
    reservation = db.get(Reservation, event.reservation_id)
    return (reservation is not None
            and reservation.status == ReservationStatus.APPROVED.value
            and reservation.start_at > now)


def _resolve_messages(db: Session, event: NotificationEvent,
                      now: datetime) -> list[tuple[int, str, str]]:
    payload = event.payload or {}
    event_type = event.event_type
    if event_type not in EVENT_CATEGORY:
        raise UnknownEventTypeError(event_type)

    no = payload.get("reservation_no") or ""
    eq = _equipment_label(payload)
    when = _format_when(payload)

    if event_type == NotificationEventType.TEACHING_FEEDBACK.value:
        recipient = _payload_user_id(payload)
        return [(recipient, payload["title"], payload["content"])] if recipient is not None else []

    if event_type == NotificationEventType.SYSTEM_ANNOUNCEMENT.value:
        title = str(payload.get("title") or "")
        content = str(payload.get("content") or "")
        recipients = db.scalars(
            select(User.id).where(User.status == AccountStatus.ENABLED.value).order_by(User.id)
        ).all()
        return [(int(recipient_id), title, content) for recipient_id in recipients]

    if event_type == NotificationEventType.ACCOUNT_FROZEN.value:
        recipient_id = _payload_user_id(payload)
        if recipient_id is None:
            return []
        frozen_until = payload.get("frozen_until")
        frozen_local = ""
        if frozen_until is not None:
            tz = zone(rules.APP_TIME_ZONE)
            frozen_local = to_local(datetime.fromtimestamp(int(frozen_until), UTC), tz).strftime(
                "%Y-%m-%d %H:%M")
        return [(
            recipient_id, "预约资格已冻结",
            f"累计违约{payload.get('violation_count', 0)}次，预约资格冻结至{frozen_local}。",
        )]

    if event_type == NotificationEventType.ACCOUNT_UNFROZEN.value:
        recipient_id = _payload_user_id(payload)
        if recipient_id is None:
            return []
        return [(
            recipient_id, "预约资格已恢复",
            "管理员已解除冻结，可重新申请；违约记录保留。",
        )]

    applicant_id = _payload_user_id(payload)
    if applicant_id is None:
        return []

    if event_type == NotificationEventType.APPROVAL_OVERDUE.value:
        party = approval_repo.reservation_party(db, event.reservation_id)
        if party is None or party.reservation.status != ReservationStatus.PENDING.value:
            return []
        return [(recipient, "预约审批超时", f"{eq}预约 {no} 已超过两工作日，请查看审批工作台。")
                for recipient in _enabled_admins(db, exclude_id=applicant_id)]

    if event_type == NotificationEventType.RESERVATION_REMINDER.value:
        if not _reminder_still_valid(db, event, now):
            return []
        start_local = _format_start_local(payload)
        return [(
            applicant_id, "预约即将开始",
            f"{eq}将于{start_local}开始，请在开始前后 15 分钟内签到；距开始已不足 2 小时，无法自助取消。",
        )]

    if event_type == NotificationEventType.RESERVATION_CREATED.value:
        applicant = db.get(User, applicant_id)
        author = _identity(applicant)
        messages = [
            (applicant_id, "预约申请已提交",
             f"您预约的{eq}，{when}，预约号{no}，已提交，等待管理员审批。"),
        ]
        for admin_id in _enabled_admins(db, exclude_id=applicant_id):
            messages.append((
                admin_id, "新的预约申请待审批",
                f"{author}申请使用{eq}，{when}，预约号{no}，请及时审批。",
            ))
        return messages

    if event_type == NotificationEventType.RESERVATION_LATE_RETURN.value:
        applicant = db.get(User, applicant_id)
        author = _identity(applicant)
        messages = [
            (applicant_id, "预约违约：逾期未归还",
             f"您预约的{eq}，{when}，预约号{no}，超过结束后 30 分钟仍未归还，记违约 1 次，请尽快交回设备。"),
        ]
        for admin_id in _enabled_admins(db, exclude_id=applicant_id):
            messages.append((
                admin_id, "设备逾期未归还",
                f"{author}使用的{eq}已逾期，设备暂停接单，请联系归还后在审批工作台确认。",
            ))
        return messages

    if event_type == NotificationEventType.RESERVATION_CANCELLED.value:
        cancel_reason = payload.get("cancel_reason")
        if cancel_reason:
            return [(
                applicant_id, "预约已被系统取消",
                f"您预约的{eq}，{when}，预约号{no}已被系统取消，取消原因：{cancel_reason}。",
            )]
        return [(
            applicant_id, "预约已取消",
            f"您预约的{eq}，{when}，预约号{no}已取消，占用时段已释放。",
        )]

    if event_type == NotificationEventType.RESERVATION_APPROVED.value:
        opinion = payload.get("opinion")
        content = f"您预约的{eq}，{when}，预约号{no}已通过审批，请在开始前后 15 分钟内签到"
        if opinion:
            content += f"；审批意见：{opinion}"
        return [(applicant_id, "预约已通过审批", content + "。")]

    if event_type == NotificationEventType.RESERVATION_REJECTED.value:
        opinion = payload.get("opinion") or "无"
        return [(
            applicant_id, "预约未通过审批",
            f"您预约的{eq}，{when}，预约号{no}未通过审批，驳回意见：{opinion}；占用时段已释放。",
        )]

    if event_type == NotificationEventType.RESERVATION_NO_SHOW.value:
        return [(
            applicant_id, "预约违约：未按时签到",
            f"您预约的{eq}，{when}，预约号{no}，未在开始后 15 分钟内签到，记违约 1 次；累计 3 次将冻结 30 天。",
        )]

    if event_type == NotificationEventType.CUSTODY_RELEASED.value:
        received_at = _parse_time(payload.get("received_at"))
        received_local = (to_local(received_at, _payload_zone(payload)).strftime("%Y-%m-%d %H:%M")
                          if received_at is not None else "")
        return [(
            applicant_id, "设备归还已确认",
            f"管理员已确认{eq}（{no}）实物归还，确认时间{received_local}。",
        )]

    raise UnknownEventTypeError(event_type)


def _due_condition(now: datetime):
    return or_(
        and_(NotificationEvent.status == NotificationEventStatus.PENDING.value,
             NotificationEvent.available_at <= now),
        and_(NotificationEvent.status == NotificationEventStatus.PROCESSING.value,
             NotificationEvent.locked_until < now),
    )


def _candidate_ids(now: datetime, limit: int) -> list[int]:
    with SessionLocal() as db:
        return list(db.scalars(
            select(NotificationEvent.id)
            .where(_due_condition(now))
            .order_by(NotificationEvent.id)
            .limit(limit)
        ))


def _claim(event_id: int, now: datetime) -> bool:
    db = SessionLocal()
    try:
        begin_write(db)
        result = db.execute(
            update(NotificationEvent)
            .where(NotificationEvent.id == event_id, _due_condition(now))
            .values(
                status=NotificationEventStatus.PROCESSING.value,
                locked_until=now + timedelta(seconds=rules.NOTIFY_LEASE_SECONDS),
                attempt_count=NotificationEvent.attempt_count + 1,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            return False
        db.commit()
        return True
    except Exception:
        db.rollback()
        logger.exception("Claim notification event %s failed", event_id)
        return False
    finally:
        db.close()


def _mark_sent(event_id: int, now: datetime) -> None:
    db = SessionLocal()
    try:
        begin_write(db)
        db.execute(
            update(NotificationEvent)
            .where(NotificationEvent.id == event_id)
            .values(status=NotificationEventStatus.SENT.value, processed_at=now, locked_until=None)
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Mark notification event %s sent failed", event_id)
    finally:
        db.close()


def _handle_failure(event_id: int, now: datetime, *, force_failed: bool = False) -> str:
    db = SessionLocal()
    try:
        begin_write(db)
        event = db.get(NotificationEvent, event_id)
        if event is None:
            db.rollback()
            return "failed"
        if force_failed or event.attempt_count >= rules.NOTIFY_MAX_ATTEMPTS:
            event.status = NotificationEventStatus.FAILED.value
            event.processed_at = now
            event.locked_until = None
            db.commit()
            return "failed"
        exponent = max(event.attempt_count - 1, 0)
        delay = min(rules.NOTIFY_BACKOFF_BASE_SECONDS * (2 ** exponent),
                    rules.NOTIFY_BACKOFF_MAX_SECONDS)
        event.status = NotificationEventStatus.PENDING.value
        event.available_at = now + timedelta(seconds=delay)
        event.locked_until = None
        db.commit()
        return "retried"
    except Exception:
        db.rollback()
        logger.exception("Failure transition failed for notification event %s", event_id)
        return "failed"
    finally:
        db.close()


def _deliver(event_id: int, now: datetime) -> tuple[str, int]:
    db = SessionLocal()
    try:
        begin_write(db)
        event = db.get(NotificationEvent, event_id)
        if event is None:
            db.rollback()
            return "failed", 0
        try:
            messages = _resolve_messages(db, event, now)
        except UnknownEventTypeError:
            db.rollback()
            logger.error("Unknown notification event type %r for event %s",
                         event.event_type, event_id)
            return _handle_failure(event_id, now, force_failed=True), 0
        except Exception:
            db.rollback()
            logger.exception("Render notification event %s failed", event_id)
            return _handle_failure(event_id, now), 0

        delivered = set(db.scalars(
            select(Notification.recipient_id).where(Notification.event_id == event_id)
        ))
        rows = []
        seen: set[int] = set()
        for recipient_id, title, content in messages:
            if recipient_id in seen or recipient_id in delivered:
                continue
            seen.add(recipient_id)
            rows.append({
                "event_id": event_id,
                "recipient_id": recipient_id,
                "title": str(title)[:50],
                "content": str(content)[:500],
                "created_at": now,
            })
        if rows:
            db.execute(insert(Notification), rows)
        event.status = NotificationEventStatus.SENT.value
        event.processed_at = now
        event.locked_until = None
        db.commit()
        return "sent", len(rows)
    except IntegrityError as error:
        db.rollback()
        if unique_constraint_name(error) == "uq_notice_event_recipient":
            _mark_sent(event_id, now)
            return "sent", 0
        logger.exception("Integrity error delivering notification event %s", event_id)
        return _handle_failure(event_id, now), 0
    except Exception:
        db.rollback()
        logger.exception("Delivery failed for notification event %s", event_id)
        return _handle_failure(event_id, now), 0
    finally:
        db.close()


def dispatch_notification_events(now: datetime | None = None,
                                 *, limit: int = rules.NOTIFY_BATCH_LIMIT) -> dict:
    now = now or utcnow()
    summary = {"sent": 0, "retried": 0, "failed": 0, "notifications": 0}
    for event_id in _candidate_ids(now, limit):
        try:
            if not _claim(event_id, now):
                continue
            outcome, inserted = _deliver(event_id, now)
        except Exception:
            logger.exception("Unexpected dispatch failure for event %s", event_id)
            continue
        if outcome in summary:
            summary[outcome] += 1
        summary["notifications"] += inserted
    return summary


def scan_upcoming_reminders(now: datetime | None = None, *, limit: int = 200) -> int:
    now = now or utcnow()
    horizon = now + timedelta(seconds=rules.REMINDER_LEAD_SECONDS)
    with SessionLocal() as db:
        candidates = list(db.execute(
            select(Reservation.id)
            .where(Reservation.status == ReservationStatus.APPROVED.value,
                   Reservation.start_at > now, Reservation.start_at <= horizon)
            .order_by(Reservation.start_at, Reservation.id).limit(limit)
        ).scalars())
        keys = [f"reservation_reminder:{reservation_id}" for reservation_id in candidates]
        existing = (set(db.scalars(select(NotificationEvent.event_key).where(
            NotificationEvent.event_key.in_(keys)))) if keys else set())

    created = 0
    for reservation_id in candidates:
        event_key = f"reservation_reminder:{reservation_id}"
        if event_key in existing:
            continue
        db = SessionLocal()
        try:
            begin_write(db)
            party = approval_repo.reservation_party(db, reservation_id)
            if (party is None
                    or party.reservation.status != ReservationStatus.APPROVED.value
                    or party.reservation.start_at <= now
                    or party.reservation.start_at > horizon):
                db.rollback()
                continue
            db.add(NotificationEvent(
                event_key=event_key,
                event_type=NotificationEventType.RESERVATION_REMINDER.value,
                reservation_id=reservation_id,
                payload=notification_payload(party.reservation, party.equipment, party.lab),
                available_at=now,
            ))
            db.commit()
            created += 1
        except IntegrityError as error:
            db.rollback()
            if unique_constraint_name(error) != "uq_notice_event_key":
                logger.exception("Reminder event insert failed for reservation %s", reservation_id)
            continue
        except Exception:
            db.rollback()
            logger.exception("Reminder scan failed for reservation %s", reservation_id)
            continue
        finally:
            db.close()
    return created


def scan_overdue_reviews(now: datetime | None = None, *, limit: int = 200) -> int:
    from app.models.resource import Equipment, Lab
    from app.services.approval_service import _workdays_since

    now = now or utcnow()
    event_type = NotificationEventType.APPROVAL_OVERDUE.value
    with SessionLocal() as db:
        begin_write(db)
        sent = select(NotificationEvent.id).where(
            NotificationEvent.reservation_id == Reservation.id,
            NotificationEvent.event_type == event_type).exists()
        candidates = db.execute(
            select(Reservation, Equipment, Lab).join(Equipment, Equipment.id == Reservation.equipment_id)
            .join(Lab, Lab.id == Equipment.lab_id)
            .where(Reservation.status == ReservationStatus.PENDING.value,
                   Reservation.created_at < now - timedelta(days=2), ~sent)
            .order_by(Reservation.created_at, Reservation.id).limit(limit).with_for_update()
        )
        count = 0
        for row, equipment, lab in candidates:
            tz = zone(lab.time_zone)
            days = _workdays_since(to_local(row.created_at, tz).date(), to_local(now, tz).date())
            if days <= rules.REVIEW_OVERDUE_WORKDAYS:
                continue
            db.add(NotificationEvent(event_key=f"approval_overdue:{row.id}", event_type=event_type,
                                     reservation_id=row.id, payload=notification_payload(row, equipment, lab),
                                     available_at=now))
            count += 1
        db.commit()
        return count
