"""超时违约扫描：应用内随 lifespan 周期调度，也可手动执行 `python -m app.jobs.scan`。"""

import asyncio

from app.core.logging import configure_logging, get_logger
from app.core.rules import SCAN_INTERVAL_SECONDS

logger = get_logger(__name__)


async def scan_loop() -> None:
    """后台扫描循环：每 SCAN_INTERVAL_SECONDS 一轮；由 main.lifespan 按 SCAN_ENABLED 启停。"""
    from app.services.violation_service import scan_violations

    while True:
        try:
            await asyncio.to_thread(scan_violations)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Violation scan failed")
        await asyncio.sleep(SCAN_INTERVAL_SECONDS)


def main() -> int:
    configure_logging()
    from app.core.database import initialize_schema
    from app.services.user_service import initialize
    from app.services.violation_service import scan_violations

    initialize_schema()
    initialize()
    summary = scan_violations()
    logger.info("Scan finished: %(no_show)d no_show, %(late_return)d late_return.", summary)
    print("扫描完成：no_show 结算 {no_show} 条，late_return 结算 {late_return} 条。".format(**summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
