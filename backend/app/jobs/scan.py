"""超时违约扫描、临近提醒与 Outbox 投递调度：随 lifespan 周期调度，也可 `python -m app.jobs.scan` 手动执行。"""

import asyncio

from app.core.logging import configure_logging, get_logger
from app.core.rules import NOTIFY_INTERVAL_SECONDS, SCAN_INTERVAL_SECONDS

logger = get_logger(__name__)


def _run_scan_cycle() -> None:
    from app.services.notification_dispatcher import (
        dispatch_notification_events, scan_overdue_reviews, scan_upcoming_reminders,
    )
    from app.services.violation_service import scan_violations

    for name, step in (
        ("scan_violations", scan_violations),
        ("scan_upcoming_reminders", scan_upcoming_reminders),
        ("scan_overdue_reviews", scan_overdue_reviews),
        ("dispatch_notification_events", dispatch_notification_events),
    ):
        try:
            step()
        except Exception:
            logger.exception("%s failed", name)


async def scan_loop() -> None:
    """后台扫描循环：每 SCAN_INTERVAL_SECONDS 一轮；由 main.lifespan 按 SCAN_ENABLED 启停。"""
    while True:
        try:
            await asyncio.to_thread(_run_scan_cycle)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Scheduled scan cycle failed")
        await asyncio.sleep(SCAN_INTERVAL_SECONDS)


async def notify_loop() -> None:
    """通知投递循环：每 NOTIFY_INTERVAL_SECONDS 一轮，仅消费 Outbox 事件。"""
    from app.services.notification_dispatcher import dispatch_notification_events

    while True:
        try:
            await asyncio.to_thread(dispatch_notification_events)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Notification dispatch loop failed")
        await asyncio.sleep(NOTIFY_INTERVAL_SECONDS)


def main() -> int:
    configure_logging()
    from app.core.database import initialize_schema
    from app.services.notification_dispatcher import (
        dispatch_notification_events, scan_overdue_reviews, scan_upcoming_reminders,
    )
    from app.services.user_service import initialize
    from app.services.violation_service import scan_violations

    initialize_schema()
    initialize()
    summary = scan_violations()
    reminders = scan_upcoming_reminders()
    review_reminders = scan_overdue_reviews()
    delivery = dispatch_notification_events()
    logger.info("Scan finished: %(no_show)d no_show, %(late_return)d late_return.", summary)
    logger.info("Reminder scan created %d events; dispatch summary: %s.", reminders, delivery)
    print(
        "扫描完成：no_show 结算 {no_show} 条，late_return 结算 {late_return} 条；"
        "临近提醒新建 {reminders} 条事件，审批超时提醒 {review_reminders} 条；通知投递 sent {sent}、retried {retried}、"
        "failed {failed}，生成消息 {notifications} 条。".format(
            reminders=reminders, review_reminders=review_reminders, **summary, **delivery)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
