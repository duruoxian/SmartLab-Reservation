"""Application entry point."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.database import ping
from app.core.exceptions import setup_exception_handlers
from app.core.logging import RequestIdMiddleware, configure_logging, get_logger
from app.core.response import response
from app.core.rules import SCAN_ENABLED
from app.core.security import TOKEN_HEADER
from app.jobs.scan import notify_loop, scan_loop
from app.routers.admin import router as admin_router
from app.routers.stats import router as stats_router
from app.routers.approval import router as approval_router
from app.routers.auth import router as auth_router
from app.routers.notification import admin_router as notification_admin_router
from app.routers.notification import router as notification_router
from app.routers.reservation import router as reservation_router
from app.routers.resource import router as resource_router
from app.routers.teaching import router as teaching_router
from app.services.user_service import initialize

configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    tasks = ([asyncio.create_task(scan_loop()), asyncio.create_task(notify_loop())]
             if SCAN_ENABLED else [])
    logger.info("SmartLab API ready.")
    yield
    for task in tasks:
        task.cancel()
    for task in tasks:
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="智约实验室设备预约系统", version="0.4.0", lifespan=lifespan)
setup_exception_handlers(app)
app.include_router(auth_router)
app.include_router(resource_router)
app.include_router(reservation_router)
app.include_router(approval_router)
app.include_router(notification_router)
app.include_router(notification_admin_router)
app.include_router(teaching_router)
app.include_router(admin_router)
app.include_router(stats_router)


@app.middleware("http")
async def session_headers(request: Request, call_next):
    result = await call_next(request)
    if request.url.path.startswith("/api/"):
        result.headers["Cache-Control"] = "no-store"
    if token := getattr(request.state, "next_token", None):
        result.headers[TOKEN_HEADER] = token
    return result


# 后添加的中间件位于最外层：请求 ID 覆盖包括异常处理在内的整个请求过程。
app.add_middleware(RequestIdMiddleware)


@app.get("/api/health", tags=["健康检查"])
def health() -> JSONResponse:
    if not ping():
        return JSONResponse(response({"status": "unavailable"}, "数据库暂不可用", code=503), status_code=503)
    return JSONResponse(response({"status": "ok", "version": app.version}))
